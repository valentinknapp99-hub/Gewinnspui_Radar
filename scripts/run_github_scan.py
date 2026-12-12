#!/usr/bin/env python3
"""Headless-Scan für GitHub Actions.

Läuft ohne Webserver und ohne SQLite-DB:
1. Quellen aus ``data/sources.json`` (und der lokalen DB, falls vorhanden) lesen
2. Items abrufen und mit dem bestehenden Parser prüfen
3. Instagram-Gewinnspiele ohne externe Website-Teilnahme zulassen
   (auch wenn Google News zunächst einen Redirect-Link liefert)
4. Story-Pflicht und mehr als 1 Markierung sofort überspringen
5. Tech-Produkte und Sachpreise bevorzugen; reine Tickets/Events aussortieren
6. Treffer ab ``TELEGRAM_MIN_SCORE`` mit ``PRIMARY_TAG_HANDLE`` kommentieren
   und strukturiert an Telegram senden
7. Geprüfte URLs in ``data/sent_history.json`` merken (kein Doppel-Versand)

Beispiel:
    python scripts/run_github_scan.py
    python scripts/run_github_scan.py --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def _isolate_database() -> bool:
    """Ohne lokale DB auf eine temporäre Datei zeigen (GitHub Actions).

    So legt der Scan im Repository keine Datenbank an.
    """
    url = os.environ.get("DATABASE_URL", "sqlite:///./gewinnspiel_radar.db")
    if not url.startswith("sqlite:///./"):
        return True
    target = BASE_DIR / url.replace("sqlite:///./", "", 1)
    if target.exists():
        return True
    temp = Path(tempfile.gettempdir()) / "gewinnspiel_radar_actions.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{temp.as_posix()}"
    return False


HAS_LOCAL_DB = _isolate_database()

from app import telegram_notifier  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.models import Giveaway  # noqa: E402
from app.services import commenter, entry_filter, extractor, fetcher, scoring  # noqa: E402
from app.services.app_settings import primary_tag_handle  # noqa: E402
from app.services.dedupe import canonical_url, title_hash, url_hash  # noqa: E402
from app.services.sent_history import (  # noqa: E402
    STATUS_BELOW_SCORE,
    STATUS_SENT,
    STATUS_SKIPPED,
    SentHistory,
)
from app.services.source_store import merged_sources  # noqa: E402

INSTAGRAM_HOSTS = {"instagram.com", "m.instagram.com"}
GOOGLE_NEWS_HOSTS = {"news.google.com"}
INSTAGRAM_URL_IN_TEXT_RE = re.compile(
    r"https?://(?:www\.|m\.)?instagram\.com/[^\s\"'<>)\]]+",
    re.IGNORECASE,
)
EXTERNAL_ENTRY_PATTERN = re.compile(
    r"\b("
    r"teilnahme\s*(über|auf|via|per)\s*(unsere\s*)?(website|webseite|homepage|blog|formular|landingpage)"
    r"|extern(es|e|er)?\s*(formular|link|website|webseite|teilnahme)"
    r"|auf\s+(unserer\s+)?(website|webseite|homepage)\s+(ausfüllen|teilnehmen|mitmachen)"
    r"|google\s*forms|typeform|surveymonkey"
    r")\b",
    re.IGNORECASE,
)
INSTAGRAM_CONTEXT_RE = re.compile(
    r"\b(instagram|insta|ig|reel|reels|kommentar\s+markieren|freund(e)?\s+markieren)\b",
    re.IGNORECASE,
)
TECH_AND_GOODS_PATTERN = re.compile(
    r"\b("
    r"iphone|samsung|galaxy|pixel|smartphone|handy|tablet|ipad|laptop|notebook|macbook|"
    r"kopfhörer|headphones|airpods|earbuds|speaker|lautsprecher|soundbar|kamera|cam|"
    r"playstation|ps5|xbox|nintendo|switch|konsole|gaming|monitor|tv|fernseher|"
    r"smartwatch|uhr|roboter|staubsauger|kaffeemaschine|airfryer|heißluftfritteuse|"
    r"sachpreis|produkt|gadget|hardware|zubehör|werkzeug"
    r")\b",
    re.IGNORECASE,
)
TICKET_OR_EVENT_PATTERN = re.compile(
    r"\b("
    r"ticket|tickets|eintrittskarte|eintrittskarten|konzert|festival|show|event|"
    r"veranstaltung|bühne|stadion|arena|tour|gästeliste|backstage|vip-pass|festivalticket"
    r")\b",
    re.IGNORECASE,
)


def _log(message: str = "") -> None:
    print(message, flush=True)


def _get_host(url: str) -> str:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"}:
        return ""
    return (parsed.netloc or "").lower().removeprefix("www.")


def _extract_instagram_url_from_text(text: str) -> str | None:
    match = INSTAGRAM_URL_IN_TEXT_RE.search(text or "")
    if not match:
        return None
    cleaned = match.group(0).rstrip(".,;!?")
    return canonical_url(cleaned)


def _resolve_target_url(title: str, description: str, candidate_url: str) -> str:
    """Bevorzugt einen direkten Instagram-Link, falls vorhanden."""
    norm_url = canonical_url(candidate_url)
    host = _get_host(norm_url)
    if host in INSTAGRAM_HOSTS:
        return norm_url

    embedded_ig = _extract_instagram_url_from_text(f"{title}\n{description}")
    if embedded_ig:
        return embedded_ig

    return norm_url


def _is_allowed_instagram_item(title: str, description: str, target_url: str) -> bool:
    """Prüft, ob der Eintrag ein Instagram-Gewinnspiel ohne externe Teilnahme ist."""
    combined = f"{title}\n{description}"
    if EXTERNAL_ENTRY_PATTERN.search(combined):
        return False

    host = _get_host(target_url)
    if host in INSTAGRAM_HOSTS:
        return True

    # Google-News-Redirect-Links zulassen, wenn erkennbar ein Instagram-Beitrag gemeint ist
    if host in GOOGLE_NEWS_HOSTS and INSTAGRAM_CONTEXT_RE.search(combined):
        return True

    return False


def _adjust_score_for_preferences(
    base_score: int, reason: str, prize_text: str, title: str, description: str
) -> tuple[int, str, bool]:
    """Bevorzugt Tech/Sachpreise und filtert reine Tickets/Events aus."""
    combined = f"{prize_text} {title} {description}"
    has_ticket_or_event = bool(TICKET_OR_EVENT_PATTERN.search(combined))
    has_tech_or_goods = bool(TECH_AND_GOODS_PATTERN.search(combined))

    adjusted = base_score
    notes: list[str] = [reason] if reason else []

    if has_tech_or_goods:
        adjusted += 15
        notes.append("Tech/Sachpreis-Bonus (+15)")

    # Reine Event-/Ticket-Gewinnspiele ohne klaren Tech-/Sachpreis aussortieren
    if has_ticket_or_event and not has_tech_or_goods:
        return 0, "Ticket-/Event-Gewinnspiel herausgefiltert", True

    if has_ticket_or_event:
        adjusted -= 15
        notes.append("Ticket/Event-Abzug (-15)")

    clamped = max(0, min(100, adjusted))
    return clamped, " · ".join(notes), False


def _format_structured_summary(giveaway: Giveaway, primary_handle: str) -> str:
    """Erzeugt eine kompakte, klar strukturierte Übersicht für Log und Prüfung."""
    handle = giveaway.host_handle.strip()
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"
    account_label = handle or "unbekannt"

    steps: list[str] = []
    if giveaway.like_required:
        steps.append("Like")
    if giveaway.follow_required:
        steps.append("Follow")
    if giveaway.comment_required:
        steps.append("Kommentar")
    if giveaway.tags_needed > 0:
        tag_target = primary_handle or "Freund"
        steps.append(f"{giveaway.tags_needed}x Markierung ({tag_target})")
    steps_text = " + ".join(steps) if steps else "Direkt unter dem Post prüfen"

    prize_text = giveaway.prize_description.strip() or giveaway.title.strip()
    deadline_text = giveaway.deadline_raw.strip() or (
        str(giveaway.deadline) if giveaway.deadline else "keine Angabe"
    )
    region_text = giveaway.region.strip() or "Unbekannt"

    return (
        f"🎁 Preis: {prize_text} | "
        f"👤 Account: {account_label} | "
        f"✅ Direkt-Teilnahme: {steps_text} | "
        f"🌍 Region: {region_text} | "
        f"⏳ Frist: {deadline_text} | "
        f"🔗 {giveaway.target_url}"
    )


async def _fetch_all(sources: list[dict[str, Any]], concurrency: int = 2):
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(source: dict[str, Any]):
        async with semaphore:
            candidates, error = await fetcher.collect_candidates(source["type"], source["url"])
            return source, candidates, error

    return await asyncio.gather(*(worker(source) for source in sources))


async def _analyze_all(items: list[tuple[dict[str, Any], fetcher.Candidate]]):
    settings = get_settings()
    budget = settings.max_llm_items_per_scan if settings.llm_enabled else 0
    semaphore = asyncio.Semaphore(3)

    async def worker(index: int, source: dict[str, Any], candidate: fetcher.Candidate):
        async with semaphore:
            if settings.llm_enabled and index < budget:
                try:
                    result = await extractor.analyze(
                        candidate.title, candidate.description, candidate.url
                    )
                    return source, candidate, result
                except Exception:  # noqa: BLE001 - Regex-Fallback ist immer möglich
                    pass
            result = extractor.regex_analyze(
                candidate.title, candidate.description, candidate.url
            )
            return source, candidate, result

    return await asyncio.gather(
        *(worker(index, source, candidate) for index, (source, candidate) in enumerate(items))
    )


def _build_giveaway(
    source: dict[str, Any],
    candidate: fetcher.Candidate,
    data: dict[str, Any],
    target_url: str,
    score: int,
    reason: str,
    comment: str,
    hashes: tuple[str, str],
) -> Giveaway:
    """Nicht gespeichertes Giveaway-Objekt für die Telegram-Nachricht."""
    host_handle = str(data.get("host_handle") or "")
    if not host_handle:
        host_handle = extractor.detect_host_handle(
            candidate.title, candidate.description, target_url
        )
    return Giveaway(
        title=candidate.title[:500],
        description=candidate.description[:4000],
        target_url=target_url[:1200],
        source_name=str(source.get("name") or "")[:200],
        prize_description=str(data.get("prize_description") or ""),
        estimated_value_eur=data.get("estimated_value_eur"),
        deadline=data.get("deadline"),
        deadline_raw=str(data.get("deadline_raw") or "")[:120],
        region=str(data.get("region") or "Unbekannt"),
        platform="Instagram",
        host_handle=host_handle[:100],
        like_required=bool(data.get("like_required")),
        follow_required=bool(data.get("follow_required")),
        story_share_required=bool(data.get("story_share_required")),
        comment_required=bool(data.get("comment_required")),
        tags_needed=int(data.get("tags_needed") or 0),
        extra_requirements=json.dumps(data.get("extra_requirements") or [], ensure_ascii=False),
        score=score,
        score_reason=reason,
        analysis_source=str(data.get("analysis_source") or "regex"),
        status="new",
        suggested_comment=comment,
        url_hash=hashes[0],
        title_hash=hashes[1],
    )


async def run_scan(args: argparse.Namespace) -> int:
    settings = get_settings()
    sources_path = Path(args.sources) if args.sources else None
    history = SentHistory(Path(args.history) if args.history else None)
    min_score = max(0, min(100, settings.telegram_min_score))
    primary_handle = primary_tag_handle()
    config = telegram_notifier.get_telegram_config()

    sources = merged_sources(sources_path)
    _log(f"📡 Quellen: {len(sources)} aktiv" + ("" if HAS_LOCAL_DB else " (ohne lokale DB)"))
    if not config.enabled:
        _log("⚠️  Telegram nicht konfiguriert – Treffer werden nur gelistet, nicht gesendet.")
    if args.dry_run:
        _log("🧪 Trockenlauf: kein Telegram-Versand, keine Änderung am Sendeverlauf.")

    errors: list[str] = []
    fetched: list[tuple[dict[str, Any], fetcher.Candidate]] = []
    items_seen = 0
    non_instagram_or_external = 0

    for source, candidates, error in await _fetch_all(sources):
        if error:
            errors.append(f"{source['name']}: {error}")
            _log(f"   ⚠️  {source['name']}: {error}")
        for candidate in candidates:
            if not fetcher.matches_keyword(candidate.title, candidate.description):
                continue
            resolved_url = _resolve_target_url(
                candidate.title, candidate.description, candidate.url
            )
            if not _is_allowed_instagram_item(
                candidate.title, candidate.description, resolved_url
            ):
                non_instagram_or_external += 1
                continue
            items_seen += 1
            fetched.append((source, candidate))

    _log(
        f"🔎 Geprüfte Instagram-Meldungen: {items_seen} "
        f"(ohne IG-Bezug/mit externer Seite verworfen: {non_instagram_or_external})"
    )

    analyses = await _analyze_all(fetched) if fetched else []
    rng = random.Random()
    today = date.today()
    run_seen: set[str] = set()

    counters = {
        "non_ig_or_external": non_instagram_or_external,
        "duplicates": 0,
        "story": 0,
        "tags": 0,
        "below_score": 0,
        "sent": 0,
        "failed": 0,
        "listed": 0,
    }
    sent_items: list[dict[str, Any]] = []

    for source, candidate, data in analyses:
        target_url = _resolve_target_url(candidate.title, candidate.description, candidate.url)
        if not _is_allowed_instagram_item(candidate.title, candidate.description, target_url):
            counters["non_ig_or_external"] += 1
            continue

        u_hash = url_hash(target_url)
        t_hash = title_hash(candidate.title)
        if u_hash in run_seen or history.seen(u_hash, t_hash):
            counters["duplicates"] += 1
            continue
        run_seen.add(u_hash)

        story_required = bool(data.get("story_share_required"))
        # Regex erkennt die Story-Pflicht streng; sie gewinnt gegen den Parser.
        if not story_required:
            story_required = extractor.detect_story_requirement(
                f"{candidate.title} {candidate.description}"
            )
        tags_needed = int(data.get("tags_needed") or 0)

        skip_reason = entry_filter.skip_reason_for(story_required, tags_needed)
        if skip_reason:
            key = "story" if skip_reason == entry_filter.STORY_SKIP_REASON else "tags"
            counters[key] += 1
            if not args.dry_run:
                history.record(
                    u_hash,
                    t_hash,
                    target_url=target_url,
                    status=STATUS_SKIPPED,
                )
            continue

        score, reason = scoring.compute_score(
            region=str(data.get("region") or "Unbekannt"),
            deadline=data.get("deadline"),
            estimated_value_eur=data.get("estimated_value_eur"),
            prize_description=str(data.get("prize_description") or ""),
            like_required=bool(data.get("like_required")),
            follow_required=bool(data.get("follow_required")),
            story_share_required=story_required,
            comment_required=bool(data.get("comment_required")),
            tags_needed=tags_needed,
            today=today,
        )

        score, reason, skip_event_only = _adjust_score_for_preferences(
            score,
            reason,
            str(data.get("prize_description") or ""),
            candidate.title,
            candidate.description,
        )
        if skip_event_only:
            counters["below_score"] += 1
            if not args.dry_run:
                history.record(
                    u_hash, t_hash, target_url=target_url, status=STATUS_BELOW_SCORE
                )
            continue

        if score < min_score:
            counters["below_score"] += 1
            if not args.dry_run:
                history.record(
                    u_hash, t_hash, target_url=target_url, status=STATUS_BELOW_SCORE
                )
            continue

        data["story_share_required"] = story_required
        data["tags_needed"] = tags_needed
        comment, warning = commenter.generate_comment(
            str(data.get("prize_description") or ""),
            tags_needed,
            [],
            rng=rng,
            primary_handle=primary_handle,
        )
        giveaway = _build_giveaway(
            source, candidate, data, target_url, score, reason, comment, (u_hash, t_hash)
        )
        todo = telegram_notifier.build_todo_line(giveaway, primary_handle)
        _log(f"🎯 {giveaway.title} · Score {score} · {todo}")
        _log(f"   ↳ {_format_structured_summary(giveaway, primary_handle)}")
        if warning:
            _log(f"   ⚠️  {warning}")

        if args.dry_run or not config.enabled:
            counters["listed"] += 1
            sent_items.append(
                {
                    "title": giveaway.title,
                    "url": giveaway.target_url,
                    "score": score,
                    "sent": False,
                }
            )
            continue

        ok = await telegram_notifier.send_giveaway(giveaway, force=True)
        if ok:
            counters["sent"] += 1
            history.record(u_hash, t_hash, target_url=target_url, status=STATUS_SENT)
            sent_items.append(
                {
                    "title": giveaway.title,
                    "url": giveaway.target_url,
                    "score": score,
                    "sent": True,
                }
            )
        else:
            # Nicht merken: der nächste Lauf versucht es erneut.
            counters["failed"] += 1
            _log(f"   ⚠️  Telegram-Versand fehlgeschlagen: {giveaway.title}")

    saved = False if args.dry_run else history.save()

    _log("")
    _log("— Zusammenfassung —")
    _log(
        f"Quellen: {len(sources)} · IG-Meldungen: {items_seen} · "
        f"Fremd-/Extern-Filter: {counters['non_ig_or_external']} · Duplikate: {counters['duplicates']}"
    )
    _log(
        f"Übersprungen: {counters['story']} Story-Pflicht · {counters['tags']} mehrere Markierungen"
    )
    _log(f"Unter Score {min_score}: {counters['below_score']}")
    _log(
        f"Gesendet: {counters['sent']} · nur gelistet: {counters['listed']} · "
        f"Fehler: {counters['failed']}"
    )
    _log(f"Sendeverlauf: {len(history)} Einträge" + (" (aktualisiert)" if saved else " (unverändert)"))
    _log(json.dumps({"scan": counters, "sent": sent_items, "errors": errors}, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Gewinnspiel-Radar ohne Webserver scannen")
    parser.add_argument("--dry-run", action="store_true", help="nichts senden, nichts speichern")
    parser.add_argument("--sources", help="Pfad zu sources.json (Standard: data/sources.json)")
    parser.add_argument("--history", help="Pfad zu sent_history.json (Standard: data/sent_history.json)")
    args = parser.parse_args()
    try:
        return asyncio.run(run_scan(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
