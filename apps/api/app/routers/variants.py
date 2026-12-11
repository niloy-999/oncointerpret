from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.errors import ApiError
from app.db import get_db
from app.models import AnalysisRun, Case, ReviewDecision, ReviewNote, Sample, SampleVariant, User, Variant, VariantAnnotation, VariantEvidence
from app.routers.common import Pg, like, pg
from app.schemas import NoteIn, ReviewIn
from app.services import views
from app.services.access import case_scope, get_run, get_sv

router = APIRouter(tags=["variants"])
SORT = {"points": SampleVariant.points, "gene_symbol": SampleVariant.gene_symbol, "vaf": SampleVariant.vaf, "depth": SampleVariant.depth, "gnomad_af": SampleVariant.gnomad_af,
        "evidence_count": SampleVariant.evidence_count, "consequence": SampleVariant.consequence}


def query_variants(db: Session, ctx: Ctx, p: Pg, *, analysis_id: str = "", q: str = "", candidate_level: str = "", consequence: str = "", review_status: str = "", filter_status: str = "",
                   sort: str = "points", order: str = "desc") -> dict:
    base = select(SampleVariant, Variant, AnalysisRun, Sample, Case).join(Variant, SampleVariant.variant_id == Variant.id).join(AnalysisRun, SampleVariant.analysis_run_id == AnalysisRun.id).join(
        Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id)
    for c in case_scope(db, ctx):
        base = base.where(c)
    if analysis_id:
        try:
            base = base.where(SampleVariant.analysis_run_id == uuid.UUID(analysis_id))
        except ValueError as e:
            raise ApiError(422, "VALIDATION_ERROR", "analysis_id must be a UUID") from e
    if q:
        pat = like(q)
        base = base.where(SampleVariant.gene_symbol.ilike(pat, escape="\\") | SampleVariant.hgvs_c.ilike(pat, escape="\\") | SampleVariant.hgvs_p.ilike(pat, escape="\\") | Case.case_code.ilike(pat, escape="\\") | Variant.variant_key.ilike(pat, escape="\\"))
    if candidate_level:
        base = base.where(SampleVariant.candidate_level == candidate_level)
    if consequence:
        base = base.where(SampleVariant.consequence.contains(consequence))
    if review_status:
        base = base.where(SampleVariant.review_status == review_status)
    if filter_status:
        base = base.where(SampleVariant.filter_status == filter_status)
    total = db.scalar(select(func.count()).select_from(base.with_only_columns(SampleVariant.id).subquery())) or 0
    col = SORT.get(sort, SampleVariant.points)
    ordered = base.order_by(col.desc().nulls_last() if order == "desc" else col.asc().nulls_last(), Variant.chrom, Variant.pos).offset(p.offset).limit(p.size)
    return views.page([views.variant_row(sv, v, r, s, c) for sv, v, r, s, c in db.execute(ordered).all()], total, p.page, p.size)


@router.get("/variants")
def list_variants(analysis_id: str = "", q: str = "", candidate_level: str = "", consequence: str = "", review_status: str = "", filter_status: str = "", sort: str = "points", order: str = "desc",
                  p: Pg = Depends(pg), ctx: Ctx = Depends(require("variant:read")), db: Session = Depends(get_db)) -> dict:
    return query_variants(db, ctx, p, analysis_id=analysis_id, q=q, candidate_level=candidate_level, consequence=consequence, review_status=review_status, filter_status=filter_status, sort=sort, order=order)


@router.get("/analyses/{run_id}/variants")
def run_variants(run_id: uuid.UUID, q: str = "", candidate_level: str = "", consequence: str = "", review_status: str = "", filter_status: str = "", sort: str = "points", order: str = "desc",
                 p: Pg = Depends(pg), ctx: Ctx = Depends(require("variant:read")), db: Session = Depends(get_db)) -> dict:
    get_run(db, ctx, run_id)  # access check
    return query_variants(db, ctx, p, analysis_id=str(run_id), q=q, candidate_level=candidate_level, consequence=consequence, review_status=review_status, filter_status=filter_status, sort=sort, order=order)


def _reviews(db: Session, svid: uuid.UUID) -> list[dict]:
    rows = db.execute(select(ReviewDecision, User.full_name).join(User, ReviewDecision.reviewed_by == User.id).where(ReviewDecision.sample_variant_id == svid).order_by(ReviewDecision.reviewed_at.desc())).all()
    return [{"id": str(d.id), "review_status": d.review_status, "classification": d.classification, "tier": d.tier, "rationale": d.rationale, "reviewed_by": name, "reviewed_at": views.iso(d.reviewed_at)} for d, name in rows]


def _notes(db: Session, svid: uuid.UUID) -> list[dict]:
    rows = db.execute(select(ReviewNote, User.full_name).join(User, ReviewNote.created_by == User.id).where(ReviewNote.sample_variant_id == svid).order_by(ReviewNote.created_at.desc())).all()
    return [{"id": str(n.id), "note": n.note, "created_by": name, "created_at": views.iso(n.created_at)} for n, name in rows]


@router.get("/variants/{sv_id}")
def variant_detail(sv_id: uuid.UUID, ctx: Ctx = Depends(require("variant:read")), db: Session = Depends(get_db)) -> dict:
    sv, v, run, sample, case = get_sv(db, ctx, sv_id)
    row = views.variant_row(sv, v, run, sample, case)
    anns = db.scalars(select(VariantAnnotation).where(VariantAnnotation.sample_variant_id == sv.id)).all()
    anns = sorted(anns, key=lambda a: (not a.canonical, a.transcript_id or ""))
    ev = db.scalars(select(VariantEvidence).where(VariantEvidence.sample_variant_id == sv.id).order_by(VariantEvidence.source, VariantEvidence.source_record_id)).all()
    a = sv.assessment
    row.update(
        assembly=v.assembly, original=sv.original, normalization_changed=sv.normalization_changed, ref_depth=sv.ref_depth, alt_depth=sv.alt_depth, qual=sv.qual, genotype=sv.genotype, qc_notes=sv.qc_notes or [], normal=sv.normal,
        annotations=[x.payload for x in anns],
        evidence=[{"source": e.source, "source_record_id": e.source_record_id, "source_url": e.source_url, "evidence_category": e.evidence_category, "evidence_type": e.evidence_type, "disease_context": e.disease_context,
                   "therapy": e.therapy, "evidence_level": e.evidence_level, "assertion": e.assertion, "direction": e.direction, "significance": e.significance, "statement": e.statement,
                   "review_status": e.review_status_src, "review_stars": e.review_stars, "retrieved_at": e.retrieved_at, "source_release": e.source_release, "parser_version": e.parser_version, "payload": e.payload} for e in ev],
        assessment={k: a.get(k) for k in ("reasons", "rule_set_version", "tier_hint_basis", "notice", "evidence_state", "population_class")}, cohort=sv.cohort, reviews=_reviews(db, sv.id), notes=_notes(db, sv.id))
    return row


@router.post("/variants/{sv_id}/reviews", status_code=201)
def add_review(sv_id: uuid.UUID, body: ReviewIn, request: Request, ctx: Ctx = Depends(require("review:write")), db: Session = Depends(get_db)) -> dict:
    sv, _v, _run, _s, _c = get_sv(db, ctx, sv_id)
    before = sv.review_status
    d = ReviewDecision(sample_variant_id=sv.id, review_status=body.review_status, classification=body.classification, tier=body.tier, rationale=body.rationale, reviewed_by=ctx.id)
    db.add(d)
    sv.review_status = body.review_status
    audit(db, request, ctx, "review.create", "sample_variant", sv.id, {"from": before, "to": body.review_status, "tier": body.tier, "classification": body.classification})  # rationale text stays out of the audit log
    db.commit()
    return {"id": str(d.id), "review_status": sv.review_status}


@router.post("/variants/{sv_id}/notes", status_code=201)
def add_note(sv_id: uuid.UUID, body: NoteIn, request: Request, ctx: Ctx = Depends(require("note:write")), db: Session = Depends(get_db)) -> dict:
    """Free-text notes are append-only and separate from formal review decisions. Do not enter direct patient identifiers."""
    sv, _v, _run, _s, _c = get_sv(db, ctx, sv_id)
    n = ReviewNote(sample_variant_id=sv.id, note=body.note, created_by=ctx.id)
    db.add(n)
    db.flush()
    audit(db, request, ctx, "note.create", "sample_variant", sv.id, {"length": len(body.note)})  # note text stays out of the audit log
    db.commit()
    return {"id": str(n.id), "note": n.note, "created_by": ctx.full_name, "created_at": views.iso(n.created_at)}
