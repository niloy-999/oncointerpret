from __future__ import annotations

from datetime import datetime, timedelta, UTC

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import audit
from app.core.deps import Ctx, current_user
from app.core.errors import ApiError
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import create_token, hash_password, validate_password_strength, verify_password
from app.db import get_db
from app.models import User, UserRole
from app.schemas import LoginIn, SignupIn
from app.services.views import aware

router = APIRouter(prefix="/auth", tags=["auth"])
_limiter = SlidingWindowLimiter(get_settings().login_rate_per_minute, 60)
_signup_limiter = SlidingWindowLimiter(get_settings().signup_rate_per_hour, 3600)
_DUMMY = hash_password("timing-equalisation-dummy-password")  # computed once; used so unknown users cost the same as real ones
GENERIC = "Invalid email or password"
STATUS_MESSAGES = {
    "PENDING": "Your access request is awaiting administrator approval. You will be able to sign in once it is approved.",
    "REJECTED": "Your access request was not approved. Please contact the administrator.",
    "SUSPENDED": "This account has been suspended. Please contact the administrator.",
}
SIGNUP_OK = {"status": "PENDING", "message": "Request received. An administrator will review it; you can sign in once it is approved."}


def user_json(u: User, roles: list[str], perms: set[str]) -> dict:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "title": u.title, "roles": roles, "permissions": sorted(perms), "is_active": u.is_active, "status": u.status}


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    if not _limiter.allow(ip):
        raise ApiError(429, "RATE_LIMITED", "Too many sign-in attempts; try again in a minute")
    user = db.scalars(select(User).where(User.email == body.email.lower())).first()
    now = datetime.now(UTC)
    locked = bool(user and user.locked_until and aware(user.locked_until) > now)  # type: ignore[operator]
    ok = verify_password(body.password, user.password_hash if user else _DUMMY)
    if not user or not ok or locked or (not user.is_active and user.status == "ACTIVE"):
        if user and not locked:
            user.failed_logins += 1
            if user.failed_logins >= s.max_failed_logins:
                user.locked_until, user.failed_logins = now + timedelta(minutes=s.lockout_minutes), 0
        audit(db, request, None, "auth.login_failed", "user", user.id if user else None, {"locked": locked}, actor_label=body.email if user else "unknown")
        db.commit()
        raise ApiError(401, "INVALID_CREDENTIALS", GENERIC)  # identical response for unknown user / bad password / disabled / locked
    if user.status != "ACTIVE":  # the password was correct, so it is safe to say why access is refused
        audit(db, request, None, "auth.login_blocked", "user", user.id, {"status": user.status}, actor_label=user.email)
        db.commit()
        raise ApiError(403, f"ACCOUNT_{user.status}", STATUS_MESSAGES.get(user.status, "This account is not active."))
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    roles = list(db.scalars(select(UserRole.role_id).where(UserRole.user_id == user.id)))
    ctx = Ctx(user.id, user.email, user.full_name, user.title, roles)
    audit(db, request, ctx, "auth.login", "user", user.id)
    db.commit()
    token = create_token({"sub": str(user.id), "type": "access"}, s.secret_key, s.access_token_minutes * 60)
    return {"access_token": token, "token_type": "bearer", "expires_in": s.access_token_minutes * 60, "user": user_json(user, roles, ctx.permissions)}


@router.post("/signup", status_code=202)
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    if not s.signup_enabled:
        raise ApiError(403, "SIGNUP_DISABLED", "Self-registration is closed. Please contact the administrator.")
    ip = request.client.host if request.client else "unknown"
    if not _signup_limiter.allow(ip):
        raise ApiError(429, "RATE_LIMITED", "Too many sign-up requests from this address; try again later")
    if (msg := validate_password_strength(body.password)) is not None:
        raise ApiError(422, "WEAK_PASSWORD", msg)
    email = body.email.lower()
    pw_hash = hash_password(body.password)  # always computed so that new and existing addresses cost the same
    if db.scalars(select(User).where(User.email == email)).first() is not None:
        audit(db, request, None, "auth.signup_duplicate", "user", None, None, actor_label=email)
        db.commit()
        return SIGNUP_OK  # identical response: the form never reveals which addresses are registered
    u = User(email=email, full_name=body.full_name, password_hash=pw_hash, title="Applicant", organization=body.organization, signup_reason=body.reason, status="PENDING", is_active=False)
    db.add(u)
    db.flush()
    audit(db, request, None, "auth.signup", "user", u.id, {"organization": body.organization or ""}, actor_label=email)
    db.commit()
    return SIGNUP_OK


@router.get("/me")
def me(ctx: Ctx = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    u = db.get(User, ctx.id)
    assert u is not None  # noqa: S101
    return user_json(u, ctx.roles, ctx.permissions)
