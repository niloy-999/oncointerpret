from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditEvent


def audit(db: Session, request: Request | None, actor: Any | None, action: str, entity_type: str | None = None, entity_id: object | None = None,
          detail: dict[str, Any] | None = None, actor_label: str | None = None) -> None:
    """Append an audit row in the caller's transaction. `detail` must never contain genomic content, filenames or free-text PHI."""
    db.add(AuditEvent(
        actor_id=getattr(actor, "id", None), actor_label=actor_label or getattr(actor, "email", "system"), action=action, entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None, detail=detail, ip=(request.client.host if request and request.client else None),
        request_id=getattr(request.state, "request_id", None) if request else None))
