"""
Analysis Pipeline Orchestrator
================================
Ties together schema inference -> data quality -> feature engineering ->
rules -> ML detection -> risk scoring -> spikes -> clusters -> exposure,
persisting results to the database and writing audit events at each stage.

This is the single place that defines "what happens when you click Analyze".
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy.orm import Session

from app.core.schema_inference import infer_schema, apply_mapping
from app.core.data_quality import run_data_quality_report, clean_dataframe
from app.core.feature_engineering import build_features
from app.core.rule_engine import evaluate_rules
from app.ml.detection_engine import run_detection
from app.core.risk_score_engine import compute_risk_scores, top_reason_codes
from app.core.spike_detector import detect_spikes
from app.core.entity_graph import build_fraud_clusters
from app.core.exposure_engine import compute_exposure_summary, threshold_sweep, BusinessAssumptions
from app.core.policy_engine import evaluate_policy, PolicyInput
from app.core.audit import log_event, MODEL_VERSION, FEATURE_VERSION, POLICY_VERSION
from app.db.models import (
    Dataset, Transaction, ModelRun, FraudCluster, FraudSpike, PolicyDecision, ReviewCase
)


class AnalysisResult:
    def __init__(self):
        self.final_df: pd.DataFrame | None = None
        self.schema_result = None
        self.quality_report = None
        self.ml_result = None
        self.rule_meta = None
        self.spikes = None
        self.clusters = None
        self.exposure = None
        self.threshold_sweep = None


def run_full_analysis(db: Session, dataset: Dataset, raw_df: pd.DataFrame,
                       overrides: dict | None = None,
                       clean_strategy: str = "exclude_invalid",
                       risk_threshold: float = 0.5) -> AnalysisResult:
    result = AnalysisResult()

    # 1. Schema inference + mapping
    schema = infer_schema(raw_df)
    mapped_df = apply_mapping(raw_df, schema, overrides)
    dataset.schema_mapping = schema.as_dict()
    dataset.unavailable_fields = schema.unavailable_fields
    log_event(db, "DATA_VALIDATED", entity_id=dataset.id, dataset_id=dataset.id,
              new_state={"unavailable_fields": schema.unavailable_fields,
                         "low_confidence_fields": schema.low_confidence_fields})

    # 2. Data quality
    quality_report, invalid_mask = run_data_quality_report(mapped_df)
    dataset.quality_report = quality_report.as_dict()
    cleaned_df, decisions = clean_dataframe(mapped_df, invalid_mask, clean_strategy)
    log_event(db, "DATA_VALIDATED", entity_id=dataset.id, dataset_id=dataset.id,
              decision=clean_strategy, new_state={"quality_score": quality_report.quality_score,
                                                    "cleaning_decisions": decisions})
    result.quality_report = quality_report

    if len(cleaned_df) == 0:
        dataset.status = "failed"
        dataset.error_message = "No valid records remained after data quality cleaning."
        log_event(db, "OUTCOME_RECORDED", entity_id=dataset.id, dataset_id=dataset.id,
                  decision="failed", reason=dataset.error_message)
        db.commit()
        return result

    if "timestamp" in cleaned_df.columns:
        cleaned_df = cleaned_df.sort_values("timestamp").reset_index(drop=True)

    # 3. Feature engineering
    featured_df, avail_features, unavail_features = build_features(cleaned_df)
    log_event(db, "FEATURES_GENERATED", entity_id=dataset.id, dataset_id=dataset.id,
              feature_version=FEATURE_VERSION,
              new_state={"available_features": avail_features, "unavailable_features": unavail_features})

    # 4. Rule engine
    rule_scored_df, rule_meta = evaluate_rules(featured_df)
    result.rule_meta = rule_meta

    # 5. ML detection (supervised if labeled, else unsupervised fallback)
    ml_scored_df, ml_result = run_detection(rule_scored_df, threshold=risk_threshold)
    result.ml_result = ml_result
    dataset.analysis_mode = ml_result.mode
    log_event(db, "MODEL_EXECUTED", entity_id=dataset.id, dataset_id=dataset.id,
              model_version=MODEL_VERSION, feature_version=FEATURE_VERSION,
              new_state={"mode": ml_result.mode,
                         "test_metrics": getattr(ml_result, "test_metrics", None)})

    if ml_result.mode == "supervised":
        model_run = ModelRun(
            dataset_id=dataset.id, model_type=ml_result.model_type, model_version=MODEL_VERSION,
            feature_version=FEATURE_VERSION, train_rows=ml_result.train_size, val_rows=ml_result.val_size,
            test_rows=ml_result.test_size, metrics=ml_result.test_metrics, threshold=ml_result.threshold_used,
            feature_columns=ml_result.feature_columns,
        )
        db.add(model_run)

    # 6. Risk scoring
    final_df = compute_risk_scores(ml_scored_df)
    log_event(db, "RISK_CALCULATED", entity_id=dataset.id, dataset_id=dataset.id,
              new_state={"risk_band_distribution": final_df["risk_band"].value_counts().to_dict()})
    result.final_df = final_df

    # 7. Spike detection
    spikes_result = detect_spikes(final_df)
    result.spikes = spikes_result
    for spike in spikes_result.get("spikes", []):
        db.add(FraudSpike(
            dataset_id=dataset.id, spike_id=spike["spike_id"], dimension=spike["dimension"],
            dimension_value=spike["dimension_value"], baseline_rate=spike["baseline_rate"],
            current_rate=spike["current_rate"], pct_increase=spike["pct_increase"],
            affected_transaction_count=spike["affected_transaction_count"], exposure=spike["exposure"],
            dominant_signals=spike["dominant_signals"], severity=spike["severity"],
            confidence=spike["confidence"], narrative=spike["narrative"],
        ))
        log_event(db, "SPIKE_DETECTED", entity_id=spike["spike_id"], dataset_id=dataset.id,
                  new_state=spike)

    # 8. Entity clustering
    clusters_result = build_fraud_clusters(final_df)
    result.clusters = clusters_result
    cluster_id_lookup: dict[str, dict] = {}
    for cluster in clusters_result.get("clusters", []):
        db.add(FraudCluster(
            dataset_id=dataset.id, cluster_id=cluster["cluster_id"], entity_types=cluster["entity_types"],
            num_entities=cluster["num_entities"], num_customers=cluster["num_customers"],
            num_transactions=cluster["num_transactions"], fraud_count=cluster["fraud_count"],
            fraud_rate=cluster["fraud_rate"], potential_exposure=cluster["potential_exposure"],
            confidence=cluster["confidence"], connected_entities=cluster["connected_entities"],
            top_suspicious_transactions=cluster["top_suspicious_transactions"],
        ))
        log_event(db, "CLUSTER_CREATED", entity_id=cluster["cluster_id"], dataset_id=dataset.id,
                  new_state=cluster)
        # Map EVERY transaction that touches one of this cluster's shared entities
        # back to the cluster (not just the top-10 "most suspicious" sample), so
        # cluster membership on the Transaction row is complete for querying.
        entity_cols_in_cluster = cluster["connected_entities"].keys()
        member_mask = pd.Series(False, index=final_df.index)
        for ecol, values in cluster["connected_entities"].items():
            if ecol in final_df.columns:
                member_mask |= final_df[ecol].isin(values)
        for txn_id in final_df.loc[member_mask, "transaction_id"] if "transaction_id" in final_df.columns else []:
            cluster_id_lookup[txn_id] = cluster

    # 9. Exposure summary
    result.exposure = compute_exposure_summary(final_df)

    # 10. Threshold sweep (only meaningful with held-out labels)
    if ml_result.mode == "supervised":
        test_df = final_df.iloc[ml_result.test_indices]
        result.threshold_sweep = threshold_sweep(test_df, BusinessAssumptions())

    # 11. Persist transactions with policy decisions + review cases for high-risk items
    triggered_rules_map = rule_meta["triggered_rules"]
    txn_col = "transaction_id" if "transaction_id" in final_df.columns else None

    for _, row in final_df.iterrows():
        txn_id = row[txn_col] if txn_col else None
        triggered = triggered_rules_map.get(txn_id, [])
        reasons = top_reason_codes(row, triggered)
        cluster_severity = None
        if txn_id in cluster_id_lookup:
            c = cluster_id_lookup[txn_id]
            cluster_severity = "high" if c["confidence"] == "high" else "medium"

        db_txn = Transaction(
            dataset_id=dataset.id,
            transaction_id=txn_id,
            timestamp=row.get("timestamp") if pd.notna(row.get("timestamp", None)) else None,
            customer_id=row.get("customer_id"),
            merchant_id=row.get("merchant_id"),
            device_id=row.get("device_id"),
            ip_address=row.get("ip_address"),
            card_id=row.get("card_id"),
            amount=float(row.get("amount", 0)) if pd.notna(row.get("amount", None)) else None,
            currency=row.get("currency"),
            country=row.get("country"),
            city=row.get("city"),
            payment_status=row.get("payment_status"),
            is_fraud=int(row["is_fraud"]) if "is_fraud" in row and pd.notna(row["is_fraud"]) else None,
            fraud_scenario=row.get("fraud_scenario") if "fraud_scenario" in row else None,
            risk_score=float(row["risk_score"]),
            risk_band=row["risk_band"],
            fraud_probability=float(row["fraud_probability"]) if pd.notna(row.get("fraud_probability", None)) else None,
            anomaly_score=float(row["anomaly_score"]) if pd.notna(row.get("anomaly_score", None)) else None,
            rule_score=float(row.get("rule_score", 0)) if pd.notna(row.get("rule_score", None)) else None,
            recommended_action=row["recommended_action"],
            cluster_id=cluster_id_lookup.get(txn_id, {}).get("cluster_id"),
            triggered_rules=triggered,
            top_reasons=reasons,
        )
        db.add(db_txn)

        # Policy engine evaluation
        policy_input = PolicyInput(
            risk_score=float(row["risk_score"]),
            fraud_probability=float(row["fraud_probability"]) if pd.notna(row.get("fraud_probability", None)) else None,
            amount=float(row.get("amount", 0)) if pd.notna(row.get("amount", None)) else 0.0,
            cluster_severity=cluster_severity,
        )
        policy_decision = evaluate_policy(policy_input)
        db.add(PolicyDecision(
            dataset_id=dataset.id, transaction_id=txn_id,
            input_snapshot=policy_input.__dict__, decision=policy_decision.action,
            requires_approval=policy_decision.requires_approval, policy_version=POLICY_VERSION,
            reason=policy_decision.reason,
        ))

        if policy_decision.requires_approval or row["risk_band"] in ("HIGH", "CRITICAL"):
            review_case = ReviewCase(
                dataset_id=dataset.id, transaction_id=txn_id, risk_score=float(row["risk_score"]),
                amount=float(row.get("amount", 0)) if pd.notna(row.get("amount", None)) else 0.0,
                risk_reason="; ".join(r["evidence"] for r in reasons[:2]) if reasons else None,
                cluster_id=cluster_id_lookup.get(txn_id, {}).get("cluster_id"),
                recommended_action=policy_decision.action,
            )
            db.add(review_case)
            log_event(db, "REVIEW_CREATED", entity_id=txn_id, dataset_id=dataset.id,
                      decision=policy_decision.action, reason=policy_decision.reason)

    dataset.status = "analyzed"
    dataset.num_records = len(final_df)
    db.commit()

    log_event(db, "OUTCOME_RECORDED", entity_id=dataset.id, dataset_id=dataset.id,
              decision="analyzed", new_state=result.exposure)

    return result
