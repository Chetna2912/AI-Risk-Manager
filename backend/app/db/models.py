"""
Database Models
=================
SQLAlchemy ORM models covering datasets, transactions, risk scores, clusters,
spikes, review cases, policy decisions, and the immutable audit log.

Uses SQLite by default for zero-config local runs; DATABASE_URL env var can
point to Postgres for production use (see docker-compose.yml).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column, String, Float, Integer, Boolean, DateTime, ForeignKey, JSON, Text, Index
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Dataset(Base):
    __tablename__ = "datasets"
    id = Column(String, primary_key=True, default=_uuid)
    filename = Column(String, nullable=False)
    file_type = Column(String, nullable=False)  # csv | json | jsonl | synthetic
    uploaded_at = Column(DateTime, default=_now)
    status = Column(String, default="uploaded")  # uploaded | quality_checked | analyzed | failed
    num_records = Column(Integer, default=0)
    schema_mapping = Column(JSON, nullable=True)
    quality_report = Column(JSON, nullable=True)
    unavailable_fields = Column(JSON, nullable=True)
    analysis_mode = Column(String, nullable=True)  # supervised | unsupervised
    error_message = Column(Text, nullable=True)


class ModelRun(Base):
    __tablename__ = "model_runs"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    model_type = Column(String)
    model_version = Column(String)
    feature_version = Column(String)
    trained_at = Column(DateTime, default=_now)
    train_rows = Column(Integer)
    val_rows = Column(Integer)
    test_rows = Column(Integer)
    parameters = Column(JSON, nullable=True)
    metrics = Column(JSON, nullable=True)
    threshold = Column(Float, default=0.5)
    feature_columns = Column(JSON, nullable=True)


class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    transaction_id = Column(String, index=True)
    timestamp = Column(DateTime, index=True)
    customer_id = Column(String, index=True)
    merchant_id = Column(String, index=True)
    device_id = Column(String, index=True)
    ip_address = Column(String, index=True)
    card_id = Column(String, index=True)
    amount = Column(Float)
    currency = Column(String, nullable=True)
    country = Column(String, nullable=True)
    city = Column(String, nullable=True)
    payment_status = Column(String, nullable=True)
    is_fraud = Column(Integer, nullable=True)  # nullable = unknown/unlabeled
    fraud_scenario = Column(String, nullable=True)

    risk_score = Column(Float, index=True, nullable=True)
    risk_band = Column(String, nullable=True)
    fraud_probability = Column(Float, nullable=True)
    anomaly_score = Column(Float, nullable=True)
    rule_score = Column(Float, nullable=True)
    recommended_action = Column(String, nullable=True)
    cluster_id = Column(String, ForeignKey("fraud_clusters.id"), nullable=True, index=True)

    raw_features = Column(JSON, nullable=True)
    triggered_rules = Column(JSON, nullable=True)
    top_reasons = Column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_txn_dataset_risk", "dataset_id", "risk_score"),
    )


class FraudCluster(Base):
    __tablename__ = "fraud_clusters"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    cluster_id = Column(String, index=True)
    entity_types = Column(JSON, nullable=True)
    num_entities = Column(Integer)
    num_customers = Column(Integer)
    num_transactions = Column(Integer)
    fraud_count = Column(Integer)
    fraud_rate = Column(Float)
    potential_exposure = Column(Float)
    confidence = Column(String)
    connected_entities = Column(JSON, nullable=True)
    top_suspicious_transactions = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now)


class FraudSpike(Base):
    __tablename__ = "fraud_spikes"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    spike_id = Column(String, index=True)
    dimension = Column(String)
    dimension_value = Column(String)
    window_start = Column(DateTime, nullable=True)
    window_end = Column(DateTime, nullable=True)
    baseline_rate = Column(Float)
    current_rate = Column(Float)
    pct_increase = Column(Float)
    affected_transaction_count = Column(Integer)
    exposure = Column(Float)
    dominant_signals = Column(JSON, nullable=True)
    severity = Column(String)
    confidence = Column(Float)
    narrative = Column(Text)
    created_at = Column(DateTime, default=_now)


class ReviewCase(Base):
    __tablename__ = "review_cases"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    transaction_id = Column(String, index=True)
    risk_score = Column(Float)
    amount = Column(Float)
    risk_reason = Column(Text, nullable=True)
    cluster_id = Column(String, nullable=True)
    recommended_action = Column(String)
    status = Column(String, default="open")  # open | investigating | approved | rejected | escalated
    assigned_analyst = Column(String, nullable=True)
    sla_due_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now)
    resolved_at = Column(DateTime, nullable=True)
    resolution_reason = Column(Text, nullable=True)


class PolicyDecision(Base):
    __tablename__ = "policy_decisions"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    transaction_id = Column(String, index=True)
    input_snapshot = Column(JSON, nullable=True)
    decision = Column(String)  # ALLOW | MONITOR | STEP_UP | MANUAL_REVIEW | TEMPORARY_HOLD | BLOCK
    requires_approval = Column(Boolean, default=False)
    policy_version = Column(String, default="v1")
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id = Column(String, primary_key=True, default=_uuid)
    timestamp = Column(DateTime, default=_now, index=True)
    actor = Column(String, default="system")
    event_type = Column(String, index=True)
    entity_id = Column(String, nullable=True, index=True)
    dataset_id = Column(String, nullable=True, index=True)
    model_version = Column(String, nullable=True)
    feature_version = Column(String, nullable=True)
    policy_version = Column(String, nullable=True)
    decision = Column(String, nullable=True)
    reason = Column(Text, nullable=True)
    previous_state = Column(JSON, nullable=True)
    new_state = Column(JSON, nullable=True)

    # Audit events are append-only by convention: application code never
    # issues UPDATE/DELETE against this table (enforced at the API layer,
    # not the DB layer, since SQLite lacks robust row-level permissioning).


class InvestigatorQuery(Base):
    __tablename__ = "investigator_queries"
    id = Column(String, primary_key=True, default=_uuid)
    dataset_id = Column(String, ForeignKey("datasets.id"), index=True)
    question = Column(Text)
    answer = Column(Text, nullable=True)
    tool_calls = Column(JSON, nullable=True)
    cited_entities = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now)


class ProcessedEvent(Base):
    """Tracks idempotency keys for webhook/event de-duplication (failure-handling demo)."""
    __tablename__ = "processed_events"
    id = Column(String, primary_key=True, default=_uuid)
    idempotency_key = Column(String, unique=True, index=True)
    event_type = Column(String)
    processed_at = Column(DateTime, default=_now)
    result = Column(JSON, nullable=True)
