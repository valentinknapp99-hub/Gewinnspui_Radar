"""Optionaler Hintergrund-Scheduler (asyncio, ohne Zusatz-Abhängigkeit)."""

from __future__ import annotations

import asyncio
import logging

from ..config import get_settings
from ..database import SessionLocal
from .scanner import run_scan

logger = logging.getLogger("gewinnspiel.scheduler")


class ScanScheduler:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def _loop(self, interval_minutes: int) -> None:
        interval = max(5, interval_minutes) * 60
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval)
                return
            except asyncio.TimeoutError:
                pass
            db = SessionLocal()
            try:
                report = await run_scan(db)
                logger.info(
                    "Auto-Scan: %s Quellen, %s neu, %s Duplikate",
                    report.sources_scanned,
                    report.new_giveaways,
                    report.duplicates,
                )
            except Exception:  # noqa: BLE001
                logger.exception("Auto-Scan fehlgeschlagen")
            finally:
                db.close()

    def start(self) -> None:
        enabled, interval = get_settings().scheduler_config()
        if not enabled or self.running:
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._loop(interval))
        logger.info("Scheduler aktiv: alle %s Minuten", interval)

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None


scheduler = ScanScheduler()
