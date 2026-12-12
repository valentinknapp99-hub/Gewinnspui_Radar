"""Scan-Ablauf: Quellen abrufen, analysieren, bewerten, speichern."""

from __future__ import annotations

import asyncio
import json
import random
import time
from datetime import date
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Giveaway, Friend, Source, utcnow
from ..schemas import ScanReport
from .. import telegram_notifier
from .. import telegram_notifier
from . import commenter, entry_filter, extractor, fetcher, scoring
from .app_settings import primary_tag_handle
from .dedupe import canonical_url, normalize_url, title_hash, url_hash


async def _fetch_all(sources: list[Source], concurrency: int = 5):
    semaphore = asyncio.Semaphore(concurrency)

    async def worker(source: Source):
        async with semaphore:
            candidates, error = await fetcher.collect_candidates(source.type, source.url)
            return source, candidates, error

    return await asyncio.gather(*(worker(source) for source in sources))


async def _analyze_all(candidates: list[tuple[Source, fetcher.Candidate]]):
    settings = get_settings()
    semaphore = asyncio.Semaphore(3)
    llm_budget = settings.max_llm_items_per_scan if settings.llm_enabled else 0

    async def worker(index: int, source: Source, candidate: fetcher.Candidate):
        async with semaphore:
            if settings.llm_enabled and index >= llm_budget:
                result = extractor.regex_analyze(candidate.title, candidate.description, candidate.url)
            else:
                try:
                    result = await extractor.analyze(candidate.title, candidate.description, candidate.url)
                except Exception:  # noqa: BLE001 - Fallback ist immer möglich
                    result = extractor.regex_analyze(candidate.title, candidate.description, candidate.url)
            return source, candidate, result

    return await asyncio.gather(
        *(worker(index, source, candidate) for index, (source, candidate) in enumerate(candidates))
    )


async def run_scan(db: Session, source_ids: Iterable[int] | None = None) -> ScanReport:
    started = time.perf_counter()
    settings = get_settings()

    query = select(Source).where(Source.enabled.is_(True)).order_by(Source.id)
    sources = list(db.scalars(query).all())
    if source_ids is not None:
        wanted = set(source_ids)
        sources = [source for source in sources if source.id in wanted]

    known_urls = set(db.scalars(select(Giveaway.url_hash)).all())
    known_titles = set(db.scalars(select(Giveaway.title_hash)).all())
    friends = list(db.scalars(select(Friend.handle).order_by(Friend.id)).all())
    today = date.today()

    errors: list[str] = []
    fetched: list[tuple[Source, fetcher.Candidate]] = []
    items_seen = 0

    if sources:
        for source, candidates, error in await _fetch_all(sources):
            source.last_scanned_at = utcnow()
            source.last_error = error or ""
            if error:
                errors.append(f"{source.name}: {error}")
            relevant = [
                candidate
                for candidate in candidates
                if fetcher.matches_keyword(candidate.title, candidate.description)
            ]
            items_seen += len(relevant)
            fetched.extend((source, candidate) for candidate in relevant)

    new_count = 0
    duplicates = 0
    created: list[Giveaway] = []
    rng = random.Random()
    primary_handle = primary_tag_handle()

    analyses = await _analyze_all(fetched) if fetched else []
    for source, candidate, data in analyses:
        target_url = canonical_url(candidate.url)
        u_hash = url_hash(target_url)
        t_hash = title_hash(candidate.title)
        if u_hash in known_urls or t_hash in known_titles:
            duplicates += 1
            continue

        score, reason = scoring.compute_score(
            region=data.get("region", "Unbekannt"),
            deadline=data.get("deadline"),
            estimated_value_eur=data.get("estimated_value_eur"),
            prize_description=data.get("prize_description", ""),
            like_required=bool(data.get("like_required")),
            follow_required=bool(data.get("follow_required")),
            story_share_required=bool(data.get("story_share_required")),
            comment_required=bool(data.get("comment_required")),
            tags_needed=int(data.get("tags_needed") or 0),
            today=today,
        )
        comment, _warning = commenter.generate_comment(
            data.get("prize_description", ""),
            int(data.get("tags_needed") or 0),
            friends,
            rng=rng,
            primary_handle=primary_handle,
        )

        # Story-Pflicht oder mehr als 1 Markierung: automatisch überspringen.
        story_required = bool(data.get("story_share_required"))
        tags_needed = int(data.get("tags_needed") or 0)
        skip_reason = entry_filter.skip_reason_for(story_required, tags_needed)
        host_handle = str(data.get("host_handle") or "") or extractor.detect_host_handle(
            candidate.title, candidate.description, target_url
        )

        giveaway = Giveaway(
            title=candidate.title[:500],
            description=candidate.description[:4000],
            target_url=target_url[:1200],
            source_name=source.name,
            prize_description=data.get("prize_description", ""),
            estimated_value_eur=data.get("estimated_value_eur"),
            deadline=data.get("deadline"),
            deadline_raw=(data.get("deadline_raw") or "")[:120],
            region=data.get("region", "Unbekannt"),
            platform=data.get("platform", "Web"),
            host_handle=host_handle[:100],
            like_required=bool(data.get("like_required")),
            follow_required=bool(data.get("follow_required")),
            story_share_required=story_required,
            comment_required=bool(data.get("comment_required")),
            tags_needed=tags_needed,
            extra_requirements=json.dumps(
                data.get("extra_requirements") or [], ensure_ascii=False
            ),
            score=score,
            score_reason=reason,
            analysis_source=data.get("analysis_source", "regex"),
            status="skipped" if skip_reason else "new",
            skip_reason=skip_reason,
            suggested_comment=comment,
            url_hash=u_hash,
            title_hash=t_hash,
        )
        db.add(giveaway)
        created.append(giveaway)
        known_urls.add(u_hash)
        known_titles.add(t_hash)
        new_count += 1

    db.commit()
    telegram_sent = await telegram_notifier.notify_giveaways(db, created)

    return ScanReport(
        sources_scanned=len(sources),
        items_seen=items_seen,
        new_giveaways=new_count,
        duplicates=duplicates,
        errors=errors,
        duration_seconds=round(time.perf_counter() - started, 2),
        llm_used=settings.llm_enabled,
        telegram_sent=telegram_sent,
    )
