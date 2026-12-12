"""Pydantic-Schemas für die REST-API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Status = Literal["new", "taken", "skipped"]
SourceType = Literal["auto", "rss", "web"]


class GiveawayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    target_url: str
    source_name: str
    prize_description: str
    estimated_value_eur: float | None
    deadline: date | None
    deadline_raw: str
    region: str
    platform: str
    host_handle: str = ""
    like_required: bool
    follow_required: bool
    story_share_required: bool
    comment_required: bool
    tags_needed: int
    extra_requirements: list[str] = Field(default_factory=list)
    score: int
    score_reason: str
    analysis_source: str
    status: Status
    skip_reason: str = ""
    suggested_comment: str
    telegram_sent: bool = False
    created_at: datetime
    updated_at: datetime
    taken_at: datetime | None

    @field_validator("extra_requirements", mode="before")
    @classmethod
    def _parse_extra(cls, value: object) -> list[str]:
        import json

        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                return []
            return [str(item) for item in parsed] if isinstance(parsed, list) else []
        return value if isinstance(value, list) else []  # type: ignore[return-value]


class GiveawayUpdate(BaseModel):
    status: Status | None = None
    suggested_comment: str | None = None
    tags_needed: int | None = Field(default=None, ge=0, le=20)
    deadline: date | None = None
    region: str | None = None
    platform: str | None = None


class CommentOut(BaseModel):
    comment: str
    warning: str | None = None


class SourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=4, max_length=1200)
    type: SourceType = "auto"
    enabled: bool = True


class SourceUpdate(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    type: SourceType | None = None


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    type: str
    enabled: bool
    last_scanned_at: datetime | None
    last_error: str


class FriendIn(BaseModel):
    handle: str = Field(min_length=2, max_length=100)


class FriendOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    handle: str


class ScanReport(BaseModel):
    sources_scanned: int
    items_seen: int
    new_giveaways: int
    duplicates: int
    errors: list[str]
    duration_seconds: float
    llm_used: bool
    telegram_sent: int = 0


class MetaOut(BaseModel):
    platforms: list[str]
    regions: list[str]
    counts: dict[str, int]
    llm_enabled: bool
    llm_model: str | None
    scheduler_enabled: bool
    scheduler_interval_minutes: int
    friends_count: int
    telegram_enabled: bool = False
    telegram_min_score: int = 70
