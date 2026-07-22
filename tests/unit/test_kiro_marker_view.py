"""마커 분석기(marker_view) 테스트 — 정직 게이트(REQ-006) 음성 통제 포함."""
import json

from tests.fixtures.kiro import build
from tokenstats.kiro.marker_view import build as build_view


def test_marker_view_plan_has_structure_but_no_usd_no_tokens():
    """REQ-006 음성통제: plan(토큰 null)은 단계·산출물 구조만, cost/토큰 없음."""
    conv = build.plan_conv()      # 마커+fs_write, 토큰 null
    v = build_view([conv], {"mode": "plan_credit"}, ep_keys=["GET /users"])
    assert v["rendered"] is True
    assert v["stages"], "단계 구조는 있어야"
    # cost_usd·토큰 키가 어디에도 없어야
    blob = json.dumps(v)
    assert "cost_usd" not in blob and "input_tokens" not in blob


def test_marker_view_bedrock_has_per_turn_usd():
    """REQ-007: bedrock(토큰 채움)은 단계별 cost_usd."""
    conv = build.bedrock_conv()
    v = build_view([conv], {"mode": "bedrock_token"}, ep_keys=["GET /users"])
    assert any("cost_usd" in s for s in v["stages"].values())


def test_marker_view_skips_conv_without_markers():
    """REQ-009: 마커<3 대화는 제외(거짓 분석 방지).

    build.plan_conv()에는 with_markers 파라미터가 없다(브리프 예시와 실제
    fixture 시그니처 불일치 — Task 7은 fixture를 만들지 않으므로, plan_conv()
    결과의 history를 첫 1단계만 남겨 잘라 같은 조건을 재현한다: 마커는
    Bash 커맨드 리터럴 1회로만 잡히고, 그 결과를 echo하는 tool_result는
    다음 history 엔트리의 user 턴에 실리므로 아직 등장하지 않는다 —
    n_markers=1 (<3) → parse_sequence가 None을 반환).
    """
    conv = build.plan_conv()
    conv["history"] = conv["history"][:1]
    v = build_view([conv], {"mode": "plan_credit"}, ep_keys=[])
    assert v["n_runs"] == 0
