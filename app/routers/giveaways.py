"""Endpunkte für Gewinnspiele, Kommentar-Generator und Statuswechsel."""

from __future__ import annotations

import random
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Giveaway, Friend, utcnow
from ..schemas import CommentOut, GiveawayOut, GiveawayUpdate, Status
from ..services import commenter, scoring
from ..services.app_settings import primary_tag_handle
from ..services.entry_filter import skip_reason_for

router = APIRouter(prefix="/api/giveaways", tags=["giveaways"])


def _get_or_404(db: Session, giveaway_id: int) -> Giveaway:
    giveaway = db.get(Giveaway, giveaway_id)
    if not giveaway:
        raise HTTPException(status_code=404, detail="Gewinnspiel nicht gefunden")
    return giveaway


def _serialize(giveaway: Giveaway) -> GiveawayOut:
    return GiveawayOut.model_validate(giveaway)


@router.get("", response_model=list[GiveawayOut])
def list_giveaways(
    status: Status | None = None,
    platform: str | None = None,
    region: str | None = None,
    sort: str = Query(default="score", pattern="^(score|deadline|newest)$"),
    q: str | None = None,
    include_skipped: bool = False,
    hide_story: bool = False,
    max_tags: int | None = Query(default=None, ge=0, le=20),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[GiveawayOut]:
    statement = select(Giveaway)
    if status:
        statement = statement.where(Giveaway.status == status)
    elif not include_skipped:
        statement = statement.where(Giveaway.status != "skipped")
    if hide_story:
        statement = statement.where(Giveaway.story_share_required.is_(False))
    if max_tags is not None:
        statement = statement.where(Giveaway.tags_needed <= max_tags)
    if platform:
        statement = statement.where(Giveaway.platform == platform)
    if region:
        statement = statement.where(Giveaway.region == region)
    if q:
        needle = f"%{q.strip().lower()}%"
        statement = statement.where(
            Giveaway.title.ilike(needle)
            | Giveaway.prize_description.ilike(needle)
            | Giveaway.description.ilike(needle)
        )

    if sort == "score":
        statement = statement.order_by(Giveaway.score.desc(), Giveaway.created_at.desc())
    elif sort == "deadline":
        statement = statement.order_by(Giveaway.deadline.is_(None), Giveaway.deadline.asc())
    else:
        statement = statement.order_by(Giveaway.created_at.desc())

    rows = db.scalars(statement.limit(limit)).all()
    return [_serialize(row) for row in rows]


@router.get("/{giveaway_id}", response_model=GiveawayOut)
def get_giveaway(giveaway_id: int, db: Session = Depends(get_db)) -> GiveawayOut:
    return _serialize(_get_or_404(db, giveaway_id))


@router.patch("/{giveaway_id}", response_model=GiveawayOut)
def update_giveaway(
    giveaway_id: int, payload: GiveawayUpdate, db: Session = Depends(get_db)
) -> GiveawayOut:
    giveaway = _get_or_404(db, giveaway_id)

    if payload.status is not None:
        giveaway.status = payload.status
        giveaway.taken_at = utcnow() if payload.status == "taken" else None
        giveaway.skip_reason = (
            skip_reason_for(giveaway.story_share_required, giveaway.tags_needed)
            if payload.status == "skipped"
            else ""
        )
    if payload.suggested_comment is not None:
        giveaway.suggested_comment = payload.suggested_comment.strip()[:2000]
    if payload.tags_needed is not None:
        giveaway.tags_needed = payload.tags_needed
    if payload.deadline is not None:
        giveaway.deadline = payload.deadline
    if payload.region is not None:
        giveaway.region = payload.region
    if payload.platform is not None:
        giveaway.platform = payload.platform

    giveaway.score, giveaway.score_reason = scoring.compute_score_for(giveaway)
    db.commit()
    db.refresh(giveaway)
    return _serialize(giveaway)


@router.post("/{giveaway_id}/comment", response_model=CommentOut)
def regenerate_comment(giveaway_id: int, db: Session = Depends(get_db)) -> CommentOut:
    giveaway = _get_or_404(db, giveaway_id)
    friends = list(db.scalars(select(Friend.handle).order_by(Friend.id)).all())
    text, warning = commenter.generate_comment(
        giveaway.prize_description or giveaway.title,
        giveaway.tags_needed,
        friends,
        rng=random.Random(),
        primary_handle=primary_tag_handle(),
    )
    giveaway.suggested_comment = text
    db.commit()
    return CommentOut(comment=text, warning=warning)


@router.post("/{giveaway_id}/take", response_model=GiveawayOut)
def mark_taken(giveaway_id: int, db: Session = Depends(get_db)) -> GiveawayOut:
    giveaway = _get_or_404(db, giveaway_id)
    giveaway.status = "taken"
    giveaway.taken_at = utcnow()
    db.commit()
    db.refresh(giveaway)
    return _serialize(giveaway)


@router.post("/{giveaway_id}/skip", response_model=GiveawayOut)
def skip_giveaway(giveaway_id: int, db: Session = Depends(get_db)) -> GiveawayOut:
    giveaway = _get_or_404(db, giveaway_id)
    giveaway.status = "skipped"
    giveaway.taken_at = None
    giveaway.skip_reason = skip_reason_for(giveaway.story_share_required, giveaway.tags_needed)
    db.commit()
    db.refresh(giveaway)
    return _serialize(giveaway)


@router.post("/{giveaway_id}/reset", response_model=GiveawayOut)
def reset_giveaway(giveaway_id: int, db: Session = Depends(get_db)) -> GiveawayOut:
    giveaway = _get_or_404(db, giveaway_id)
    giveaway.status = "new"
    giveaway.taken_at = None
    giveaway.skip_reason = ""
    db.commit()
    db.refresh(giveaway)
    return _serialize(giveaway)


@router.post("/recalculate", response_model=list[GiveawayOut])
def recalculate_scores(db: Session = Depends(get_db)) -> list[GiveawayOut]:
    today = date.today()
    rows = db.scalars(select(Giveaway)).all()
    for row in rows:
        row.score, row.score_reason = scoring.compute_score_for(row, today=today)
    db.commit()
    return [_serialize(row) for row in rows]
