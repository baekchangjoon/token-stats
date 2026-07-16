"""REQ-016 — stage-stats `_stats_views`의 C′ 표본 부족 분기.

rv3 골든은 이 분기(EP 귀속 표본 4건 미만)를 구조적으로 보호하지 못한다 — 골든에
렌더되는 5개 셀 모두 EP 표본이 8건씩이라 `len(ep_meds) < 4`가 한 번도 안 탄다
(task-10-brief.md 트랩 경고 참고). `data`/`ms`를 직접 합성해 분기를 구동한다.
"""
from tokenstats.core.profile import Cell
from tokenstats.stage.render import _stats_views


def test_c_prime_records_skipped_reason_when_ep_sample_too_small():
    cells = [Cell(label="X", arm="x", model="opus", topology="direct",
                  template_like=False, pack_based=False)]
    data = {"X": {1: {"stage": {}, "art": {}, "reason": {},
                      "ep": {"EP1": 5.0, "EP2": 3.0}, "total": 8.0, "recon": []}}}
    ms = {"EP1": {"w_m_tokens": 100}, "EP2": {"w_m_tokens": 200}}

    views = _stats_views(data, [1], cells, ms)

    cell_view = views["C_prime"]["cells"][0]
    assert cell_view["rendered"] is False
    assert cell_view["skipped_reason"] and "2건" in cell_view["skipped_reason"]
