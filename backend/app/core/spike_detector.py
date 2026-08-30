"""
Fraud Spike Detector (signature feature)
==========================================
Compares a rolling baseline fraud/risk rate against a recent window and
flags statistically significant increases, then explains WHY using the
dominant signals actually present in the spiking transactions.

Since ground-truth fraud labels may not exist on uploaded datasets, this
uses `risk_score >= HIGH_RISK_THRESHOLD` as the working definition of
"suspicious" when `is_fraud` is unavailable, and clearly labels which
definition was used.

All statistics (rates, percentage increase, exposure, dominant signals) are
computed directly from the dataframe — nothing is templated or hardcoded.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from datetime import timedelta

import numpy as np
import pandas as pd
from scipy import stats

HIGH_RISK_THRESHOLD = 60  # risk_band HIGH/CRITICAL cutoff, used as suspicious-transaction proxy when no label


@dataclass
class FraudSpike:
    spike_id: str
    dimension: str          # "overall" | "merchant" | "device" | "location" | "payment_method" | "account_age"
    dimension_value: str
    window_start: str
    window_end: str
    baseline_rate: float
    current_rate: float
    pct_increase: float
    affected_transaction_count: int
    baseline_transaction_count: int
    exposure: float
    dominant_signals: list[dict]
    severity: str
    confidence: float
    narrative: str

    def as_dict(self) -> dict:
        return self.__dict__


def _label_col_and_definition(df: pd.DataFrame) -> tuple[str, str]:
    if "is_fraud" in df.columns and df["is_fraud"].notna().sum() > 0 and df["is_fraud"].nunique() > 1:
        return "is_fraud", "confirmed fraud label"
    elif "risk_band" in df.columns:
        return "_is_suspicious_proxy", f"risk_score >= {HIGH_RISK_THRESHOLD} (no ground-truth labels available)"
    else:
        return None, "no suitable signal available"


def _severity_from_pct_increase(pct: float, confidence: float) -> str:
    if confidence < 0.9:
        return "low"
    if pct >= 400:
        return "critical"
    if pct >= 150:
        return "high"
    if pct >= 50:
        return "medium"
    return "low"


def detect_spikes(df: pd.DataFrame, baseline_days: int = 7, recent_hours: int = 24,
                   min_recent_transactions: int = 10) -> dict:
    """
    Splits the dataset's time range into a rolling baseline window and a
    recent window, computes fraud/suspicious rate in each, and runs a
    two-proportion z-test for statistical significance.
    """
    if "timestamp" not in df.columns:
        return {"spikes": [], "message": "Timestamp column unavailable; spike detection requires temporal data."}

    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
    df = df.dropna(subset=["timestamp"])
    if df.empty:
        return {"spikes": [], "message": "No valid timestamps available."}

    label_col, definition = _label_col_and_definition(df)
    if label_col is None:
        return {"spikes": [], "message": "No fraud label or risk score available for spike detection."}

    if label_col == "_is_suspicious_proxy":
        df[label_col] = (df["risk_score"] >= HIGH_RISK_THRESHOLD).astype(int)

    max_ts = df["timestamp"].max()
    recent_start = max_ts - timedelta(hours=recent_hours)
    baseline_start = recent_start - timedelta(days=baseline_days)

    recent_df = df[df["timestamp"] >= recent_start]
    baseline_df = df[(df["timestamp"] >= baseline_start) & (df["timestamp"] < recent_start)]

    if len(recent_df) < min_recent_transactions or len(baseline_df) < min_recent_transactions:
        return {"spikes": [], "message": f"Insufficient data volume for reliable spike detection "
                                          f"(recent={len(recent_df)}, baseline={len(baseline_df)} transactions; "
                                          f"need >= {min_recent_transactions} each)."}

    spikes = []
    overall_spike = _evaluate_window(df, baseline_df, recent_df, label_col, "overall", "all_transactions",
                                      baseline_start, recent_start, max_ts, definition)
    if overall_spike:
        spikes.append(overall_spike)

    # dimensional breakdowns
    for dim_col, dim_name in [("merchant_id", "merchant"), ("device_id", "device"),
                               ("country", "location")]:
        if dim_col not in df.columns:
            continue
        for value in recent_df[dim_col].dropna().unique():
            recent_slice = recent_df[recent_df[dim_col] == value]
            baseline_slice = baseline_df[baseline_df[dim_col] == value]
            if len(recent_slice) < 5 or len(baseline_slice) < 3:
                continue
            spike = _evaluate_window(df, baseline_slice, recent_slice, label_col, dim_name, str(value),
                                      baseline_start, recent_start, max_ts, definition)
            if spike:
                spikes.append(spike)

    spikes.sort(key=lambda s: s.pct_increase, reverse=True)
    return {
        "spikes": [s.as_dict() for s in spikes],
        "definition_used": definition,
        "baseline_window": {"start": baseline_start.isoformat(), "end": recent_start.isoformat()},
        "recent_window": {"start": recent_start.isoformat(), "end": max_ts.isoformat()},
    }


def _evaluate_window(full_df, baseline_slice, recent_slice, label_col, dimension, dimension_value,
                      baseline_start, recent_start, max_ts, definition) -> FraudSpike | None:
    n_baseline = len(baseline_slice)
    n_recent = len(recent_slice)
    baseline_events = int(baseline_slice[label_col].sum())
    recent_events = int(recent_slice[label_col].sum())

    baseline_rate = baseline_events / n_baseline if n_baseline else 0.0
    current_rate = recent_events / n_recent if n_recent else 0.0

    if current_rate <= baseline_rate or recent_events == 0:
        return None

    # Two-proportion z-test for statistical significance
    count = np.array([recent_events, baseline_events])
    nobs = np.array([n_recent, n_baseline])
    pooled_p = count.sum() / nobs.sum()
    if pooled_p in (0, 1):
        z, p_value = 0.0, 1.0
    else:
        se = np.sqrt(pooled_p * (1 - pooled_p) * (1 / n_recent + 1 / n_baseline))
        z = (current_rate - baseline_rate) / se if se > 0 else 0.0
        p_value = 2 * (1 - stats.norm.cdf(abs(z)))

    confidence = 1 - p_value
    if confidence < 0.8:  # not statistically significant enough to report
        return None

    pct_increase = ((current_rate - baseline_rate) / baseline_rate * 100) if baseline_rate > 0 else float("inf")
    pct_increase_display = round(pct_increase, 1) if pct_increase != float("inf") else 999.9

    # Exposure: sum of amounts for suspicious transactions in the recent window
    suspicious_recent = recent_slice[recent_slice[label_col] == 1]
    exposure = float(suspicious_recent["amount"].sum()) if "amount" in suspicious_recent.columns else 0.0

    # Dominant signals: what fraction of suspicious recent txns share a trait
    dominant_signals = []
    if "feat_is_new_device" in suspicious_recent.columns and len(suspicious_recent):
        pct_new_device = suspicious_recent["feat_is_new_device"].mean() * 100
        if pct_new_device >= 30:
            dominant_signals.append({"signal": "new_device", "pct_of_suspicious_transactions": round(pct_new_device, 1)})
    if "country" in suspicious_recent.columns and len(suspicious_recent):
        top_country = suspicious_recent["country"].value_counts()
        if len(top_country):
            pct = top_country.iloc[0] / len(suspicious_recent) * 100
            if pct >= 30:
                dominant_signals.append({"signal": f"country={top_country.index[0]}", "pct_of_suspicious_transactions": round(pct, 1)})
    if "device_id" in suspicious_recent.columns and len(suspicious_recent):
        top_device = suspicious_recent["device_id"].value_counts()
        if len(top_device) and top_device.iloc[0] >= 3:
            device_exposure = suspicious_recent[suspicious_recent["device_id"] == top_device.index[0]]["amount"].sum() if "amount" in suspicious_recent.columns else 0
            dominant_signals.append({"signal": f"device_cluster={top_device.index[0]}",
                                      "transaction_count": int(top_device.iloc[0]),
                                      "exposure": round(float(device_exposure), 2)})

    narrative_parts = [
        f"{'Fraud' if label_col == 'is_fraud' else 'High-risk transaction'} rate for {dimension_value} "
        f"increased from {baseline_rate*100:.1f}% to {current_rate*100:.1f}% "
        f"({pct_increase_display}% relative increase, confidence {confidence*100:.1f}%)."
    ]
    for sig in dominant_signals:
        if "pct_of_suspicious_transactions" in sig:
            narrative_parts.append(f"{sig['pct_of_suspicious_transactions']:.0f}% of suspicious transactions involve {sig['signal']}.")
        elif "exposure" in sig:
            narrative_parts.append(f"{sig['signal']} accounts for {sig['transaction_count']} transactions and \u20b9{sig['exposure']:,.0f} potential exposure.")

    severity = _severity_from_pct_increase(pct_increase if pct_increase != float("inf") else 999, confidence)

    return FraudSpike(
        spike_id=f"SPK-{dimension.upper()}-{abs(hash(dimension_value)) % 100000}",
        dimension=dimension,
        dimension_value=str(dimension_value),
        window_start=recent_start.isoformat(),
        window_end=max_ts.isoformat(),
        baseline_rate=round(baseline_rate, 4),
        current_rate=round(current_rate, 4),
        pct_increase=pct_increase_display,
        affected_transaction_count=recent_events,
        baseline_transaction_count=n_baseline,
        exposure=round(exposure, 2),
        dominant_signals=dominant_signals,
        severity=severity,
        confidence=round(confidence, 4),
        narrative=" ".join(narrative_parts),
    )
