"""
Audit Logger
=============
Thin helper for writing immutable audit events. The application never
issues UPDATE/DELETE against AuditEvent rows through this module or
anywhere else — every state change is a new row.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import AuditEvent

MODEL_VERSION = "logreg-v1"
FEATURE_VERSION = "features-v1"
POLICY_VERSION = "policy-v1"


def log_event(db: Session, event_type: str, entity_id: str = None, dataset_id: str = None,
              actor: str = "system", decision: str = None, reason: str = None,
              previous_state: dict = None, new_state: dict = None,
              model_version: str = None, feature_version: str = None, policy_version: str = None) -> AuditEvent:
    event = AuditEvent(
        actor=actor,
        event_type=event_type,
        entity_id=entity_id,
        dataset_id=dataset_id,
        model_version=model_version,
        feature_version=feature_version,
        policy_version=policy_version,
        decision=decision,
        reason=reason,
        previous_state=previous_state,
        new_state=new_state,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event
