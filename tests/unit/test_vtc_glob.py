"""REQ-020 — vtc glob 중복집계.

골든으로는 원리적으로 검증 불가하다: rv3엔 vtc-red/가 0건이라 수정 전후 출력이
같다. 세션1 batched-n8-r3엔 8건이 실재해 이미 이중집계 중이지만, 골든 조합
(rv3 × stage_stats)이 그 경로를 안 탄다. 합성 fixture가 유일한 검증 수단이다.
"""
from pathlib import Path

from tokenstats.stage.reconcile import count_step2b_artifacts

FIXTURE = Path(__file__).parent.parent / "fixtures" / "vtc_double_count"


def test_req020_vtc_dirs_counted_once():
    """vtc-red 3 + vtc-other 2 = 5. 버그가 있으면 8(=3+5)이 된다."""
    snap = FIXTURE / "snapshot"
    assert count_step2b_artifacts(snap) == 5


def test_req020_session1_batched_r3_is_the_live_case(repo):
    """이 버그는 잠복이 아니다 — 세션1 데이터에서 이미 살아 있다."""
    snap = repo / "results" / "prior-e44fa24" / "runs" / "batched-n8-r3" / "snapshot"
    red = list(snap.glob("artifacts/vtc-red/*"))
    wide = list(snap.glob("artifacts/vtc*/*"))
    assert len(red) == 8 and len(wide) == 8, "전제 확인: red ⊂ wide"
    assert count_step2b_artifacts(snap) == 8, "합집합이지 합이 아니다"
