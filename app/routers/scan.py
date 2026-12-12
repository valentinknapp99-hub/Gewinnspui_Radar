"""Endpunkte für Scan-Lauf und Metadaten."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Friend, Giveaway, Source
from ..schemas import MetaOut, ScanReport
from ..services.scanner import run_scan
from ..telegram_notifier import get_telegram_config

router = APIRouter(prefix="/api", tags=["scan"])


@router.post("/scan", response_model=ScanReport)
async def scan_now(
    source_ids: list[int] | None = Body(default=None, embed=True),
    db: Session = Depends(get_db),
) -> ScanReport:
    return await run_scan(db, source_ids=source_ids)


@router.get("/meta", response_model=MetaOut)
def meta(db: Session = Depends(get_db)) -> MetaOut:
    platforms = [row for row in db.scalars(select(Giveaway.platform).distinct()).all() if row]
    regions = [row for row in db.scalars(select(Giveaway.region).distinct()).all() if row]
    status_rows = db.execute(
        select(Giveaway.status, func.count()).group_by(Giveaway.status)
    ).all()
    counts = {status: count for status, count in status_rows}
    counts["total"] = sum(counts.values())
    counts["friends"] = db.scalar(select(func.count()).select_from(Friend)) or 0
    counts["sources"] = db.scalar(select(func.count()).select_from(Source)) or 0
    counts["sources_enabled"] = (
        db.scalar(select(func.count()).select_from(Source).where(Source.enabled.is_(True))) or 0
    )

    settings = get_settings()
    scheduler_enabled, scheduler_interval = settings.scheduler_config()
    return MetaOut(
        platforms=sorted(platforms),
        regions=sorted(regions),
        counts=counts,
        llm_enabled=settings.llm_enabled,
        llm_model=settings.llm_model if settings.llm_enabled else None,
        scheduler_enabled=scheduler_enabled,
        scheduler_interval_minutes=scheduler_interval,
        friends_count=counts["friends"],
        telegram_enabled=get_telegram_config().enabled,
        telegram_min_score=get_telegram_config().min_score,
    )
