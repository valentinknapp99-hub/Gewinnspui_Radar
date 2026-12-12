"""Telegram-Integration: Push-Nachrichten, Inline-Buttons und Long-Polling-Listener.

Der Bot arbeitet nur mit ausgehenden Verbindungen (sendMessage, getUpdates).
Es ist keine öffentliche Domain und keine Portfreigabe nötig.
"""

from __future__ import annotations

import asyncio
import html
import logging
import os
import random
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import SessionLocal
from .models import AppSetting, Friend, Giveaway, utcnow
from .services import commenter
from .services.app_settings import primary_tag_handle
from .services.entry_filter import STORY_SKIP_REASON, is_allowed

logger = logging.getLogger("gewinnspiel.telegram")

API_BASE = os.getenv("TELEGRAM_API_BASE", "https://api.telegram.org").rstrip("/")
REQUEST_TIMEOUT = 30.0
POLL_TIMEOUT = 25

KEY_TOKEN = "telegram_bot_token"
KEY_CHAT = "telegram_chat_id"
KEY_MIN = "telegram_min_score"


# --------------------------------------------------------------------------- #
# Konfiguration (Priorität: Umgebungsvariable > UI-Einstellung > Standard)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class TelegramConfig:
    token: str = ""
    chat_id: str = ""
    min_score: int = 70

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)


def _stored_settings() -> dict[str, str]:
    db = SessionLocal()
    try:
        rows = db.scalars(
            select(AppSetting).where(AppSetting.key.in_((KEY_TOKEN, KEY_CHAT, KEY_MIN)))
        ).all()
        return {row.key: row.value for row in rows}
    except Exception:  # noqa: BLE001 - fehlende Tabelle darf den Start nicht blockieren
        return {}
    finally:
        db.close()


def get_telegram_config() -> TelegramConfig:
    settings = get_settings()
    stored = _stored_settings()
    token = settings.telegram_bot_token.strip() or stored.get(KEY_TOKEN, "").strip()
    chat_id = settings.telegram_chat_id.strip() or stored.get(KEY_CHAT, "").strip()

    min_score = settings.telegram_min_score
    if not os.getenv("TELEGRAM_MIN_SCORE"):
        try:
            if stored.get(KEY_MIN, "").strip():
                min_score = int(stored[KEY_MIN])
        except (TypeError, ValueError):
            pass
    min_score = max(0, min(100, min_score))
    return TelegramConfig(token=token, chat_id=chat_id, min_score=min_score)


def save_telegram_settings(
    db: Session,
    *,
    bot_token: str | None = None,
    chat_id: str | None = None,
    min_score: int | None = None,
) -> None:
    updates: dict[str, str] = {}
    if bot_token is not None:
        updates[KEY_TOKEN] = bot_token.strip()
    if chat_id is not None:
        updates[KEY_CHAT] = chat_id.strip()
    if min_score is not None:
        updates[KEY_MIN] = str(max(0, min(100, int(min_score))))
    for key, value in updates.items():
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()


# --------------------------------------------------------------------------- #
# Nachrichten-Aufbau
# --------------------------------------------------------------------------- #


def _truncate(text: str, limit: int) -> str:
    value = re.sub(r"\s+", " ", (text or "")).strip()
    if len(value) <= limit:
        return value
    return value[: limit - 1].rsplit(" ", 1)[0] + "…"


def _deadline_text(giveaway: Giveaway) -> str:
    if not giveaway.deadline:
        return "kein Termin erkannt"
    label = giveaway.deadline.strftime("%d.%m.%Y")
    days = (giveaway.deadline - date.today()).days
    if days < 0:
        return f"abgelaufen ({label})"
    if days == 0:
        return f"heute letzter Tag ({label})"
    if days == 1:
        return f"bis {label} · noch 1 Tag"
    return f"bis {label} · noch {days} Tage"


def build_todo_line(giveaway: Giveaway, primary_handle: str | None = None) -> str:
    """Ultrakurze Checkliste: „❤️ Liken · ➕ @account · 💬 1 Tag (@erstaccount)“."""
    parts: list[str] = []
    tags = int(giveaway.tags_needed or 0)
    tag = (primary_handle if primary_handle is not None else primary_tag_handle()) or "@name1"
    if giveaway.like_required:
        parts.append("❤️ Liken")
    if giveaway.follow_required:
        parts.append(f"➕ {giveaway.host_handle}" if giveaway.host_handle else "➕ Folgen")
    if giveaway.comment_required and tags == 1:
        parts.append(f"💬 1 Tag ({tag})")
    elif giveaway.comment_required and tags > 1:
        parts.append(f"💬 {tags} Freunde")
    elif giveaway.comment_required:
        parts.append("💬 Kommentar")
    elif tags == 1:
        parts.append(f"👥 1 Tag ({tag})")
    elif tags > 1:
        parts.append(f"👥 {tags} Freunde")
    if giveaway.story_share_required:
        parts.append("📖 Story")
    return " · ".join(parts) if parts else "✅ Keine Aktion nötig"


def build_message(giveaway: Giveaway, *, done: bool = False) -> str:
    """HTML-Nachricht (parse_mode=HTML) mit kopierbarem Kommentar-Block."""
    title = html.escape(_truncate(giveaway.title or "Gewinnspiel", 120))
    prize = html.escape(_truncate(giveaway.prize_description or "Preis unklar", 160))
    comment = html.escape(_truncate(giveaway.suggested_comment or "—", 900))
    platform = html.escape(giveaway.platform or "Web")
    region = html.escape(giveaway.region or "Unbekannt")
    deadline = html.escape(_deadline_text(giveaway))
    todo = html.escape(build_todo_line(giveaway))
    score = int(giveaway.score or 0)

    head = (
        f"✅ <b>Erledigt</b> · <b>{title}</b>"
        if done
        else f"🎯 <b>{title}</b> · Score {score}"
    )
    lines = [
        head,
        f"💰 {prize}",
        f"📅 {deadline} · 🌍 {region} · {platform}",
        "",
        f"<b>To-do:</b> {todo}",
        "",
        f"<code>{comment}</code>",
        "",
        "<i>Kommentar antippen kopiert ihn.</i>",
    ]
    return "\n".join(lines)


def build_keyboard(giveaway: Giveaway, *, done: bool = False) -> dict[str, Any]:
    rows: list[list[dict[str, str]]] = []
    if giveaway.target_url:
        rows.append([{"text": "📲 Im Zweitaccount öffnen", "url": giveaway.target_url}])
    if not done and giveaway.id:
        rows.append(
            [
                {"text": "✅ Erledigt", "callback_data": f"done:{giveaway.id}"},
                {"text": "🎲 Neuer Kommentar", "callback_data": f"reroll:{giveaway.id}"},
            ]
        )
    return {"inline_keyboard": rows}


TEST_MESSAGE = (
    "🎯 <b>Testgewinn: 2 Kino-Tickets</b> · Score 78\n"
    "💰 2 Kino-Tickets für dich und eine Begleitung\n"
    "📅 bis 24.12.2026 · noch 12 Tage · 🌍 AT · Instagram\n\n"
    "<b>To-do:</b> ❤️ Liken · ➕ @veranstalter · 💬 1 Tag (@mein_erstaccount)\n\n"
    "<code>Da mache ich gerne mit! Über 2 Kino-Tickets würde ich mich riesig freuen. "
    "@mein_erstaccount kommt mit.</code>\n\n"
    "<i>So sieht eine echte Benachrichtigung aus. Dieser Test hat keine Buttons.</i>"
)


# --------------------------------------------------------------------------- #
# Bot-API
# --------------------------------------------------------------------------- #


async def _api(
    method: str, payload: dict[str, Any], *, token: str | None = None, timeout: float = REQUEST_TIMEOUT
) -> tuple[bool, Any]:
    token = (token or get_telegram_config().token).strip()
    if not token:
        return False, "Kein Bot-Token gesetzt"
    url = f"{API_BASE}/bot{token}/{method}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json=payload)
    except httpx.HTTPError as exc:
        return False, f"Netzwerkfehler: {type(exc).__name__}"
    try:
        data = response.json()
    except ValueError:
        return False, f"Ungültige Antwort (HTTP {response.status_code})"
    if not isinstance(data, dict) or not data.get("ok"):
        detail = data.get("description") if isinstance(data, dict) else None
        return False, str(detail or f"HTTP {response.status_code}")
    return True, data.get("result")


async def send_giveaway(giveaway: Giveaway, *, force: bool = False) -> bool:
    """Sendet ein Gewinnspiel. Story-Pflicht wird niemals gesendet.

    Funktioniert auch mit einem nicht gespeicherten Giveaway (ohne ID), wie im
    Headless-Scan für GitHub Actions: dann gibt es nur den Link-Button.
    """
    config = get_telegram_config()
    if not config.enabled:
        return False
    if not is_allowed(giveaway.story_share_required, giveaway.tags_needed):
        logger.info(
            "Telegram ausgelassen (Story-Pflicht oder mehr als 1 Markierung): #%s", giveaway.id
        )
        return False
    if not force and (giveaway.telegram_sent or int(giveaway.score or 0) < config.min_score):
        return False

    ok, result = await _api(
        "sendMessage",
        {
            "chat_id": config.chat_id,
            "text": build_message(giveaway),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
            "reply_markup": build_keyboard(giveaway),
        },
    )
    if not ok:
        logger.warning("Telegram-Versand fehlgeschlagen: %s", result)
        return False

    giveaway.telegram_sent = True
    if isinstance(result, dict):
        message_id = result.get("message_id")
        if isinstance(message_id, int):
            giveaway.telegram_message_id = message_id
    return True


async def notify_giveaways(db: Session, giveaways: list[Giveaway]) -> int:
    """Sendet alle passenden neuen Gewinnspiele und speichert das Flag."""
    config = get_telegram_config()
    if not config.enabled:
        return 0
    sent = 0
    for giveaway in giveaways:
        if await send_giveaway(giveaway):
            sent += 1
    if sent:
        db.commit()
    return sent


async def send_test_message() -> tuple[bool, str]:
    config = get_telegram_config()
    if not config.token:
        return False, "Kein Bot-Token gesetzt (TELEGRAM_BOT_TOKEN oder Einstellungen)."
    if not config.chat_id:
        return False, "Keine Chat-ID gesetzt (TELEGRAM_CHAT_ID oder Einstellungen)."
    ok, result = await _api(
        "sendMessage",
        {
            "chat_id": config.chat_id,
            "text": TEST_MESSAGE,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
    )
    if ok:
        return True, f"Test-Nachricht gesendet (Chat {config.chat_id})."
    return False, f"Telegram-Fehler: {result}"


# --------------------------------------------------------------------------- #
# Callback-Listener (Long-Polling, ohne öffentliche Domain)
# --------------------------------------------------------------------------- #


class TelegramListener:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.running:
            return
        if not get_telegram_config().token:
            logger.info("Telegram-Listener inaktiv (kein Bot-Token gesetzt)")
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._loop())
        logger.info("Telegram-Listener gestartet (Long-Polling)")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None

    async def restart(self) -> None:
        await self.stop()
        await self.start()

    async def _loop(self) -> None:
        offset: int | None = None
        while not self._stop.is_set():
            config = get_telegram_config()
            if not config.token:
                await asyncio.sleep(10)
                continue
            payload: dict[str, Any] = {
                "timeout": POLL_TIMEOUT,
                "allowed_updates": ["callback_query"],
            }
            if offset is not None:
                payload["offset"] = offset
            ok, result = await _api(
                "getUpdates", payload, token=config.token, timeout=POLL_TIMEOUT + 15
            )
            if not ok:
                logger.warning("getUpdates fehlgeschlagen: %s", result)
                await asyncio.sleep(8)
                continue
            if not isinstance(result, list):
                await asyncio.sleep(2)
                continue
            for update in result:
                if not isinstance(update, dict):
                    continue
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    offset = update_id + 1
                callback = update.get("callback_query")
                if not isinstance(callback, dict):
                    continue
                try:
                    await self._handle_callback(callback)
                except Exception:  # noqa: BLE001 - ein Fehler darf den Listener nicht stoppen
                    logger.exception("Telegram-Callback fehlgeschlagen")

    async def _answer(self, callback_id: str, text: str, *, alert: bool = False) -> None:
        await _api(
            "answerCallbackQuery",
            {"callback_query_id": callback_id, "text": text, "show_alert": alert},
        )

    async def _edit(self, chat_id: Any, message_id: Any, giveaway: Giveaway, *, done: bool) -> None:
        await _api(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": build_message(giveaway, done=done),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                "reply_markup": build_keyboard(giveaway, done=done),
            },
        )

    async def _handle_callback(self, callback: dict[str, Any]) -> None:
        raw = str(callback.get("data") or "")
        callback_id = str(callback.get("id") or "")
        message = callback.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        message_id = message.get("id")

        action, _, id_part = raw.partition(":")
        if action not in {"done", "reroll"} or not id_part.isdigit():
            if callback_id:
                await self._answer(callback_id, "Unbekannte Aktion")
            return

        giveaway_id = int(id_part)
        db = SessionLocal()
        try:
            giveaway = db.get(Giveaway, giveaway_id)
            if giveaway is None:
                if callback_id:
                    await self._answer(callback_id, "Gewinnspiel nicht mehr vorhanden", alert=True)
                return

            if action == "done":
                giveaway.status = "taken"
                giveaway.skip_reason = ""
                giveaway.taken_at = utcnow()
                if isinstance(message_id, int):
                    giveaway.telegram_message_id = message_id
                db.commit()
                await self._edit(chat_id, message_id, giveaway, done=True)
                if callback_id:
                    await self._answer(callback_id, "Als teilgenommen markiert ✅")
                logger.info("Telegram: #%s als teilgenommen markiert", giveaway.id)
                return

            friends = list(db.scalars(select(Friend.handle).order_by(Friend.id)).all())
            text, warning = commenter.generate_comment(
                giveaway.prize_description or giveaway.title,
                giveaway.tags_needed,
                friends,
                rng=random.Random(),
                primary_handle=primary_tag_handle(),
            )
            giveaway.suggested_comment = text
            if isinstance(message_id, int):
                giveaway.telegram_message_id = message_id
            db.commit()
            await self._edit(chat_id, message_id, giveaway, done=giveaway.status == "taken")
            if callback_id:
                await self._answer(callback_id, warning or "Neuer Kommentar 🎲", alert=bool(warning))
            logger.info("Telegram: neuer Kommentar für #%s", giveaway.id)
        finally:
            db.close()


telegram_listener = TelegramListener()
