"""Kleine App-Einstellungen in der Datenbank, mit Vorrang für Umgebungsvariablen."""

from __future__ import annotations

import os
import re

from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import AppSetting

PRIMARY_HANDLE_KEY = "primary_tag_handle"

HANDLE_PATTERN = re.compile(r"^[A-Za-z0-9._]{2,30}$")


def normalize_handle(raw: str | None) -> str:
    """Gibt "@handle" zurück, oder "" wenn der Wert ungültig ist."""
    handle = (raw or "").strip().lstrip("@").strip()
    if not handle or not HANDLE_PATTERN.match(handle):
        return ""
    return f"@{handle}"


def read_setting(key: str) -> str:
    db = SessionLocal()
    try:
        row = db.get(AppSetting, key)
        return (row.value if row else "") or ""
    except Exception:  # noqa: BLE001 - fehlende Tabelle darf nichts blockieren
        return ""
    finally:
        db.close()


def write_setting(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()


def primary_tag_handle() -> str:
    """Fester Erstaccount für Markierungen. Reihenfolge: .env > Web-UI > leer."""
    from_env = normalize_handle(os.getenv("PRIMARY_TAG_HANDLE", ""))
    if from_env:
        return from_env
    return normalize_handle(read_setting(PRIMARY_HANDLE_KEY))


def primary_tag_handle_from_env() -> bool:
    return bool(normalize_handle(os.getenv("PRIMARY_TAG_HANDLE", "")))
