"""원장 뷰 분석기 테스트."""
from tokenstats.kiro.ledger_view import build


def _unit(**kw):
    """테스트 유닛 팩토리."""
    base = {
        "variant": "flat_opus",
        "role": "orchestrator",
        "stage": "test_gen",
        "endpoints": ["/users"],
        "context_shared_chars": 1000,
        "context_variable_chars": 200,
        "output_chars": 3000,
        "credits": 0.4,
        "conversation": None,
    }
    base.update(kw)
    return base


def test_ledger_view_aggregates_by_arm_role_stage():
    """arm·role·stage로 집계."""
    units = [
        _unit(variant="flat_opus", credits=0.4),
        _unit(
            variant="subagent_batched",
            role="subagent",
            stage="data_query",
            credits=0.9,
        ),
    ]
    v = build(units, {"mode": "plan_credit"})
    assert v["rendered"] is True
    assert "flat_opus" in v["by_arm"] and "subagent_batched" in v["by_arm"]
    # 크레딧 중앙값이 arm별로 집계
    assert v["by_arm"]["flat_opus"]["credit_median"] == 0.4


def test_ledger_view_has_no_artifact_type():
    """REQ-008: 산출물 유형은 원장에 없음 — marker 전용."""
    v = build([_unit()], {"mode": "plan_credit"})
    assert "artifact_types" not in v.get("by_arm", {}).get("flat_opus", {})
