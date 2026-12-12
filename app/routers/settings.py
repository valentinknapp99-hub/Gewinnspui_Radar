"""Endpunkte für einfache App-Einstellungen (Erstaccount für Markierungen)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..services.app_settings import (
    PRIMARY_HANDLE_KEY,
    normalize_handle,
    primary_tag_handle,
    primary_tag_handle_from_env,
    write_setting,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsIn(BaseModel):
    primary_tag_handle: str | None = Field(default=None, max_length=100)


class SettingsOut(BaseModel):
    primary_tag_handle: str
    from_env: bool


@router.get("", response_model=SettingsOut)
def read_settings() -> SettingsOut:
    return SettingsOut(
        primary_tag_handle=primary_tag_handle(),
        from_env=primary_tag_handle_from_env(),
    )


@router.put("", response_model=SettingsOut)
def write_settings(payload: SettingsIn, db: Session = Depends(get_db)) -> SettingsOut:
    if payload.primary_tag_handle is not None:
        raw = payload.primary_tag_handle.strip()
        handle = normalize_handle(raw)
        if raw and not handle:
            raise HTTPException(
                status_code=400,
                detail="Ungültiger Handle. Erlaubt sind Buchstaben, Zahlen, Punkt und "
                "Unterstrich (2–30 Zeichen).",
            )
        write_setting(db, PRIMARY_HANDLE_KEY, handle)
    return SettingsOut(
        primary_tag_handle=primary_tag_handle(),
        from_env=primary_tag_handle_from_env(),
    )
