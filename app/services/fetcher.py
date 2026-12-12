"""Abruf und Parsing von RSS/Atom-Feeds und öffentlichen Webseiten."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import feedparser
import httpx
from bs4 import BeautifulSoup

from ..config import USER_AGENT, get_settings
from .extractor import clean_text, is_giveaway_text

MAX_BYTES = 3_000_000


@dataclass
class Candidate:
    title: str
    description: str
    url: str


async def fetch(client: httpx.AsyncClient, url: str) -> tuple[str, bytes]:
    response = await client.get(url)
    response.raise_for_status()
    content = response.content[:MAX_BYTES]
    return response.headers.get("content-type", ""), content


def parse_feed(content: bytes | str) -> list[Candidate]:
    parsed = feedparser.parse(content)
    candidates: list[Candidate] = []
    for entry in parsed.entries:
        title = clean_text(entry.get("title", ""), 300)
        link = entry.get("link") or ""
        description = ""
        if entry.get("summary"):
            description = entry.get("summary")
        elif entry.get("description"):
            description = entry.get("description")
        elif entry.get("content"):
            description = " ".join(block.get("value", "") for block in entry["content"])
        description = clean_text(description, 2000)
        if title and link:
            candidates.append(Candidate(title=title, description=description, url=link))
    return candidates


def _link_text(anchor) -> str:
    return clean_text(anchor.get_text(" ", strip=True), 200)


def _context_text(anchor, fallback: str) -> str:
    for parent_name in ("article", "li", "section", "div"):
        parent = anchor.find_parent(parent_name)
        if parent is not None:
            text = clean_text(parent.get_text(" ", strip=True), 700)
            if len(text) > len(_link_text(anchor)) + 20:
                return text
            break
    return fallback


def parse_web(content: bytes | str, base_url: str, max_items: int = 20) -> list[Candidate]:
    html = content.decode("utf-8", errors="ignore") if isinstance(content, bytes) else content
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    page_title = clean_text(soup.title.get_text(" ", strip=True), 300) if soup.title else ""
    meta = soup.find("meta", attrs={"name": "description"})
    page_description = clean_text(meta.get("content", ""), 800) if meta else ""

    candidates: list[Candidate] = []
    seen_urls: set[str] = set()

    def add(title: str, description: str, url: str) -> None:
        url = urljoin(base_url, url)
        if not url.startswith(("http://", "https://")):
            return
        if url in seen_urls:
            return
        seen_urls.add(url)
        candidates.append(Candidate(title=title, description=description, url=url))

    if page_title and is_giveaway_text(page_title, page_description):
        body = clean_text(soup.get_text(" ", strip=True), 1500)
        add(page_title, page_description or body, base_url)

    for anchor in soup.find_all("a", href=True):
        text = _link_text(anchor)
        if len(text) < 12 or not is_giveaway_text(text):
            continue
        href = anchor["href"]
        if href.startswith(("mailto:", "javascript:", "#", "tel:")):
            continue
        add(text, _context_text(anchor, text), href)
        if len(candidates) >= max_items:
            break

    if not candidates:
        for heading in soup.find_all(["h1", "h2", "h3"]):
            text = clean_text(heading.get_text(" ", strip=True), 200)
            if len(text) < 12 or not is_giveaway_text(text):
                continue
            link = heading.find("a", href=True)
            url = urljoin(base_url, link["href"]) if link else base_url
            add(text, _context_text(heading, text), url)
            if len(candidates) >= max_items:
                break

    return candidates[:max_items]


def looks_like_feed(content_type: str, content: bytes) -> bool:
    lowered = content_type.lower()
    if any(token in lowered for token in ("rss", "atom", "xml")):
        return True
    head = content[:400].lower()
    return b"<rss" in head or b"<feed" in head


async def collect_candidates(source_type: str, url: str) -> tuple[list[Candidate], str | None]:
    """Lädt eine Quelle und liefert Kandidaten plus optionale Fehlermeldung."""
    settings = get_settings()
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "de-DE,de;q=0.9,en;q=0.6"}
    try:
        async with httpx.AsyncClient(
            headers=headers,
            follow_redirects=True,
            timeout=settings.request_timeout,
        ) as client:
            content_type, content = await fetch(client, url)
    except httpx.HTTPStatusError as exc:
        return [], f"HTTP {exc.response.status_code}"
    except httpx.HTTPError as exc:
        return [], f"Netzwerkfehler: {type(exc).__name__}"

    limit = settings.max_items_per_source
    is_feed = source_type == "rss" or (source_type == "auto" and looks_like_feed(content_type, content))

    if is_feed:
        candidates = parse_feed(content)
        if candidates:
            return candidates[:limit], None
        if source_type == "rss":
            return [], "Keine Feed-Einträge gefunden"

    host = urlsplit(url).netloc
    text_candidates = parse_web(content, url, max_items=limit)
    for candidate in text_candidates:
        if candidate.url == url and host:
            candidate.url = url
    if not text_candidates:
        return [], "Keine Gewinnspiel-Hinweise auf der Seite gefunden"
    return text_candidates, None


def matches_keyword(title: str, description: str) -> bool:
    return is_giveaway_text(title, description)
