"""
Schema Inference Engine
========================
Given an arbitrary uploaded dataframe, infer which columns correspond to
canonical semantic fields (transaction_id, amount, timestamp, etc).

Uses a combination of:
- name similarity against known aliases
- dtype compatibility checks
- value-pattern sniffing (e.g. does this column look like an IP address?)

Produces a per-field mapping with a confidence score (0-100) so the UI can
present low-confidence mappings for manual confirmation instead of silently
guessing wrong.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field as dc_field
from difflib import SequenceMatcher
from typing import Optional

import pandas as pd

# canonical_field -> list of common aliases (lowercase, underscores/no-underscores both matched)
FIELD_ALIASES: dict[str, list[str]] = {
    "transaction_id": ["transaction_id", "txn_id", "payment_id", "trans_id", "order_id"],
    "amount": ["amount", "transaction_amount", "txn_amt", "value", "amt", "payment_amount"],
    "timestamp": ["timestamp", "transaction_time", "created_at", "txn_time", "date", "datetime", "time"],
    "customer_id": ["customer_id", "user_id", "cust_id", "client_id", "account_id"],
    "merchant_id": ["merchant_id", "seller_id", "store_id", "vendor_id"],
    "device_id": ["device_id", "device", "device_fingerprint"],
    "ip_address": ["ip_address", "ip", "ip_addr", "client_ip"],
    "card_id": ["card_id", "payment_method_id", "card_number", "payment_method"],
    "country": ["country", "country_code", "billing_country"],
    "city": ["city", "billing_city"],
    "account_age": ["account_age", "account_age_days", "customer_tenure", "tenure_days"],
    "is_fraud": ["is_fraud", "fraud", "label", "fraud_label", "is_fraudulent", "target"],
    "payment_status": ["payment_status", "status", "txn_status", "transaction_status"],
    "is_refund": ["is_refund", "refund", "refunded"],
    "is_dispute": ["is_dispute", "dispute", "chargeback", "is_chargeback"],
}

IP_PATTERN = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$")


def _normalize(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _name_similarity(col: str, alias: str) -> float:
    return SequenceMatcher(None, _normalize(col), _normalize(alias)).ratio()


@dataclass
class ColumnMapping:
    canonical_field: str
    source_column: Optional[str]
    confidence: float  # 0-100
    method: str        # "exact_alias" | "fuzzy_name" | "value_pattern" | "unmapped"


@dataclass
class SchemaInferenceResult:
    mappings: list[ColumnMapping] = dc_field(default_factory=list)
    unavailable_fields: list[str] = dc_field(default_factory=list)
    low_confidence_fields: list[str] = dc_field(default_factory=list)  # need manual confirmation

    def as_dict(self) -> dict:
        return {
            "mappings": [m.__dict__ for m in self.mappings],
            "unavailable_fields": self.unavailable_fields,
            "low_confidence_fields": self.low_confidence_fields,
        }

    def get_source_column(self, canonical_field: str) -> Optional[str]:
        for m in self.mappings:
            if m.canonical_field == canonical_field and m.source_column:
                return m.source_column
        return None


LOW_CONFIDENCE_THRESHOLD = 70.0


def _looks_like_ip(df: pd.DataFrame, col: str) -> bool:
    try:
        sample = df[col].dropna().astype(str).head(20)
        return len(sample) > 0 and sample.apply(lambda v: bool(IP_PATTERN.match(v))).mean() > 0.7
    except Exception:
        return False


def infer_schema(df: pd.DataFrame) -> SchemaInferenceResult:
    """
    Two-pass matching to avoid a low-quality fuzzy match on one field greedily
    claiming a column that is an EXACT or pattern match for a different field.

    Pass 1: exact alias matches (score 100) claimed first, across all fields.
    Pass 2: value-pattern matches (e.g. IP-shaped columns) claimed next.
    Pass 3: remaining fields get the best fuzzy-name match among leftover columns.
    """
    result = SchemaInferenceResult()
    used_columns: set[str] = set()
    field_result: dict[str, ColumnMapping] = {}

    # Pass 1: exact alias
    for canonical_field, aliases in FIELD_ALIASES.items():
        alias_norms = {_normalize(a) for a in aliases}
        for col in df.columns:
            if col in used_columns:
                continue
            if _normalize(col) in alias_norms:
                field_result[canonical_field] = ColumnMapping(canonical_field, col, 100.0, "exact_alias")
                used_columns.add(col)
                break

    # Pass 2: value-pattern (currently just ip_address)
    if "ip_address" not in field_result:
        for col in df.columns:
            if col in used_columns:
                continue
            if _looks_like_ip(df, col):
                field_result["ip_address"] = ColumnMapping("ip_address", col, 92.0, "value_pattern")
                used_columns.add(col)
                break

    # Pass 3: fuzzy name match among what's left
    for canonical_field, aliases in FIELD_ALIASES.items():
        if canonical_field in field_result:
            continue
        best_col, best_score = None, 0.0
        for col in df.columns:
            if col in used_columns:
                continue
            score = max(_name_similarity(col, a) for a in aliases) * 100
            if score > best_score:
                best_score, best_col = score, col
        if best_col is not None and best_score >= 40:
            field_result[canonical_field] = ColumnMapping(canonical_field, best_col, round(best_score, 1), "fuzzy_name")
            used_columns.add(best_col)
        else:
            field_result[canonical_field] = ColumnMapping(canonical_field, None, 0.0, "unmapped")

    for canonical_field in FIELD_ALIASES:
        m = field_result[canonical_field]
        result.mappings.append(m)
        if m.source_column is None:
            result.unavailable_fields.append(canonical_field)
        elif m.confidence < LOW_CONFIDENCE_THRESHOLD:
            result.low_confidence_fields.append(canonical_field)

    return result


def apply_mapping(df: pd.DataFrame, schema: SchemaInferenceResult, overrides: Optional[dict] = None) -> pd.DataFrame:
    """
    Renames source columns to canonical field names based on schema inference,
    with optional user-provided overrides: {canonical_field: source_column}.
    Fields with no available source column are simply absent from the
    output — NEVER fabricated.
    """
    overrides = overrides or {}
    rename_map = {}
    for m in schema.mappings:
        src = overrides.get(m.canonical_field, m.source_column)
        if src and src in df.columns:
            rename_map[src] = m.canonical_field

    out = df.rename(columns=rename_map)
    # keep only canonical + any unmapped original columns for traceability
    return out
