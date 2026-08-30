"""
ML Detection Engine
=====================
- If ground-truth fraud labels (`is_fraud`) are present: trains a supervised
  Logistic Regression baseline with a strictly CHRONOLOGICAL 60/20/20
  train/validation/test split (no shuffling, no future leakage).
- If labels are absent: falls back to unsupervised mode (Isolation Forest +
  robust z-score statistics) and explicitly tells the caller that supervised
  metrics cannot be computed. No precision/recall is ever fabricated in this
  mode.

Also always runs Isolation Forest anomaly detection regardless of label
availability, since it's complementary signal.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import (
    precision_score, recall_score, f1_score, roc_auc_score,
    average_precision_score, confusion_matrix, precision_recall_curve,
)

FEATURE_PREFIX = "feat_"


@dataclass
class SupervisedResult:
    mode: str  # "supervised"
    model_type: str
    feature_columns: list[str]
    train_size: int
    val_size: int
    test_size: int
    train_fraud_count: int
    val_fraud_count: int
    test_fraud_count: int
    test_metrics: dict
    threshold_used: float
    trained_at: str
    fraud_probability: np.ndarray = dc_field(repr=False, default=None)
    test_indices: np.ndarray = dc_field(repr=False, default=None)
    model: object = dc_field(repr=False, default=None)
    scaler: object = dc_field(repr=False, default=None)


@dataclass
class UnsupervisedResult:
    mode: str  # "unsupervised"
    message: str
    feature_columns: list[str]
    anomaly_score: np.ndarray = dc_field(repr=False, default=None)


def _get_feature_columns(df: pd.DataFrame) -> list[str]:
    cols = [c for c in df.columns if c.startswith(FEATURE_PREFIX)]
    # drop columns that are entirely NaN or constant (uninformative / unsafe for scaling)
    usable = []
    for c in cols:
        s = df[c]
        if s.notna().sum() == 0:
            continue
        if s.nunique(dropna=True) <= 1:
            continue
        usable.append(c)
    return usable


def run_anomaly_detection(df: pd.DataFrame, feature_columns: list[str], contamination: float = 0.05) -> np.ndarray:
    """Isolation Forest anomaly score, normalized to 0-100 (higher = more anomalous)."""
    X = df[feature_columns].fillna(df[feature_columns].median())
    if len(X) < 10 or X.shape[1] == 0:
        return np.zeros(len(df))
    iso = IsolationForest(n_estimators=200, contamination=contamination, random_state=42)
    iso.fit(X)
    raw_scores = -iso.score_samples(X)  # higher = more anomalous
    lo, hi = raw_scores.min(), raw_scores.max()
    if hi - lo < 1e-9:
        return np.zeros(len(df))
    normalized = (raw_scores - lo) / (hi - lo) * 100
    return normalized


def run_detection(df: pd.DataFrame, threshold: float = 0.5) -> tuple[pd.DataFrame, SupervisedResult | UnsupervisedResult]:
    """
    df must be sorted chronologically already (by timestamp) and contain
    feature_* columns. Returns (df_with_scores, result_metadata).
    """
    feature_columns = _get_feature_columns(df)
    df = df.copy()

    has_labels = "is_fraud" in df.columns and df["is_fraud"].notna().sum() > 0 and df["is_fraud"].nunique() > 1

    # Always run anomaly detection
    anomaly_scores = run_anomaly_detection(df, feature_columns)
    df["anomaly_score"] = anomaly_scores

    if not has_labels:
        df["fraud_probability"] = np.nan
        result = UnsupervisedResult(
            mode="unsupervised",
            message="Ground-truth fraud labels are unavailable. Supervised performance metrics cannot be calculated. "
                    "Risk scoring falls back to anomaly detection and rule-based signals only.",
            feature_columns=feature_columns,
        )
        return df, result

    # Chronological split: assumes df already sorted by timestamp
    n = len(df)
    train_end = int(n * 0.6)
    val_end = int(n * 0.8)

    train_df = df.iloc[:train_end]
    val_df = df.iloc[train_end:val_end]
    test_df = df.iloc[val_end:]

    X_train = train_df[feature_columns].fillna(0)
    y_train = train_df["is_fraud"].astype(int)
    X_val = val_df[feature_columns].fillna(0)
    y_val = val_df["is_fraud"].astype(int)
    X_test = test_df[feature_columns].fillna(0)
    y_test = test_df["is_fraud"].astype(int)

    if y_train.nunique() < 2:
        # degenerate case: training window has only one class (e.g. tiny dataset)
        df["fraud_probability"] = np.nan
        result = UnsupervisedResult(
            mode="unsupervised",
            message="Training split contains only one class after chronological splitting "
                    "(insufficient fraud examples in the earliest 60% of data). "
                    "Supervised metrics cannot be reliably calculated; falling back to anomaly/rule signals.",
            feature_columns=feature_columns,
        )
        return df, result

    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_val_s = scaler.transform(X_val)
    X_test_s = scaler.transform(X_test)

    model = LogisticRegression(max_iter=1000, class_weight="balanced")
    model.fit(X_train_s, y_train)

    # Score the FULL dataset for downstream use (risk scores for every transaction)
    X_full_s = scaler.transform(df[feature_columns].fillna(0))
    full_proba = model.predict_proba(X_full_s)[:, 1]
    df["fraud_probability"] = full_proba

    test_proba = model.predict_proba(X_test_s)[:, 1]
    test_pred = (test_proba >= threshold).astype(int)

    cm = confusion_matrix(y_test, test_pred, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel() if cm.size == 4 else (0, 0, 0, 0)

    test_metrics = {
        "precision": float(precision_score(y_test, test_pred, zero_division=0)),
        "recall": float(recall_score(y_test, test_pred, zero_division=0)),
        "f1": float(f1_score(y_test, test_pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_test, test_proba)) if y_test.nunique() > 1 else None,
        "pr_auc": float(average_precision_score(y_test, test_proba)) if y_test.nunique() > 1 else None,
        "false_positive_rate": float(fp / (fp + tn)) if (fp + tn) > 0 else None,
        "false_negative_rate": float(fn / (fn + tp)) if (fn + tp) > 0 else None,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }

    result = SupervisedResult(
        mode="supervised",
        model_type="logistic_regression",
        feature_columns=feature_columns,
        train_size=len(train_df),
        val_size=len(val_df),
        test_size=len(test_df),
        train_fraud_count=int(y_train.sum()),
        val_fraud_count=int(y_val.sum()),
        test_fraud_count=int(y_test.sum()),
        test_metrics=test_metrics,
        threshold_used=threshold,
        trained_at=datetime.now(timezone.utc).isoformat(),
        fraud_probability=full_proba,
        test_indices=test_df.index.values,
        model=model,
        scaler=scaler,
    )
    return df, result


def compute_pr_curve(df_test: pd.DataFrame, y_col: str, proba_col: str) -> dict:
    y = df_test[y_col].astype(int)
    proba = df_test[proba_col]
    if y.nunique() < 2:
        return {"precisions": [], "recalls": [], "thresholds": []}
    precisions, recalls, thresholds = precision_recall_curve(y, proba)
    return {
        "precisions": precisions.tolist(),
        "recalls": recalls.tolist(),
        "thresholds": thresholds.tolist(),
    }
