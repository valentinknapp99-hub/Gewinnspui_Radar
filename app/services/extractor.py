"""Analyse von Gewinnspiel-Texten: LLM mit Regex-Fallback."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

import httpx

from ..config import get_settings

GIVEAWAY_KEYWORDS = (
    "gewinnspiel",
    "verlosung",
    "verlosen",
    "verlost",
    "zu gewinnen",
    "giveaway",
    "mitmachen",
    "teilnahme",
    "auslosung",
    "verlosung",
    "gratis gewinnen",
    "preisverlosung",
)

MONTHS = {
    "januar": 1,
    "jänner": 1,
    "jaenner": 1,
    "jan": 1,
    "februar": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "mrz": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "dez": 12,
}

NUMBER_WORDS = {
    "ein": 1,
    "eine": 1,
    "einen": 1,
    "einer": 1,
    "einem": 1,
    "zwei": 2,
    "zwo": 2,
    "drei": 3,
    "vier": 4,
    "fünf": 5,
    "fuenf": 5,
    "sechs": 6,
}

STORY_WORD = r"(?:insta[- ]?story|instagram[- ]?story|story|stories)"

# Jede Form der Story-Pflicht. Bewusst streng: im Zweifel gilt die Story-Pflicht.
STORY_SHARE_PATTERNS = (
    rf"{STORY_WORD}[^.!?]{{0,70}}(?:teilen|teilst|teilt|teile|posten|postest|postet|poste|packen|packst|packe|"
    r"verlinken|verlinkst|verlinke|reposten|repostest|reposte|sharen|share|stellen|stellst|stelle|"
    r"erwähnen|erwaehnen|markieren|veröffentlichen|veroeffentlichen|hochladen|zeigen|zeigst)",
    rf"(?:teilen|teilst|teile|posten|postest|poste|packen|packst|packe|verlinken|verlinke|reposten|reposte|"
    rf"share|sharen|stellen|stell|erwähnen|markieren|veröffentlichen)[^.!?]{{0,70}}{STORY_WORD}",
    r"story[- ]?pflicht",
    r"story[- ]?repost|repost[- ]?story",
    r"story[- ]?share|storyshare",
    r"\brepost\w*",
    r"\bstory\b",
    r"\bstories\b",
    r"in die story|in deine story|in deiner story|in der story|auf die story",
    r"weiterleit",
)

# Formulierungen, die eine Story-Pflicht ausdrücklich ausschließen.
STORY_NOT_REQUIRED = (
    r"\bkeine?\s+(?:insta[- ]?story|instagram[- ]?story|story|stories)\b",
    r"\bohne\s+(?:insta[- ]?story|instagram[- ]?story|story|stories)\b",
    r"\bstory\w*\b[^.!?]{0,40}\b(?:nicht nötig|nicht notwendig|nicht erforderlich|kein muss|optional|freiwillig)\b",
    r"\b(?:nicht nötig|nicht notwendig|nicht erforderlich|kein muss|optional|freiwillig)\b[^.!?]{0,25}\bstor(?:y|ies)\b",
)

HANDLE_PATTERN = re.compile(r"@([A-Za-z0-9._]{2,30})")
FOLLOW_HANDLE_PATTERN = re.compile(
    r"(?:folge|folgt|folgen|follow)\s+(?:uns\s+)?(?:auf\s+)?@([A-Za-z0-9._]{2,30})",
    re.IGNORECASE,
)
IG_PROFILE_PATTERN = re.compile(r"instagram\.com/([A-Za-z0-9._]{2,30})", re.IGNORECASE)
IG_RESERVED = {
    "p",
    "reel",
    "reels",
    "tv",
    "stories",
    "explore",
    "accounts",
    "about",
    "legal",
    "directory",
    "web",
}

DEADLINE_HINTS = (
    "teilnahmeschluss",
    "einsendeschluss",
    "teilnahmefrist",
    "deadline",
    "endet am",
    "endet",
    "bis zum",
    "bis spätestens",
    "letzter teilnahmetag",
    "einsenden bis",
    "läuft bis",
    "laeuft bis",
    "schluss",
)

PLATFORMS = ("Instagram", "Facebook", "TikTok", "YouTube", "Web", "Sonstige")
REGIONS = ("AT", "DE", "CH", "DACH", "International", "Unbekannt")


def clean_text(value: str, limit: int | None = None) -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = (
        text.replace("&amp;", "&")
        .replace("&nbsp;", " ")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    text = re.sub(r"\s+", " ", text).strip()
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " …"
    return text


def is_giveaway_text(*parts: str) -> bool:
    haystack = " ".join(parts).lower()
    return any(keyword in haystack for keyword in GIVEAWAY_KEYWORDS)


def detect_platform(title: str, description: str, url: str) -> str:
    haystack = f"{title} {description} {url}".lower()
    if "instagram.com" in url.lower() or "instagram" in haystack:
        return "Instagram"
    if "facebook.com" in url.lower() or "facebook" in haystack:
        return "Facebook"
    if "tiktok.com" in url.lower() or "tiktok" in haystack:
        return "TikTok"
    if "youtube.com" in url.lower() or "youtube" in haystack:
        return "YouTube"
    if url.lower().startswith(("http://", "https://")):
        return "Web"
    return "Sonstige"


def detect_region(text: str) -> str:
    haystack = text.lower()
    austria = bool(
        re.search(
            r"österreich|oesterreich|austria|\bwien\b|\bgraz\b|\blinz\b|\bsalzburg\b|"
            r"\binnsbruck\b|\btirol\b|\bsteiermark\b|\boberösterreich\b|\bkärnten\b|\bvorarlberg\b",
            haystack,
        )
    )
    germany = bool(
        re.search(
            r"deutschland|germany|\bberlin\b|\bmünchen\b|\bmuenchen\b|\bhamburg\b|"
            r"\bköln\b|\bkoeln\b|\bfrankfurt\b|\bstuttgart\b|\bnrw\b|\bbayern\b",
            haystack,
        )
    )
    swiss = bool(
        re.search(r"schweiz|switzerland|\bzürich\b|\bzuerich\b|\bbasel\b|\bbern\b|\bgenf\b", haystack)
    )

    if (
        re.search(r"\bDACH\b", text)
        or "dach-raum" in haystack
        or "dach region" in haystack
        or "deutschland, österreich" in haystack
    ):
        return "DACH"
    if austria and (germany or swiss):
        return "DACH"
    if austria:
        return "AT"
    if germany:
        return "DE"
    if swiss:
        return "CH"
    codes = set(re.findall(r"\b(AT|DE|CH)\b", text))
    if "AT" in codes:
        return "AT"
    if "DE" in codes:
        return "DE"
    if "CH" in codes:
        return "CH"
    if re.search(r"weltweit|worldwide|international|europaweit|europa", haystack):
        return "International"
    return "Unbekannt"


def _normalize_number(raw: str) -> float | None:
    value = raw.strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", value):
        value = value.replace(".", "")
    value = value.replace(",", ".")
    try:
        return float(value)
    except ValueError:
        return None


def detect_value(text: str) -> float | None:
    patterns = (
        r"(?:im\s+wert\s+von|wert:|gutschein\s+über|preis\s+im\s+wert\s+von)?\s*"
        r"(\d{1,3}(?:[.\s]\d{3})+|\d+)(?:,(\d{2}))?\s*(?:€|eur\b|euro\b)",
        r"(?:€|eur|euro)\s*(\d{1,3}(?:[.\s]\d{3})+|\d+)(?:[.,](\d{1,2}))?",
    )
    best: float | None = None
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            main, decimals = match.group(1), match.group(2)
            amount: float | None
            if re.fullmatch(r"\d{1,3}(\.\d{3})+", main):
                amount = _normalize_number(main)
            else:
                amount = float(main.replace(" ", ""))
            if amount is None:
                continue
            if decimals:
                amount += float(f"0.{decimals}")
            if 5 <= amount <= 500_000:
                best = amount if best is None else max(best, amount)
    return round(best, 2) if best is not None else None


def _date_from_parts(day: int, month: int, year: int | None, anchor: date) -> date | None:
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    target_year = year if year else anchor.year
    if target_year < 100:
        target_year += 2000
    try:
        candidate = date(target_year, month, day)
    except ValueError:
        return None
    if not year and candidate < anchor:
        try:
            candidate = date(anchor.year + 1, month, day)
        except ValueError:
            return None
    return candidate


def _extract_dates(text: str, anchor: date) -> list[tuple[date, int, str]]:
    found: list[tuple[date, int, str]] = []
    seen: set[date] = set()

    for match in re.finditer(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4}|\d{2})\b", text):
        parsed = _date_from_parts(int(match.group(1)), int(match.group(2)), int(match.group(3)), anchor)
        if parsed and parsed not in seen:
            seen.add(parsed)
            found.append((parsed, match.start(), match.group(0)))

    for match in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        parsed = _date_from_parts(int(match.group(3)), int(match.group(2)), int(match.group(1)), anchor)
        if parsed and parsed not in seen:
            seen.add(parsed)
            found.append((parsed, match.start(), match.group(0)))

    month_names = "|".join(sorted(MONTHS, key=len, reverse=True))
    for match in re.finditer(rf"\b(\d{{1,2}})\.?\s*({month_names})\.?(?:\s*(\d{{4}}))?", text, flags=re.IGNORECASE):
        month = MONTHS.get(match.group(2).lower())
        if not month:
            continue
        year = int(match.group(3)) if match.group(3) else None
        parsed = _date_from_parts(int(match.group(1)), month, year, anchor)
        if parsed and parsed not in seen:
            seen.add(parsed)
            found.append((parsed, match.start(), match.group(0)))

    return sorted(found, key=lambda item: item[1])


def detect_deadline(text: str, anchor: date | None = None) -> tuple[date | None, str]:
    anchor = anchor or date.today()
    dates = _extract_dates(text, anchor)
    if not dates:
        return None, ""

    lowered = text.lower()
    hints = [lowered.find(hint) for hint in DEADLINE_HINTS if lowered.find(hint) >= 0]
    for hint_pos in sorted(hints):
        for parsed, pos, raw in dates:
            if 0 <= pos - hint_pos <= 90:
                return parsed, raw.strip()

    future = [item for item in dates if item[0] >= anchor]
    if future:
        parsed, _, raw = future[0]
        return parsed, raw.strip()
    parsed, _, raw = dates[-1]
    return parsed, raw.strip()


def detect_story_requirement(text: str) -> bool:
    """True, sobald der Text eine Story-Pflicht verlangt (streng)."""
    haystack = re.sub(r"\s+", " ", (text or "")).lower()
    if not haystack:
        return False
    for pattern in STORY_NOT_REQUIRED:
        haystack = re.sub(pattern, " ", haystack)
    return any(re.search(pattern, haystack) for pattern in STORY_SHARE_PATTERNS)


def _clean_handle(raw: str) -> str:
    handle = (raw or "").strip().strip(".").lstrip("@")
    if len(handle) < 2 or handle.lower() in IG_RESERVED:
        return ""
    return f"@{handle}"


def detect_host_handle(title: str, description: str, target_url: str = "") -> str:
    """Veranstalter-Handle (z. B. @veranstalter), falls im Text erkennbar."""
    text = clean_text(f"{title} {description}", 4000)
    match = FOLLOW_HANDLE_PATTERN.search(text)
    if match:
        handle = _clean_handle(match.group(1))
        if handle:
            return handle

    handles = [_clean_handle(item) for item in HANDLE_PATTERN.findall(text)]
    handles = [handle for handle in handles if handle]
    if handles:
        counts: dict[str, int] = {}
        for handle in handles:
            counts[handle.lower()] = counts.get(handle.lower(), 0) + 1
        best = max(counts, key=lambda key: counts[key])
        return next(handle for handle in handles if handle.lower() == best)

    if target_url:
        match = IG_PROFILE_PATTERN.search(target_url)
        if match:
            return _clean_handle(match.group(1))
    return ""


TAG_VERBS = r"(?:markier\w*|verlink\w*|taggt?|tagge?n?|nenn\w*|nominiere\w*|erwähn\w*|erwaehn\w*)"
TAG_NOUNS = r"(?:freund(?:in)?(?:nen|e)?|person(?:en)?|leute|accounts?|bekannte[nm]?|jemand(?:en|em)?)"
TAG_COUNT = r"(?:\d+|ein|eine|einen|einer|einem|zwei|zwo|drei|vier|fünf|fuenf|sechs|mehrere)"

TAG_PATTERNS = (
    rf"{TAG_VERBS}\s*(?:bitte\s*)?(?:noch\s*)?(?:gerne\s*)?(?P<count>{TAG_COUNT})?\s*"
    rf"(?:deiner\s+|deine\s+|deinen\s+|deinem\s+)?{TAG_NOUNS}",
    rf"(?P<count>{TAG_COUNT})\s+(?:deiner\s+|deine\s+|deinen\s+|deinem\s+)?{TAG_NOUNS}",
)


def _tag_matches(text: str) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = []
    for pattern in TAG_PATTERNS:
        matches.extend(re.finditer(pattern, text))
    return matches


def _tags_from_match(match: re.Match[str]) -> int:
    """Anzahl der nötigen Markierungen aus einem Treffer lesen."""
    token = (match.group("count") or "").strip().lower()
    if token.isdigit():
        return max(1, min(10, int(token)))
    if token in NUMBER_WORDS:
        return max(1, min(10, NUMBER_WORDS[token]))
    if token.startswith("mehrer"):
        return 2
    found = match.group(0).lower()
    if "jemand" in found:
        return 1
    if re.search(r"\bfreund(in)?\b|\bperson\b|\bbekannte[nm]?\b", found):
        return 1
    return 2


def detect_requirements(text: str) -> dict[str, Any]:
    haystack = text.lower()
    like = bool(re.search(r"\blike\b|liken|gefällt mir|gefaellt mir|herz-?symbol|daumen", haystack))
    follow = bool(
        re.search(
            r"\bfollow\b|folgen|abonnier|\bfolge\b|folge uns|folgt uns|profil folgen",
            haystack,
        )
    )
    story = detect_story_requirement(haystack)
    comment = bool(re.search(r"kommentar|kommentier|schreib(e)? (uns )?(einen|in die)|hinterlasse", haystack))

    tags = 0
    for match in _tag_matches(haystack):
        tags = _tags_from_match(match)
        if tags:
            break
    if tags == 0 and re.search(r"@\w+", text) and re.search(r"markier|verlink|tag", haystack):
        tags = 1

    extras: list[str] = []
    extra_rules = (
        (r"mindestalter|ab 18|volljährig|volljaehrig|18 jahre", "Mindestalter 18"),
        (r"newsletter", "Newsletter-Anmeldung"),
        (r"kauf|kaufbeleg|rechnung|einkauf", "Kauf erforderlich"),
        (r"einmalig|nur einmal|pro person", "Nur eine Teilnahme"),
        (r"wohnsitz", "Wohnsitz-Beschränkung"),
        (r"gewinn wird nicht ausgezahlt|barablöse|barauszahlung", "Keine Barablöse"),
        (r"\bapp\b|herunterladen|download", "App-Download"),
    )
    for pattern, label in extra_rules:
        if re.search(pattern, haystack) and label not in extras:
            extras.append(label)

    return {
        "like_required": like,
        "follow_required": follow,
        "story_share_required": story,
        "comment_required": comment,
        "tags_needed": tags,
        "extra_requirements": extras,
    }


def detect_prize(title: str, description: str) -> str:
    text = f"{description} {title}".strip()
    patterns = (
        r"(?:zu gewinnen gibt es|zu gewinnen ist|zu gewinnen|verlosen wir|verlost wird|verlosen|verlost|gewinn ist|wartet auf dich|gibt es)\s+"
        r"([^.!?\n]{4,160})",
        r"(?:preis|hauptpreis)\s*:?\s*([^.!?\n]{4,160})",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            candidate = clean_text(match.group(1), 160)
            candidate = re.sub(r"^(?:einen|eine|ein|den|die|das)\s+", "", candidate, flags=re.IGNORECASE)
            if len(candidate) > 3:
                return candidate[0].upper() + candidate[1:]

    trimmed = re.sub(
        r"(?i)^(gewinnspiel|verlosung|giveaway)\s*[:\-–]\s*",
        "",
        clean_text(title),
    )
    return clean_text(trimmed, 120) or "Preis unklar"


def regex_analyze(title: str, description: str, target_url: str) -> dict[str, Any]:
    text = clean_text(f"{title} {description}", 4000)
    deadline, deadline_raw = detect_deadline(text)
    requirements = detect_requirements(text)
    return {
        "prize_description": detect_prize(title, description),
        "host_handle": detect_host_handle(title, description, target_url),
        "estimated_value_eur": detect_value(text),
        "deadline": deadline,
        "deadline_raw": deadline_raw,
        "region": detect_region(text),
        "platform": detect_platform(title, description, target_url),
        **requirements,
        "target_url": target_url,
        "analysis_source": "regex",
    }


SYSTEM_PROMPT = (
    "Du analysierst deutschsprachige Gewinnspiel-Texte. Antworte NUR mit einem JSON-Objekt "
    "und ohne Markdown. Alle Textfelder auf Deutsch. Wenn eine Angabe fehlt, nutze null "
    "(bei Zahlen/Datum) oder 'Unbekannt' (bei region)."
)

USER_PROMPT_TEMPLATE = """Analysiere diesen Gewinnspiel-Eintrag.

TITEL: {title}
URL: {url}
TEXT: {description}

Gib JSON mit genau diesen Schlüsseln zurück:
{{
  "prize_description": "Kurzbeschreibung des Preises",
  "host_handle": "@handle des Veranstalters oder null",
  "estimated_value_eur": Zahl oder null,
  "deadline": "YYYY-MM-DD" oder null,
  "region": "AT" | "DE" | "CH" | "DACH" | "International" | "Unbekannt",
  "platform": "Instagram" | "Facebook" | "TikTok" | "YouTube" | "Web" | "Sonstige",
  "like_required": true/false,
  "follow_required": true/false,
  "story_share_required": true, wenn der Text verlangt, die Story zu teilen/verlinken/reposten (auch bei Formulierungen wie "in deiner Story", "Story posten", "in die Story packen"), sonst false,
  "comment_required": true/false,
  "tags_needed": 0-10 (Anzahl zu markierender Freunde),
  "extra_requirements": ["kurze Bedingung", ...]
}}
Heutiges Datum: {today}
"""


def _parse_iso_date(value: Any, anchor: date) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    parsed, _ = detect_deadline(raw, anchor)
    return parsed


def _sanitize_llm(payload: dict[str, Any], anchor: date) -> dict[str, Any]:
    value_raw = payload.get("estimated_value_eur")
    value: float | None = None
    if isinstance(value_raw, (int, float)):
        value = float(value_raw)
    elif isinstance(value_raw, str):
        value = _normalize_number(re.sub(r"[^\d.,]", "", value_raw) or "0")
    if value is not None and not (0 < value <= 500_000):
        value = None

    region = str(payload.get("region") or "Unbekannt").strip()
    region = region if region in REGIONS else "Unbekannt"
    platform = str(payload.get("platform") or "Web").strip()
    platform = platform if platform in PLATFORMS else "Web"

    tags_raw = payload.get("tags_needed", 0)
    try:
        tags = int(tags_raw)
    except (TypeError, ValueError):
        tags = 0
    tags = max(0, min(10, tags))

    extras = payload.get("extra_requirements") or []
    if not isinstance(extras, list):
        extras = []
    extras = [str(item)[:80] for item in extras if str(item).strip()][:6]

    return {
        "prize_description": clean_text(str(payload.get("prize_description") or ""), 200),
        "host_handle": _clean_handle(str(payload.get("host_handle") or "")),
        "estimated_value_eur": round(value, 2) if value is not None else None,
        "deadline": _parse_iso_date(payload.get("deadline"), anchor),
        "region": region,
        "platform": platform,
        "like_required": bool(payload.get("like_required")),
        "follow_required": bool(payload.get("follow_required")),
        "story_share_required": bool(payload.get("story_share_required")),
        "comment_required": bool(payload.get("comment_required")),
        "tags_needed": tags,
        "extra_requirements": extras,
    }


async def _llm_analyze(title: str, description: str, target_url: str) -> dict[str, Any] | None:
    settings = get_settings()
    if not settings.llm_enabled:
        return None

    anchor = date.today()
    body = {
        "model": settings.llm_model,
        "temperature": 0.1,
        "max_tokens": 700,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": USER_PROMPT_TEMPLATE.format(
                    title=title,
                    url=target_url,
                    description=clean_text(description, 3000) or "-",
                    today=anchor.isoformat(),
                ),
            },
        ],
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(
                f"{settings.llm_base_url}/chat/completions", json=body, headers=headers
            )
            response.raise_for_status()
            data = response.json()
        content = data["choices"][0]["message"]["content"] or ""
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None

    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", content)
    match = re.search(r"\{.*\}", content, flags=re.DOTALL)
    if not match:
        return None
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None

    result = _sanitize_llm(payload, anchor)
    result.update({"deadline_raw": "", "target_url": target_url, "analysis_source": "llm"})
    if not result["prize_description"]:
        result["prize_description"] = detect_prize(title, description)
    return result


async def analyze(title: str, description: str, target_url: str) -> dict[str, Any]:
    """LLM-Analyse mit Regex-Fallback; fehlende LLM-Felder werden ergänzt."""
    fallback = regex_analyze(title, description, target_url)
    llm = await _llm_analyze(title, description, target_url)
    if not llm:
        return fallback

    merged = dict(fallback)
    merged.update({key: value for key, value in llm.items() if value is not None})
    # LLM darf Region/Plattform nur setzen, wenn es sie wirklich erkannt hat.
    if llm["region"] == "Unbekannt" and fallback["region"] != "Unbekannt":
        merged["region"] = fallback["region"]
    if not llm["prize_description"]:
        merged["prize_description"] = fallback["prize_description"]
    if not merged.get("host_handle"):
        merged["host_handle"] = fallback["host_handle"]
    # Story-Pflicht ist ein Ausschlusskriterium: Regex-Erkennung gewinnt immer.
    merged["story_share_required"] = bool(
        fallback["story_share_required"] or llm["story_share_required"]
    )
    merged["analysis_source"] = "llm"
    merged["deadline_raw"] = fallback.get("deadline_raw", "")
    if merged.get("deadline") is None:
        merged["deadline"] = fallback["deadline"]
    return merged
