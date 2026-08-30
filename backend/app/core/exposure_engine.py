"""
Financial Exposure & Cost-Sensitive Evaluation Engine
========================================================
Calculates dashboard-level financial figures purely from transaction data
and (where available) model predictions at a given threshold. Also runs
threshold sweep analysis with configurable business-cost assumptions.

Never fabricates values. If `is_fraud` is unavailable, financial-exposure
figures based on "true" fraud are replaced with figures based on the
risk-score proxy, and this is clearly labeled.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field

import numpy as np
import pandas as pd


@dataclass
class BusinessAssumptions:
    margin_percentage: float = 0.05       # used to estimate false-positive cost as lost margin on blocked legit txns
    customer_impact_cost: float = 2.0     # flat cost per falsely-blocked legitimate customer (friction/churn proxy)
    review_cost_per_case: float = 3.0     # analyst cost per manual review case


def compute_exposure_summary(df: pd.DataFrame) -> dict:
    """Dashboard-level totals. Uses is_fraud if available, else risk_band proxy."""
    total_value = float(df["amount"].sum()) if "amount" in df.columns else 0.0
    total_txns = len(df)

    has_labels = "is_fraud" in df.columns and df["is_fraud"].nunique() > 1
    definition = "confirmed fraud label" if has_labels else "risk_band HIGH/CRITICAL proxy (no ground-truth labels)"

    if has_labels:
        fraud_mask = df["is_fraud"] == 1
    elif "risk_band" in df.columns:
        fraud_mask = df["risk_band"].isin(["HIGH", "CRITICAL"])
    else:
        fraud_mask = pd.Series(False, index=df.index)

    fraud_count = int(fraud_mask.sum())
    fraud_value = float(df.loc[fraud_mask, "amount"].sum()) if "amount" in df.columns else 0.0
    fraud_rate = fraud_count / total_txns if total_txns else 0.0

    # "Detected" = flagged by risk_band as HIGH/CRITICAL (i.e., system would have caught it)
    if "risk_band" in df.columns:
        detected_mask = df["risk_band"].isin(["HIGH", "CRITICAL"])
        detected_fraud_mask = detected_mask & fraud_mask
        missed_fraud_mask = (~detected_mask) & fraud_mask
        blocked_legit_mask = detected_mask & (~fraud_mask)

        detected_fraud_value = float(df.loc[detected_fraud_mask, "amount"].sum()) if "amount" in df.columns else 0.0
        missed_fraud_value = float(df.loc[missed_fraud_mask, "amount"].sum()) if "amount" in df.columns else 0.0
        blocked_legit_value = float(df.loc[blocked_legit_mask, "amount"].sum()) if "amount" in df.columns else 0.0
        estimated_prevented_loss = detected_fraud_value
    else:
        detected_fraud_value = missed_fraud_value = blocked_legit_value = estimated_prevented_loss = 0.0

    return {
        "definition_used": definition,
        "total_transaction_value": round(total_value, 2),
        "total_transactions": total_txns,
        "potential_fraud_exposure": round(fraud_value, 2),
        "fraud_count": fraud_count,
        "fraud_rate": round(fraud_rate, 4),
        "detected_fraud_value": round(detected_fraud_value, 2),
        "missed_fraud_value": round(missed_fraud_value, 2),
        "blocked_legitimate_value": round(blocked_legit_value, 2),
        "estimated_prevented_loss": round(estimated_prevented_loss, 2),
    }


def evaluate_threshold(df_test: pd.DataFrame, threshold: float, assumptions: BusinessAssumptions) -> dict:
    """
    Cost-sensitive evaluation at a single threshold, on a dataframe that has
    `is_fraud` (ground truth) and `fraud_probability` (model score) columns,
    ideally the held-out test set.
    """
    y = df_test["is_fraud"].astype(int)
    proba = df_test["fraud_probability"]
    amount = df_test["amount"] if "amount" in df_test.columns else pd.Series(0, index=df_test.index)

    pred = (proba >= threshold).astype(int)

    tp_mask = (pred == 1) & (y == 1)
    fp_mask = (pred == 1) & (y == 0)
    fn_mask = (pred == 0) & (y == 1)
    tn_mask = (pred == 0) & (y == 0)

    tp, fp, fn, tn = int(tp_mask.sum()), int(fp_mask.sum()), int(fn_mask.sum()), int(tn_mask.sum())

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    fraud_captured_value = float(amount[tp_mask].sum())
    legitimate_blocked_value = float(amount[fp_mask].sum())
    missed_exposure = float(amount[fn_mask].sum())

    false_positive_cost = legitimate_blocked_value * assumptions.margin_percentage \
        + fp * assumptions.customer_impact_cost
    review_cost = (tp + fp) * assumptions.review_cost_per_case  # every flagged txn needs review
    net_benefit = fraud_captured_value - false_positive_cost - review_cost

    return {
        "threshold": threshold,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "fraud_captured_count": tp,
        "fraud_captured_value": round(fraud_captured_value, 2),
        "legitimate_blocked_count": fp,
        "legitimate_blocked_value": round(legitimate_blocked_value, 2),
        "missed_exposure_count": fn,
        "missed_exposure_value": round(missed_exposure, 2),
        "false_positive_cost": round(false_positive_cost, 2),
        "review_cost": round(review_cost, 2),
        "net_benefit": round(net_benefit, 2),
    }


def threshold_sweep(df_test: pd.DataFrame, assumptions: BusinessAssumptions,
                     thresholds: list[float] = None) -> dict:
    thresholds = thresholds or [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
    if "is_fraud" not in df_test.columns or df_test["is_fraud"].nunique() < 2:
        return {"results": [], "recommended_threshold": None,
                "message": "Threshold sweep requires held-out ground-truth labels."}

    results = [evaluate_threshold(df_test, t, assumptions) for t in thresholds]
    best = max(results, key=lambda r: r["net_benefit"])

    return {
        "results": results,
        "recommended_threshold": best["threshold"],
        "recommendation_reason": f"Threshold {best['threshold']} maximizes net benefit "
                                  f"(₹{best['net_benefit']:,.0f}) given the configured cost assumptions "
                                  f"(margin={assumptions.margin_percentage*100:.1f}%, "
                                  f"customer impact cost=₹{assumptions.customer_impact_cost}, "
                                  f"review cost=₹{assumptions.review_cost_per_case}/case).",
        "assumptions": assumptions.__dict__,
    }
