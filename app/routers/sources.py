"""Endpunkte für den Quellen-Manager."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Source
from ..schemas import SourceIn, SourceOut, SourceUpdate
from ..services.dedupe import normalize_url
from ..services.source_store import sync_sources_from_db

router = APIRouter(prefix="/api/sources", tags=["sources"])


def _sync_file() -> None:
    """Quellen für GitHub Actions in data/sources.json spiegeln."""
    try:
        sync_sources_from_db()
    except OSError:
        pass


@router.get("", response_model=list[SourceOut])
def list_sources(db: Session = Depends(get_db)) -> list[SourceOut]:
    rows = db.scalars(select(Source).order_by(Source.id)).all()
    return [SourceOut.model_validate(row) for row in rows]


@router.post("", response_model=SourceOut, status_code=201)
def create_source(payload: SourceIn, db: Session = Depends(get_db)) -> SourceOut:
    url = normalize_url(payload.url)
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL muss mit http:// oder https:// beginnen")
    if db.scalar(select(Source).where(Source.url == url)):
        raise HTTPException(status_code=409, detail="Quelle existiert bereits")

    source = Source(
        name=payload.name.strip()[:200],
        url=url,
        type=payload.type,
        enabled=payload.enabled,
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    _sync_file()
    return SourceOut.model_validate(source)


@router.patch("/{source_id}", response_model=SourceOut)
def update_source(
    source_id: int, payload: SourceUpdate, db: Session = Depends(get_db)
) -> SourceOut:
    source = db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Quelle nicht gefunden")
    if payload.name is not None:
        source.name = payload.name.strip()[:200]
    if payload.enabled is not None:
        source.enabled = payload.enabled
    if payload.type is not None:
        source.type = payload.type
    db.commit()
    db.refresh(source)
    _sync_file()
    return SourceOut.model_validate(source)


@router.delete("/{source_id}", status_code=204, response_class=Response)
def delete_source(source_id: int, db: Session = Depends(get_db)) -> Response:
    source = db.get(Source, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Quelle nicht gefunden")
    db.delete(source)
    db.commit()
    _sync_file()
    return Response(status_code=204)
