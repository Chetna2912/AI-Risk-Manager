from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import ModelRun, AuditEvent

router = APIRouter(tags=["model-audit"])


@router.get("/api/model/metrics")
def get_model_metrics(dataset_id: str = Query(...), db: Session = Depends(get_db)):
    run = db.query(ModelRun).filter(ModelRun.dataset_id == dataset_id).order_by(
        ModelRun.trained_at.desc()
    ).first()
    if not run:
        return {"available": False, "message": "No supervised model run found for this dataset "
                                                 "(dataset may be in unsupervised mode, or not yet analyzed)."}
    return {
        "available": True,
        "model_type": run.model_type, "model_version": run.model_version, "feature_version": run.feature_version,
        "trained_at": run.trained_at.isoformat(),
        "train_rows": run.train_rows, "val_rows": run.val_rows, "test_rows": run.test_rows,
        "threshold": run.threshold, "feature_columns": run.feature_columns,
        "metrics": run.metrics,
    }


@router.get("/api/model/thresholds")
def get_model_thresholds(dataset_id: str = Query(...), db: Session = Depends(get_db)):
    from app.db.models import Transaction
    import pandas as pd
    from app.core.exposure_engine import threshold_sweep, BusinessAssumptions

    run = db.query(ModelRun).filter(ModelRun.dataset_id == dataset_id).order_by(
        ModelRun.trained_at.desc()
    ).first()
    if not run:
        return {"results": [], "message": "No supervised model run available for threshold analysis."}

    txns = db.query(Transaction).filter(
        Transaction.dataset_id == dataset_id, Transaction.is_fraud.isnot(None),
        Transaction.fraud_probability.isnot(None),
    ).all()
    if not txns:
        return {"results": [], "message": "No labeled transactions with model scores available."}

    df = pd.DataFrame([{
        "is_fraud": t.is_fraud, "fraud_probability": t.fraud_probability, "amount": t.amount or 0
    } for t in txns])

    result = threshold_sweep(df, BusinessAssumptions())
    result["note"] = ("Computed across all scored transactions in this dataset, not strictly the original "
                       "held-out test split (which is not persisted row-by-row); for the authoritative "
                       "held-out metrics see /api/model/metrics.")
    return result


@router.get("/api/audit")
def get_audit_trail(
    dataset_id: str = Query(None),
    entity_id: str = Query(None),
    event_type: str = Query(None),
    limit: int = 200,
    db: Session = Depends(get_db),
):
    q = db.query(AuditEvent)
    if dataset_id:
        q = q.filter(AuditEvent.dataset_id == dataset_id)
    if entity_id:
        q = q.filter(AuditEvent.entity_id == entity_id)
    if event_type:
        q = q.filter(AuditEvent.event_type == event_type)
    events = q.order_by(AuditEvent.timestamp.desc()).limit(limit).all()
    return {"items": [
        {
            "id": e.id, "timestamp": e.timestamp.isoformat(), "actor": e.actor, "event_type": e.event_type,
            "entity_id": e.entity_id, "dataset_id": e.dataset_id, "model_version": e.model_version,
            "feature_version": e.feature_version, "policy_version": e.policy_version,
            "decision": e.decision, "reason": e.reason,
            "previous_state": e.previous_state, "new_state": e.new_state,
        } for e in events
    ]}
