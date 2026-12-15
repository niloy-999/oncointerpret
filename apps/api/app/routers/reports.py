from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.errors import ApiError, Forbidden, NotFound
from app.db import get_db
from app.models import AnalysisRun, Case, Report, ReviewDecision, ReviewNote, Sample, SampleVariant, User, Variant
from app.schemas import ReportsIn
from app.services import views
from app.services.access import case_scope, get_run
from app.services.runs import ensure_result, storage
from pipeline.stages.report import write_reports

router = APIRouter(tags=["reports"])
MEDIA = {"json": "application/json", "csv": "text/csv", "tsv": "text/tab-separated-values", "html": "text/html", "pdf": "application/pdf"}
RESTRICTED = {"json", "csv", "tsv"}  # raw exports need export:download; html/pdf need report:read


def report_row(r: Report, case: Case, sample: Sample, by: str | None) -> dict:
    return {"id": str(r.id), "analysis_id": str(r.analysis_run_id), "case_code": case.case_code, "sample_code": sample.sample_code, "format": r.format, "filename": r.filename, "sha256": r.sha256,
            "size_bytes": r.size_bytes, "created_at": views.iso(r.created_at), "created_by": by or ""}


@router.post("/analyses/{run_id}/reports", status_code=201)
def generate(run_id: uuid.UUID, body: ReportsIn, request: Request, ctx: Ctx = Depends(require("report:generate")), db: Session = Depends(get_db)) -> list[dict]:
    run, sample, case = get_run(db, ctx, run_id)
    if run.status != "COMPLETED":
        raise ApiError(409, "NOT_COMPLETED", "Reports can only be generated for completed analyses")
    st = storage()
    result_path = st.path(f"runs/{run.id}/result.json")
    if not ensure_result(db, run) or not result_path.is_file():
        raise ApiError(409, "RESULT_MISSING", "The run's result file is missing and its input is no longer available; upload the file again and re-run the analysis")
    result = json.loads(result_path.read_text())
    rv = db.execute(select(ReviewDecision, SampleVariant, Variant, User.full_name).join(SampleVariant, ReviewDecision.sample_variant_id == SampleVariant.id).join(Variant, SampleVariant.variant_id == Variant.id).join(
        User, ReviewDecision.reviewed_by == User.id).where(SampleVariant.analysis_run_id == run.id).order_by(ReviewDecision.reviewed_at)).all()
    reviews = [{"variant": sv.hgvs_c or v.variant_key, "review_status": d.review_status, "tier": d.tier, "classification": d.classification, "rationale": d.rationale, "reviewed_by": name, "reviewed_at": views.iso(d.reviewed_at)} for d, sv, v, name in rv]
    nt = db.execute(select(ReviewNote, SampleVariant, Variant, User.full_name).join(SampleVariant, ReviewNote.sample_variant_id == SampleVariant.id).join(Variant, SampleVariant.variant_id == Variant.id).join(
        User, ReviewNote.created_by == User.id).where(SampleVariant.analysis_run_id == run.id).order_by(ReviewNote.created_at)).all()
    reviews += [{"variant": sv.hgvs_c or v.variant_key, "review_status": "NOTE", "tier": None, "classification": None, "rationale": n.note, "reviewed_by": name, "reviewed_at": views.iso(n.created_at)} for n, sv, v, name in nt]
    version = (db.scalar(select(func.max(Report.version)).where(Report.analysis_run_id == run.id)) or 0) + 1
    rel = f"reports/{run.id}/v{version}"
    files = write_reports(result, st.path(rel), reviews, tuple(body.formats))
    st.persist_tree(rel)
    out = []
    for f in files:
        r = Report(analysis_run_id=run.id, format=f["format"], filename=f["filename"], storage_key=f"{rel}/{f['filename']}", sha256=f["sha256"], size_bytes=f["size_bytes"], version=version, created_by=ctx.id)
        db.add(r)
        db.flush()
        out.append(report_row(r, case, sample, ctx.full_name))
    audit(db, request, ctx, "report.generate", "analysis", run.id, {"version": version, "formats": body.formats})
    db.commit()
    return out


@router.get("/reports")
def list_reports(ctx: Ctx = Depends(require("report:read")), db: Session = Depends(get_db)) -> dict:
    q = select(Report, AnalysisRun, Sample, Case, User.full_name).join(AnalysisRun, Report.analysis_run_id == AnalysisRun.id).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id).outerjoin(
        User, Report.created_by == User.id)
    for c in case_scope(db, ctx):
        q = q.where(c)
    items = [report_row(r, c, s, name) for r, _run, s, c, name in db.execute(q.order_by(Report.created_at.desc()).limit(200)).all()]
    return views.page(items, len(items), 1, max(25, len(items)))


def _get_report(db: Session, ctx: Ctx, rid: uuid.UUID) -> Report:
    r = db.get(Report, rid)
    if r is None:
        raise NotFound("report")
    get_run(db, ctx, r.analysis_run_id)  # project access check
    return r


@router.get("/reports/{report_id}/download")
def download(report_id: uuid.UUID, request: Request, ctx: Ctx = Depends(require("report:read")), db: Session = Depends(get_db)) -> FileResponse:
    r = _get_report(db, ctx, report_id)
    if r.format in RESTRICTED and not ctx.can("export:download"):
        raise Forbidden("Your role cannot download raw data exports")
    audit(db, request, ctx, "report.download", "report", r.id, {"format": r.format})
    db.commit()
    return FileResponse(storage().path(r.storage_key), media_type=MEDIA.get(r.format, "application/octet-stream"), filename=r.filename)


@router.get("/reports/{report_id}/preview")
def preview(report_id: uuid.UUID, request: Request, ctx: Ctx = Depends(require("report:read")), db: Session = Depends(get_db)) -> HTMLResponse:
    r = _get_report(db, ctx, report_id)
    if r.format != "html":
        raise ApiError(400, "NOT_HTML", "Only HTML reports can be previewed")
    audit(db, request, ctx, "report.preview", "report", r.id)
    db.commit()
    return HTMLResponse(storage().path(r.storage_key).read_text(encoding="utf-8"), headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})
