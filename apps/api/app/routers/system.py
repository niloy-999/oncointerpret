from __future__ import annotations

from datetime import datetime, UTC

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.deps import Ctx, require
from app.db import get_db
from app.models import AnalysisRun, Case, Sample, SampleVariant, Variant
from app.routers.common import like
from app.services import dashboard, views
from app.services.access import case_scope
from pipeline import PIPELINE_VERSION, RESEARCH_USE_NOTICE

router = APIRouter(tags=["system"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/system/info")
def info(db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    try:
        db.execute(text("SELECT 1"))
        dbs = "ok"
    except Exception:  # noqa: BLE001
        dbs = "error"
    return {"app_name": "OncoInterpret", "version": PIPELINE_VERSION, "org_name": s.org_name, "org_tagline": s.org_tagline, "environment": s.environment, "research_use_notice": RESEARCH_USE_NOTICE, "signup_enabled": s.signup_enabled,
            "db": dbs, "queue": s.job_backend, "synthetic_mode": s.synthetic_mode, "time": views.iso(datetime.now(UTC))}


@router.get("/dashboard/summary")
def summary(days: int = Query(30, ge=1, le=365), ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    return dashboard.build_summary(db, ctx, days)


@router.get("/search")
def search(q: str = Query(min_length=2, max_length=100), ctx: Ctx = Depends(require("variant:read")), db: Session = Depends(get_db)) -> dict:
    pat = like(q)
    scope = case_scope(db, ctx)
    base = select(SampleVariant, Variant, AnalysisRun, Sample, Case).join(Variant, SampleVariant.variant_id == Variant.id).join(AnalysisRun, SampleVariant.analysis_run_id == AnalysisRun.id).join(
        Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id)
    for c in scope:
        base = base.where(c)
    genes = db.execute(select(SampleVariant.gene_symbol, func.count()).join(AnalysisRun, SampleVariant.analysis_run_id == AnalysisRun.id).join(Sample, AnalysisRun.sample_id == Sample.id).join(
        Case, Sample.case_id == Case.id).where(SampleVariant.gene_symbol.ilike(pat, escape="\\"), *scope).group_by(SampleVariant.gene_symbol).limit(8)).all()
    vrows = db.execute(base.where(SampleVariant.gene_symbol.ilike(pat, escape="\\") | SampleVariant.hgvs_c.ilike(pat, escape="\\") | SampleVariant.hgvs_p.ilike(pat, escape="\\")).limit(8)).all()
    crows = db.execute(select(Case).where(Case.case_code.ilike(pat, escape="\\") | Case.tumor_type.ilike(pat, escape="\\"), *scope).limit(5)).scalars().all()
    from app.models import Project
    pn = {p.id: p.name for p in db.scalars(select(Project))}
    return {"genes": [{"gene": g, "n_variants": n} for g, n in genes if g], "variants": [views.variant_row(sv, v, r, s, c) for sv, v, r, s, c in vrows],
            "cases": [views.case_row(c, pn.get(c.project_id, ""), 0, 0) for c in crows]}
