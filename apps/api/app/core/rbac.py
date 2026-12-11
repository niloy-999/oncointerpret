"""Role -> permission matrix. Pure data + functions (unit-tested). Project membership is enforced separately in queries."""
from __future__ import annotations

ROLES = ("admin", "analyst", "reviewer", "viewer")
_READ = {"project:read", "case:read", "analysis:read", "variant:read", "evidence:read", "report:read", "review:read"}
PERMISSIONS: dict[str, set[str]] = {
    "admin": {"*"},  # includes admin:users, admin:jobs, audit:read, project:write
    "analyst": _READ | {"note:write", "case:write", "file:upload", "analysis:run", "report:generate", "export:download", "biomarker:import"},
    "reviewer": _READ | {"note:write", "review:write", "report:generate", "export:download"},
    "viewer": set(_READ),
}


def permissions_for(roles: list[str]) -> set[str]:
    out: set[str] = set()
    for r in roles:
        out |= PERMISSIONS.get(r, set())
    return out


def has_permission(roles: list[str], perm: str) -> bool:
    p = permissions_for(roles)
    return "*" in p or perm in p
