from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import Transaction, FraudCluster, PolicyDecision, AuditEvent

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


def _txn_to_dict(t: Transaction) -> dict:
    return {
        "id": t.id, "dataset_id": t.dataset_id, "transaction_id": t.transaction_id,
        "timestamp": t.timestamp.isoformat() if t.timestamp else None,
        "customer_id": t.customer_id, "merchant_id": t.merchant_id, "device_id": t.device_id,
        "ip_address": t.ip_address, "card_id": t.card_id, "amount": t.amount, "currency": t.currency,
        "country": t.country, "city": t.city, "payment_status": t.payment_status,
        "is_fraud": t.is_fraud, "fraud_scenario": t.fraud_scenario,
        "risk_score": t.risk_score, "risk_band": t.risk_band, "fraud_probability": t.fraud_probability,
        "anomaly_score": t.anomaly_score, "rule_score": t.rule_score,
        "recommended_action": t.recommended_action, "cluster_id": t.cluster_id,
        "triggered_rules": t.triggered_rules, "top_reasons": t.top_reasons,
    }


@router.get("")
def list_transactions(
    dataset_id: str = Query(...),
    risk_band: Optional[str] = None,
    merchant_id: Optional[str] = None,
    min_risk_score: Optional[float] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    db: Session = Depends(get_db),
):
    q = db.query(Transaction).filter(Transaction.dataset_id == dataset_id)
    if risk_band:
        q = q.filter(Transaction.risk_band == risk_band.upper())
    if merchant_id:
        q = q.filter(Transaction.merchant_id == merchant_id)
    if min_risk_score is not None:
        q = q.filter(Transaction.risk_score >= min_risk_score)
    if search:
        q = q.filter(Transaction.transaction_id.contains(search))

    total = q.count()
    q = q.order_by(Transaction.risk_score.desc()).offset((page - 1) * page_size).limit(page_size)
    items = [_txn_to_dict(t) for t in q.all()]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/{transaction_id}")
def get_transaction(transaction_id: str, dataset_id: str = Query(...), db: Session = Depends(get_db)):
    t = db.query(Transaction).filter(
        Transaction.dataset_id == dataset_id, Transaction.transaction_id == transaction_id
    ).first()
    if not t:
        raise HTTPException(404, "Transaction not found")

    policy = db.query(PolicyDecision).filter(
        PolicyDecision.dataset_id == dataset_id, PolicyDecision.transaction_id == transaction_id
    ).order_by(PolicyDecision.created_at.desc()).first()

    cluster = None
    if t.cluster_id:
        cluster = db.query(FraudCluster).filter(FraudCluster.cluster_id == t.cluster_id).first()

    related = db.query(Transaction).filter(
        Transaction.dataset_id == dataset_id, Transaction.customer_id == t.customer_id,
        Transaction.transaction_id != transaction_id,
    ).order_by(Transaction.timestamp.desc()).limit(10).all()

    audit_events = db.query(AuditEvent).filter(AuditEvent.entity_id == transaction_id).order_by(
        AuditEvent.timestamp.desc()
    ).all()

    return {
        "transaction": _txn_to_dict(t),
        "policy_decision": {
            "action": policy.decision, "requires_approval": policy.requires_approval,
            "reason": policy.reason, "policy_version": policy.policy_version,
        } if policy else None,
        "cluster": {
            "cluster_id": cluster.cluster_id, "num_customers": cluster.num_customers,
            "fraud_rate": cluster.fraud_rate, "potential_exposure": cluster.potential_exposure,
            "confidence": cluster.confidence,
        } if cluster else None,
        "related_transactions": [_txn_to_dict(r) for r in related],
        "audit_trail": [
            {"timestamp": e.timestamp.isoformat(), "event_type": e.event_type, "actor": e.actor,
             "decision": e.decision, "reason": e.reason}
            for e in audit_events
        ],
    }


@router.get("/{transaction_id}/risk")
def get_transaction_risk(transaction_id: str, dataset_id: str = Query(...), db: Session = Depends(get_db)):
    t = db.query(Transaction).filter(
        Transaction.dataset_id == dataset_id, Transaction.transaction_id == transaction_id
    ).first()
    if not t:
        raise HTTPException(404, "Transaction not found")
    return {
        "transaction_id": t.transaction_id, "risk_score": t.risk_score, "risk_band": t.risk_band,
        "fraud_probability": t.fraud_probability, "anomaly_score": t.anomaly_score, "rule_score": t.rule_score,
        "top_reasons": t.top_reasons, "triggered_rules": t.triggered_rules,
        "recommended_action": t.recommended_action,
    }
