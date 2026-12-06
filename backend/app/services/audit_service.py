import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    *,
    action: str,
    outcome: str,
    request: Request | None = None,
    school_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit entry to the current transaction. The caller commits."""
    db.add(
        AuditLog(
            school_id=school_id,
            actor_user_id=actor_user_id,
            action=action,
            outcome=outcome,
            entity_type=entity_type,
            entity_id=entity_id,
            ip_address=request.client.host if request and request.client else None,
            request_id=getattr(request.state, "request_id", None) if request else None,
            details=details,
        )
    )
