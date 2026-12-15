from __future__ import annotations

import uuid
from datetime import datetime, timedelta, UTC
from typing import Literal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.errors import ApiError, NotFound
from app.core.security import hash_password, validate_password_strength
from app.db import get_db
from app.models import USER_STATUSES, AnalysisRun, AuditEvent, Case, PipelineProfile, Project, ProjectMember, ReferenceDataset, Role, Sample, User, UserRole
from app.routers.common import Pg, like, pg
from app.schemas import DecisionIn, UserCreateIn, UserPatchIn
from app.services import views

router = APIRouter(tags=["admin"])


def _user(u: User, roles: list[str], n_cases: int = 0, n_runs: int = 0, last_activity: datetime | None = None) -> dict:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "organization": u.organization, "signup_reason": u.signup_reason, "roles": roles, "status": u.status,
            "is_active": u.is_active, "created_at": views.iso(u.created_at), "approved_at": views.iso(u.approved_at), "last_login_at": views.iso(u.last_login_at),
            "last_activity_at": views.iso(last_activity), "n_cases": n_cases, "n_runs": n_runs}


@router.get("/admin/users")
def users(status: str = "", q: str = "", ctx: Ctx = Depends(require("admin:users")), db: Session = Depends(get_db)) -> dict:
    rmap: dict[uuid.UUID, list[str]] = {}
    for uid, rid in db.execute(select(UserRole.user_id, UserRole.role_id)):
        rmap.setdefault(uid, []).append(rid)
    cases = dict(db.execute(select(Case.created_by, func.count()).group_by(Case.created_by)).all())
    runs = dict(db.execute(select(AnalysisRun.created_by, func.count()).group_by(AnalysisRun.created_by)).all())
    last = dict(db.execute(select(AuditEvent.actor_id, func.max(AuditEvent.at)).where(AuditEvent.actor_id.is_not(None)).group_by(AuditEvent.actor_id)).all())
    counts = dict(db.execute(select(User.status, func.count()).group_by(User.status)).all())
    query = select(User).order_by(User.created_at.desc())
    if status:
        query = query.where(User.status == status.upper())
    if q:
        query = query.where(User.email.ilike(like(q), escape="\\") | User.full_name.ilike(like(q), escape="\\") | User.organization.ilike(like(q), escape="\\"))
    items = [_user(u, rmap.get(u.id, []), cases.get(u.id, 0), runs.get(u.id, 0), last.get(u.id)) for u in db.scalars(query)]
    out = views.page(items, len(items), 1, max(25, len(items)))
    out["counts"] = {k: counts.get(k, 0) for k in USER_STATUSES}
    return out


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
        if not body.is_active and u.status == "ACTIVE":
            u.status = "SUSPENDED"
        elif body.is_active and u.status in ("SUSPENDED", "REJECTED"):
            u.status = "ACTIVE"
    if body.role:
        if db.get(Role, body.role) is None:
            raise ApiError(422, "UNKNOWN_ROLE", "Unknown role")
        db.execute(delete(UserRole).where(UserRole.user_id == u.id))
        db.add(UserRole(user_id=u.id, role_id=body.role))
    audit(db, request, ctx, "user.update", "user", u.id, body.model_dump(exclude_none=True))
    db.commit()
    return _user(u, list(db.scalars(select(UserRole.role_id).where(UserRole.user_id == u.id))))


def _ensure_workspace(db: Session, u: User) -> None:
    """Every approved account gets its own private project; project membership is what isolates users' data from each other."""
    if db.scalars(select(Project.id).join(ProjectMember, ProjectMember.project_id == Project.id).where(ProjectMember.user_id == u.id, Project.created_by == u.id)).first() is not None:
        return
    p = Project(name=f"{u.full_name} · workspace {str(u.id)[:6]}"[:200], description=f"Private workspace of {u.email}", created_by=u.id)
    db.add(p)
    db.flush()
    db.add(ProjectMember(project_id=p.id, user_id=u.id, role="owner"))


@router.post("/admin/users/{user_id}/{action}")
def user_action(user_id: uuid.UUID, action: Literal["approve", "reject", "suspend", "reactivate"], request: Request, body: DecisionIn | None = None,
                ctx: Ctx = Depends(require("admin:users")), db: Session = Depends(get_db)) -> dict:
    u = db.get(User, user_id)
    if u is None:
        raise NotFound("user")
    if user_id == ctx.id:
        raise ApiError(409, "SELF_LOCKOUT", "You cannot change the status of your own account")
    allowed = {"approve": ("PENDING", "REJECTED"), "reject": ("PENDING",), "suspend": ("ACTIVE",), "reactivate": ("SUSPENDED", "REJECTED")}
    if u.status not in allowed[action]:
        raise ApiError(409, "INVALID_TRANSITION", f"A {u.status.lower()} account cannot be {action}d")
    roles = list(db.scalars(select(UserRole.role_id).where(UserRole.user_id == u.id)))
    if action in ("approve", "reactivate"):
        role = (body.role if body else None) or (roles[0] if roles else "analyst")
        if db.get(Role, role) is None:
            raise ApiError(422, "UNKNOWN_ROLE", "Unknown role")
        db.execute(delete(UserRole).where(UserRole.user_id == u.id))
        db.add(UserRole(user_id=u.id, role_id=role))
        u.status, u.is_active, u.approved_at, u.approved_by, u.title = "ACTIVE", True, datetime.now(UTC), ctx.id, role.capitalize()
        _ensure_workspace(db, u)
        roles = [role]
    else:
        u.status, u.is_active = ("REJECTED" if action == "reject" else "SUSPENDED"), False
    audit(db, request, ctx, f"user.{action}", "user", u.id, {"email": u.email, "role": roles[0] if roles else ""})
    db.commit()
    return _user(u, roles)


@router.get("/admin/overview")
def overview(ctx: Ctx = Depends(require("admin:users")), db: Session = Depends(get_db)) -> dict:
    now = datetime.now(UTC)
    since = lambda h: now - timedelta(hours=h)  # noqa: E731
    users_by = dict(db.execute(select(User.status, func.count()).group_by(User.status)).all())
    runs_by = dict(db.execute(select(AnalysisRun.status, func.count()).where(AnalysisRun.created_at >= since(24 * 7)).group_by(AnalysisRun.status)).all())

    def n(action: str, hours: int) -> int:
        return db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == action, AuditEvent.at >= since(hours))) or 0

    active_now = db.scalar(select(func.count(func.distinct(AuditEvent.actor_id))).where(AuditEvent.actor_id.is_not(None), AuditEvent.at >= since(24))) or 0
    recent = db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(10)).all()
    return {"users": {k: users_by.get(k, 0) for k in USER_STATUSES}, "runs_7d": {k: runs_by.get(k, 0) for k in ("QUEUED", "RUNNING", "COMPLETED", "FAILED")},
            "logins_24h": n("auth.login", 24), "failed_logins_24h": n("auth.login_failed", 24), "uploads_7d": n("file.upload", 24 * 7), "signups_7d": n("auth.signup", 24 * 7), "active_users_24h": active_now,
            "recent": [_event(a) for a in recent]}


@router.get("/admin/jobs")
def jobs(ctx: Ctx = Depends(require("admin:jobs")), db: Session = Depends(get_db)) -> dict:
    rows = db.execute(select(AnalysisRun, Case.case_code).join(Sample, AnalysisRun.sample_id == Sample.id).join(Case, Sample.case_id == Case.id).order_by(AnalysisRun.created_at.desc()).limit(200)).all()
    items = [{"id": str(r.id), "case_code": cc, "status": r.status, "stage": r.current_stage, "created_at": views.iso(r.created_at), "finished_at": views.iso(r.finished_at), "attempts": r.attempts, "error_code": r.error_code} for r, cc in rows]
    return views.page(items, len(items), 1, max(25, len(items)))


def _event(a: AuditEvent) -> dict:
    return {"id": str(a.id), "at": views.iso(a.at), "actor": a.actor_label, "action": a.action, "entity": f"{a.entity_type}:{a.entity_id}" if a.entity_type else "", "ip": a.ip,
            "detail": ", ".join(f"{k}={v}" for k, v in (a.detail or {}).items())[:200]}


@router.get("/admin/audit")
def audit_log(actor: str = "", action: str = "", p: Pg = Depends(pg), ctx: Ctx = Depends(require("audit:read")), db: Session = Depends(get_db)) -> dict:
    base = select(AuditEvent)
    if actor:
        base = base.where(AuditEvent.actor_label.ilike(like(actor), escape="\\"))
    if action:
        base = base.where(AuditEvent.action.ilike(like(action), escape="\\"))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(AuditEvent.id.desc()).offset(p.offset).limit(p.size)).all()
    return views.page([_event(a) for a in rows], total, p.page, p.size)


@router.get("/pipeline-profiles")
def profiles(ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    items = [{"id": str(p.id), "name": p.name, "version": p.version, "is_active": p.is_active, "config": p.config} for p in db.scalars(select(PipelineProfile).order_by(PipelineProfile.name))]
    return views.page(items, len(items), 1, max(25, len(items)))


@router.get("/reference-datasets")
def reference_datasets(ctx: Ctx = Depends(require("analysis:read")), db: Session = Depends(get_db)) -> dict:
    """Server-side paths (`config`) are never exposed."""
    items = [{"id": str(d.id), "name": d.name, "kind": d.kind, "assembly": d.assembly, "version": d.version, "status": d.status, "synthetic": d.synthetic, "license": d.license} for d in db.scalars(select(ReferenceDataset).order_by(ReferenceDataset.kind, ReferenceDataset.name))]
    return views.page(items, len(items), 1, max(25, len(items)))
