"""Kompakter Speicher für bereits geprüfte Gewinnspiele (GitHub Actions).

GitHub Actions startet bei jedem Lauf in einer frischen Umgebung ohne
SQLite-DB. Darum merkt sich diese Datei normalisierte URL-/Titel-Hashes samt
Zeitstempel, damit kein Gewinnspiel doppelt an Telegram geht.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..config import BASE_DIR

HISTORY_PATH = BASE_DIR / "data" / "sent_history.json"
HISTORY_TTL_DAYS = 60
MAX_ENTRIES = 2000
VERSION = 1

# Status eines Eintrags
STATUS_SENT = "sent"
STATUS_SKIPPED = "skipped"
STATUS_BELOW_SCORE = "below_score"


def _now_iso(moment: datetime | None = None) -> str:
    value = moment or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            parsed = datetime.strptime(raw, fmt)
        except ValueError:
            continue
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class SentHistory:
    """Sendeverlauf als JSON-Datei mit automatischer Bereinigung."""

    def __init__(
        self,
        path: Path | None = None,
        ttl_days: int = HISTORY_TTL_DAYS,
        max_entries: int = MAX_ENTRIES,
    ) -> None:
        self.path = Path(path) if path else HISTORY_PATH
        self.ttl_days = max(1, int(ttl_days))
        self.max_entries = max(1, int(max_entries))
        self._entries: dict[str, dict[str, Any]] = {}
        self._keys: set[str] = set()
        self._original = ""
        self.pruned = 0
        self.load()

    # -- Laden / Speichern -------------------------------------------------- #

    def load(self) -> None:
        text = ""
        if self.path.exists():
            try:
                text = self.path.read_text(encoding="utf-8")
            except OSError:
                text = ""

        raw: Any = []
        if text.strip():
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                data = {}
            raw = data.get("entries", []) if isinstance(data, dict) else data

        self._entries = {}
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            key = str(item.get("id") or item.get("url_hash") or "").strip()
            if not key:
                continue
            self._entries[key] = {
                "id": key,
                "url_hash": str(item.get("url_hash") or key),
                "title_hash": str(item.get("title_hash") or ""),
                "url": str(item.get("url") or "")[:300],
                "status": str(item.get("status") or STATUS_SENT),
                "at": str(item.get("at") or ""),
            }
        self._rebuild_keys()
        self._original = self._snapshot()
        self.pruned = self.prune()

    def _rebuild_keys(self) -> None:
        keys: set[str] = set()
        for entry in self._entries.values():
            for value in (entry["id"], entry["url_hash"], entry["title_hash"]):
                if value:
                    keys.add(value)
        self._keys = keys

    def _snapshot(self) -> str:
        return json.dumps(
            [self._entries[key] for key in sorted(self._entries)], sort_keys=True, ensure_ascii=False
        )

    def _payload(self) -> str:
        entries = sorted(self._entries.values(), key=lambda item: (item["at"], item["id"]), reverse=True)
        return (
            json.dumps(
                {"version": VERSION, "updated_at": _now_iso(), "entries": entries},
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )

    def save(self) -> bool:
        """Schreibt die Datei nur bei Änderungen. True = geschrieben."""
        if self._snapshot() == self._original:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + ".tmp")
        temp.write_text(self._payload(), encoding="utf-8")
        temp.replace(self.path)
        self._original = self._snapshot()
        return True

    # -- Abfragen ----------------------------------------------------------- #

    def __len__(self) -> int:
        return len(self._entries)

    def seen(self, url_hash: str, title_hash: str = "") -> bool:
        """True, wenn URL- oder Titel-Hash schon bekannt ist."""
        for value in (url_hash, title_hash):
            if value and value in self._keys:
                return True
        return False

    def record(
        self,
        url_hash: str,
        title_hash: str = "",
        *,
        target_url: str = "",
        status: str = STATUS_SENT,
        now: datetime | None = None,
    ) -> None:
        """Eintrag hinzufügen oder aktualisieren."""
        if not url_hash:
            return
        self._entries[url_hash] = {
            "id": url_hash,
            "url_hash": url_hash,
            "title_hash": title_hash,
            "url": (target_url or "")[:300],
            "status": status,
            "at": _now_iso(now),
        }
        for value in (url_hash, title_hash):
            if value:
                self._keys.add(value)

    # -- Bereinigung -------------------------------------------------------- #

    def prune(self, now: datetime | None = None) -> int:
        """Alte Einträge löschen (älter als ``ttl_days``) und die Menge begrenzen."""
        moment = now or datetime.now(timezone.utc)
        limit = moment - timedelta(days=self.ttl_days)
        removed = 0
        for key, entry in list(self._entries.items()):
            stamp = _parse_iso(entry.get("at"))
            if stamp is not None and stamp < limit:
                del self._entries[key]
                removed += 1

        if len(self._entries) > self.max_entries:
            ordered = sorted(
                self._entries.values(), key=lambda item: item["at"], reverse=True
            )
            keep = {entry["id"] for entry in ordered[: self.max_entries]}
            for key in list(self._entries):
                if key not in keep:
                    del self._entries[key]
                    removed += 1

        if removed:
            self._rebuild_keys()
        return removed
