"""
Tests for the core deterministic pipeline: generator, schema inference,
data quality, feature engineering, rules, ML detection, risk scoring,
spike detection, entity clustering, and exposure/threshold analysis.

These tests specifically guard against the two real bugs found during
development:
  1. Schema inference greedily matching a column to the wrong field.
  2. Target/temporal leakage in feature engineering (entity fraud-rate and
     entity-count features must be historical-only, not whole-dataset).
"""
import numpy as np
import pandas as pd
import pytest

from app.core.synthetic_data import SyntheticDataGenerator, GeneratorConfig
from app.core.schema_inference import infer_schema, apply_mapping
from app.core.data_quality import run_data_quality_report, clean_dataframe
from app.core.feature_engineering import build_features
from app.core.rule_engine import evaluate_rules
from app.ml.detection_engine import run_detection
from app.core.risk_score_engine import compute_risk_scores, top_reason_codes
from app.core.spike_detector import detect_spikes
from app.core.entity_graph import build_fraud_clusters
from app.core.exposure_engine import compute_exposure_summary, threshold_sweep, BusinessAssumptions


@pytest.fixture
def synthetic_df():
    cfg = GeneratorConfig(num_records=4000, fraud_rate=0.05, num_clusters=3,
                           cluster_severity="high", days=30, seed=123)
    gen = SyntheticDataGenerator(cfg)
    df = pd.DataFrame(gen.generate())
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.sort_values("timestamp").reset_index(drop=True)


@pytest.fixture
def full_pipeline_result(synthetic_df):
    featured, avail, unavail = build_features(synthetic_df)
    scored_rules, rule_meta = evaluate_rules(featured)
    scored_ml, ml_result = run_detection(scored_rules)
    final = compute_risk_scores(scored_ml)
    return {
        "df": final, "avail": avail, "unavail": unavail,
        "rule_meta": rule_meta, "ml_result": ml_result,
    }


# ---------------- Synthetic Data Generator ----------------

def test_generator_produces_labeled_fraud(synthetic_df):
    assert len(synthetic_df) > 0
    assert synthetic_df["is_fraud"].sum() > 0
    assert synthetic_df["is_fraud"].isin([0, 1]).all()


def test_generator_produces_varied_scenarios(synthetic_df):
    scenarios = synthetic_df.loc[synthetic_df.is_fraud == 1, "fraud_scenario"]
    assert scenarios.nunique() >= 3  # should have multiple distinct fraud types


def test_generator_deterministic_with_seed():
    cfg = GeneratorConfig(num_records=500, seed=7)
    df1 = pd.DataFrame(SyntheticDataGenerator(cfg).generate())
    cfg2 = GeneratorConfig(num_records=500, seed=7)
    df2 = pd.DataFrame(SyntheticDataGenerator(cfg2).generate())
    assert df1["is_fraud"].sum() == df2["is_fraud"].sum()


# ---------------- Schema Inference ----------------

def test_schema_exact_alias_match():
    df = pd.DataFrame({"txn_id": ["a"], "amount": [10]})
    result = infer_schema(df)
    assert result.get_source_column("transaction_id") == "txn_id"
    assert result.get_source_column("amount") == "amount"


def test_schema_ip_pattern_not_stolen_by_fuzzy_match():
    """
    Regression test for a real bug: a fuzzy name match on a low-quality
    alias (e.g. merchant_id ~ client_ip) must not claim a column before an
    exact-alias or value-pattern match for a DIFFERENT, better-fitting field
    gets a chance to claim it.
    """
    df = pd.DataFrame({
        "client_ip": ["192.168.1.1", "10.0.0.5", "8.8.8.8", "1.2.3.4"],
        "trans_id": ["a", "b", "c", "d"],
    })
    result = infer_schema(df)
    assert result.get_source_column("ip_address") == "client_ip"


def test_schema_unavailable_fields_not_fabricated():
    df = pd.DataFrame({"amount": [1, 2, 3]})
    result = infer_schema(df)
    assert "device_id" in result.unavailable_fields
    mapped = apply_mapping(df, result)
    assert "device_id" not in mapped.columns


# ---------------- Data Quality ----------------

def test_data_quality_detects_duplicates_and_invalid_values():
    df = pd.DataFrame({
        "transaction_id": ["t1", "t2", "t1", "t3"],
        "amount": [10, -5, 10, None],
        "timestamp": ["2024-01-01", "2024-01-02", "2024-01-01", "not-a-date"],
    })
    report, mask = run_data_quality_report(df)
    assert report.duplicate_transaction_ids >= 1
    assert report.invalid_amounts >= 2  # -5 and None
    assert report.invalid_timestamps >= 1
    assert report.quality_score < 100


def test_clean_dataframe_excludes_invalid_rows():
    df = pd.DataFrame({
        "transaction_id": ["t1", "t2", "t1"],
        "amount": [10, 20, 10],
        "timestamp": ["2024-01-01", "2024-01-02", "2024-01-01"],
    })
    report, mask = run_data_quality_report(df)
    cleaned, decisions = clean_dataframe(df, mask, "exclude_invalid")
    assert len(cleaned) < len(df)
    assert any(d["decision"] == "exclude_invalid_rows" for d in decisions)


# ---------------- Feature Engineering ----------------

def test_features_degrade_gracefully_when_columns_missing(synthetic_df):
    df = synthetic_df.drop(columns=["device_id", "ip_address"])
    featured, avail, unavail = build_features(df)
    assert "feat_accounts_per_device" in unavail
    assert "feat_device_fraud_rate" in unavail
    assert "feat_accounts_per_device" not in featured.columns


def test_features_missing_history_is_nan_not_fabricated(synthetic_df):
    """
    Historical-only features (device/IP fraud rate, amount-deviation-from-avg)
    are legitimately NaN for an entity's first occurrence, since no prior
    history exists yet - this must NOT be silently fabricated as 0 at the
    feature-engineering stage (that would misrepresent "no data" as "clean
    history"). The ML/rule stages are responsible for handling NaN explicitly
    at model-input time instead.
    """
    featured, avail, unavail = build_features(synthetic_df)
    # features with real historical dependency should have SOME NaNs (first-occurrence rows)
    assert featured["feat_device_fraud_rate"].isna().sum() > 0
    # features with no historical dependency should have NONE
    assert featured["feat_velocity_1h"].isna().sum() == 0
    assert featured["feat_log_amount"].isna().sum() == 0


def test_entity_fraud_rate_is_historical_only_not_whole_dataset():
    """
    Regression test for a real leakage bug: feat_device_fraud_rate and
    feat_accounts_per_device must be computed using only transactions
    STRICTLY BEFORE the current row for a given device, never the whole
    dataset. This test builds a tiny deterministic case where the leak
    would be obvious if reintroduced.
    """
    df = pd.DataFrame({
        "transaction_id": ["t1", "t2", "t3"],
        "timestamp": pd.to_datetime(["2024-01-01T00:00:00", "2024-01-01T01:00:00", "2024-01-01T02:00:00"]),
        "customer_id": ["c1", "c2", "c3"],
        "device_id": ["d1", "d1", "d1"],  # same device across 3 different customers
        "amount": [10, 20, 30],
        "is_fraud": [1, 1, 0],
    })
    featured, avail, unavail = build_features(df)
    # For the FIRST transaction on this device, there is no prior history,
    # so accounts_per_device must be 0 (not 3, which would be the whole-dataset count).
    assert featured.loc[0, "feat_accounts_per_device"] == 0
    # For the third transaction, exactly 2 distinct accounts (c1, c2) were seen before it.
    assert featured.loc[2, "feat_accounts_per_device"] == 2
    # Device fraud rate for the 3rd transaction should reflect only txns 1 and 2 (both fraud=1) => rate 1.0,
    # NOT include its own label (fraud=0), which a whole-dataset mean() would incorrectly average in.
    assert featured.loc[2, "feat_device_fraud_rate"] == 1.0


# ---------------- Rule Engine ----------------

def test_rules_fire_with_evidence(full_pipeline_result):
    triggered = full_pipeline_result["rule_meta"]["triggered_rules"]
    assert len(triggered) > 0
    for txn_id, rules in list(triggered.items())[:5]:
        for r in rules:
            assert r["evidence"]  # must have real evidence text
            assert r["rule_id"]
            assert r["points"] > 0


def test_rules_correlate_with_fraud_label(full_pipeline_result):
    df = full_pipeline_result["df"]
    fraud_mean = df.loc[df.is_fraud == 1, "rule_score"].mean()
    legit_mean = df.loc[df.is_fraud == 0, "rule_score"].mean()
    assert fraud_mean > legit_mean  # rules should discriminate meaningfully


# ---------------- ML Detection ----------------

def test_ml_chronological_split_sizes(full_pipeline_result):
    result = full_pipeline_result["ml_result"]
    total = result.train_size + result.val_size + result.test_size
    assert result.train_size / total == pytest.approx(0.6, abs=0.02)
    assert result.val_size / total == pytest.approx(0.2, abs=0.02)


def test_ml_metrics_are_not_suspiciously_perfect(full_pipeline_result):
    """
    Regression test: after fixing temporal leakage, held-out precision/recall
    should NOT be exactly 1.0/1.0 (which was the observed symptom of the bug).
    Some realistic error rate is expected given the fraud is genuinely subtle.
    """
    metrics = full_pipeline_result["ml_result"].test_metrics
    assert not (metrics["precision"] == 1.0 and metrics["recall"] == 1.0)


def test_ml_unsupervised_fallback_when_no_labels(synthetic_df):
    df = synthetic_df.drop(columns=["is_fraud"])
    featured, _, _ = build_features(df)
    scored, result = run_detection(featured)
    assert result.mode == "unsupervised"
    assert scored["fraud_probability"].isna().all()
    assert scored["anomaly_score"].notna().all()


# ---------------- Risk Score Engine ----------------

def test_risk_scores_bounded_0_to_100(full_pipeline_result):
    df = full_pipeline_result["df"]
    assert (df["risk_score"] >= 0).all()
    assert (df["risk_score"] <= 100).all()


def test_risk_bands_match_score_ranges(full_pipeline_result):
    df = full_pipeline_result["df"]
    critical = df[df.risk_band == "CRITICAL"]
    if len(critical):
        assert (critical["risk_score"] >= 80).all()


def test_top_reason_codes_returns_real_evidence(full_pipeline_result):
    df = full_pipeline_result["df"]
    triggered_map = full_pipeline_result["rule_meta"]["triggered_rules"]
    crit_rows = df[df.risk_band == "CRITICAL"]
    if len(crit_rows):
        row = crit_rows.iloc[0]
        reasons = top_reason_codes(row, triggered_map.get(row["transaction_id"], []))
        assert len(reasons) > 0
        for r in reasons:
            assert r["evidence"]


# ---------------- Spike Detector ----------------

def test_spike_detector_finds_injected_recent_burst():
    cfg = GeneratorConfig(num_records=4000, fraud_rate=0.04, num_clusters=3, cluster_severity="high",
                           days=30, seed=42, inject_recent_burst=True, recent_burst_hours=12)
    gen = SyntheticDataGenerator(cfg)
    df = pd.DataFrame(gen.generate())
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    featured, _, _ = build_features(df)
    scored_rules, _ = evaluate_rules(featured)
    scored_ml, _ = run_detection(scored_rules)
    final = compute_risk_scores(scored_ml)

    result = detect_spikes(final, recent_hours=12)
    assert len(result["spikes"]) > 0
    assert result["spikes"][0]["confidence"] >= 0.8


def test_spike_detector_handles_missing_timestamp_gracefully():
    df = pd.DataFrame({"amount": [1, 2, 3], "is_fraud": [0, 1, 0]})
    result = detect_spikes(df)
    assert result["spikes"] == []
    assert "message" in result


# ---------------- Entity Graph / Clustering ----------------

def test_cluster_detection_finds_injected_fraud_ring():
    cfg = GeneratorConfig(num_records=5000, fraud_rate=0.05, num_clusters=3,
                           cluster_severity="high", seed=99)
    gen = SyntheticDataGenerator(cfg)
    df = pd.DataFrame(gen.generate())
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    featured, _, _ = build_features(df)
    scored_rules, _ = evaluate_rules(featured)
    scored_ml, _ = run_detection(scored_rules)
    final = compute_risk_scores(scored_ml)

    result = build_fraud_clusters(final)
    assert len(result["clusters"]) > 0
    for c in result["clusters"]:
        assert c["num_customers"] >= 3
        assert c["fraud_rate"] >= 0.25
        assert c["potential_exposure"] >= 0


def test_cluster_detection_does_not_flag_incidental_sharing():
    """Two customers sharing a device with a low fraud rate should NOT be surfaced as a cluster."""
    df = pd.DataFrame({
        "transaction_id": [f"t{i}" for i in range(10)],
        "customer_id": [f"c{i}" for i in range(10)],
        "device_id": ["shared_device"] * 10,
        "amount": [100] * 10,
        "is_fraud": [0] * 9 + [1],  # only 10% fraud rate - should be below MIN_SUSPICIOUS_RATE
    })
    result = build_fraud_clusters(df)
    assert len(result["clusters"]) == 0


# ---------------- Exposure & Threshold Analysis ----------------

def test_exposure_summary_totals_are_consistent(full_pipeline_result):
    df = full_pipeline_result["df"]
    summary = compute_exposure_summary(df)
    assert summary["total_transaction_value"] == pytest.approx(df["amount"].sum(), rel=1e-6)
    assert summary["fraud_count"] == int(df["is_fraud"].sum())


def test_threshold_sweep_requires_labels():
    df = pd.DataFrame({"amount": [1, 2], "fraud_probability": [0.1, 0.9]})
    result = threshold_sweep(df, BusinessAssumptions())
    assert result["results"] == []
    assert result["recommended_threshold"] is None


def test_threshold_sweep_net_benefit_computed(full_pipeline_result):
    df = full_pipeline_result["df"]
    ml_result = full_pipeline_result["ml_result"]
    test_df = df.iloc[ml_result.test_indices]
    result = threshold_sweep(test_df, BusinessAssumptions())
    assert len(result["results"]) == 7
    assert result["recommended_threshold"] is not None
    for r in result["results"]:
        assert "net_benefit" in r
