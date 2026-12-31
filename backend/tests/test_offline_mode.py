import io
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import create_db_engine, get_db
from app.main import _resolve_frontend_dist, create_app
from app.services.embedding.factory import reset_embedding_provider
from app.services.embedding.harrier import SentenceTransformerProvider

REPO_ROOT = Path(__file__).resolve().parents[2]
SA_CSV = REPO_ROOT / "sample_data" / "historical_sa_sample.csv"
INCOMING_CSV = REPO_ROOT / "sample_data" / "incoming_customer_req_sample.csv"


def test_spa_static_serving_and_api_404_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist_dir = tmp_path / "frontend_dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>Offline SPA OK</body></html>", "utf-8")
    (dist_dir / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", "utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", "utf-8")

    db_url = f"sqlite:///{tmp_path / 'spa_test.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "mock")
    monkeypatch.setenv("EMBEDDING_LOCAL_FILES_ONLY", "true")
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist_dir))
    get_settings.cache_clear()
    reset_embedding_provider()

    engine = create_db_engine(db_url)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    app = create_app()

    def _override_db():
        db: Session = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db

    try:
        with TestClient(app) as client:
            root = client.get("/")
            assert root.status_code == 200
            assert "Offline SPA OK" in root.text

            fav = client.get("/favicon.svg")
            assert fav.status_code == 200
            assert "svg" in fav.text

            js = client.get("/assets/app.js")
            assert js.status_code == 200
            assert "console.log" in js.text

            spa_route = client.get("/compare/history/123")
            assert spa_route.status_code == 200
            assert "Offline SPA OK" in spa_route.text

            api_404 = client.get("/api/v1/does-not-exist")
            assert api_404.status_code == 404
            assert api_404.json()["detail"] == "Not Found"

            health = client.get("/api/v1/health")
            assert health.status_code == 200
            body = health.json()
            assert body["offline_mode"] is True
            assert body["frontend_served"] is True
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        get_settings.cache_clear()
        reset_embedding_provider()


def test_harrier_provider_offline_missing_local_path_raises(tmp_path: Path) -> None:
    missing = tmp_path / "harrier-oss-v1-270m-missing"
    provider = SentenceTransformerProvider(
        model_name=str(missing),
        local_files_only=True,
    )
    with pytest.raises(RuntimeError, match="Offline model directory not found"):
        provider.embed_queries(["display temperature requirement"])


def test_download_model_script_help() -> None:
    script = REPO_ROOT / "scripts" / "download_model.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--model" in proc.stdout
    assert "--output" in proc.stdout


def test_qa_bulk_import_idempotent_and_template(test_client) -> None:
    tpl = test_client.get("/api/v1/imports/qa-template")
    assert tpl.status_code == 200
    tpl_wb = load_workbook(io.BytesIO(tpl.content))
    assert "QA" in tpl_wb.sheetnames

    # Seed historical SA data
    sa_bytes = SA_CSV.read_bytes()
    res = test_client.post(
        "/api/v1/imports/commit",
        files={"file": ("historical_sa_sample.csv", sa_bytes, "text/csv")},
        data={"source_project": "SYN_QA_TEST", "skip_headings": "true"},
    )
    assert res.status_code == 200

    # Create a QA workbook with 1 new QA, 1 unmatched ID, and 1 blank row
    wb = Workbook()
    ws = wb.active
    ws.append(["A_CustomerObjectID", "QA_Question", "QA_Answer", "QA_Notes"])
    ws.append(["SYN-DISP-001(A)", "Support 120Hz refresh?", "No, 60Hz only.", "Rev 1"])
    ws.append(["NON-EXISTENT-999", "Unknown req?", "N/A", ""])
    ws.append(["SYN-DISP-002(A)", "", "Answer without question", ""])
    buf = io.BytesIO()
    wb.save(buf)
    qa_bytes = buf.getvalue()

    first = test_client.post(
        "/api/v1/imports/qa",
        files={
            "file": (
                "qa_extra.xlsx",
                qa_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"source_project": "SYN_QA_TEST"},
    )
    assert first.status_code == 200
    data = first.json()
    assert data["attached_count"] == 1
    assert data["duplicate_skipped_count"] == 0
    assert data["unmatched_count"] == 1
    assert data["skipped_count"] == 1
    assert "NON-EXISTENT-999" in data["unmatched_ids"]

    # Re-importing the exact same file should skip duplicate
    second = test_client.post(
        "/api/v1/imports/qa",
        files={
            "file": (
                "qa_extra.xlsx",
                qa_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"source_project": "SYN_QA_TEST"},
    )
    assert second.status_code == 200
    assert second.json()["attached_count"] == 0
    assert second.json()["duplicate_skipped_count"] == 1


def test_export_batch_compare_has_three_sheets_and_top3(test_client) -> None:
    sa_bytes = SA_CSV.read_bytes()
    inc_bytes = INCOMING_CSV.read_bytes()
    test_client.post(
        "/api/v1/imports/commit",
        files={"file": ("historical_sa_sample.csv", sa_bytes, "text/csv")},
        data={"source_project": "SYN_SA_2026", "skip_headings": "true"},
    )
    export = test_client.post(
        "/api/v1/compare/batch/export",
        files={"file": ("incoming_customer_req_sample.csv", inc_bytes, "text/csv")},
        data={"skip_headings": "true", "top_k": "3"},
    )
    assert export.status_code == 200
    wb = load_workbook(io.BytesIO(export.content))
    assert wb.sheetnames == ["Comparison_Results", "All_TopK_Matches", "Summary"]

    comp_headers = [cell.value for cell in wb["Comparison_Results"][1]]
    assert len(comp_headers) == 28
    assert comp_headers[2] == "Customer Object ID"
    assert comp_headers[3] == "Matched ID"
    assert comp_headers[4] == "Customer Requirement"
    assert comp_headers[5] == "Matched Content"
    assert comp_headers[7] == "Matched Terms"
    assert comp_headers[8] == "Match Level"
    assert comp_headers[9] == "Spec Diff Detail"
    assert comp_headers[10] == "Top1 Score (%)"
    assert comp_headers[20] == "A_Target_Doc"
    assert comp_headers[21] == "Status"
    assert comp_headers[26] == "A_Remarks_from_Customer"
    assert comp_headers[27] == "Reference Q&A"
    # 6 incoming rows × 3 matches = 18 rows + 1 header = 19 rows
    assert wb["All_TopK_Matches"].max_row == 19
    summary_items = [row[0] for row in wb["Summary"].iter_rows(values_only=True)]
    assert "High Matches (>=80%)" in summary_items
    assert "Medium Matches (75-79.9%)" in summary_items
    assert "Low Matches (<75%)" in summary_items
    assert "Stage 1: ID Exact Matches" in summary_items
    assert "Stage 2: BM25 100% Exact Matches" in summary_items
    assert "Stage 3: Semantic Matches" in summary_items


def test_resolve_frontend_dist_autodetects_repo_build() -> None:
    expected = REPO_ROOT / "frontend" / "dist"
    if (expected / "index.html").is_file():
        resolved = _resolve_frontend_dist(None)
        assert resolved is not None
        assert resolved.resolve() == expected.resolve()
