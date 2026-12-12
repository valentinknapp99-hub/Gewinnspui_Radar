"""Transparente Gewinnchancen-Bewertung (1–100)."""

from __future__ import annotations

from datetime import date
from typing import Any

REGION_BONUS = {
    "AT": (20, "regional auf AT begrenzt"),
    "DACH": (16, "regional auf DACH begrenzt"),
    "DE": (14, "regional auf DE begrenzt"),
    "CH": (12, "regional auf CH begrenzt"),
    "International": (2, "international ausgeschrieben"),
    "Unbekannt": (4, "Teilnahmeregion unklar"),
}


def _value_bonus(value: float | None) -> tuple[int, str]:
    if value is None:
        return -3, "Preiswert nicht erkennbar"
    if value >= 1000:
        return 15, f"hoher Preiswert (~{value:.0f} €)"
    if value >= 500:
        return 12, f"guter Preiswert (~{value:.0f} €)"
    if value >= 250:
        return 9, f"solider Preiswert (~{value:.0f} €)"
    if value >= 100:
        return 5, f"moderater Preiswert (~{value:.0f} €)"
    if value >= 40:
        return 2, f"kleiner Preis (~{value:.0f} €)"
    return 0, f"geringer Preiswert (~{value:.0f} €)"


def _deadline_bonus(deadline: date | None, today: date) -> tuple[int, str]:
    if deadline is None:
        return -5, "kein Teilnahmeschluss erkennbar"
    days = (deadline - today).days
    if days < 0:
        return -40, f"Teilnahmeschluss war am {deadline.strftime('%d.%m.%Y')}"
    if days == 0:
        return 24, "letzter Teilnahmetag (kaum Spät-Teilnehmer)"
    if days <= 3:
        return 22, f"nur noch {days} Tage Zeit (wenig Konkurrenz)"
    if days <= 7:
        return 17, f"noch {days} Tage Zeit"
    if days <= 14:
        return 11, f"noch {days} Tage Zeit"
    if days <= 30:
        return 5, f"noch {days} Tage Zeit"
    return 0, f"noch {days} Tage Zeit (viele Spät-Teilnehmer möglich)"


def _effort_penalty(
    like_required: bool,
    follow_required: bool,
    story_share_required: bool,
    comment_required: bool,
    tags_needed: int,
) -> tuple[int, list[str]]:
    penalty = 0
    parts: list[str] = []
    if like_required:
        penalty -= 2
        parts.append("Like")
    if follow_required:
        penalty -= 3
        parts.append("Follow")
    if comment_required:
        penalty -= 2
        parts.append("Kommentar")
    if story_share_required:
        penalty -= 8
        parts.append("Story teilen")
    if tags_needed:
        tag_penalty = min(6, tags_needed * 2)
        penalty -= tag_penalty
        parts.append(f"{tags_needed} Freunde markieren")
    return penalty, parts


def compute_score(
    *,
    region: str,
    deadline: date | None,
    estimated_value_eur: float | None,
    prize_description: str = "",
    like_required: bool = False,
    follow_required: bool = False,
    story_share_required: bool = False,
    comment_required: bool = False,
    tags_needed: int = 0,
    today: date | None = None,
) -> tuple[int, str]:
    today = today or date.today()
    score = 38
    reasons: list[str] = []

    region_bonus, region_reason = REGION_BONUS.get(region, REGION_BONUS["Unbekannt"])
    score += region_bonus
    reasons.append(f"{region_reason} ({region_bonus:+d})")

    deadline_bonus, deadline_reason = _deadline_bonus(deadline, today)
    score += deadline_bonus
    reasons.append(f"{deadline_reason} ({deadline_bonus:+d})")

    value_bonus, value_reason = _value_bonus(estimated_value_eur)
    score += value_bonus
    reasons.append(f"{value_reason} ({value_bonus:+d})")

    effort, effort_parts = _effort_penalty(
        like_required, follow_required, story_share_required, comment_required, tags_needed
    )
    score += effort
    if effort_parts:
        reasons.append(f"Aufwand: {', '.join(effort_parts)} ({effort:+d})")
    else:
        reasons.append("kein Zusatzaufwand (+0)")

    unclear: list[str] = []
    if not prize_description or prize_description.strip().lower() in {"", "preis unklar"}:
        score -= 5
        unclear.append("Preisbeschreibung unklar (−5)")
    if deadline is None:
        unclear.append("Teilnahmeschluss unklar")
    if region == "Unbekannt":
        unclear.append("Region unklar")
    if unclear:
        reasons.append("; ".join(unclear))

    final = max(1, min(100, int(round(score))))
    return final, " · ".join(reasons)


def compute_score_for(record: Any, today: date | None = None) -> tuple[int, str]:
    return compute_score(
        region=getattr(record, "region", "Unbekannt"),
        deadline=getattr(record, "deadline", None),
        estimated_value_eur=getattr(record, "estimated_value_eur", None),
        prize_description=getattr(record, "prize_description", ""),
        like_required=bool(getattr(record, "like_required", False)),
        follow_required=bool(getattr(record, "follow_required", False)),
        story_share_required=bool(getattr(record, "story_share_required", False)),
        comment_required=bool(getattr(record, "comment_required", False)),
        tags_needed=int(getattr(record, "tags_needed", 0) or 0),
        today=today,
    )


def score_color(score: int) -> str:
    if score >= 75:
        return "emerald"
    if score >= 50:
        return "amber"
    return "rose"
