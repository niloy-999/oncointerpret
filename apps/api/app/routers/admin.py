from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.errors import ApiError, NotFound
from app.core.security import hash_password, validate_password_strength
from app.db import get_db
from app.models import AnalysisRun, AuditEvent, Case, PipelineProfile, ReferenceDataset, Role, Sample, User, UserRole
from app.routers.common import Pg, pg
from app.schemas import UserCreateIn, UserPatchIn
from app.services import views

router = APIRouter(tags=["admin"])


def _user(u: User, roles: list[str]) -> dict:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "roles": roles, "is_active": u.is_active, "last_login_at": views.iso(u.last_login_at)}


@router.get("/admin/users")
def users(ctx: Ctx = Depends(require("admin:users")), db: Session = Depends(get_db)) -> dict:
    rmap: dict[uuid.UUID, list[str]] = {}
    for uid, rid in db.execute(select(UserRole.user_id, UserRole.role_id)):
        rmap.setdefault(uid, []).append(rid)
    items = [_user(u, rmap.get(u.id, [])) for u in db.scalars(select(User).order_by(User.full_name))]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.post("/admin/users", status_code=201)
def create_user(body: UserCreateIn, request: Request, ctx: Ctx = Depends(require("admin:users")), db: Session = Depends(get_db)) -> dict:
    if (msg := validate_password_strength(body.password)) is not None:
        raise ApiError(422, "WEAK_PASSWORD", msg)
    u = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password), title=body.role.capitalize())
    db.add(u)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise ApiError(409, "CONFLICT", "A user with this email already exists") from e
    db.add(UserRole(user_id=u.id, role_id=body.role))
    audit(db, request, ctx, "user.create", "user", u.id, {"role": body.role})
    db.commit()
    return _user(u, [body.role])


@router.patch("/admin/users/{user_id}")
def patch_user(user_id: uuid.UUID, body: UserPatchIn, request: Request, ctx: Ctx = Depends(require("admin:users")), db: Session = Depends(get_db)) -> dict:
    u = db.get(User, user_id)
    if u is None:
        raise NotFound("user")
    if user_id == ctx.id and (body.is_active is False or (body.role and body.role != "admin")):
        raise ApiError(409, "SELF_LOCKOUT", "You cannot disable or demote your own account")
    if body.is_active is not None:
        u.is_active = body.is_active
    if body.role:
        if db.get(Role, body.role) is None:
            raise ApiError(422, "UNKNOWN_ROLE", "Unknown role")
        db.execute(delete(UserRole).where(UserRole.user_id == u.id))
        db.add(UserRole(user_id=u.id, role_id=body.role))
    audit(db, request, ctx, "user.update", "user", u.id, body.model_dump(exclude_none=True))
    db.commit()
    return _user(u, list(db.scalars(select(UserRole.role_id).where(UserRole.user_id == u.id))))


@router.get("/admin/jobs")
def jobs(ctx: Ctx = Depends(require("admin:jobs")), db: Session = Depends(get_db)) -> dict:
    rows = db.execute(select(AnalysisRun, Case.case_code).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id).order_by(AnalysisRun.created_at.desc()).limit(200)).all()
    items = [{"id": str(r.id), "case_code": cc, "status": r.status, "stage": r.current_stage, "created_at": views.iso(r.created_at), "finished_at": views.iso(r.finished_at), "attempts": r.attempts, "error_code": r.error_code} for r, cc in rows]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.get("/admin/audit")
def audit_log(p: Pg = Depends(pg), ctx: Ctx = Depends(require("audit:read")), db: Session = Depends(get_db)) -> dict:
    total = db.scalar(select(func.count()).select_from(AuditEvent)) or 0
    rows = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).offset(p.offset).limit(p.size)).all()
    items = [{"id": str(a.id), "at": views.iso(a.at), "actor": a.actor_label, "action": a.action, "entity": f"{a.entity_type}:{a.entity_id}" if a.entity_type else "", "detail": ", ".join(f"{k}={v}" for k, v in (a.detail or {}).items())[:200]} for a in rows]
    return views.page(items, total, p.page, p.size)


@router.get("/pipeline-profiles")
def profiles(ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    items = [{"id": str(p.id), "name": p.name, "version": p.version, "is_active": p.is_active, "config": p.config} for p in db.scalars(select(PipelineProfile).order_by(PipelineProfile.name))]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.get("/reference-datasets")
def reference_datasets(ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    """Server-side paths (`config`) are never exposed."""
    items = [{"id": str(d.id), "name": d.name, "kind": d.kind, "assembly": d.assembly, "version": d.version, "status": d.status, "synthetic": d.synthetic, "license": d.license} for d in db.scalars(select(ReferenceDataset).order_by(ReferenceDataset.kind, ReferenceDataset.name))]
    return views.page(items, len(items), 1, max(25, len(items)))
