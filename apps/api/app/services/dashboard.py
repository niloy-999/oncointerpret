"""Dashboard summary: every figure is computed from stored runs/variants within the caller's project scope."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import Ctx
from app.models import AnalysisRun, BiomarkerResult, Case, PipelineStage, Report, Sample, SampleVariant, Variant, VariantEvidence
from app.services import metrics
from app.services.access import case_scope
from app.services.views import aware, iso

SOURCES_CONFIGURED = ["ClinVar", "gnomAD", "CIViC", "COSMIC", "OncoKB", "cBioPortal-format cohort"]


def _runs(db: Session, ctx: Ctx, since: datetime | None = None, status: str | None = None):  # type: ignore[no-untyped-def]
    q = select(AnalysisRun, Sample, Case).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id)
    for c in case_scope(db, ctx):
        q = q.where(c)
    if since is not None:
        q = q.where(AnalysisRun.created_at >= since)
    if status:
        q = q.where(AnalysisRun.status == status)
    return q


def _top_candidate(db: Session, run: AnalysisRun, case: Case) -> dict[str, Any] | None:
    row = db.execute(select(SampleVariant, Variant).join(Variant, SampleVariant.variant_id == Variant.id).where(
        SampleVariant.analysis_run_id == run.id, SampleVariant.candidate_level.in_(["CANDIDATE_HIGH", "CANDIDATE"])).order_by(SampleVariant.points.desc(), Variant.chrom, Variant.pos).limit(1)).first()
    if row is None:
        return None
    sv, _v = row
    ev = list(db.scalars(select(VariantEvidence).where(VariantEvidence.sample_variant_id == sv.id)))
    cv = next((e for e in ev if e.source == "ClinVar"), None)
    civ = [e for e in ev if e.source == "CIViC"]
    gn = next((e for e in ev if e.source == "gnomAD"), None)
    ther = [e for e in civ if e.evidence_category == "THERAPEUTIC_ASSOCIATION"]
    a = sv.assessment
    return {"sample_variant_id": str(sv.id), "analysis_id": str(run.id), "gene_symbol": sv.gene_symbol, "hgvs_c": sv.hgvs_c, "hgvs_p": sv.hgvs_p, "consequence": sv.consequence, "candidate_level": sv.candidate_level,
            "tier_hint": sv.tier_hint, "points": sv.points, "review_status": sv.review_status,
            "evidence": {"clinvar": {"assertion": cv.assertion, "review_status": cv.review_status_src, "id": cv.source_record_id} if cv else None,
                         "civic": {"n": len(civ), "best_level": min((e.evidence_level for e in civ if e.evidence_level), default=None), "disease_matched": bool(a.get("disease_match"))} if civ else None,
                         "gnomad": {"af": (gn.payload or {}).get("af")} if gn else None},
            "therapeutic": {"n_records": len(ther), "levels": sorted({e.evidence_level for e in ther if e.evidence_level}), "therapies": sorted({e.therapy for e in ther if e.therapy}), "disease_matched": bool(a.get("disease_match"))},
            "reasons": a.get("reasons", []), "synthetic": bool(case.synthetic), "notice": a.get("notice", "")}


def build_summary(db: Session, ctx: Ctx, days: int) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    cur_start, prev_start = metrics.split_windows(now, days)
    rows = db.execute(_runs(db, ctx, since=prev_start)).all()
    cur = [(r, s, c) for r, s, c in rows if aware(r.created_at) >= cur_start]  # type: ignore[operator]
    prev = [(r, s, c) for r, s, c in rows if aware(r.created_at) < cur_start]  # type: ignore[operator]

    def stats(group: list) -> tuple[int, int, list[float]]:
        done = [r for r, _s, _c in group if r.status == "COMPLETED"]
        failed = [r for r, _s, _c in group if r.status == "FAILED"]
        durs = [d for r in done if (d := metrics.duration_seconds(aware(r.started_at), aware(r.finished_at))) is not None]
        return len(done), len(failed), durs

    cd, cf, cdur = stats(cur)
    pd_, pf, pdur = stats(prev)
    labels, per_day = metrics.daily_series([aware(r.created_at) for r, _s, _c in cur], now, days)  # type: ignore[misc]
    _l2, ok_day = metrics.daily_series([aware(r.created_at) for r, _s, _c in cur if r.status == "COMPLETED"], now, days)  # type: ignore[misc]
    sr_cur, sr_prev = metrics.success_rate(cd, cf), metrics.success_rate(pd_, pf)
    avg_cur, avg_prev = metrics.mean(cdur), metrics.mean(pdur)

    latest = db.execute(_runs(db, ctx, status="COMPLETED").order_by(AnalysisRun.finished_at.desc()).limit(1)).first()
    srcs: list[dict[str, Any]] = []
    biomarkers = top_candidate = latest_report = latest_analysis = None
    if latest:
        run, sample, case = latest
        by_name = {s["name"]: s for s in (run.sources or [])}
        for name in SOURCES_CONFIGURED:
            s = by_name.get(name)
            srcs.append({"name": name, "status": s["status"] if s else "UNAVAILABLE", "synthetic": bool(s and s.get("synthetic")), "reason": s.get("reason") if s else None})
        latest_analysis = {"id": str(run.id), "case_code": case.case_code, "sample_code": sample.sample_code, "status": run.status, "finished_at": iso(run.finished_at), "tumor_type": case.tumor_type, "synthetic": bool(case.synthetic)}
        bms = db.scalars(select(BiomarkerResult).where(BiomarkerResult.analysis_run_id == run.id)).all()
        order = {"TMB": 0, "MSI": 1, "HRD": 2}
        biomarkers = {"analysis_id": str(run.id), "case_code": case.case_code, "items": [
            {"biomarker_type": b.biomarker_type, "status": b.status, "value": b.value, "unit": b.unit, "method": b.method, "method_version": b.method_version, "reason": b.reason, "limitations": b.limitations,
             "details": b.details, "parameters": b.parameters} for b in sorted(bms, key=lambda b: order.get(b.biomarker_type, 9))]}
        top_candidate = _top_candidate(db, run, case)
        rep = db.scalars(select(Report).where(Report.analysis_run_id == run.id).order_by((Report.format == "pdf").desc(), Report.created_at.desc())).first()
        if rep:
            stg = {s.name: s.status for s in db.scalars(select(PipelineStage).where(PipelineStage.analysis_run_id == run.id))}
            latest_report = {"id": str(rep.id), "analysis_id": str(run.id), "filename": rep.filename, "format": rep.format, "created_at": iso(rep.created_at),
                             "sections": [{"label": "Variant annotation", "included": stg.get("ANNOTATING") == "SUCCEEDED"}, {"label": "Biomarker analysis", "included": stg.get("BIOMARKER_ANALYSIS") == "SUCCEEDED"},
                                          {"label": "Gene–drug evidence", "included": stg.get("EVIDENCE_AGGREGATION") == "SUCCEEDED"}, {"label": "Provenance and limitations", "included": True}]}
    else:
        srcs = [{"name": n, "status": "UNAVAILABLE", "synthetic": False, "reason": "No analysis has run yet"} for n in SOURCES_CONFIGURED]

    n_done_all = db.scalar(select(func.count()).select_from(_runs(db, ctx, status="COMPLETED").subquery())) or 0
    top_genes: list[dict[str, Any]] = []
    if n_done_all:
        ids = [r.id for r, _s, _c in db.execute(_runs(db, ctx, status="COMPLETED")).all()]
        q = (select(SampleVariant.gene_symbol, func.count(func.distinct(SampleVariant.analysis_run_id))).where(
            SampleVariant.analysis_run_id.in_(ids), SampleVariant.filter_status == "PASS", SampleVariant.impact.in_(["HIGH", "MODERATE"]), SampleVariant.gene_symbol.is_not(None))
            .group_by(SampleVariant.gene_symbol).order_by(func.count(func.distinct(SampleVariant.analysis_run_id)).desc(), SampleVariant.gene_symbol).limit(3))
        top_genes = [{"gene": g, "n_analyses": n, "pct": round(100 * n / n_done_all, 1)} for g, n in db.execute(q)]
    failed_recent = [(r, c) for r, _s, c in db.execute(_runs(db, ctx, status="FAILED").order_by(AnalysisRun.created_at.desc()).limit(5)).all()]
    alerts = [{"level": "error", "message": f"Analysis for {c.case_code} failed at {r.current_stage} ({r.error_code}).", "href": f"/analyses/{r.id}"} for r, c in failed_recent]
    alerts += [{"level": "info", "message": f"{s['name']} requires a licence and is not queried.", "href": "/evidence"} for s in srcs if s["status"] == "LICENSE_REQUIRED"]
    alerts += [{"level": "warning", "message": f"{s['name']} snapshot is stale.", "href": "/evidence"} for s in srcs if s["status"] == "STALE"]
    if any(s["synthetic"] for s in srcs):
        alerts.append({"level": "info", "message": "Showing synthetic demonstration data only.", "href": None})
    pending = db.scalar(select(func.count()).select_from(SampleVariant).join(AnalysisRun, SampleVariant.analysis_run_id == AnalysisRun.id).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id).where(
        SampleVariant.review_status == "PENDING_REVIEW", SampleVariant.candidate_level.in_(["CANDIDATE_HIGH", "CANDIDATE"]), *case_scope(db, ctx))) or 0
    return {
        "generated_at": iso(now), "window_days": days, "scope": "all projects you can access",
        "totals": {"analyses": {"value": len(cur), "previous": len(prev) if prev else None, "delta_pct": metrics.pct_delta(len(cur), len(prev))},
                   "success_rate": {"value": sr_cur, "completed": cd, "failed": cf, "denominator": cd + cf, "previous": sr_prev, "delta_pts": (round(sr_cur - sr_prev, 1) if sr_cur is not None and sr_prev is not None else None)},
                   "avg_runtime_seconds": {"value": avg_cur, "n": len(cdur), "previous": avg_prev, "delta_pct": metrics.pct_delta(avg_cur, avg_prev)},
                   "sources": {"available": sum(1 for s in srcs if s["status"] in {"AVAILABLE", "STALE"}), "configured": len(srcs), "items": srcs}},
        "series": {"labels": labels, "analyses": per_day, "successful": ok_day},
        "latest_analysis": latest_analysis, "biomarkers": biomarkers,
        "top_genes": {"denominator": n_done_all, "scope": f"Share of {n_done_all} completed analyses with a passing protein-altering variant in the gene.", "items": top_genes},
        "top_candidate": top_candidate, "latest_report": latest_report, "alerts": alerts, "counts": {"pending_review": pending, "failed_runs": cf},
    }
