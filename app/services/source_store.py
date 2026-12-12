"""Quellen-Liste als eingecheckte Datei ``data/sources.json``.

GitHub Actions hat keine SQLite-Datenbank. Damit der Scan dort trotzdem die
gleichen Quellen nutzt, wird die lokale Quellenverwaltung zusätzlich in diese
Datei geschrieben (und kann per Git gepusht werden).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import BASE_DIR
from ..database import SessionLocal
from .dedupe import normalize_url

SOURCES_PATH = BASE_DIR / "data" / "sources.json"
VALID_TYPES = {"auto", "rss", "web"}


def _clean_source(item: Any) -> dict[str, Any] | None:
    """Einzelne Quelle prüfen und auf feste Schlüssel bringen."""
    if not isinstance(item, dict):
        return None
    url = normalize_url(str(item.get("url") or ""))
    if not url.startswith(("http://", "https://")):
        return None
    source_type = str(item.get("type") or "auto").strip().lower()
    return {
        "name": str(item.get("name") or url)[:200],
        "url": url,
        "type": source_type if source_type in VALID_TYPES else "auto",
        "enabled": bool(item.get("enabled", True)),
    }


def _clean_list(items: Any) -> list[dict[str, Any]]:
    """Liste bereinigen und nach URL entdoppeln."""
    cleaned: dict[str, dict[str, Any]] = {}
    for item in items if isinstance(items, list) else []:
        source = _clean_source(item)
        if source:
            cleaned[source["url"]] = source
    return list(cleaned.values())


def load_sources_file(path: Path | None = None) -> list[dict[str, Any]]:
    """Quellen aus der Datei lesen. Fehler ergeben eine leere Liste."""
    target = Path(path) if path else SOURCES_PATH
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    raw = data.get("sources", []) if isinstance(data, dict) else data
    return _clean_list(raw)


def save_sources_file(sources: list[dict[str, Any]], path: Path | None = None) -> bool:
    """Schreibt die Datei nur, wenn sich der Inhalt ändert. True = geschrieben."""
    target = Path(path) if path else SOURCES_PATH
    payload = json.dumps({"sources": _clean_list(sources)}, indent=2, ensure_ascii=False) + "\n"
    try:
        if target.exists() and target.read_text(encoding="utf-8") == payload:
            return False
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload, encoding="utf-8")
    return True


def sources_from_db() -> list[dict[str, Any]]:
    """Quellen aus der lokalen SQLite-DB. Ohne DB (GitHub Actions) leer."""
    from sqlalchemy import select

    from ..models import Source

    session = SessionLocal()
    try:
        rows = session.scalars(select(Source).order_by(Source.id)).all()
    except Exception:  # noqa: BLE001 - fehlende Tabelle darf nichts blockieren
        return []
    finally:
        session.close()

    return _clean_list(
        [
            {
                "name": row.name,
                "url": row.url,
                "type": row.type,
                "enabled": bool(row.enabled),
            }
            for row in rows
        ]
    )


def sync_sources_from_db(path: Path | None = None) -> bool:
    """Aktive und inaktive Quellen aus der DB in die Datei schreiben."""
    rows = sources_from_db()
    if not rows:
        return False
    return save_sources_file(rows, path)


def merged_sources(path: Path | None = None) -> list[dict[str, Any]]:
    """Datei und DB zusammenführen (DB gewinnt) und nur aktive Quellen liefern."""
    merged: dict[str, dict[str, Any]] = {}
    for source in load_sources_file(path):
        merged[source["url"]] = source

    db_sources = sources_from_db()
    for source in db_sources:
        merged[source["url"]] = source
    if db_sources:
        # Web-UI-Quellen landen damit automatisch in der eingecheckten Datei.
        save_sources_file(list(merged.values()), path)

    return [source for source in merged.values() if source["enabled"]]
