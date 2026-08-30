"""
Event/Webhook Ingestion (Failure Handling Demonstration)
===========================================================
Demonstrates graceful, idempotent handling of duplicate events: the same
idempotency_key arriving twice must be processed exactly once, with the
second delivery safely ignored and logged as a duplicate rather than
silently reprocessed or erroring.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import ProcessedEvent
from app.core.audit import log_event

router = APIRouter(prefix="/api/events", tags=["events"])


class InboundEvent(BaseModel):
    idempotency_key: str
    event_type: str
    payload: dict = {}


@router.post("/ingest")
def ingest_event(event: InboundEvent, db: Session = Depends(get_db)):
    existing = db.query(ProcessedEvent).filter(
        ProcessedEvent.idempotency_key == event.idempotency_key
    ).first()

    if existing:
        log_event(db, "OUTCOME_RECORDED", entity_id=event.idempotency_key,
                  decision="DUPLICATE_IGNORED",
                  reason=f"Event with idempotency_key '{event.idempotency_key}' was already processed "
                         f"at {existing.processed_at.isoformat()}; second delivery safely ignored, "
                         f"no duplicate case or action created.")
        return {
            "status": "duplicate_ignored",
            "message": "This event was already processed. No action was taken.",
            "original_processed_at": existing.processed_at.isoformat(),
        }

    # first delivery: actually process (here, just record it)
    processed = ProcessedEvent(
        idempotency_key=event.idempotency_key, event_type=event.event_type,
        result={"status": "processed", "payload_keys": list(event.payload.keys())},
    )
    db.add(processed)
    db.commit()

    log_event(db, "OUTCOME_RECORDED", entity_id=event.idempotency_key,
              decision="PROCESSED", reason=f"Event '{event.event_type}' processed for the first time.")

    return {"status": "processed", "message": "Event processed successfully."}
