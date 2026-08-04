"""마커 분석기(marker_view) 테스트 — 정직 게이트(REQ-006) 음성 통제 포함.
segmentation REQ-016 — mode=llm 배선(boundaries 소비 + 대상 외 대화 skipped)."""
import json

import pytest
from tests.fixtures.kiro import build
from tokenstats.core import domain
from tokenstats.core.kiro import to_sequence
from tokenstats.core.profile import Profile
from tokenstats.kiro.marker_view import build as build_view
from tokenstats.segment.consume import BoundariesError


def test_marker_view_plan_has_structure_but_no_usd_no_tokens():
    """REQ-006 음성통제: plan(토큰 null)은 단계·산출물 구조만, cost/토큰 없음."""
    conv = build.plan_conv()      # 마커+fs_write, 토큰 null
    v = build_view([conv], {"mode": "plan_credit"}, ep_keys=["GET /items"])
    assert v["rendered"] is True
    assert v["stages"], "단계 구조는 있어야"
    # cost_usd·토큰 키가 어디에도 없어야
    blob = json.dumps(v)
    assert "cost_usd" not in blob and "input_tokens" not in blob


def test_marker_view_bedrock_has_per_turn_usd():
    """REQ-007: bedrock(토큰 채움)은 단계별 cost_usd."""
    conv = build.bedrock_conv()
    v = build_view([conv], {"mode": "bedrock_token"}, ep_keys=["GET /items"])
    assert any("cost_usd" in s for s in v["stages"].values())


def test_marker_view_ignores_profile_pricing():
    """generalization REQ-012: [pricing]은 명시적으로 범위 밖 — profile에 다른
    가격표가 실려도 kiro의 bedrock cost_usd는 도메인 기본 단가로 계산돼야 한다.
    (kiro의 과금은 kiro_cost.cost_policy가 판정하는 별도 체계이므로, 다른
    CLI들의 모델 단가표 덮어쓰기 용도인 [pricing]이 여기 새어들면 안 된다.)"""
    conv = build.bedrock_conv()
    baseline = build_view([conv], {"mode": "bedrock_token"}, ep_keys=[])

    inflated = domain.Pricing(models={k: (i * 1000, o * 1000)
                                      for k, (i, o) in domain.DEFAULT_PRICING.models.items()})
    profile = Profile(name="t", cells=[], default_reps=[], n=1,
                      run_id_template="{arm}", pricing=inflated)
    with_profile = build_view([conv], {"mode": "bedrock_token"}, ep_keys=[], profile=profile)

    assert with_profile["stages"] == baseline["stages"], (
        "profile.pricing이 kiro cost_usd를 바꿨다 — REQ-012의 [pricing] 범위 밖 위반")


def test_marker_view_schema_mismatch_flagged_when_markers_exist_but_ids_dont_match():
    """generalization REQ-026: [stage_schema]가 선언됐는데 데이터 마커(plan/build/
    verify)가 스키마(design/code)와 전혀 안 맞으면 n_runs=0이 되지만, "마커가
    없다"와는 다른 상황임을 schema_mismatch=True로 구분해 알려야 한다."""
    conv = build.bedrock_conv()   # 마커: plan/build/verify(STAGE_BEGIN)
    schema = domain.StageSchema(stages=(domain.StageDef(id="design", unit="design"),
                                        domain.StageDef(id="code", unit="code")))
    profile = Profile(name="t", cells=[], default_reps=[], n=1,
                      run_id_template="{arm}", stage_schema=schema)
    v = build_view([conv], {"mode": "bedrock_token"}, ep_keys=[], profile=profile)
    assert v["n_runs"] == 0
    assert v["stages"] == {}
    assert v["schema_mismatch"] is True


def test_marker_view_no_schema_mismatch_when_genuinely_no_markers():
    """음성통제: 스키마가 선언돼 있어도, 데이터에 마커 자체가 없으면(<3) 그건
    진짜 "마커 없음"이지 스키마 불일치가 아니다 — schema_mismatch는 False."""
    conv = build.plan_conv()
    conv["history"] = conv["history"][:1]   # 마커<3
    schema = domain.StageSchema(stages=(domain.StageDef(id="design", unit="design"),))
    profile = Profile(name="t", cells=[], default_reps=[], n=1,
                      run_id_template="{arm}", stage_schema=schema)
    v = build_view([conv], {"mode": "plan_credit"}, ep_keys=[], profile=profile)
    assert v["n_runs"] == 0
    assert v["schema_mismatch"] is False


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


def _llm_boundaries(tmp_path, target_cid, seq, stage="design"):
    """대화 전체를 한 구간(1..len(seq))으로 덮는 boundaries.json — evidence_quote는
    fixture 대화의 첫 턴 텍스트("{stage} 실행")에서 그대로 따온다."""
    doc = {"target": {"platform": "kiro", "id": target_cid, "n_turns": len(seq)},
           "profile": "t", "runner": "manual", "generated_at": "2026-01-01T00:00:00Z",
           "segments": [{"stage": stage, "start_turn": 1, "end_turn": len(seq),
                        "evidence_quote": "실행"}]}
    p = tmp_path / "b.json"
    p.write_text(json.dumps(doc, ensure_ascii=False))
    return p


def test_marker_view_req016_llm_mode_consumes_boundaries_and_skips_non_target(tmp_path):
    """segmentation REQ-016 kiro-stats 배선: mode=llm이면 conversation_id로
    boundaries 대상을 가려 대상 대화만 load_boundaries로 재검증·라벨링하고,
    대상 외 대화는 사유와 함께 skipped로 넘긴다(exit 0에 해당하는 정상 진행)."""
    target, other = build.bedrock_conv(), build.bedrock_conv()
    target["_conversation_id"], other["_conversation_id"] = "target-conv", "other-conv"

    seq = to_sequence(target)
    boundaries_path = _llm_boundaries(tmp_path, "target-conv", seq)
    schema = domain.StageSchema(stages=(domain.StageDef(id="design", unit="design"),))
    profile = Profile(name="t", cells=[], default_reps=[], n=1,
                      run_id_template="{arm}", stage_schema=schema,
                      segmentation=domain.Segmentation(mode="llm", boundaries=boundaries_path))

    v = build_view([target, other], {"mode": "bedrock_token"}, ep_keys=[], profile=profile)

    assert v["n_runs"] == 1
    assert "design" in v["stages"]
    assert v["skipped"] == [{"conversation_id": "other-conv",
                             "reason": "boundaries 대상 아님(target=target-conv)"}]


def test_marker_view_req016_llm_mode_schema_drift_raises(tmp_path):
    """segmentation REQ-016: boundaries가 참조하는 stage가 현행 [stage_schema]에서
    빠지면(드리프트) marker_view.build가 BoundariesError를 그대로 전파한다 —
    cli_kiro.py가 이를 잡아 stderr + exit 1로 잇는다(호출부 책임)."""
    conv = build.bedrock_conv()
    conv["_conversation_id"] = "target-conv"
    seq = to_sequence(conv)
    boundaries_path = _llm_boundaries(tmp_path, "target-conv", seq)
    # 현행 [stage_schema]에는 'design'이 없다(드리프트) — 'other'만 선언.
    schema = domain.StageSchema(stages=(domain.StageDef(id="other", unit="other"),))
    profile = Profile(name="t", cells=[], default_reps=[], n=1,
                      run_id_template="{arm}", stage_schema=schema,
                      segmentation=domain.Segmentation(mode="llm", boundaries=boundaries_path))
    with pytest.raises(BoundariesError, match="design"):
        build_view([conv], {"mode": "bedrock_token"}, ep_keys=[], profile=profile)
