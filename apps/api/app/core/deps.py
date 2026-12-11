from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import rbac
from app.core.errors import ApiError, Forbidden
from app.core.security import TokenError, decode_token
from app.db import get_db
from app.models import ProjectMember, User, UserRole

bearer = HTTPBearer(auto_error=False)


@dataclass
class Ctx:
    id: uuid.UUID
    email: str
    full_name: str
    title: str | None
    roles: list[str]

    @property
    def permissions(self) -> set[str]:
        return rbac.permissions_for(self.roles)

    @property
    def is_admin(self) -> bool:
        return "admin" in self.roles

    def can(self, perm: str) -> bool:
        return rbac.has_permission(self.roles, perm)


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> Ctx:
    if creds is None:
        raise ApiError(401, "UNAUTHENTICATED", "Authentication required")
    try:
        claims = decode_token(creds.credentials, get_settings().secret_key)
        uid = uuid.UUID(claims["sub"])
    except (TokenError, KeyError, ValueError) as e:
        raise ApiError(401, "INVALID_TOKEN", "Invalid or expired token") from e
    user = db.get(User, uid)
    if user is None or not user.is_active:
        raise ApiError(401, "INVALID_TOKEN", "Invalid or expired token")
    roles = list(db.scalars(select(UserRole.role_id).where(UserRole.user_id == uid)))
    ctx = Ctx(user.id, user.email, user.full_name, user.title, roles)
    request.state.actor = ctx
    return ctx


def require(perm: str):  # type: ignore[no-untyped-def]
    def dep(ctx: Ctx = Depends(current_user)) -> Ctx:
        if not ctx.can(perm):
            raise Forbidden()
        return ctx
    return dep


def accessible_project_ids(db: Session, ctx: Ctx) -> list[uuid.UUID] | None:
    """None = unrestricted (admin). Otherwise the projects the user is a member of."""
    if ctx.is_admin:
        return None
    return list(db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == ctx.id)))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
