from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_EXTENDED_REQUIREMENT_COLUMNS: tuple[tuple[str, str], ...] = (
    ("status", "VARCHAR(120)"),
    ("remark_internal", "TEXT"),
    ("object_text_bhtc", "TEXT"),
    ("remarks_for_customer", "TEXT"),
    ("status_customer", "VARCHAR(120)"),
    ("remarks_from_customer", "TEXT"),
)


def _ensure_sqlite_dir(database_url: str) -> None:
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        db_path = Path(url.database)
        if not db_path.is_absolute():
            db_path = Path.cwd() / db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)


def ensure_schema_columns(target_engine: Engine) -> None:
    """Safely add newly introduced columns to existing databases without data loss."""
    inspector = inspect(target_engine)
    if "requirements" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("requirements")}
    missing = [
        (name, ddl) for name, ddl in _EXTENDED_REQUIREMENT_COLUMNS if name not in existing
    ]
    if not missing:
        return
    with target_engine.begin() as conn:
        for name, ddl in missing:
            conn.execute(text(f"ALTER TABLE requirements ADD COLUMN {name} {ddl}"))


def create_db_engine(database_url: str) -> Engine:
    _ensure_sqlite_dir(database_url)
    connect_args: dict[str, Any] = {}
    is_sqlite = database_url.startswith("sqlite")
    if is_sqlite:
        connect_args["check_same_thread"] = False

    engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)

    if is_sqlite:
        url = make_url(database_url)
        is_file_db = bool(url.database and url.database != ":memory:")

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            if is_file_db:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    return engine


settings = get_settings()
engine = create_db_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
