from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import FraudSpike, FraudCluster, Transaction

router = APIRouter(tags=["spikes-clusters"])


@router.get("/api/spikes")
def list_spikes(dataset_id: str = Query(...), db: Session = Depends(get_db)):
    spikes = db.query(FraudSpike).filter(FraudSpike.dataset_id == dataset_id).order_by(
        FraudSpike.pct_increase.desc()
    ).all()
    return {"items": [
        {
            "spike_id": s.spike_id, "dimension": s.dimension, "dimension_value": s.dimension_value,
            "baseline_rate": s.baseline_rate, "current_rate": s.current_rate, "pct_increase": s.pct_increase,
            "affected_transaction_count": s.affected_transaction_count, "exposure": s.exposure,
            "dominant_signals": s.dominant_signals, "severity": s.severity, "confidence": s.confidence,
            "narrative": s.narrative,
        } for s in spikes
    ]}


@router.get("/api/spikes/{spike_id}")
def get_spike(spike_id: str, dataset_id: str = Query(...), db: Session = Depends(get_db)):
    s = db.query(FraudSpike).filter(FraudSpike.dataset_id == dataset_id, FraudSpike.spike_id == spike_id).first()
    if not s:
        raise HTTPException(404, "Spike not found")
    return {
        "spike_id": s.spike_id, "dimension": s.dimension, "dimension_value": s.dimension_value,
        "baseline_rate": s.baseline_rate, "current_rate": s.current_rate, "pct_increase": s.pct_increase,
        "affected_transaction_count": s.affected_transaction_count, "exposure": s.exposure,
        "dominant_signals": s.dominant_signals, "severity": s.severity, "confidence": s.confidence,
        "narrative": s.narrative, "window_start": s.window_start, "window_end": s.window_end,
    }


@router.get("/api/clusters")
def list_clusters(dataset_id: str = Query(...), db: Session = Depends(get_db)):
    clusters = db.query(FraudCluster).filter(FraudCluster.dataset_id == dataset_id).order_by(
        FraudCluster.potential_exposure.desc()
    ).all()
    return {"items": [
        {
            "cluster_id": c.cluster_id, "entity_types": c.entity_types, "num_entities": c.num_entities,
            "num_customers": c.num_customers, "num_transactions": c.num_transactions,
            "fraud_count": c.fraud_count, "fraud_rate": c.fraud_rate,
            "potential_exposure": c.potential_exposure, "confidence": c.confidence,
        } for c in clusters
    ]}


@router.get("/api/clusters/{cluster_id}")
def get_cluster(cluster_id: str, dataset_id: str = Query(...), db: Session = Depends(get_db)):
    c = db.query(FraudCluster).filter(
        FraudCluster.dataset_id == dataset_id, FraudCluster.cluster_id == cluster_id
    ).first()
    if not c:
        raise HTTPException(404, "Cluster not found")

    member_txns = db.query(Transaction).filter(
        Transaction.dataset_id == dataset_id, Transaction.cluster_id == cluster_id
    ).order_by(Transaction.risk_score.desc()).limit(50).all()

    return {
        "cluster_id": c.cluster_id, "entity_types": c.entity_types, "num_entities": c.num_entities,
        "num_customers": c.num_customers, "num_transactions": c.num_transactions,
        "fraud_count": c.fraud_count, "fraud_rate": c.fraud_rate,
        "potential_exposure": c.potential_exposure, "confidence": c.confidence,
        "connected_entities": c.connected_entities,
        "top_suspicious_transactions": c.top_suspicious_transactions,
        "member_transactions": [
            {"transaction_id": t.transaction_id, "amount": t.amount, "risk_score": t.risk_score,
             "is_fraud": t.is_fraud} for t in member_txns
        ],
    }
