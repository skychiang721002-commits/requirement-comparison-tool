import io
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import Requirement, RequirementEmbedding
from app.db.session import create_db_engine
from app.services.embedding.base import EmbeddingProvider
from app.services.embedding.harrier import SentenceTransformerProvider
from app.services.embedding.mock import HashEmbeddingProvider
from app.services.job_manager import job_manager
from app.services.requirement_service import (
    build_length_sorted_text_batches,
    rebuild_all_embeddings,
    upsert_embedding_for_requirements,
)


class _RecordingProvider(EmbeddingProvider):
    provider_name = "recording"
    model_name = "recording-mock-16d"

    def __init__(self, cancel_event: threading.Event | None = None, cancel_after: int = 0):
        self.calls: list[list[str]] = []
        self._cancel_event = cancel_event
        self._cancel_after = cancel_after

    @property
    def dimension(self) -> int:
        return 16

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        self.calls.append(list(texts))
        if (
            self._cancel_event is not None
            and self._cancel_after > 0
            and len(self.calls) >= self._cancel_after
        ):
            self._cancel_event.set()
        rng = np.random.default_rng(42)
        return rng.random((len(texts), 16), dtype=np.float32)

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        return self.embed_documents(texts)


def _wait_for_job(client: TestClient, job_id: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = client.get(f"/api/v1/jobs/{job_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in {"completed", "failed", "cancelled"}:
            return data
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


def test_build_length_sorted_text_batches_dedup_sort_and_char_cap():
    texts = [
        "x" * 100,
        "a" * 5,
        "b" * 10,
        "a" * 5,  # duplicate
        "c" * 40,
        "d" * 60,
        "e" * 15,
    ]
    batches = build_length_sorted_text_batches(texts, max_batch_size=3, max_batch_chars=80)
    flattened = [t for batch in batches for t in batch]
    assert len(flattened) == 6
    assert [len(t) for t in flattened] == [5, 10, 15, 40, 60, 100]
    for batch in batches:
        assert len(batch) <= 3
        if len(batch) > 1:
            assert sum(len(t) for t in batch) <= 80


def test_upsert_embedding_dedup_sorted_progress_and_cancel(tmp_path: Path):
    db_file = tmp_path / "upsert.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    with SessionMaker() as db:
        reqs = [
            Requirement(
                source_project="P1",
                content="long text " * 8,
                normalized_content="long text " * 8,
            ),
            Requirement(source_project="P1", content="tiny", normalized_content="tiny"),
            Requirement(source_project="P1", content="tiny", normalized_content="tiny"),
            Requirement(
                source_project="P1",
                content="medium text",
                normalized_content="medium text",
            ),
            Requirement(
                source_project="P1",
                content="another medium text",
                normalized_content="another medium text",
            ),
        ]
        db.add_all(reqs)
        db.commit()

        events: list[tuple[int, int, str]] = []
        cancel_event = threading.Event()
        provider = _RecordingProvider(cancel_event=cancel_event, cancel_after=1)

        count = upsert_embedding_for_requirements(
            db,
            reqs,
            provider,
            batch_size=2,
            commit_per_batch=True,
            progress_callback=lambda d, t, m: events.append((d, t, m)),
            cancel_event=cancel_event,
        )
        # First sorted unique batch: ["tiny", "medium text"] covers 3 rows ("tiny" x2 + 1)
        assert provider.calls == [["tiny", "medium text"]]
        assert count == 3
        assert events[0][0] == 0
        assert any(d == 3 and t == 5 for d, t, _ in events)

    # Separate session confirms committed partial progress survived cancellation
    with SessionMaker() as db:
        emb_count = int(db.scalar(select(func.count(RequirementEmbedding.requirement_id))) or 0)
        assert emb_count == 3

        # Now resume with missing_only=True using a normal provider
        resume_provider = _RecordingProvider()
        rebuilt = rebuild_all_embeddings(
            db,
            resume_provider,
            missing_only=True,
            batch_size=2,
            commit_per_batch=True,
        )
        # The 3 rows from batch 1 used the exact same model_name, so only 2 remain missing!
        assert rebuilt == 2
        total_emb = int(db.scalar(select(func.count(RequirementEmbedding.requirement_id))) or 0)
        assert total_emb == 5

    engine.dispose()


def test_sentence_transformer_provider_applies_max_seq_and_batch_size(monkeypatch):
    recorded: dict[str, object] = {}

    class _FakeSentenceTransformer:
        def __init__(self, model_name: str, **kwargs):
            recorded["model_name"] = model_name
            recorded["init_kwargs"] = kwargs
            self.max_seq_length = 32768

        def get_sentence_embedding_dimension(self) -> int:
            return 8

        def encode(self, texts, **kwargs):
            recorded["encode_kwargs"] = kwargs
            return np.ones((len(texts), 8), dtype=np.float32)

    fake_mod = types.ModuleType("sentence_transformers")
    fake_mod.SentenceTransformer = _FakeSentenceTransformer  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_mod)

    provider = SentenceTransformerProvider(
        model_name="microsoft/harrier-oss-v1-270m",
        local_files_only=True,
        batch_size=6,
        max_seq_length=384,
    )
    vecs = provider.embed_documents(["hello display spec"])
    assert vecs.shape == (1, 8)
    assert provider._model is not None
    assert provider._model.max_seq_length == 384
    assert recorded["encode_kwargs"]["batch_size"] == 6  # type: ignore[index]


def test_async_import_rebuild_and_batch_compare_export(test_client: TestClient):
    job_manager.reset()
    sa_csv = (
        "ID,A_CustomerObjectID,Specification Analysis,A_Category_SA,"
        "A_ObjectType,QA_Question,QA_Answer\n"
        "SA1,SYN-001,The display shall operate from 9V to 16V DC.,HW,"
        "Non Functional,Is 9V minimum?,Yes\n"
        "SA2,SYN-002,Touch panel shall support glove operation.,SW,Functional,,\n"
        "SA3,,1.0 Overview,,Heading,,\n"
    ).encode("utf-8")

    # 1. Async import
    res = test_client.post(
        "/api/v1/imports/commit-async",
        files={"file": ("sa_async.csv", sa_csv, "text/csv")},
        data={"source_project": "ASYNC_PRJ", "skip_headings": "true"},
    )
    assert res.status_code == 200
    import_job = _wait_for_job(test_client, res.json()["job_id"])
    assert import_job["status"] == "completed"
    assert import_job["percent"] == 100.0
    assert import_job["result"]["imported_count"] == 2
    assert import_job["result"]["embedded_count"] == 2
    assert import_job["result"]["qa_created_count"] == 1

    # 2. Async rebuild (missing_only=true -> 0 rows need recompute)
    reb = test_client.post("/api/v1/index/rebuild-async?missing_only=true")
    assert reb.status_code == 200
    reb_job = _wait_for_job(test_client, reb.json()["job_id"])
    assert reb_job["status"] == "completed"
    assert reb_job["result"]["rebuilt_count"] == 0

    # 3. Async batch compare + cached Excel export
    incoming_csv = (
        "A_CustomerObjectID,Specification Analysis,A_ObjectType\n"
        "CUST-1,Operating voltage range shall be 9V to 16V DC.,Non Functional\n"
        "CUST-2,Screen touch must work with gloves.,Functional\n"
    ).encode("utf-8")
    cmp_res = test_client.post(
        "/api/v1/compare/batch-async",
        files={"file": ("incoming.csv", incoming_csv, "text/csv")},
        data={"top_k": "2"},
    )
    assert cmp_res.status_code == 200
    cmp_job = _wait_for_job(test_client, cmp_res.json()["job_id"])
    assert cmp_job["status"] == "completed"
    assert cmp_job["can_export"] is True
    assert cmp_job["result"]["compared_rows"] == 2

    export_res = test_client.get(f"/api/v1/jobs/{cmp_job['job_id']}/export")
    assert export_res.status_code == 200
    wb = load_workbook(io.BytesIO(export_res.content), read_only=True)
    try:
        assert wb.sheetnames == ["Comparison_Results", "All_TopK_Matches", "Summary"]
    finally:
        wb.close()

    # 4. List jobs endpoint includes all three jobs
    jobs_list = test_client.get("/api/v1/jobs")
    assert jobs_list.status_code == 200
    ids = {j["job_id"] for j in jobs_list.json()}
    assert {import_job["job_id"], reb_job["job_id"], cmp_job["job_id"]}.issubset(ids)

    # 5. Missing job returns 404
    assert test_client.get("/api/v1/jobs/doesnotexist").status_code == 404
    assert test_client.post("/api/v1/jobs/doesnotexist/cancel").status_code == 404
    assert test_client.get("/api/v1/jobs/doesnotexist/export").status_code == 404


def test_cancel_queued_job():
    job_manager.reset()
    blocker = threading.Event()
    started = threading.Event()

    def _block_worker(ctx):
        started.set()
        blocker.wait(timeout=5.0)
        return {"ok": True}, "done"

    first = job_manager.submit(
        job_type="rebuild",
        title="blocker",
        total=1,
        worker_fn=_block_worker,
    )
    assert started.wait(timeout=2.0)

    second = job_manager.submit(
        job_type="rebuild",
        title="queued",
        total=5,
        worker_fn=lambda ctx: ({"ok": False}, "should not run"),
    )
    cancelled = job_manager.cancel_job(second.job_id)
    assert cancelled is not None
    blocker.set()

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        st = job_manager.get_job(second.job_id)
        if st and st.status == "cancelled":
            break
        time.sleep(0.05)
    assert job_manager.get_job(second.job_id).status == "cancelled"  # type: ignore[union-attr]
    assert first.job_id != second.job_id


def test_hash_provider_compatibility_in_rebuild(tmp_path: Path):
    db_file = tmp_path / "hash_compat.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    with SessionMaker() as db:
        db.add(Requirement(source_project="P", content="Display brightness 800 cd/m2"))
        db.commit()
        n = rebuild_all_embeddings(db, HashEmbeddingProvider(dim=32))
        assert n == 1
    engine.dispose()
