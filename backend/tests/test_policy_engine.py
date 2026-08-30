from app.core.policy_engine import evaluate_policy, PolicyInput, HIGH_IMPACT_ACTIONS, AUTO_ALLOW_MAX_AMOUNT


def test_low_risk_allows():
    d = evaluate_policy(PolicyInput(risk_score=10, fraud_probability=0.05, amount=500, cluster_severity=None))
    assert d.action == "ALLOW"
    assert d.requires_approval is False


def test_high_risk_requires_manual_review():
    d = evaluate_policy(PolicyInput(risk_score=70, fraud_probability=0.7, amount=1000, cluster_severity=None))
    assert d.action == "MANUAL_REVIEW"


def test_critical_risk_requires_approval():
    d = evaluate_policy(PolicyInput(risk_score=90, fraud_probability=0.95, amount=1000, cluster_severity=None))
    assert d.action in HIGH_IMPACT_ACTIONS
    assert d.requires_approval is True


def test_high_severity_cluster_always_escalates_regardless_of_score():
    """Even a nominally low individual risk score must escalate if linked to a severe coordinated cluster."""
    d = evaluate_policy(PolicyInput(risk_score=25, fraud_probability=0.2, amount=1000, cluster_severity="high"))
    assert d.action == "TEMPORARY_HOLD"
    assert d.requires_approval is True


def test_large_amount_over_ceiling_blocks_even_at_critical_but_lower_amount_holds():
    high_amount = evaluate_policy(PolicyInput(risk_score=90, fraud_probability=0.9,
                                                amount=AUTO_ALLOW_MAX_AMOUNT + 1, cluster_severity=None))
    low_amount = evaluate_policy(PolicyInput(risk_score=90, fraud_probability=0.9,
                                               amount=100, cluster_severity=None))
    assert high_amount.action == "BLOCK"
    assert low_amount.action == "TEMPORARY_HOLD"


def test_all_high_impact_actions_require_approval():
    critical = evaluate_policy(PolicyInput(risk_score=85, fraud_probability=0.9, amount=100, cluster_severity=None))
    cluster = evaluate_policy(PolicyInput(risk_score=10, fraud_probability=0.1, amount=100, cluster_severity="critical"))
    assert critical.action in HIGH_IMPACT_ACTIONS and critical.requires_approval
    assert cluster.action in HIGH_IMPACT_ACTIONS and cluster.requires_approval


def test_prior_fraud_history_triggers_step_up_even_at_moderate_score():
    d = evaluate_policy(PolicyInput(risk_score=35, fraud_probability=0.3, amount=500,
                                     cluster_severity=None, customer_prior_fraud=True))
    assert d.action == "STEP_UP"


def test_strict_merchant_policy_lowers_critical_threshold():
    standard = evaluate_policy(PolicyInput(risk_score=68, fraud_probability=0.6, amount=100,
                                            cluster_severity=None, merchant_policy="standard"))
    strict = evaluate_policy(PolicyInput(risk_score=68, fraud_probability=0.6, amount=100,
                                          cluster_severity=None, merchant_policy="strict"))
    assert standard.action == "MANUAL_REVIEW"
    assert strict.action in HIGH_IMPACT_ACTIONS


def test_every_decision_has_a_reason():
    for score in [5, 25, 40, 65, 85]:
        d = evaluate_policy(PolicyInput(risk_score=score, fraud_probability=score/100, amount=100, cluster_severity=None))
        assert d.reason and len(d.reason) > 10
