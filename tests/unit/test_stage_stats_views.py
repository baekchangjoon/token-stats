"""REQ-016 — stage-stats `_stats_views`의 C′ 표본 부족 분기.

rv3 골든은 이 분기(EP 귀속 표본 4건 미만)를 구조적으로 보호하지 못한다 — 골든에
렌더되는 5개 셀 모두 EP 표본이 8건씩이라 `len(ep_meds) < 4`가 한 번도 안 탄다
(task-10-brief.md 트랩 경고 참고). `data`/`ms`를 직접 합성해 분기를 구동한다.

generalization REQ-004b/REQ-005 이후 `DEFAULT_STAGE_SCHEMA`는 빈 스키마다(선언
없으면 A′/대사를 정직하게 생략) — 이 파일의 두 번째 테스트는 셀별 A′/대사/B′/C′
생략 처리(스키마와 무관한 관계)를 보고 싶은 것이라, 빈 기본값 대신 스키마가
"선언된" 상태(schema.stages 비어있지 않음)를 합성해 그 경로를 구동한다."""
from tokenstats.core.domain import StageDef, StageSchema
from tokenstats.core.profile import Cell
from tokenstats.stage.render import _stats_views

_DECLARED_SCHEMA = StageSchema(stages=(StageDef(id="step1", unit="step1", role="분석"),))


def test_c_prime_records_skipped_reason_when_ep_sample_too_small():
    cells = [Cell(label="X", arm="x", model="opus", topology="direct",
                  template_like=False, pack_based=False)]
    data = {"X": {1: {"stage": {}, "art": {}, "reason": {},
                      "ep": {"EP1": 5.0, "EP2": 3.0}, "total": 8.0, "recon": []}}}
    ms = {"EP1": {"w_m_tokens": 100}, "EP2": {"w_m_tokens": 200}}

    views = _stats_views(data, [1], cells, ms, _DECLARED_SCHEMA)

    cell_view = views["C_prime"]["cells"][0]
    assert cell_view["rendered"] is False
    assert cell_view["skipped_reason"] and "2건" in cell_view["skipped_reason"]


def test_declared_cell_absent_from_data_is_marked_not_dropped():
    """Finding 3 — 프로파일이 선언했지만 `data`에 없는 셀(rv3의 sonnet 5셀 등)은
    A′/B′/대사/C′ 모두 `rendered: False` + `skipped_reason`으로 남아야 한다.
    이전에는 네 뷰 모두 이 셀을 `cells` 목록에서 조용히 빼버렸다."""
    cells = [
        Cell(label="measured", arm="m", model="opus", topology="direct",
             template_like=False, pack_based=False),
        Cell(label="unmeasured", arm="u", model="sonnet", topology="direct",
             template_like=False, pack_based=False),
    ]
    data = {"measured": {1: {"stage": {}, "art": {}, "reason": {}, "ep": {},
                             "total": 1.0,
                             "recon": [("step1", "O", "0/0", "없음", "⚠️")]}}}
    ms = {"EP1": {"w_m_tokens": 100}}

    views = _stats_views(data, [1], cells, ms, _DECLARED_SCHEMA)

    for view_name in ("A_prime", "reconciliation", "B_prime", "C_prime"):
        labels = {c["label"]: c for c in views[view_name]["cells"]}
        assert set(labels) == {"measured", "unmeasured"}, view_name
        absent = labels["unmeasured"]
        assert absent["rendered"] is False, view_name
        assert absent["skipped_reason"], view_name
