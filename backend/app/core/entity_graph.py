"""
Entity-Linking / Fraud Graph
=============================
Builds a graph connecting customer / device / IP / card entities via shared
transactions, then finds connected components as candidate fraud clusters.
A cluster is only surfaced if it shows a genuinely elevated risk profile
(not just "5 people share a device", which can be legitimate — e.g. family
sharing a laptop) — the risk/fraud rate and size thresholds are both checked.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field

import networkx as nx
import pandas as pd

MIN_CLUSTER_SIZE = 3            # minimum distinct customer accounts to consider "coordinated"
MAX_CLUSTER_SIZE = 200          # components larger than this are treated as graph noise/hub artifacts,
                                 # not a coordinated ring, and are skipped rather than reported
MIN_SUSPICIOUS_RATE = 0.25      # fraction of the cluster's transactions must be suspicious/fraud


@dataclass
class FraudCluster:
    cluster_id: str
    entity_types: list[str]
    num_entities: int
    num_customers: int
    num_transactions: int
    fraud_count: int
    fraud_rate: float
    potential_exposure: float
    confidence: str
    connected_entities: dict
    top_suspicious_transactions: list[str]

    def as_dict(self) -> dict:
        return self.__dict__


def _label_col(df: pd.DataFrame) -> str:
    if "is_fraud" in df.columns and df["is_fraud"].nunique() > 1:
        return "is_fraud"
    elif "risk_band" in df.columns:
        return "_is_suspicious_proxy"
    return None


def build_fraud_clusters(df: pd.DataFrame) -> dict:
    label_col = _label_col(df)
    definition = "confirmed fraud label" if label_col == "is_fraud" else \
                 "risk_score >= 60 proxy (no ground-truth labels available)" if label_col else "unavailable"

    if label_col is None:
        return {"clusters": [], "message": "No fraud label or risk score available for cluster detection."}

    work = df.copy()
    if label_col == "_is_suspicious_proxy":
        work[label_col] = (work["risk_score"] >= 60).astype(int)

    entity_cols = [c for c in ["customer_id", "device_id", "ip_address", "card_id"] if c in work.columns]
    if "customer_id" not in entity_cols or len(entity_cols) < 2:
        return {"clusters": [], "message": "Entity-linking requires at least customer_id plus one of "
                                            "device_id/ip_address/card_id."}

    G = nx.Graph()
    for _, row in work.iterrows():
        cust_node = ("customer_id", row["customer_id"])
        G.add_node(cust_node, kind="customer_id")
        for ecol in entity_cols:
            if ecol == "customer_id":
                continue
            val = row.get(ecol)
            if pd.isna(val):
                continue
            other_node = (ecol, val)
            G.add_node(other_node, kind=ecol)
            G.add_edge(cust_node, other_node)

    components = list(nx.connected_components(G))
    clusters = []

    for comp in components:
        customer_nodes = [n for n in comp if n[0] == "customer_id"]
        if len(customer_nodes) < MIN_CLUSTER_SIZE or len(customer_nodes) > MAX_CLUSTER_SIZE:
            continue

        customer_ids = {n[1] for n in customer_nodes}
        comp_txns = work[work["customer_id"].isin(customer_ids)]
        # restrict to transactions actually touching one of the shared non-customer entities in this component
        shared_entity_values = {n[1] for n in comp if n[0] != "customer_id"}
        shared_entity_cols = {n[0] for n in comp if n[0] != "customer_id"}

        mask = pd.Series(False, index=comp_txns.index)
        for ecol in shared_entity_cols:
            mask |= comp_txns[ecol].isin(shared_entity_values)
        comp_txns = comp_txns[mask]

        if comp_txns.empty:
            continue

        fraud_count = int(comp_txns[label_col].sum())
        fraud_rate = fraud_count / len(comp_txns)

        if fraud_rate < MIN_SUSPICIOUS_RATE:
            continue  # not suspicious enough to surface — avoids flagging benign shared devices

        exposure = float(comp_txns[comp_txns[label_col] == 1]["amount"].sum()) if "amount" in comp_txns.columns else 0.0
        confidence = "high" if fraud_rate >= 0.6 and len(customer_ids) >= 5 else \
                     "medium" if fraud_rate >= 0.4 else "low"

        connected = {}
        for ecol in shared_entity_cols:
            connected[ecol] = sorted({v for k, v in comp if k == ecol})

        top_susp = comp_txns[comp_txns[label_col] == 1]
        if "amount" in top_susp.columns:
            top_susp = top_susp.sort_values("amount", ascending=False)
        top_txn_ids = top_susp["transaction_id"].head(10).tolist() if "transaction_id" in top_susp.columns else []

        cluster_key = "-".join(sorted(str(v) for vs in connected.values() for v in vs))[:20]
        clusters.append(FraudCluster(
            cluster_id=f"CLU-{abs(hash(cluster_key)) % 100000}",
            entity_types=sorted(shared_entity_cols),
            num_entities=len(comp),
            num_customers=len(customer_ids),
            num_transactions=len(comp_txns),
            fraud_count=fraud_count,
            fraud_rate=round(fraud_rate, 4),
            potential_exposure=round(exposure, 2),
            confidence=confidence,
            connected_entities=connected,
            top_suspicious_transactions=top_txn_ids,
        ))

    clusters.sort(key=lambda c: c.potential_exposure, reverse=True)
    return {"clusters": [c.as_dict() for c in clusters], "definition_used": definition,
            "total_components_examined": len(components)}
