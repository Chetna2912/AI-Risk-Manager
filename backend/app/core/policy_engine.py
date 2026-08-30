"""
Policy Engine
==============
Deterministic decision engine that maps risk signals to a bounded action.
The LLM never touches this logic and cannot bypass it — it can only ask
about past decisions via read-only tools.

Design principle from spec: ML DETECTS, RULES CONSTRAIN, GENAI EXPLAINS,
POLICY ENGINE RECOMMENDS, HUMANS APPROVE HIGH-IMPACT ACTIONS.
"""
from __future__ import annotations

from dataclasses import dataclass

POLICY_VERSION = "policy-v1"

# Maximum amount the system may auto-allow without any human involvement,
# even at LOW risk — a safety ceiling independent of the model's opinion.
AUTO_ALLOW_MAX_AMOUNT = 50000.0

# High-impact actions (defined by the spec) that ALWAYS require human approval
# before being executed, regardless of model/policy confidence.
HIGH_IMPACT_ACTIONS = {"TEMPORARY_HOLD", "BLOCK"}


@dataclass
class PolicyInput:
    risk_score: float
    fraud_probability: float | None
    amount: float
    cluster_severity: str | None  # "low" | "medium" | "high" | "critical" | None
    customer_prior_fraud: bool = False
    merchant_policy: str = "standard"  # "standard" | "strict" | "lenient"
    model_confidence: float | None = None  # e.g. distance from 0.5, or None if unsupervised


@dataclass
class PolicyDecision:
    action: str
    requires_approval: bool
    reason: str
    policy_version: str = POLICY_VERSION


def evaluate_policy(inp: PolicyInput) -> PolicyDecision:
    """
    Deterministic, auditable rule cascade. Order matters: earlier rules take
    precedence. Every branch produces an explicit, human-readable reason.
    """
    strict = inp.merchant_policy == "strict"
    lenient = inp.merchant_policy == "lenient"

    # Cluster-driven overrides: coordinated fraud always escalates regardless of score
    if inp.cluster_severity in ("high", "critical"):
        return PolicyDecision(
            action="TEMPORARY_HOLD",
            requires_approval=True,
            reason=f"Transaction is linked to a {inp.cluster_severity}-severity coordinated fraud cluster; "
                   f"policy requires a temporary hold pending human approval regardless of the individual risk score.",
        )

    if inp.risk_score >= 80 or (strict and inp.risk_score >= 65):
        action = "BLOCK" if inp.amount > AUTO_ALLOW_MAX_AMOUNT else "TEMPORARY_HOLD"
        return PolicyDecision(
            action=action,
            requires_approval=True,
            reason=f"Risk score {inp.risk_score}/100 is in the CRITICAL band"
                   f"{' under strict merchant policy' if strict else ''}; "
                   f"{'transaction amount exceeds the auto-allow ceiling, so BLOCK is proposed' if action=='BLOCK' else 'a temporary hold is proposed'}. "
                   f"Human approval is mandatory before this action is executed.",
        )

    if inp.risk_score >= 60:
        return PolicyDecision(
            action="MANUAL_REVIEW",
            requires_approval=False,  # review itself is the human step; no separate approval gate
            reason=f"Risk score {inp.risk_score}/100 is in the HIGH band; routed to manual review queue.",
        )

    if inp.customer_prior_fraud and inp.risk_score >= 30:
        return PolicyDecision(
            action="STEP_UP",
            requires_approval=False,
            reason=f"Customer has prior confirmed fraud history and current risk score ({inp.risk_score}/100) "
                   f"is elevated; step-up verification is required before proceeding.",
        )

    if inp.risk_score >= 30:
        if lenient:
            return PolicyDecision(
                action="MONITOR",
                requires_approval=False,
                reason=f"Risk score {inp.risk_score}/100 is MEDIUM but merchant policy is lenient; "
                       f"allowing with monitoring only.",
            )
        return PolicyDecision(
            action="STEP_UP",
            requires_approval=False,
            reason=f"Risk score {inp.risk_score}/100 is in the MEDIUM band; step-up verification recommended.",
        )

    if inp.amount > AUTO_ALLOW_MAX_AMOUNT and inp.risk_score >= 15:
        return PolicyDecision(
            action="MONITOR",
            requires_approval=False,
            reason=f"Transaction amount (\u20b9{inp.amount:,.0f}) exceeds the auto-allow ceiling "
                   f"(\u20b9{AUTO_ALLOW_MAX_AMOUNT:,.0f}) even though risk score is low; monitoring applied as a safety margin.",
        )

    return PolicyDecision(
        action="ALLOW",
        requires_approval=False,
        reason=f"Risk score {inp.risk_score}/100 is in the LOW band with no aggravating factors; transaction allowed.",
    )
