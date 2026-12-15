from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.core import errors
from app.routers import admin, analyses, auth, cases, evidence, files, reports, system, variants
from app.services.jobs import recover_orphaned_runs


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        recover_orphaned_runs()
    except Exception:  # noqa: BLE001  (never block start-up)
        logging.getLogger("oncointerpret").exception("could not restart interrupted runs")
    yield


def create_app() -> FastAPI:
    s = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    app = FastAPI(lifespan=lifespan, title="OncoInterpret API", version="0.1.0", description="Research use only. Not for clinical decision-making.", docs_url="/docs" if s.environment == "dev" else None, redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=False, allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
    errors.install(app)
    api = APIRouter(prefix="/api/v1")
    for r in (auth.router, system.router, cases.router, files.router, analyses.router, variants.router, evidence.router, reports.router, admin.router):
        api.include_router(r)
    app.include_router(api)
    app.get("/health", include_in_schema=False)(lambda: {"status": "ok"})
    return app


app = create_app()
