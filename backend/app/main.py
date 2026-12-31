from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.session import engine, ensure_schema_columns


def _resolve_frontend_dist(configured: str | None) -> Path | None:
    if configured:
        candidate = Path(configured)
        if not candidate.is_absolute():
            candidate = Path.cwd() / candidate
        return candidate if (candidate / "index.html").is_file() else None

    repo_root = Path(__file__).resolve().parents[2]
    for candidate in (
        repo_root / "frontend_dist",
        repo_root / "frontend" / "dist",
    ):
        if (candidate / "index.html").is_file():
            return candidate
    return None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema exists for zero-config local runs; Alembic manages versioned migrations.
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns(engine)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "比對客戶需求內文與歷史資料庫需求之相似度，參照高相似度需求當時的分類結果與問答內容。"
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.api_v1_prefix)

    dist_dir = _resolve_frontend_dist(settings.frontend_dist_dir)
    app.state.frontend_served = dist_dir is not None

    if dist_dir is not None:
        resolved_root = dist_dir.resolve()
        assets_dir = resolved_root / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            if full_path:
                candidate = (resolved_root / full_path).resolve()
                if candidate.is_relative_to(resolved_root) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(resolved_root / "index.html")

    return app


app = create_app()
