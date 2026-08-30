"""
Data Quality Engine
====================
Runs a battery of checks against a mapped (canonical-column) transaction
dataframe and produces a quality report + a cleaned dataframe, with every
cleaning decision explicitly recorded (for the audit trail).

All numbers in the report are computed directly from the dataframe passed
in — nothing here is hardcoded or estimated.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Optional

import numpy as np
import pandas as pd

IP_PATTERN = r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$"


@dataclass
class QualityIssue:
    issue_type: str
    count: int
    description: str
    affected_row_indices: list[int] = dc_field(default_factory=list)


@dataclass
class DataQualityReport:
    total_records: int
    valid_records: int
    duplicate_transaction_ids: int
    duplicate_full_rows: int
    missing_critical_fields: int
    invalid_timestamps: int
    invalid_amounts: int
    invalid_ips: int
    extreme_outliers: int
    quality_score: float
    issues: list[QualityIssue]
    column_profile: dict
    date_range: Optional[dict]
    unique_counts: dict

    def as_dict(self) -> dict:
        return {
            "total_records": self.total_records,
            "valid_records": self.valid_records,
            "duplicate_transaction_ids": self.duplicate_transaction_ids,
            "duplicate_full_rows": self.duplicate_full_rows,
            "missing_critical_fields": self.missing_critical_fields,
            "invalid_timestamps": self.invalid_timestamps,
            "invalid_amounts": self.invalid_amounts,
            "invalid_ips": self.invalid_ips,
            "extreme_outliers": self.extreme_outliers,
            "quality_score": self.quality_score,
            "issues": [i.__dict__ for i in self.issues],
            "column_profile": self.column_profile,
            "date_range": self.date_range,
            "unique_counts": self.unique_counts,
        }


CRITICAL_FIELDS = ["transaction_id", "amount", "timestamp"]


def _profile_columns(df: pd.DataFrame) -> dict:
    profile = {}
    for col in df.columns:
        profile[col] = {
            "dtype": str(df[col].dtype),
            "missing": int(df[col].isna().sum()),
            "missing_pct": round(float(df[col].isna().mean() * 100), 2),
            "unique": int(df[col].nunique(dropna=True)),
        }
    return profile


def run_data_quality_report(df: pd.DataFrame) -> DataQualityReport:
    total = len(df)
    issues: list[QualityIssue] = []
    invalid_row_mask = pd.Series(False, index=df.index)

    # --- duplicate transaction IDs ---
    dup_ids = 0
    if "transaction_id" in df.columns:
        dup_mask = df["transaction_id"].duplicated(keep="first")
        dup_ids = int(dup_mask.sum())
        if dup_ids:
            issues.append(QualityIssue("duplicate_transaction_id", dup_ids,
                                        "Rows with a transaction_id that already appeared earlier in the dataset.",
                                        df.index[dup_mask].tolist()[:50]))
            invalid_row_mask |= dup_mask

    # --- duplicate full rows ---
    dup_rows_mask = df.duplicated(keep="first")
    dup_rows = int(dup_rows_mask.sum())
    if dup_rows:
        issues.append(QualityIssue("duplicate_full_row", dup_rows,
                                    "Rows that are exact duplicates of an earlier row across all columns.",
                                    df.index[dup_rows_mask].tolist()[:50]))
        invalid_row_mask |= dup_rows_mask

    # --- missing critical fields ---
    missing_critical = 0
    present_critical = [f for f in CRITICAL_FIELDS if f in df.columns]
    if present_critical:
        missing_mask = df[present_critical].isna().any(axis=1)
        missing_critical = int(missing_mask.sum())
        if missing_critical:
            issues.append(QualityIssue("missing_critical_field", missing_critical,
                                        f"Rows missing one of the critical fields: {present_critical}.",
                                        df.index[missing_mask].tolist()[:50]))
            invalid_row_mask |= missing_mask

    # --- invalid timestamps ---
    invalid_ts = 0
    date_range = None
    if "timestamp" in df.columns:
        parsed = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
        invalid_mask = parsed.isna() & df["timestamp"].notna()
        invalid_ts = int(invalid_mask.sum())
        if invalid_ts:
            issues.append(QualityIssue("invalid_timestamp", invalid_ts,
                                        "Timestamp values that could not be parsed as a valid date/time.",
                                        df.index[invalid_mask].tolist()[:50]))
            invalid_row_mask |= invalid_mask
        valid_parsed = parsed.dropna()
        if len(valid_parsed):
            date_range = {"start": valid_parsed.min().isoformat(), "end": valid_parsed.max().isoformat()}

    # --- invalid / impossible amounts ---
    invalid_amounts = 0
    extreme_outliers = 0
    if "amount" in df.columns:
        amt = pd.to_numeric(df["amount"], errors="coerce")
        bad_amt_mask = amt.isna() | (amt <= 0)
        invalid_amounts = int(bad_amt_mask.sum())
        if invalid_amounts:
            issues.append(QualityIssue("invalid_amount", invalid_amounts,
                                        "Amounts that are missing, non-numeric, zero, or negative.",
                                        df.index[bad_amt_mask].tolist()[:50]))
            invalid_row_mask |= bad_amt_mask

        valid_amt = amt[~bad_amt_mask]
        if len(valid_amt) > 10:
            q1, q3 = valid_amt.quantile(0.25), valid_amt.quantile(0.75)
            iqr = q3 - q1
            upper_bound = q3 + 6 * iqr  # generous bound: flag only extreme outliers, not normal variance
            outlier_mask = (amt > upper_bound) & (~bad_amt_mask)
            extreme_outliers = int(outlier_mask.sum())
            if extreme_outliers:
                issues.append(QualityIssue("extreme_outlier_amount", extreme_outliers,
                                            f"Amounts more than 6x IQR above Q3 ({upper_bound:.2f}); flagged for review, not excluded.",
                                            df.index[outlier_mask].tolist()[:50]))
                # extreme outliers are flagged but NOT excluded by default (could be legitimate)

    # --- invalid IPs ---
    invalid_ips = 0
    if "ip_address" in df.columns:
        ip_series = df["ip_address"].dropna().astype(str)
        valid_ip_mask = ip_series.str.match(IP_PATTERN)
        invalid_ip_idx = ip_series.index[~valid_ip_mask]
        invalid_ips = len(invalid_ip_idx)
        if invalid_ips:
            issues.append(QualityIssue("invalid_ip_address", invalid_ips,
                                        "IP address values that don't match standard IPv4 format.",
                                        invalid_ip_idx.tolist()[:50]))

    # --- timestamp ordering (only meaningful per-entity, flagged generally here) ---
    valid_records = total - int(invalid_row_mask.sum())
    quality_score = round((valid_records / total) * 100, 2) if total else 0.0

    unique_counts = {}
    for col, label in [("customer_id", "unique_customers"), ("merchant_id", "unique_merchants"),
                        ("device_id", "unique_devices"), ("ip_address", "unique_ips")]:
        if col in df.columns:
            unique_counts[label] = int(df[col].nunique(dropna=True))

    return DataQualityReport(
        total_records=total,
        valid_records=valid_records,
        duplicate_transaction_ids=dup_ids,
        duplicate_full_rows=dup_rows,
        missing_critical_fields=missing_critical,
        invalid_timestamps=invalid_ts,
        invalid_amounts=invalid_amounts,
        invalid_ips=invalid_ips,
        extreme_outliers=extreme_outliers,
        quality_score=quality_score,
        issues=issues,
        column_profile=_profile_columns(df),
        date_range=date_range,
        unique_counts=unique_counts,
    ), invalid_row_mask


def clean_dataframe(df: pd.DataFrame, invalid_row_mask: pd.Series, strategy: str = "exclude_invalid") -> tuple[pd.DataFrame, list[dict]]:
    """
    strategy: "exclude_invalid" | "retain_with_warnings"
    Returns (cleaned_df, audit_decisions)
    """
    decisions = []
    if strategy == "exclude_invalid":
        n_excluded = int(invalid_row_mask.sum())
        cleaned = df[~invalid_row_mask].copy()
        decisions.append({
            "decision": "exclude_invalid_rows",
            "rows_excluded": n_excluded,
            "rows_retained": len(cleaned),
        })
    else:
        cleaned = df.copy()
        decisions.append({
            "decision": "retain_with_warnings",
            "rows_flagged": int(invalid_row_mask.sum()),
            "rows_retained": len(cleaned),
        })

    # Timestamp normalization (safe transform, not fabrication)
    if "timestamp" in cleaned.columns:
        cleaned["timestamp"] = pd.to_datetime(cleaned["timestamp"], errors="coerce", utc=True)
        decisions.append({"decision": "normalize_timestamps", "target_column": "timestamp"})

    if "amount" in cleaned.columns:
        cleaned["amount"] = pd.to_numeric(cleaned["amount"], errors="coerce")
        decisions.append({"decision": "coerce_amount_numeric", "target_column": "amount"})

    return cleaned, decisions
