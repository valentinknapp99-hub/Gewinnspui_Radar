"""Natürliche deutsche Kommentarvorschläge mit zufälligen Freunden."""

from __future__ import annotations

import random
import re
from collections.abc import Sequence

OPENERS = (
    "Da mache ich gerne mit!",
    "Das klingt richtig gut!",
    "Ich bin dabei!",
    "Was für ein schönes Gewinnspiel!",
    "Da würde ich mich riesig freuen!",
    "Das wäre genau meins!",
    "Ich probiere mein Glück!",
    "Das passt perfekt!",
    "Da bin ich sofort dabei!",
    "Das lasse ich mir nicht entgehen!",
)

PRIZE_LINES = (
    "Der Preis {prize} wäre ein Traum.",
    "Über {prize} würde ich mich wirklich freuen.",
    "{prize} – das wäre großartig.",
    "Über {prize} würde ich mich riesig freuen.",
    "Für {prize} drücke ich fest die Daumen.",
    "{prize} steht schon lange auf meiner Wunschliste.",
)

TAG_LINES = (
    "Ich nehme {tags} mit.",
    "Mit {tags} im Team!",
    "{tags} sollen auch mitmachen.",
    "Ich markiere {tags} – die freuen sich sicher.",
    "{tags}, das wäre auch was für euch!",
    "Hab {tags} gleich mitgenommen.",
    "{tags} – wir drücken uns die Daumen!",
)

CLOSERS = (
    "Viel Glück allen! 🍀",
    "Danke für die Chance!",
    "Toi toi toi! 🍀",
    "Ich freue mich drauf.",
    "Liebe Grüße und viel Glück!",
    "🤞",
    "Das wäre ein Highlight.",
)

GENERIC_LINES = (
    "Ich drücke fest die Daumen!",
    "Das wäre ein schöner Gewinn.",
    "Ich freue mich schon auf die Auslosung.",
    "Da wäre ich richtig glücklich.",
)

DANGLING_WORDS = {
    "und", "oder", "für", "fuer", "mit", "in", "im", "bei", "von", "vom", "der", "die",
    "das", "den", "dem", "des", "am", "an", "auf", "aus", "zu", "zum", "zur", "zwischen",
    "über", "ueber", "unter", "ein", "eine", "einen", "einem", "eines", "ca.", "inkl.",
    "inklusive", "sowie", "als", "ist", "wird", "nach", "vor", "seit", "durch", "gegen",
    "um", "was", "wer", "wie", "wir", "sie", "er",
}


def _format_handle(handle: str) -> str:
    handle = handle.strip()
    if not handle:
        return ""
    return handle if handle.startswith("@") else f"@{handle}"


def _join_german(items: Sequence[str]) -> str:
    items = [item for item in items if item]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " und " + items[-1]


def _trim_phrase(prize: str, limit: int = 60) -> str:
    if len(prize) <= limit:
        return prize
    cut = prize[:limit].rsplit(" ", 1)[0]
    while cut and cut.split()[-1].lower() in DANGLING_WORDS:
        cut = cut.rsplit(" ", 1)[0]
    return cut


def _prize_phrase(prize_description: str) -> str:
    prize = re.sub(r"\s+", " ", (prize_description or "").strip(" .!?…"))
    prize = re.sub(
        r"^(?:gewinnspiel|verlosung|giveaway|gewinn)\s*[:\-–|]\s*", "", prize, flags=re.IGNORECASE
    )
    prize = re.sub(r"^(?:gewinne|gewinnt|verlose|verlosen wir)\s+", "", prize, flags=re.IGNORECASE)
    prize = re.sub(r"^(?:der|die|das|den|dem)\s+", "", prize, flags=re.IGNORECASE)
    # Nachrichten-Titel enden oft auf " - Seitennamen".
    prize = re.sub(r"\s+[-–|]\s+[^-–|]{2,40}$", "", prize).strip(" .!?…-–|")
    if not prize or prize.lower() in {"preis unklar", "unbekannt"}:
        return ""

    # Überschriften mit Satzteil nach dem Doppelpunkt klingen im Kommentar schief.
    if re.search(r":\s+\S", prize) and len(prize) > 40:
        return ""
    # Zu lange oder zu wortreiche Titel sind keine gute Preisbeschreibung.
    if len(prize) > 65 or len(prize.split()) > 9:
        return ""
    prize = _trim_phrase(prize, 60)
    if not prize or len(prize) < 3:
        return ""
    return prize


def generate_comment(
    prize_description: str,
    tags_needed: int,
    friends: Sequence[str],
    rng: random.Random | None = None,
    primary_handle: str = "",
) -> tuple[str, str | None]:
    """Erzeugt einen Kommentar und optional eine Warnung.

    Bei ``tags_needed == 1`` wird immer ``primary_handle`` (PRIMARY_TAG_HANDLE)
    eingesetzt. Bei ``tags_needed == 0`` entsteht ein Kommentar ohne Markierung.
    """
    rng = rng or random.Random()
    handles = [h for h in (_format_handle(f) for f in friends) if h]
    primary = _format_handle(primary_handle) if (primary_handle or "").strip() else ""
    tags_needed = max(0, int(tags_needed))
    warning: str | None = None
    chosen: list[str] = []

    if tags_needed:
        if primary:
            chosen.append(primary)
        missing = max(0, tags_needed - len(chosen))
        pool = [handle for handle in handles if handle.lower() != primary.lower()]
        if missing and pool:
            take = min(missing, len(pool))
            chosen.extend(rng.sample(pool, take))
            missing -= take
        if missing:
            chosen.extend(f"@name{index}" for index in range(1, missing + 1))
            if not primary:
                warning = (
                    f"Kein PRIMARY_TAG_HANDLE gesetzt. {tags_needed} Platzhalter (@name) "
                    "bitte ersetzen oder den Erstaccount in den Einstellungen speichern."
                )
            else:
                warning = (
                    f"Zu wenige Freunde gespeichert: {missing} Platzhalter (@name) bitte ersetzen."
                )
        elif tags_needed == 1 and not primary:
            warning = (
                "Kein PRIMARY_TAG_HANDLE gesetzt – der Kommentar markiert einen Freund aus "
                "der Freundesliste."
            )

    parts: list[str] = []
    if rng.random() < 0.85:
        parts.append(rng.choice(OPENERS))

    prize = _prize_phrase(prize_description)
    if prize:
        parts.append(rng.choice(PRIZE_LINES).format(prize=prize))
    elif rng.random() < 0.7:
        parts.append(rng.choice(GENERIC_LINES))

    if chosen:
        parts.append(rng.choice(TAG_LINES).format(tags=_join_german(chosen)))
    elif rng.random() < 0.25 and not prize:
        parts.append("Ich drücke fest die Daumen.")

    if rng.random() < 0.5:
        parts.append(rng.choice(CLOSERS))

    comment = " ".join(part.strip() for part in parts if part.strip()).strip()
    if not comment:
        comment = "Da mache ich gerne mit! Viel Glück allen! 🍀"
    return comment, warning
