"""
Rule Engine
============
Transparent, deterministic rules evaluated against the engineered-feature
dataframe. Every rule that fires produces a structured record with
rule_id, severity, and concrete evidence — nothing is hidden inside a model.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field

import pandas as pd


@dataclass
class RuleDefinition:
    rule_id: str
    rule_name: str
    severity: str  # low | medium | high | critical
    points: int    # contribution to rule-based risk score component (0-100 scale)
    requires: list[str]
    evaluator: callable  # (row) -> (bool, evidence_str)


def _rule_high_velocity(row) -> tuple[bool, str]:
    v = row.get("feat_velocity_15m", 0)
    if v >= 5:
        return True, f"{int(v)} transactions by this customer in the preceding 15 minutes"
    return False, ""


def _rule_repeated_failures(row) -> tuple[bool, str]:
    f = row.get("feat_failed_attempts_1h", 0)
    if f >= 3:
        return True, f"{int(f)} failed payment attempts by this customer in the preceding hour"
    return False, ""


def _rule_new_device(row) -> tuple[bool, str]:
    if row.get("feat_is_new_device", 0) == 1:
        return True, "Transaction originates from a device not previously seen for any customer"
    return False, ""


def _rule_new_account_high_value(row) -> tuple[bool, str]:
    if row.get("feat_new_account_high_value", 0) == 1:
        age = row.get("feat_account_age_days", "unknown")
        return True, f"Account age is {age} days and transaction amount is well above typical for this population"
    return False, ""


def _rule_amount_anomaly(row) -> tuple[bool, str]:
    dev = row.get("feat_amount_dev_from_customer_avg", 0)
    if pd.notna(dev) and abs(dev) >= 3:
        return True, f"Amount deviates {dev:.1f} standard deviations from this customer's historical average"
    return False, ""

def _rule_amount_anomaly_neg(row) -> tuple[bool, str]:
    return _rule_amount_anomaly(row)


def _rule_shared_device(row) -> tuple[bool, str]:
    n = row.get("feat_accounts_per_device", 0)
    if n >= 4:
        return True, f"{int(n)} distinct customer accounts have transacted from this same device"
    return False, ""


def _rule_shared_ip(row) -> tuple[bool, str]:
    n = row.get("feat_accounts_per_ip", 0)
    if n >= 4:
        return True, f"{int(n)} distinct customer accounts have transacted from this same IP address"
    return False, ""


def _rule_unusual_location(row) -> tuple[bool, str]:
    if row.get("feat_unusual_country", 0) == 1:
        return True, f"Transaction country ({row.get('country', 'unknown')}) differs from this customer's usual country"
    return False, ""


def _rule_device_fraud_history(row) -> tuple[bool, str]:
    rate = row.get("feat_device_fraud_rate", 0)
    if pd.notna(rate) and rate >= 0.3:
        return True, f"This device has a {rate*100:.0f}% historical fraud rate across its transactions"
    return False, ""


def _rule_ip_fraud_history(row) -> tuple[bool, str]:
    rate = row.get("feat_ip_fraud_rate", 0)
    if pd.notna(rate) and rate >= 0.3:
        return True, f"This IP address has a {rate*100:.0f}% historical fraud rate across its transactions"
    return False, ""


RULES: list[RuleDefinition] = [
    RuleDefinition("R001", "excessive_transaction_velocity", "high", 21, ["feat_velocity_15m"], _rule_high_velocity),
    RuleDefinition("R002", "repeated_payment_failures", "medium", 11, ["feat_failed_attempts_1h"], _rule_repeated_failures),
    RuleDefinition("R003", "new_device", "medium", 17, ["feat_is_new_device"], _rule_new_device),
    RuleDefinition("R004", "new_account_high_value", "high", 19, ["feat_new_account_high_value"], _rule_new_account_high_value),
    RuleDefinition("R005", "unusual_amount", "medium", 15, ["feat_amount_dev_from_customer_avg"], _rule_amount_anomaly),
    RuleDefinition("R006", "shared_device_multiple_accounts", "critical", 25, ["feat_accounts_per_device"], _rule_shared_device),
    RuleDefinition("R007", "shared_ip_multiple_accounts", "critical", 22, ["feat_accounts_per_ip"], _rule_shared_ip),
    RuleDefinition("R008", "unusual_location", "medium", 14, ["feat_unusual_country"], _rule_unusual_location),
    RuleDefinition("R009", "device_fraud_history", "high", 20, ["feat_device_fraud_rate"], _rule_device_fraud_history),
    RuleDefinition("R010", "ip_fraud_history", "high", 18, ["feat_ip_fraud_rate"], _rule_ip_fraud_history),
]


def evaluate_rules(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, list[dict]]]:
    """
    Returns:
      - df with an added `rule_score` column (sum of points of triggered rules, capped at 100)
      - a dict mapping transaction_id -> list of triggered rule evidence dicts
    """
    available_rules = [r for r in RULES if all(col in df.columns for col in r.requires)]
    skipped_rules = [r.rule_id for r in RULES if r not in available_rules]

    rule_scores = []
    triggered_map: dict[str, list[dict]] = {}

    txn_ids = df["transaction_id"] if "transaction_id" in df.columns else df.index.astype(str)

    for idx, row in df.iterrows():
        total_points = 0
        triggered = []
        for rule in available_rules:
            fired, evidence = rule.evaluator(row)
            if fired:
                total_points += rule.points
                triggered.append({
                    "rule_id": rule.rule_id,
                    "rule_name": rule.rule_name,
                    "triggered": True,
                    "severity": rule.severity,
                    "evidence": evidence,
                    "points": rule.points,
                })
        rule_scores.append(min(total_points, 100))
        txn_id = txn_ids.loc[idx] if hasattr(txn_ids, "loc") else str(idx)
        if triggered:
            triggered_map[txn_id] = triggered

    df = df.copy()
    df["rule_score"] = rule_scores
    return df, {"triggered_rules": triggered_map, "skipped_rules_missing_data": skipped_rules,
                "rules_evaluated": [r.rule_id for r in available_rules]}
