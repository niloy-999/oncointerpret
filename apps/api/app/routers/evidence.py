from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import Ctx, require
from app.db import get_db
from app.models import AnalysisRun, Case, Sample, SampleVariant, VariantEvidence
from app.routers.common import Pg, like, pg
from app.services import views
from app.services.access import case_scope

router = APIRouter(tags=["evidence"])


@router.get("/evidence")
def list_evidence(q: str = "", source: str = "", evidence_category: str = "", p: Pg = Depends(pg), ctx: Ctx = Depends(require("evidence:read")), db: Session = Depends(get_db)) -> dict:
    base = select(VariantEvidence, SampleVariant, Case).join(SampleVariant, VariantEvidence.sample_variant_id == SampleVariant.id).join(AnalysisRun, SampleVariant.analysis_run_id == AnalysisRun.id).join(
        Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id)
    for c in case_scope(db, ctx):
        base = base.where(c)
    if source:
        base = base.where(VariantEvidence.source == source)
    if evidence_category:
        base = base.where(VariantEvidence.evidence_category == evidence_category)
    if q:
        pat = like(q)
        base = base.where(SampleVariant.gene_symbol.ilike(pat, escape="\\") | VariantEvidence.therapy.ilike(pat, escape="\\") | VariantEvidence.disease_context.ilike(pat, escape="\\") | VariantEvidence.assertion.ilike(pat, escape="\\"))
    total = db.scalar(select(func.count()).select_from(base.with_only_columns(VariantEvidence.id).subquery())) or 0
    rows = db.execute(base.order_by(VariantEvidence.source, SampleVariant.gene_symbol).offset(p.offset).limit(p.size)).all()
    items = [{"id": str(e.id), "source": e.source, "source_record_id": e.source_record_id, "source_url": e.source_url, "gene_symbol": sv.gene_symbol, "variant": sv.hgvs_c or "", "hgvs_p": sv.hgvs_p,
              "evidence_category": e.evidence_category, "evidence_level": e.evidence_level, "disease_context": e.disease_context, "therapy": e.therapy, "assertion": e.assertion, "direction": e.direction,
              "source_release": e.source_release, "retrieved_at": e.retrieved_at, "case_code": c.case_code, "synthetic": bool(c.synthetic)} for e, sv, c in rows]
    return views.page(items, total, p.page, p.size)


@router.get("/evidence/sources")
def sources(ctx: Ctx = Depends(require("evidence:read")), db: Session = Depends(get_db)) -> dict:
    q = select(AnalysisRun).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id).where(AnalysisRun.status == "COMPLETED")
    for c in case_scope(db, ctx):
        q = q.where(c)
    run = db.scalars(q.order_by(AnalysisRun.finished_at.desc()).limit(1)).first()
    items = [{k: s.get(k) for k in ("name", "kind", "status", "reason", "release_version", "retrieved_at", "assembly", "coverage", "terms_url", "n_records", "synthetic")} for s in (run.sources if run and run.sources else [])]
    return views.page(items, len(items), 1, max(25, len(items)))
