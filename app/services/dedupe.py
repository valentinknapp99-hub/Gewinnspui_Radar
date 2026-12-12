"""Deduplizierung anhand von URL und Titel-Hash."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "igsh")


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url.lower()
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=False)
        if not key.lower().startswith(TRACKING_PREFIXES) and key.lower() not in TRACKING_PREFIXES
    ]
    path = parts.path.rstrip("/")
    host = parts.netloc.lower().removeprefix("www.")
    scheme = parts.scheme.lower() or "https"
    return urlunsplit((scheme, host, path, urlencode(query), ""))


def url_hash(url: str) -> str:
    return hashlib.sha1(normalize_url(url).encode("utf-8")).hexdigest()


def canonical_url(url: str) -> str:
    """Saubere Ziel-URL: Instagram kanonisch ohne Tracking, sonst ohne Tracking-Parameter."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw
    host = parts.netloc.lower()
    if host.endswith("instagram.com"):
        path = parts.path.rstrip("/")
        return f"https://www.instagram.com{path}" if path else "https://www.instagram.com/"
    return normalize_url(raw)


def normalize_title(title: str) -> str:
    text = (title or "").lower()
    text = re.sub(r"[\W_]+", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def title_hash(title: str) -> str:
    return hashlib.sha1(normalize_title(title).encode("utf-8")).hexdigest()
