"""
Feature Engineering Pipeline
=============================
Builds ML-ready features from the cleaned canonical transaction dataframe.

CRITICAL RULE: a feature is only computed if its source columns are actually
present. If a needed column is missing, the feature is simply omitted from
the output (and recorded in `unavailable_features`) rather than fabricated
with a placeholder value.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _expanding_historical_nunique(df: pd.DataFrame, group_col: str, value_col: str) -> pd.Series:
    """
    For each row, counts the number of DISTINCT values of `value_col` seen so
    far (strictly before the current row) within the same `group_col` group.
    E.g. "how many distinct customer accounts has this device been used by,
    before this transaction" - a legitimate, non-leaking entity-linking signal.
    Implemented with a running set per group; O(n) single pass.
    """
    df = df.reset_index(drop=True)
    seen: dict = {}
    result = np.empty(len(df), dtype=float)
    group_vals = df[group_col].values
    value_vals = df[value_col].values
    for i in range(len(df)):
        g = group_vals[i]
        v = value_vals[i]
        s = seen.setdefault(g, set())
        result[i] = len(s)
        if pd.notna(v):
            s.add(v)
    return pd.Series(result, index=df.index)


def _expanding_historical_rate(df: pd.DataFrame, group_col: str, label_col: str) -> pd.Series:
    """
    Computes, for each row, the mean of `label_col` among all PRIOR rows
    (strictly before the current row, by position in the already-chronologically-
    sorted dataframe) sharing the same `group_col` value. The current row's own
    label is never included in its own feature value - this is what prevents
    target leakage. Rows with no prior history for their group get NaN
    (filled with 0 by the caller / model input step), which correctly reflects
    "no historical information available yet".
    """
    df = df.reset_index(drop=True)
    cum_sum = df.groupby(group_col)[label_col].cumsum() - df[label_col]
    cum_count = df.groupby(group_col).cumcount()
    with np.errstate(invalid="ignore", divide="ignore"):
        rate = cum_sum / cum_count.replace(0, np.nan)
    return rate


def build_features(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], list[str]]:
    """
    Returns (df_with_features, available_features, unavailable_features)
    """
    out = df.copy()
    available: list[str] = []
    unavailable: list[str] = []

    has = lambda c: c in out.columns and out[c].notna().any()

    # Ensure timestamp is datetime for time-based features
    if has("timestamp"):
        out["timestamp"] = pd.to_datetime(out["timestamp"], errors="coerce", utc=True)
        out = out.sort_values("timestamp").reset_index(drop=True)

    # ---------------- Transaction-level ----------------
    if has("amount"):
        out["feat_log_amount"] = np.log1p(out["amount"].clip(lower=0))
        available.append("feat_log_amount")
    else:
        unavailable.append("feat_log_amount")

    # NOTE: deviation-from-average features use an EXPANDING (historical-only)
    # mean/std, not the whole-group mean, so a transaction is only compared
    # against behavior seen BEFORE it - avoiding leakage from future transactions.
    if has("amount") and has("customer_id"):
        grp = out.groupby("customer_id")["amount"]
        cust_avg = grp.transform(lambda s: s.expanding().mean().shift(1))
        cust_std = grp.transform(lambda s: s.expanding().std().shift(1))
        out["feat_amount_dev_from_customer_avg"] = (out["amount"] - cust_avg) / cust_std.replace(0, np.nan).fillna(1)
        available.append("feat_amount_dev_from_customer_avg")
    else:
        unavailable.append("feat_amount_dev_from_customer_avg")

    if has("amount") and has("merchant_id"):
        grp = out.groupby("merchant_id")["amount"]
        merch_avg = grp.transform(lambda s: s.expanding().mean().shift(1))
        merch_std = grp.transform(lambda s: s.expanding().std().shift(1))
        out["feat_amount_dev_from_merchant_avg"] = (out["amount"] - merch_avg) / merch_std.replace(0, np.nan).fillna(1)
        available.append("feat_amount_dev_from_merchant_avg")
    else:
        unavailable.append("feat_amount_dev_from_merchant_avg")

    if has("customer_id"):
        out["feat_customer_txn_count"] = out.groupby("customer_id").cumcount() + 1
        available.append("feat_customer_txn_count")
    else:
        unavailable.append("feat_customer_txn_count")

    # ---------------- Velocity features ----------------
    # Reset to a clean unique RangeIndex before any rolling-by-group operation,
    # since duplicate timestamps make pandas' index-based rolling reindex fail.
    out = out.reset_index(drop=True)

    if has("timestamp") and has("customer_id"):
        amount_col = out["amount"] if has("amount") else pd.Series(1, index=out.index)
        tmp = pd.DataFrame({
            "customer_id": out["customer_id"].values,
            "timestamp": out["timestamp"].values,
            "amount": amount_col.values,
            "_orig_idx": out.index,
        })
        for window, label in [("1min", "1m"), ("5min", "5m"), ("15min", "15m"), ("1h", "1h"), ("24h", "24h")]:
            colname = f"feat_velocity_{label}"
            tmp_sorted = tmp.sort_values(["customer_id", "timestamp"])
            counts = (
                tmp_sorted.set_index("timestamp")
                .groupby("customer_id")["amount"]
                .rolling(window, closed="left")
                .count()
            )
            counts = counts.reset_index(level=0, drop=True).fillna(0)
            tmp_sorted = tmp_sorted.reset_index(drop=True)
            tmp_sorted[colname] = counts.values
            merged_back = tmp_sorted.set_index("_orig_idx")[colname].reindex(out.index)
            out[colname] = merged_back.values
            available.append(colname)
    else:
        unavailable.extend([f"feat_velocity_{l}" for l in ["1m", "5m", "15m", "1h", "24h"]])

    if has("payment_status") and has("customer_id") and has("timestamp"):
        tmp = pd.DataFrame({
            "customer_id": out["customer_id"].values,
            "timestamp": out["timestamp"].values,
            "_is_failed": (out["payment_status"] == "failed").astype(int).values,
            "_orig_idx": out.index,
        }).sort_values(["customer_id", "timestamp"])
        rolled = (
            tmp.set_index("timestamp")
            .groupby("customer_id")["_is_failed"]
            .rolling("1h", closed="left").sum()
            .reset_index(level=0, drop=True).fillna(0)
        )
        tmp = tmp.reset_index(drop=True)
        tmp["feat_failed_attempts_1h"] = rolled.values
        merged_back = tmp.set_index("_orig_idx")["feat_failed_attempts_1h"].reindex(out.index)
        out["feat_failed_attempts_1h"] = merged_back.values
        available.append("feat_failed_attempts_1h")
    else:
        unavailable.append("feat_failed_attempts_1h")

    # ---------------- Device / IP entity features ----------------
    # NOTE ON LEAKAGE: entity-count features (accounts-per-device, txn-count-per-
    # device, etc) must only count PRIOR transactions relative to the current
    # row, not the whole dataset. A whole-dataset nunique()/count() tells the
    # model "this device will eventually be shared by N accounts" - information
    # that is not actually available at the time this transaction occurs, and
    # which trivially reveals fraud rings (whose whole signature IS a device
    # ending up shared by many accounts). Fraud-rate features already used a
    # historical-only expanding window; these entity-count features now do too.
    if has("device_id") and has("customer_id"):
        out["feat_accounts_per_device"] = _expanding_historical_nunique(out, "device_id", "customer_id")
        available.append("feat_accounts_per_device")
        out["feat_device_txn_count"] = out.groupby("device_id").cumcount()
        available.append("feat_device_txn_count")
    else:
        unavailable.extend(["feat_accounts_per_device", "feat_device_txn_count"])

    if has("device_id") and has("is_fraud"):
        out["feat_device_fraud_rate"] = _expanding_historical_rate(out, "device_id", "is_fraud")
        available.append("feat_device_fraud_rate")
    else:
        unavailable.append("feat_device_fraud_rate")

    if has("ip_address") and has("customer_id"):
        out["feat_accounts_per_ip"] = _expanding_historical_nunique(out, "ip_address", "customer_id")
        available.append("feat_accounts_per_ip")
        out["feat_ip_txn_count"] = out.groupby("ip_address").cumcount()
        available.append("feat_ip_txn_count")
    else:
        unavailable.extend(["feat_accounts_per_ip", "feat_ip_txn_count"])

    if has("ip_address") and has("is_fraud"):
        out["feat_ip_fraud_rate"] = _expanding_historical_rate(out, "ip_address", "is_fraud")
        available.append("feat_ip_fraud_rate")
    else:
        unavailable.append("feat_ip_fraud_rate")

    # ---------------- New device / account indicators ----------------
    if has("device_id") and has("customer_id") and has("timestamp"):
        first_seen = out.groupby("device_id")["timestamp"].transform("min")
        out["feat_is_new_device"] = (out["timestamp"] == first_seen).astype(int)
        available.append("feat_is_new_device")
    else:
        unavailable.append("feat_is_new_device")

    if has("account_age_days"):
        out["feat_account_age_days"] = pd.to_numeric(out["account_age_days"], errors="coerce")
        available.append("feat_account_age_days")
        out["feat_new_account_high_value"] = (
            (out["feat_account_age_days"] <= 3) & (out.get("amount", 0) > out.get("amount", pd.Series([0])).median() * 3)
        ).astype(int) if has("amount") else 0
        available.append("feat_new_account_high_value")
    else:
        unavailable.extend(["feat_account_age_days", "feat_new_account_high_value"])

    # ---------------- Time features ----------------
    if has("timestamp"):
        out["feat_hour"] = out["timestamp"].dt.hour
        out["feat_is_weekend"] = out["timestamp"].dt.dayofweek.isin([5, 6]).astype(int)
        available.extend(["feat_hour", "feat_is_weekend"])
    else:
        unavailable.extend(["feat_hour", "feat_is_weekend"])

    # ---------------- Location deviation ----------------
    if has("country") and has("customer_id"):
        primary_country = out.groupby("customer_id")["country"].transform(lambda s: s.mode().iloc[0] if len(s.mode()) else s.iloc[0])
        out["feat_unusual_country"] = (out["country"] != primary_country).astype(int)
        available.append("feat_unusual_country")
    else:
        unavailable.append("feat_unusual_country")

    return out, sorted(set(available)), sorted(set(unavailable))
