"""SQLite-Verbindung über SQLAlchemy."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import BASE_DIR, get_settings


class Base(DeclarativeBase):
    pass


def _database_url() -> str:
    url = get_settings().database_url
    # Relative SQLite-Pfade immer im Projektordner auflösen.
    if url.startswith("sqlite:///./"):
        target = BASE_DIR / url.replace("sqlite:///./", "", 1)
        return f"sqlite:///{target.as_posix()}"
    return url


settings = get_settings()
engine = create_engine(
    _database_url(),
    connect_args={"check_same_thread": False},
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _ensure_columns() -> None:
    """Ergänzt neue Spalten in einer bereits vorhandenen SQLite-Datei."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "giveaways" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("giveaways")}
    additions = {
        "host_handle": "VARCHAR(100) DEFAULT ''",
        "skip_reason": "VARCHAR(60) DEFAULT ''",
        "telegram_sent": "BOOLEAN DEFAULT 0",
        "telegram_message_id": "INTEGER",
    }
    missing = {name: ddl for name, ddl in additions.items() if name not in existing}
    if not missing:
        return
    with engine.begin() as connection:
        for name, ddl in missing.items():
            connection.execute(text(f"ALTER TABLE giveaways ADD COLUMN {name} {ddl}"))


def init_db() -> None:
    Path(BASE_DIR).mkdir(parents=True, exist_ok=True)
    from . import models  # noqa: F401  (Tabellen registrieren)

    Base.metadata.create_all(bind=engine)
    _ensure_columns()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
