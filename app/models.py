"""Datenbankmodelle: Gewinnspiele, Quellen, Freunde, Einstellungen."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utcnow() -> datetime:
    """Naive UTC-Zeit (SQLite speichert keine Zeitzonen)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Giveaway(Base):
    __tablename__ = "giveaways"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(500), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    target_url: Mapped[str] = mapped_column(String(1200))
    source_name: Mapped[str] = mapped_column(String(200), default="")

    prize_description: Mapped[str] = mapped_column(Text, default="")
    estimated_value_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    deadline_raw: Mapped[str] = mapped_column(String(120), default="")
    region: Mapped[str] = mapped_column(String(20), default="Unbekannt")
    platform: Mapped[str] = mapped_column(String(30), default="Web")
    host_handle: Mapped[str] = mapped_column(String(100), default="")

    like_required: Mapped[bool] = mapped_column(Boolean, default=False)
    follow_required: Mapped[bool] = mapped_column(Boolean, default=False)
    story_share_required: Mapped[bool] = mapped_column(Boolean, default=False)
    comment_required: Mapped[bool] = mapped_column(Boolean, default=False)
    tags_needed: Mapped[int] = mapped_column(Integer, default=0)
    extra_requirements: Mapped[str] = mapped_column(Text, default="[]")

    score: Mapped[int] = mapped_column(Integer, default=50)
    score_reason: Mapped[str] = mapped_column(Text, default="")
    analysis_source: Mapped[str] = mapped_column(String(20), default="regex")

    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    skip_reason: Mapped[str] = mapped_column(String(60), default="")
    suggested_comment: Mapped[str] = mapped_column(Text, default="")

    telegram_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    telegram_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    url_hash: Mapped[str] = mapped_column(String(40), index=True)
    title_hash: Mapped[str] = mapped_column(String(40), index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1200), unique=True)
    type: Mapped[str] = mapped_column(String(20), default="auto")  # auto | rss | web
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Friend(Base):
    __tablename__ = "friends"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    handle: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
