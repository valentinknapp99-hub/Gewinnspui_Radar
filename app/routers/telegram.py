"""Endpunkte für die Telegram-Konfiguration und den Verbindungstest."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..telegram_notifier import (
    get_telegram_config,
    save_telegram_settings,
    send_test_message,
    telegram_listener,
)

router = APIRouter(prefix="/api/telegram", tags=["telegram"])

CHAT_PATTERN = re.compile(r"^-?\d{4,20}$|^@[A-Za-z0-9_]{4,64}$")


class TelegramSettingsIn(BaseModel):
    bot_token: str | None = Field(default=None, max_length=200)
    chat_id: str | None = Field(default=None, max_length=64)
    min_score: int | None = Field(default=None, ge=0, le=100)


class TelegramSettingsOut(BaseModel):
    token_set: bool
    chat_id: str
    min_score: int
    enabled: bool
    listener_running: bool


class TelegramTestOut(BaseModel):
    ok: bool
    detail: str


def _current_settings() -> TelegramSettingsOut:
    config = get_telegram_config()
    return TelegramSettingsOut(
        token_set=bool(config.token),
        chat_id=config.chat_id,
        min_score=config.min_score,
        enabled=config.enabled,
        listener_running=telegram_listener.running,
    )


@router.get("/settings", response_model=TelegramSettingsOut)
def read_settings() -> TelegramSettingsOut:
    return _current_settings()


@router.put("/settings", response_model=TelegramSettingsOut)
async def write_settings(
    payload: TelegramSettingsIn, db: Session = Depends(get_db)
) -> TelegramSettingsOut:
    chat_id = (payload.chat_id or "").strip()
    if chat_id and not CHAT_PATTERN.match(chat_id):
        raise HTTPException(
            status_code=400,
            detail="Chat-ID muss eine Zahl (z. B. 123456789) oder ein @Kanalname sein.",
        )
    bot_token = payload.bot_token
    if bot_token is not None and bot_token.strip() and ":" not in bot_token:
        raise HTTPException(
            status_code=400, detail="Bot-Token sieht falsch aus (Format 123456:AABB…)."
        )

    save_telegram_settings(
        db,
        bot_token=bot_token if bot_token else None,
        chat_id=chat_id if payload.chat_id is not None else None,
        min_score=payload.min_score,
    )
    await telegram_listener.restart()
    return _current_settings()


@router.post("/test", response_model=TelegramTestOut)
async def test_connection() -> TelegramTestOut:
    ok, detail = await send_test_message()
    return TelegramTestOut(ok=ok, detail=detail)
