"""Gemeinsame Filterregeln: Story-Pflicht und Anzahl der Markierungen."""

from __future__ import annotations

STORY_SKIP_REASON = "Story-Pflicht"
TAGS_SKIP_REASON = "Mehr als 1 Markierung"
MAX_TAGS = 1


def skip_reason_for(story_share_required: bool, tags_needed: int) -> str:
    """Grund für automatisches Überspringen, oder "" wenn das Gewinnspiel durchkommt."""
    if story_share_required:
        return STORY_SKIP_REASON
    if int(tags_needed or 0) > MAX_TAGS:
        return TAGS_SKIP_REASON
    return ""


def is_allowed(story_share_required: bool, tags_needed: int) -> bool:
    return not skip_reason_for(story_share_required, tags_needed)
