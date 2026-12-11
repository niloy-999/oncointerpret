"""Object access with project scoping. Objects outside the caller's projects are reported as 404 (existence not disclosed)."""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.deps import Ctx, accessible_project_ids
from app.core.errors import NotFound
from app.models import AnalysisRun, Case, File, Sample, SampleVariant, Variant


def case_scope(db: Session, ctx: Ctx) -> list:
    ids = accessible_project_ids(db, ctx)
    return [] if ids is None else [Case.project_id.in_(ids)]


def _check(db: Session, ctx: Ctx, case: Case | None, what: str) -> Case:
    ids = accessible_project_ids(db, ctx)
    if case is None or (ids is not None and case.project_id not in ids):
        raise NotFound(what)
    return case


def get_case(db: Session, ctx: Ctx, cid: uuid.UUID) -> Case:
    return _check(db, ctx, db.get(Case, cid), "case")


def get_sample(db: Session, ctx: Ctx, sid: uuid.UUID) -> tuple[Sample, Case]:
    s = db.get(Sample, sid)
    if s is None:
        raise NotFound("sample")
    return s, _check(db, ctx, db.get(Case, s.case_id), "sample")


def get_run(db: Session, ctx: Ctx, rid: uuid.UUID) -> tuple[AnalysisRun, Sample, Case]:
    r = db.get(AnalysisRun, rid)
    if r is None:
        raise NotFound("analysis")
    s, c = get_sample(db, ctx, r.sample_id)
    return r, s, c


def get_file(db: Session, ctx: Ctx, fid: uuid.UUID) -> tuple[File, Sample, Case]:
    f = db.get(File, fid)
    if f is None:
        raise NotFound("file")
    s, c = get_sample(db, ctx, f.sample_id)
    return f, s, c


def get_sv(db: Session, ctx: Ctx, svid: uuid.UUID) -> tuple[SampleVariant, Variant, AnalysisRun, Sample, Case]:
    sv = db.get(SampleVariant, svid)
    if sv is None:
        raise NotFound("variant")
    r, s, c = get_run(db, ctx, sv.analysis_run_id)
    v = db.get(Variant, sv.variant_id)
    assert v is not None  # noqa: S101
    return sv, v, r, s, c
