"""FastAPI-Anwendung des Gewinnspiel-Radars."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .database import SessionLocal, init_db
from .routers import friends, giveaways, scan, settings, sources, telegram
from .services.scheduler import scheduler
from .services.seed import seed_giveaways, seed_sources
from .telegram_notifier import telegram_listener

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("gewinnspiel")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        created_sources = seed_sources(db)
        created_giveaways = seed_giveaways(db)
        if created_sources or created_giveaways:
            logger.info(
                "Erststart: %s Quellen und %s Demo-Gewinnspiele angelegt",
                created_sources,
                created_giveaways,
            )
    finally:
        db.close()
    scheduler.start()
    await telegram_listener.start()
    yield
    await telegram_listener.stop()
    await scheduler.stop()


app = FastAPI(
    title="Gewinnspiel-Radar",
    description=(
        "Lokales Dashboard für öffentliche Gewinnspiel-Quellen. "
        "Die Teilnahme erfolgt immer manuell über den Direktlink."
    ),
    version=__version__,
    lifespan=lifespan,
)

app.include_router(giveaways.router)
app.include_router(sources.router)
app.include_router(friends.router)
app.include_router(scan.router)
app.include_router(telegram.router)
app.include_router(settings.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
