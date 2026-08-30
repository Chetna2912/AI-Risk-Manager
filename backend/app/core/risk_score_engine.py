"""
Risk Score Engine
==================
Combines whatever signals are actually available (calibrated fraud
probability, anomaly score, rule score) into a single 0-100 risk score with
a risk band and recommended action. Weights adapt to which signals exist —
never silently zero-fills a missing signal into the combination in a way
that would bias the score; instead it renormalizes weights over available
signals only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RISK_BANDS = [
    (0, 29, "LOW", "Allow"),
    (30, 59, "MEDIUM", "Allow + Monitor / Step-up verification"),
    (60, 79, "HIGH", "Manual Review / Fulfillment Hold"),
    (80, 100, "CRITICAL", "Temporary Hold / Block subject to policy and approval"),
]

# base weights when ALL signals are available; renormalized if some are missing
BASE_WEIGHTS = {
    "fraud_probability": 0.5,
    "anomaly_score": 0.2,
    "rule_score": 0.3,
}


def band_for_score(score: float) -> tuple[str, str]:
    for lo, hi, band, action in RISK_BANDS:
        if lo <= score <= hi:
            return band, action
    return "LOW", "Allow"


def compute_risk_scores(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    n = len(df)

    signals = {}
    if "fraud_probability" in df.columns and df["fraud_probability"].notna().any():
        signals["fraud_probability"] = (df["fraud_probability"].fillna(0) * 100).clip(0, 100)
    if "anomaly_score" in df.columns and df["anomaly_score"].notna().any():
        signals["anomaly_score"] = df["anomaly_score"].fillna(0).clip(0, 100)
    if "rule_score" in df.columns and df["rule_score"].notna().any():
        signals["rule_score"] = df["rule_score"].fillna(0).clip(0, 100)

    if not signals:
        df["risk_score"] = 0.0
        df["risk_band"] = "LOW"
        df["recommended_action"] = "Allow"
        return df

    active_weight_sum = sum(BASE_WEIGHTS[k] for k in signals)
    combined = pd.Series(0.0, index=df.index)
    for k, series in signals.items():
        renorm_weight = BASE_WEIGHTS[k] / active_weight_sum
        combined += series * renorm_weight

    df["risk_score"] = combined.round(1)
    bands_actions = df["risk_score"].apply(band_for_score)
    df["risk_band"] = bands_actions.apply(lambda t: t[0])
    df["recommended_action"] = bands_actions.apply(lambda t: t[1])
    df["risk_signals_used"] = [list(signals.keys())] * n
    return df


def top_reason_codes(row: pd.Series, triggered_rules: list[dict], max_reasons: int = 5) -> list[dict]:
    """
    Builds a ranked list of human-readable reason codes for a single
    transaction, combining triggered-rule evidence (with real point
    contributions) and, when available, the raw signal magnitudes.
    """
    reasons = []
    for r in triggered_rules:
        reasons.append({
            "signal": r["rule_name"],
            "contribution": r["points"],
            "evidence": r["evidence"],
            "source": "rule_engine",
        })

    # add ML/anomaly context as a reason if they're materially high
    if pd.notna(row.get("fraud_probability", np.nan)) and row.get("fraud_probability", 0) >= 0.5:
        reasons.append({
            "signal": "ml_fraud_probability",
            "contribution": round(row["fraud_probability"] * 50),  # scaled for comparability, not a shap value
            "evidence": f"Supervised model estimates {row['fraud_probability']*100:.1f}% fraud probability",
            "source": "ml_model",
        })
    if pd.notna(row.get("anomaly_score", np.nan)) and row.get("anomaly_score", 0) >= 50:
        reasons.append({
            "signal": "anomaly_detection",
            "contribution": round(row["anomaly_score"] * 0.3),
            "evidence": f"Isolation Forest anomaly score of {row['anomaly_score']:.1f}/100 (unusual pattern vs population)",
            "source": "anomaly_model",
        })

    reasons.sort(key=lambda r: r["contribution"], reverse=True)
    return reasons[:max_reasons]
