"""
AI Risk Investigator
======================
LLM-powered investigation assistant restricted to a fixed set of read-only
tools that query already-computed, persisted results. The LLM never touches
the database directly, never decides fraud/block outcomes, and must cite the
transaction/cluster/spike IDs or metrics it used. If a tool returns nothing
useful, the model is instructed to say so rather than invent facts.

Uses OpenRouter (https://openrouter.ai), an OpenAI-compatible API gateway
that can route to many underlying models with a single API key. Requires
OPENROUTER_API_KEY to be set. If absent, the /investigator/query endpoint
returns a clear, honest error rather than a fabricated answer.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
import httpx

from sqlalchemy.orm import Session

from app.db.models import Transaction, FraudCluster, FraudSpike, ModelRun, ReviewCase, AuditEvent

# Load backend/.env regardless of the process working directory.
BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# Any OpenRouter-hosted model that supports tool calling works here.
# Override with OPENROUTER_MODEL if you'd prefer a different one.
DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"

# Tools in OpenAI/OpenRouter "function calling" format: each tool is wrapped
# in {"type": "function", "function": {...}} rather than Anthropic's flatter
# {"name": ..., "input_schema": ...} shape.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_risk_summary",
            "description": "Get overall risk summary for the dataset: fraud rate, exposure, risk band distribution.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_transaction_details",
            "description": "Get full details, risk score, triggered rules, and explanation for one transaction.",
            "parameters": {"type": "object", "properties": {
                "transaction_id": {"type": "string"}}, "required": ["transaction_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_cluster_details",
            "description": "Get details of a fraud cluster: entities, exposure, fraud rate, confidence.",
            "parameters": {"type": "object", "properties": {
                "cluster_id": {"type": "string"}}, "required": ["cluster_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_spike_details",
            "description": "Get details of a fraud spike alert: rates, dominant signals, narrative.",
            "parameters": {"type": "object", "properties": {
                "spike_id": {"type": "string"}}, "required": ["spike_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_model_metrics",
            "description": "Get the held-out test set performance metrics of the fraud detection model.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_exposure_summary",
            "description": "Get financial exposure figures: total value, fraud exposure, prevented loss, blocked legitimate value.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_risk_entities",
            "description": "Get the highest-exposure fraud clusters and highest-risk transactions currently on record.",
            "parameters": {"type": "object", "properties": {
                "limit": {"type": "integer", "default": 5}}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_risk_events",
            "description": "Get recent audit events (spikes detected, clusters created, reviews created) for this dataset.",
            "parameters": {"type": "object", "properties": {
                "limit": {"type": "integer", "default": 20}}, "required": []},
        },
    },
]

SYSTEM_PROMPT = """You are the AI Risk Investigator for AI Risk Sentinel, a fraud analytics platform.

You ONLY have access to read-only tools that query already-computed results. You cannot query the
database directly, cannot change any decision, and cannot block/allow/hold any transaction - that is
exclusively the deterministic policy engine's job, subject to human approval.

Rules:
- Only state facts returned by your tools. Never invent transaction IDs, amounts, cluster IDs, or metrics.
- Always cite the specific transaction ID(s), cluster ID(s), spike ID(s), or metric names you used.
- If a tool returns no data or an empty result, say plainly: "I cannot determine this from the uploaded dataset."
- Keep answers concise and analytical, like a fraud analyst briefing a colleague.
"""


def _tx_to_summary(t: Transaction) -> dict:
    return {
        "transaction_id": t.transaction_id, "amount": t.amount, "risk_score": t.risk_score,
        "risk_band": t.risk_band, "is_fraud": t.is_fraud, "customer_id": t.customer_id,
        "merchant_id": t.merchant_id, "device_id": t.device_id, "cluster_id": t.cluster_id,
        "top_reasons": t.top_reasons, "recommended_action": t.recommended_action,
    }


def execute_tool(db: Session, dataset_id: str, tool_name: str, tool_input: dict) -> dict:
    """Dispatches a tool call to the corresponding read-only query. Never raises to the LLM;
    returns a structured 'not found'/'unavailable' payload instead so the model can report it honestly."""
    if tool_name == "get_risk_summary":
        from app.core.exposure_engine import compute_exposure_summary
        import pandas as pd
        txns = db.query(Transaction).filter(Transaction.dataset_id == dataset_id).all()
        if not txns:
            return {"error": "No transactions found for this dataset."}
        df = pd.DataFrame([{"amount": t.amount, "is_fraud": t.is_fraud, "risk_band": t.risk_band} for t in txns])
        band_counts = df["risk_band"].value_counts().to_dict()
        return {"total_transactions": len(txns), "risk_band_distribution": band_counts,
                **compute_exposure_summary(df)}

    if tool_name == "get_transaction_details":
        t = db.query(Transaction).filter(
            Transaction.dataset_id == dataset_id, Transaction.transaction_id == tool_input.get("transaction_id")
        ).first()
        if not t:
            return {"error": f"Transaction {tool_input.get('transaction_id')} not found in this dataset."}
        return _tx_to_summary(t)

    if tool_name == "get_cluster_details":
        c = db.query(FraudCluster).filter(
            FraudCluster.dataset_id == dataset_id, FraudCluster.cluster_id == tool_input.get("cluster_id")
        ).first()
        if not c:
            return {"error": f"Cluster {tool_input.get('cluster_id')} not found in this dataset."}
        return {
            "cluster_id": c.cluster_id, "num_customers": c.num_customers, "num_transactions": c.num_transactions,
            "fraud_count": c.fraud_count, "fraud_rate": c.fraud_rate, "potential_exposure": c.potential_exposure,
            "confidence": c.confidence, "entity_types": c.entity_types,
        }

    if tool_name == "get_spike_details":
        s = db.query(FraudSpike).filter(
            FraudSpike.dataset_id == dataset_id, FraudSpike.spike_id == tool_input.get("spike_id")
        ).first()
        if not s:
            return {"error": f"Spike {tool_input.get('spike_id')} not found in this dataset."}
        return {
            "spike_id": s.spike_id, "dimension": s.dimension, "dimension_value": s.dimension_value,
            "baseline_rate": s.baseline_rate, "current_rate": s.current_rate, "pct_increase": s.pct_increase,
            "exposure": s.exposure, "dominant_signals": s.dominant_signals, "narrative": s.narrative,
        }

    if tool_name == "get_model_metrics":
        run = db.query(ModelRun).filter(ModelRun.dataset_id == dataset_id).order_by(
            ModelRun.trained_at.desc()
        ).first()
        if not run:
            return {"error": "No supervised model run exists for this dataset (may be in unsupervised mode)."}
        return {"model_type": run.model_type, "test_rows": run.test_rows, "metrics": run.metrics,
                "threshold": run.threshold}

    if tool_name == "get_exposure_summary":
        from app.core.exposure_engine import compute_exposure_summary
        import pandas as pd
        txns = db.query(Transaction).filter(Transaction.dataset_id == dataset_id).all()
        if not txns:
            return {"error": "No transactions found for this dataset."}
        df = pd.DataFrame([{"amount": t.amount, "is_fraud": t.is_fraud, "risk_band": t.risk_band} for t in txns])
        return compute_exposure_summary(df)

    if tool_name == "get_top_risk_entities":
        limit = tool_input.get("limit", 5)
        clusters = db.query(FraudCluster).filter(FraudCluster.dataset_id == dataset_id).order_by(
            FraudCluster.potential_exposure.desc()
        ).limit(limit).all()
        txns = db.query(Transaction).filter(Transaction.dataset_id == dataset_id).order_by(
            Transaction.risk_score.desc()
        ).limit(limit).all()
        return {
            "top_clusters": [{"cluster_id": c.cluster_id, "exposure": c.potential_exposure,
                               "fraud_rate": c.fraud_rate} for c in clusters],
            "top_transactions": [_tx_to_summary(t) for t in txns],
        }

    if tool_name == "get_recent_risk_events":
        limit = tool_input.get("limit", 20)
        events = db.query(AuditEvent).filter(AuditEvent.dataset_id == dataset_id).order_by(
            AuditEvent.timestamp.desc()
        ).limit(limit).all()
        return {"events": [{"event_type": e.event_type, "entity_id": e.entity_id,
                             "timestamp": e.timestamp.isoformat(), "reason": e.reason} for e in events]}

    return {"error": f"Unknown tool: {tool_name}"}


def run_investigator_query(db: Session, dataset_id: str, question: str) -> dict:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return {
            "answer": "The AI Risk Investigator requires an OPENROUTER_API_KEY to be configured on the "
                      "backend (see .env.example). Without it, I cannot answer natural-language questions, "
                      "but all underlying data remains available through the regular dashboard/API endpoints.",
            "tool_calls": [], "cited_entities": [], "available": False,
        }

    model = os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    tool_call_log = []

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        # OpenRouter uses these optional headers for its public leaderboard/analytics;
        # harmless to include, safe to omit if you'd rather not.
        "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://github.com"),
        "X-Title": "AI Risk Sentinel",
    }

    try:
        with httpx.Client(timeout=30.0) as client:
            for _ in range(6):  # bounded tool-call loop to prevent runaway cost/latency
                resp = client.post(
                    OPENROUTER_URL,
                    headers=headers,
                    json={
                        "model": model,
                        "messages": messages,
                        "tools": TOOLS,
                        "max_tokens": 1200,
                    },
                )
                if resp.status_code != 200:
                    return {
                        "answer": f"The AI Risk Investigator's request to OpenRouter failed "
                                  f"(HTTP {resp.status_code}). This does not affect any other part of "
                                  f"the platform. Details: {resp.text[:300]}",
                        "tool_calls": tool_call_log, "cited_entities": [], "available": False,
                    }

                data = resp.json()
                choice = data["choices"][0]
                msg = choice["message"]
                tool_calls = msg.get("tool_calls")

                if not tool_calls:
                    return {"answer": msg.get("content") or "", "tool_calls": tool_call_log,
                            "cited_entities": [], "available": True}

                # Assistant's tool-call turn must be echoed back before the tool results,
                # per the OpenAI-compatible chat/completions tool-calling contract.
                messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": tool_calls})

                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    try:
                        fn_args = json.loads(tc["function"].get("arguments") or "{}")
                    except json.JSONDecodeError:
                        fn_args = {}
                    result = execute_tool(db, dataset_id, fn_name, fn_args)
                    tool_call_log.append({"tool": fn_name, "input": fn_args, "result": result})
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(result),
                    })
    except httpx.RequestError as e:
        return {
            "answer": f"The AI Risk Investigator could not reach OpenRouter (network error: {e}). "
                      f"This does not affect any other part of the platform.",
            "tool_calls": tool_call_log, "cited_entities": [], "available": False,
        }

    return {"answer": "I was unable to complete the investigation within the allotted tool-call budget.",
            "tool_calls": tool_call_log, "cited_entities": [], "available": True}
