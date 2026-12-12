"""Erstbefüllung: Quellen aus config.json und Demo-Gewinnspiele."""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Giveaway, Source
from . import commenter, entry_filter, extractor, scoring
from .dedupe import normalize_url, title_hash, url_hash
from .source_store import load_sources_file


def _initial_sources() -> list[dict]:
    """Quellen für den Erststart: data/sources.json hat Vorrang vor config.json."""
    from_file = load_sources_file()
    return from_file or get_settings().initial_sources()


def seed_sources(db: Session) -> int:
    added = 0
    for item in _initial_sources():
        url = normalize_url(str(item["url"]))
        exists = db.scalar(select(Source).where(Source.url == url))
        if exists:
            continue
        source_type = str(item.get("type", "auto"))
        db.add(
            Source(
                name=str(item.get("name") or url)[:200],
                url=url,
                type=source_type if source_type in {"auto", "rss", "web"} else "auto",
                enabled=bool(item.get("enabled", True)),
            )
        )
        added += 1
    db.commit()
    return added


DEMO_GIVEAWAYS = [
    {
        "title": "Weingut Almhof verlost 3× Genuss-Paket im Wert von 250 €",
        "source_name": "Demo – Instagram",
        "target_url": "https://www.instagram.com/p/demo-weingut-almhof",
        "description": (
            "Wir verlosen 3 Genuss-Pakete mit je 6 Flaschen Wein, Deko und Rezeptheft. "
            "Teilnahmeschluss ist der {d1}. So machst du mit: Like den Beitrag, folge "
            "@weingut_almhof und markiere zwei Freunde in den Kommentaren."
        ),
        "days": 6,
        "region": "AT",
        "platform": "Instagram",
        "prize": "Genuss-Paket mit 6 Flaschen Wein und Rezeptheft",
        "value": 250.0,
        "like": True,
        "follow": True,
        "story": False,
        "comment": True,
        "tags": 2,
        "extras": ["Mindestalter 18", "Nur eine Teilnahme"],
    },
    {
        "title": "Sony WH-1000XM5 gewinnen: Technik-Blog verlost Kopfhörer",
        "source_name": "Demo – Web",
        "target_url": "https://technikblog.example.com/sony-wh-1000xm5-gewinnspiel",
        "description": (
            "Zu gewinnen gibt es einen Sony WH-1000XM5 Kopfhörer im Wert von 380 Euro. "
            "Einsendeschluss: {d2}. Hinterlasse einfach einen Kommentar mit deinem "
            "Lieblingssong, ein Instagram-Account ist nicht nötig."
        ),
        "days": 21,
        "region": "DE",
        "platform": "Web",
        "prize": "Sony WH-1000XM5 Kopfhörer",
        "value": 380.0,
        "like": False,
        "follow": False,
        "story": False,
        "comment": True,
        "tags": 0,
        "extras": ["Kauf nicht erforderlich"],
    },
    {
        "title": "Familienhotel Sonnenhof: 2 Nächte für 2 Personen in Tirol",
        "source_name": "Demo – Instagram",
        "target_url": "https://www.instagram.com/p/demo-sonnenhof-tirol",
        "description": (
            "Kaum zu glauben, aber wir verlosen 2 Nächte inklusive Frühstück für zwei "
            "Personen in unserem Familienhotel in Tirol. Der Wert liegt bei 620 €. "
            "Läuft bis {d3}. Markiere 3 Freunde, teile die Story und folge uns."
        ),
        "days": 12,
        "region": "AT",
        "platform": "Instagram",
        "prize": "2 Nächte im Familienhotel Sonnenhof für 2 Personen",
        "value": 620.0,
        "like": False,
        "follow": True,
        "story": True,
        "comment": False,
        "tags": 3,
        "extras": ["Wohnsitz-Beschränkung"],
    },
    {
        "title": "E-Bike-Verlösung im DACH-Raum: Veloshop verlost ein City-E-Bike",
        "source_name": "Demo – Web",
        "target_url": "https://veloshop.example.com/gewinnspiel-ebike",
        "description": (
            "DACH-Raum aufgepasst: Wir verlosen ein City-E-Bike im Wert von 2400 €. "
            "Teilnahmeschluss ist der {d4}. Folge uns und trage dich in unseren "
            "Newsletter ein – das war es schon."
        ),
        "days": 45,
        "region": "DACH",
        "platform": "Web",
        "prize": "City-E-Bike, Wert ca. 2400 €",
        "value": 2400.0,
        "like": False,
        "follow": True,
        "story": False,
        "comment": False,
        "tags": 0,
        "extras": ["Newsletter-Anmeldung"],
    },
    {
        "title": "Kaffee-Röster verlost Advent-Geschenkset (Wert 90 €)",
        "source_name": "Demo – Facebook",
        "target_url": "https://www.facebook.com/demo-kaffeeroester/posts/123456789",
        "description": (
            "Zu gewinnen gibt es ein Advent-Geschenkset mit 4 Sorten Kaffee und "
            "Tasse. Deadline: {d5}. Like unsere Seite und schreibe einen Kommentar, "
            "mit wem du den Kaffee genießen würdest."
        ),
        "days": 2,
        "region": "DE",
        "platform": "Facebook",
        "prize": "Advent-Geschenkset mit 4 Kaffeesorten und Tasse",
        "value": 90.0,
        "like": True,
        "follow": True,
        "story": False,
        "comment": True,
        "tags": 0,
        "extras": ["Nur eine Teilnahme"],
    },
]


def seed_giveaways(db: Session) -> int:
    existing = db.scalar(select(func.count()).select_from(Giveaway)) or 0
    if existing:
        return 0

    rng = random.Random(7)
    today = date.today()
    for index, demo in enumerate(DEMO_GIVEAWAYS):
        deadline = today + timedelta(days=demo["days"])
        description = demo["description"].format(
            d1=deadline.strftime("%d.%m.%Y"),
            d2=deadline.strftime("%d.%m.%Y"),
            d3=deadline.strftime("%d.%m.%Y"),
            d4=deadline.strftime("%d.%m.%Y"),
            d5=deadline.strftime("%d.%m.%Y"),
        )
        score, reason = scoring.compute_score(
            region=demo["region"],
            deadline=deadline,
            estimated_value_eur=demo["value"],
            prize_description=demo["prize"],
            like_required=demo["like"],
            follow_required=demo["follow"],
            story_share_required=demo["story"],
            comment_required=demo["comment"],
            tags_needed=demo["tags"],
            today=today,
        )
        comment, _ = commenter.generate_comment(demo["prize"], demo["tags"], [], rng=rng)
        host_handle = extractor.detect_host_handle(demo["title"], description, demo["target_url"])
        demo_skip_reason = entry_filter.skip_reason_for(demo["story"], demo["tags"])
        created = datetime.utcnow() - timedelta(hours=(3 - index) * 9)
        db.add(
            Giveaway(
                title=demo["title"],
                description=description,
                target_url=demo["target_url"],
                source_name=demo["source_name"],
                prize_description=demo["prize"],
                estimated_value_eur=demo["value"],
                deadline=deadline,
                deadline_raw=deadline.strftime("%d.%m.%Y"),
                region=demo["region"],
                platform=demo["platform"],
                host_handle=host_handle,
                like_required=demo["like"],
                follow_required=demo["follow"],
                story_share_required=demo["story"],
                comment_required=demo["comment"],
                tags_needed=demo["tags"],
                extra_requirements=json.dumps(demo["extras"], ensure_ascii=False),
                score=score,
                score_reason=reason,
                analysis_source="demo",
                status="skipped" if demo_skip_reason else "new",
                skip_reason=demo_skip_reason,
                suggested_comment=comment,
                url_hash=url_hash(demo["target_url"]),
                title_hash=title_hash(demo["title"]),
                created_at=created,
                updated_at=created,
            )
        )
    db.commit()
    return len(DEMO_GIVEAWAYS)
