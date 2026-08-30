from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import ReviewCase
from app.core.audit import log_event
from app.api.schemas import ReviewActionRequest

router = APIRouter(prefix="/api/review", tags=["review"])


def _case_to_dict(c: ReviewCase) -> dict:
    return {
        "id": c.id, "dataset_id": c.dataset_id, "transaction_id": c.transaction_id,
        "risk_score": c.risk_score, "amount": c.amount, "risk_reason": c.risk_reason,
        "cluster_id": c.cluster_id, "recommended_action": c.recommended_action, "status": c.status,
        "assigned_analyst": c.assigned_analyst, "created_at": c.created_at.isoformat(),
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "resolution_reason": c.resolution_reason,
    }


@router.get("/cases")
def list_cases(dataset_id: str = Query(...), status: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(ReviewCase).filter(ReviewCase.dataset_id == dataset_id)
    if status:
        q = q.filter(ReviewCase.status == status)
    cases = q.order_by(ReviewCase.risk_score.desc()).all()
    return {"items": [_case_to_dict(c) for c in cases]}


def _get_case_or_404(case_id: str, db: Session) -> ReviewCase:
    case = db.query(ReviewCase).filter(ReviewCase.id == case_id).first()
    if not case:
        raise HTTPException(404, "Review case not found")
    return case


@router.post("/cases/{case_id}/approve")
def approve_case(case_id: str, req: ReviewActionRequest, db: Session = Depends(get_db)):
    case = _get_case_or_404(case_id, db)
    prev = _case_to_dict(case)
    case.status = "approved"
    case.assigned_analyst = req.analyst
    case.resolved_at = datetime.now(timezone.utc)
    case.resolution_reason = req.reason
    db.commit()
    log_event(db, "ACTION_APPROVED", entity_id=case.transaction_id, dataset_id=case.dataset_id,
              actor=req.analyst, decision=case.recommended_action, reason=req.reason,
              previous_state=prev, new_state=_case_to_dict(case))
    log_event(db, "ACTION_EXECUTED", entity_id=case.transaction_id, dataset_id=case.dataset_id,
              actor=req.analyst, decision=case.recommended_action,
              reason=f"Action '{case.recommended_action}' executed following analyst approval.")
    return _case_to_dict(case)


@router.post("/cases/{case_id}/reject")
def reject_case(case_id: str, req: ReviewActionRequest, db: Session = Depends(get_db)):
    case = _get_case_or_404(case_id, db)
    if not req.reason:
        raise HTTPException(400, "A reason is required to reject a recommended action.")
    prev = _case_to_dict(case)
    case.status = "rejected"
    case.assigned_analyst = req.analyst
    case.resolved_at = datetime.now(timezone.utc)
    case.resolution_reason = req.reason
    db.commit()
    log_event(db, "ACTION_REJECTED", entity_id=case.transaction_id, dataset_id=case.dataset_id,
              actor=req.analyst, decision=case.recommended_action, reason=req.reason,
              previous_state=prev, new_state=_case_to_dict(case))
    return _case_to_dict(case)


@router.post("/cases/{case_id}/override")
def override_case(case_id: str, req: ReviewActionRequest, db: Session = Depends(get_db)):
    case = _get_case_or_404(case_id, db)
    if not req.reason:
        raise HTTPException(400, "A reason is required to override the recommended action.")
    prev = _case_to_dict(case)
    case.status = "escalated"
    case.assigned_analyst = req.analyst
    case.resolution_reason = req.reason
    db.commit()
    log_event(db, "ACTION_EXECUTED", entity_id=case.transaction_id, dataset_id=case.dataset_id,
              actor=req.analyst, decision="OVERRIDE", reason=req.reason,
              previous_state=prev, new_state=_case_to_dict(case))
    return _case_to_dict(case)


@router.post("/cases/{case_id}/escalate")
def escalate_case(case_id: str, req: ReviewActionRequest, db: Session = Depends(get_db)):
    case = _get_case_or_404(case_id, db)
    prev = _case_to_dict(case)
    case.status = "escalated"
    case.assigned_analyst = req.analyst
    db.commit()
    log_event(db, "REVIEW_CREATED", entity_id=case.transaction_id, dataset_id=case.dataset_id,
              actor=req.analyst, decision="ESCALATED", reason=req.reason,
              previous_state=prev, new_state=_case_to_dict(case))
    return _case_to_dict(case)
