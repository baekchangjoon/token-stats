from tokenstats.core.kiro_cost import cost_policy


def test_plan_credit_policy_no_usd():
    p = cost_policy({"mode": "plan_credit"})
    assert p["unit"] == "credit" and p["granularity"] == "per_run"
    assert p["render_usd"] is False


def test_bedrock_policy_renders_usd_per_turn():
    p = cost_policy({"mode": "bedrock_token"})
    assert p["unit"] == "usd" and p["granularity"] == "per_turn"
    assert p["render_usd"] is True
    assert "서차지" in p["note"]              # 리전 서차지 근사 경고


def test_unknown_policy_skips_cost():
    p = cost_policy({"mode": "unknown"})
    assert p["unit"] == "none" and p["render_usd"] is False
    assert p["note"]
