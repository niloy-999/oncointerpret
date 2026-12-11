from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.errors import ApiError
from app.db import get_db
from app.models import AnalysisRun, BiomarkerResult, Case, File, GeneDrugEvidence, PipelineProfile, PipelineStage, ReferenceDataset, Sample
from app.routers.common import Pg, like, pg
from app.schemas import MsiImportIn, RunIn
from app.services import views
from app.services.access import case_scope, get_file, get_run, get_sample
from app.services.jobs import enqueue_run
from app.services.runs import create_run, latest_dataset
from pipeline.schemas.models import EXECUTABLE_STAGES

router = APIRouter(tags=["analyses"])
ORDER = {s.value: i for i, s in enumerate(EXECUTABLE_STAGES)}


@router.get("/analyses")
def list_analyses(status: str = "", q: str = "", sort: str = "created_at", order: str = "desc", p: Pg = Depends(pg), ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    base = select(AnalysisRun, Sample, Case, PipelineProfile).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id).join(PipelineProfile, AnalysisRun.profile_id == PipelineProfile.id)
    for c in case_scope(db, ctx):
        base = base.where(c)
    if status:
        base = base.where(AnalysisRun.status == status)
    if q:
        base = base.where(Case.case_code.ilike(like(q), escape="\\") | Sample.sample_code.ilike(like(q), escape="\\"))
    total = db.scalar(select(func.count()).select_from(base.with_only_columns(AnalysisRun.id).subquery())) or 0
    col = {"created_at": AnalysisRun.created_at, "finished_at": AnalysisRun.finished_at, "status": AnalysisRun.status}.get(sort, AnalysisRun.created_at)
    rows = db.execute(base.order_by(col.desc() if order == "desc" else col.asc()).offset(p.offset).limit(p.size)).all()
    return views.page([views.analysis_row(r, s, c, pr) for r, s, c, pr in rows], total, p.page, p.size)


@router.post("/samples/{sample_id}/analyses", status_code=201)
def start_analysis(sample_id: uuid.UUID, body: RunIn, request: Request, ctx: Ctx = Depends(require("analysis:run")), db: Session = Depends(get_db)) -> dict:
    sample, case = get_sample(db, ctx, sample_id)
    f, _s, _c = get_file(db, ctx, body.file_id)
    if f.sample_id != sample.id:
        raise ApiError(400, "FILE_SAMPLE_MISMATCH", "The file does not belong to this sample")
    if f.validation_status == "INVALID":
        raise ApiError(400, "FILE_INVALID", "The file failed validation; fix the issues and upload a corrected VCF")
    profile = db.get(PipelineProfile, body.profile_id) if body.profile_id else db.scalars(select(PipelineProfile).where(PipelineProfile.is_active.is_(True)).order_by(PipelineProfile.created_at.desc())).first()
    ref = db.get(ReferenceDataset, body.reference_dataset_id) if body.reference_dataset_id else latest_dataset(db, "REFERENCE_GENOME", sample.reference_build)
    if profile is None:
        raise ApiError(400, "NO_PROFILE", "No active pipeline profile is available")
    if ref is None or ref.kind != "REFERENCE_GENOME":
        raise ApiError(400, "NO_REFERENCE", f"No reference genome is registered for build {sample.reference_build}")
    if ref.assembly != sample.reference_build:
        raise ApiError(400, "BUILD_MISMATCH", f"Sample declares {sample.reference_build} but the selected reference is {ref.assembly}; builds are never mixed")
    run, created = create_run(db, ctx.id, sample, f, profile, ref, client_key=body.idempotency_key)
    if created:
        audit(db, request, ctx, "analysis.create", "analysis", run.id)
    db.commit()
    if created:
        enqueue_run(str(run.id))
    return views.analysis_row(run, sample, case, profile)


@router.get("/analyses/{run_id}")
def analysis_detail(run_id: uuid.UUID, ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    run, sample, case = get_run(db, ctx, run_id)
    profile = db.get(PipelineProfile, run.profile_id)
    f = db.get(File, run.file_id)
    stages = sorted(db.scalars(select(PipelineStage).where(PipelineStage.analysis_run_id == run.id)).all(), key=lambda s: ORDER.get(s.name, 99))
    val = run.validation
    row = views.analysis_row(run, sample, case, profile)
    row.update(
        stages=[{"name": s.name, "status": s.status, "attempt": s.attempt, "tool": s.tool, "tool_version": s.tool_version, "started_at": s.started_at, "finished_at": s.finished_at,
                 "duration_seconds": s.duration_seconds, "error": ({"code": s.error["code"], "message": s.error["message"]} if s.error else None), "reused": s.reused} for s in stages],
        validation=({"status": val["status"], "n_records": val["n_records"], "issues": [{k: i[k] for k in ("code", "severity", "message", "line")} for i in val["issues"]]} if val else None),
        summary=run.summary, sources=run.sources or [], config_snapshot_sha256=run.config_snapshot_sha256,
        input={"filename": f.original_filename, "sha256": f.sha256, "size_bytes": f.size_bytes} if f else None,
        error=({"code": run.error["code"], "message": run.error["message"]} if run.error else None), limitations=run.limitations or [])
    return row


@router.get("/analyses/{run_id}/biomarkers")
def biomarkers(run_id: uuid.UUID, ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    run, _s, _c = get_run(db, ctx, run_id)
    order = {"TMB": 0, "MSI": 1, "HRD": 2}
    items = [{"biomarker_type": b.biomarker_type, "status": b.status, "value": b.value, "unit": b.unit, "method": b.method, "method_version": b.method_version, "reason": b.reason, "limitations": b.limitations,
              "details": b.details, "parameters": b.parameters} for b in sorted(db.scalars(select(BiomarkerResult).where(BiomarkerResult.analysis_run_id == run.id)), key=lambda b: order.get(b.biomarker_type, 9))]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.get("/analyses/{run_id}/gene-drug")
def gene_drug(run_id: uuid.UUID, ctx: Ctx = Depends(require("evidence:read")), db: Session = Depends(get_db)) -> dict:
    run, _s, _c = get_run(db, ctx, run_id)
    rows = db.scalars(select(GeneDrugEvidence).where(GeneDrugEvidence.analysis_run_id == run.id)).all()
    items = [{c: getattr(g, c) for c in ("gene_symbol", "alteration", "therapy", "disease_context", "evidence_level", "direction", "significance", "source", "source_record_id", "source_url", "retrieved_at", "source_release", "notice")} for g in rows]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.post("/analyses/{run_id}/retry")
def retry(run_id: uuid.UUID, request: Request, ctx: Ctx = Depends(require("analysis:run")), db: Session = Depends(get_db)) -> dict:
    run, sample, case = get_run(db, ctx, run_id)
    if run.status != "FAILED":
        raise ApiError(409, "NOT_RETRYABLE", "Only failed analyses can be retried")
    run.status, run.error, run.error_code, run.finished_at = "QUEUED", None, None, None
    audit(db, request, ctx, "analysis.retry", "analysis", run.id, {"attempts": run.attempts})
    db.commit()
    enqueue_run(str(run.id))
    return views.analysis_row(run, sample, case, db.get(PipelineProfile, run.profile_id))


@router.post("/analyses/{run_id}/msi-import", status_code=201)
def msi_import(run_id: uuid.UUID, body: MsiImportIn, request: Request, ctx: Ctx = Depends(require("biomarker:import")), db: Session = Depends(get_db)) -> dict:
    """MSI is never inferred: an imported tool result creates a NEW run (new provenance) that records it."""
    run, sample, case = get_run(db, ctx, run_id)
    f = db.get(File, run.file_id)
    profile = db.get(PipelineProfile, run.profile_id)
    ref = db.get(ReferenceDataset, run.reference_dataset_id) if run.reference_dataset_id else None
    if not (f and profile):
        raise ApiError(409, "RUN_INCOMPLETE", "The source run lacks its input file or profile")
    msi = {**body.model_dump(), "sample_code": sample.sample_code, "provenance": "IMPORTED"}
    new, created = create_run(db, ctx.id, sample, f, profile, ref, msi=msi, parent=run)
    if created:
        audit(db, request, ctx, "biomarker.msi_import", "analysis", new.id, {"parent": str(run.id), "tool": body.tool_name})
    db.commit()
    if created:
        enqueue_run(str(new.id))
    return views.analysis_row(new, sample, case, profile)
