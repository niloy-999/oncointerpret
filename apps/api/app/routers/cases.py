from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import Ctx, accessible_project_ids, require
from app.core.errors import ApiError, NotFound
from app.db import get_db
from app.models import AnalysisRun, Case, PipelineProfile, Project, ProjectMember, Sample
from app.routers.common import Pg, like, pg
from app.schemas import CaseIn, CasePatchIn, ProjectIn, ProjectPatchIn, SampleIn, SamplePatchIn
from app.services import views
from app.services.access import case_scope, get_case, get_sample

router = APIRouter(tags=["cases"])


def _project_row(p: Project, n_cases: int, role: str) -> dict:
    return {"id": str(p.id), "name": p.name, "description": p.description, "created_at": views.iso(p.created_at), "n_cases": n_cases, "role": role}


@router.get("/projects")
def list_projects(ctx: Ctx = Depends(require("project:read")), db: Session = Depends(get_db)) -> dict:
    ids = accessible_project_ids(db, ctx)
    q = select(Project).order_by(Project.name)
    if ids is not None:
        q = q.where(Project.id.in_(ids))
    rows = db.scalars(q).all()
    counts = dict(db.execute(select(Case.project_id, func.count()).group_by(Case.project_id)).all())
    roles = {m.project_id: m.role for m in db.scalars(select(ProjectMember).where(ProjectMember.user_id == ctx.id))}
    items = [_project_row(p, counts.get(p.id, 0), "admin" if ctx.is_admin else roles.get(p.id, "member")) for p in rows]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, request: Request, ctx: Ctx = Depends(require("project:write")), db: Session = Depends(get_db)) -> dict:
    p = Project(name=body.name, description=body.description, created_by=ctx.id)
    db.add(p)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "CONFLICT", "A project with this name already exists") from e
    db.add(ProjectMember(project_id=p.id, user_id=ctx.id, role="owner"))
    audit(db, request, ctx, "project.create", "project", p.id)
    db.commit()
    return _project_row(p, 0, "owner")


@router.get("/cases")
def list_cases(q: str = "", sort: str = "created_at", order: str = "desc", p: Pg = Depends(pg), ctx: Ctx = Depends(require("case:read")), db: Session = Depends(get_db)) -> dict:
    n_samples = select(func.count()).where(Sample.case_id == Case.id).correlate(Case).scalar_subquery()
    n_runs = select(func.count()).select_from(AnalysisRun).join(Sample, AnalysisRun.sample_id == Sample.id).where(Sample.case_id == Case.id).correlate(Case).scalar_subquery()
    base = select(Case, Project.name, n_samples, n_runs).join(Project, Case.project_id == Project.id)
    for c in case_scope(db, ctx):
        base = base.where(c)
    if q:
        base = base.where(Case.case_code.ilike(like(q), escape="\\") | Case.tumor_type.ilike(like(q), escape="\\"))
    total = db.scalar(select(func.count()).select_from(base.with_only_columns(Case.id).subquery())) or 0
    col = {"created_at": Case.created_at, "case_code": Case.case_code}.get(sort, Case.created_at)
    base = base.order_by(col.desc() if order == "desc" else col.asc()).offset(p.offset).limit(p.size)
    items = [views.case_row(c, pname, ns, nr) for c, pname, ns, nr in db.execute(base).all()]
    return views.page(items, total, p.page, p.size)


@router.post("/cases", status_code=201)
def create_case(body: CaseIn, request: Request, ctx: Ctx = Depends(require("case:write")), db: Session = Depends(get_db)) -> dict:
    ids = accessible_project_ids(db, ctx)
    proj = db.get(Project, body.project_id)
    if proj is None or (ids is not None and proj.id not in ids):
        raise NotFound("project")
    c = Case(project_id=proj.id, case_code=body.case_code, tumor_type=body.tumor_type, disease_ontology_id=body.disease_ontology_id, created_by=ctx.id)
    db.add(c)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "CONFLICT", "A case with this code already exists in the project") from e
    audit(db, request, ctx, "case.create", "case", c.id)
    db.commit()
    return views.case_row(c, proj.name, 0, 0)


@router.get("/cases/{case_id}")
def get_case_detail(case_id: uuid.UUID, ctx: Ctx = Depends(require("case:read")), db: Session = Depends(get_db)) -> dict:
    c = get_case(db, ctx, case_id)
    proj = db.get(Project, c.project_id)
    samples = db.scalars(select(Sample).where(Sample.case_id == c.id).order_by(Sample.created_at)).all()
    runs = db.execute(select(AnalysisRun, Sample, PipelineProfile).join(Sample, AnalysisRun.sample_id == Sample.id).join(PipelineProfile, AnalysisRun.profile_id == PipelineProfile.id).where(
        Sample.case_id == c.id).order_by(AnalysisRun.created_at.desc())).all()
    row = views.case_row(c, proj.name if proj else "", len(samples), len(runs))
    row["samples"] = [views.sample_row(s) for s in samples]
    row["analyses"] = [views.analysis_row(r, s, c, p) for r, s, p in runs]
    return row


@router.post("/cases/{case_id}/samples", status_code=201)
def add_sample(case_id: uuid.UUID, body: SampleIn, request: Request, ctx: Ctx = Depends(require("case:write")), db: Session = Depends(get_db)) -> dict:
    c = get_case(db, ctx, case_id)
    s = Sample(case_id=c.id, **body.model_dump())
    db.add(s)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "CONFLICT", "A sample with this code already exists in the case") from e
    audit(db, request, ctx, "sample.create", "sample", s.id)
    db.commit()
    return views.sample_row(s)


@router.patch("/projects/{project_id}")
def update_project(project_id: uuid.UUID, body: ProjectPatchIn, request: Request, ctx: Ctx = Depends(require("project:write")), db: Session = Depends(get_db)) -> dict:
    p = db.get(Project, project_id)
    if p is None:
        raise NotFound("project")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "CONFLICT", "A project with this name already exists") from e
    audit(db, request, ctx, "project.update", "project", p.id, body.model_dump(exclude_unset=True, exclude={"description"}))
    db.commit()
    return _project_row(p, db.scalar(select(func.count()).select_from(Case).where(Case.project_id == p.id)) or 0, "admin")


@router.patch("/cases/{case_id}")
def update_case(case_id: uuid.UUID, body: CasePatchIn, request: Request, ctx: Ctx = Depends(require("case:write")), db: Session = Depends(get_db)) -> dict:
    c = get_case(db, ctx, case_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    audit(db, request, ctx, "case.update", "case", c.id, {"fields": sorted(body.model_dump(exclude_unset=True))})
    db.commit()
    proj = db.get(Project, c.project_id)
    return views.case_row(c, proj.name if proj else "", db.scalar(select(func.count()).select_from(Sample).where(Sample.case_id == c.id)) or 0, 0)


@router.patch("/samples/{sample_id}")
def update_sample(sample_id: uuid.UUID, body: SamplePatchIn, request: Request, ctx: Ctx = Depends(require("case:write")), db: Session = Depends(get_db)) -> dict:
    s, _case = get_sample(db, ctx, sample_id)
    changes = body.model_dump(exclude_unset=True)
    has_runs = (db.scalar(select(func.count()).select_from(AnalysisRun).where(AnalysisRun.sample_id == s.id)) or 0) > 0
    if has_runs and "reference_build" in changes and changes["reference_build"] != s.reference_build:
        raise ApiError(409, "BUILD_LOCKED", "The reference build cannot change after analyses exist; create a new sample instead (builds are never mixed)")
    for k, v in changes.items():
        setattr(s, k, v)
    audit(db, request, ctx, "sample.update", "sample", s.id, {"fields": sorted(changes), "has_runs": has_runs})
    db.commit()
    return views.sample_row(s)
