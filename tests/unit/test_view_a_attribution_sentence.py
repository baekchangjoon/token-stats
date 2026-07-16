"""Finding 2 (task-11 리뷰 라운드 1) — views/a_stage.py의 서브에이전트/flat 귀속

설명 문장은 예전에 "batched/per_endpoint/tiering"을 소스에 박아뒀다. rv3 프로파일처럼
서브에이전트 암이 0개인 데이터셋에서도 그 arm들이 "실측 그대로 집계됐다"고 단언하는
거짓 문장이 나왔다 — 100%가 flat 마커-휴리스틱 귀속인데도. 이제 profile.cells에서
동적으로 도출하므로, 두 목록(서브에이전트 arm / flat 휴리스틱 그룹) 중 하나가 비어도
참인 문장이 나와야 한다.
"""
from tokenstats.core.profile import Cell, Profile
from tokenstats.views.a_stage import _attribution_sentence


def _cell(arm: str, topology: str) -> Cell:
    return Cell(label=arm, arm=arm, model="sonnet", topology=topology,
               template_like=False, pack_based=False)


def test_both_present_lists_actual_subagent_arms_in_cell_order():
    """session1처럼 서브에이전트 암과 flat 휴리스틱 그룹이 둘 다 있으면, arm 이름을
    profile.cells 순서 그대로 나열한 문장을 낸다 (골든과 동일 문구가 나와야 한다)."""
    profile = Profile(
        name="session1-like",
        cells=[_cell("batched", "subagent"), _cell("per_endpoint", "subagent"),
               _cell("tiering", "subagent"), _cell("script_driven", "script_driven")],
        default_reps=[1], n=8, run_id_template="{arm}-n{n}-r{rep}",
        view_groups={"A": [{"label": "flat × opus", "run_ids": ["flat-n8-r1"],
                            "model": "opus", "attribution": "heuristic", "markers": "flat"}]})
    sentence = _attribution_sentence(profile)
    assert "batched/per_endpoint/tiering" in sentence
    assert "실측 그대로" in sentence
    assert "휴리스틱 귀속" in sentence
    # script_driven은 topology가 subagent가 아니므로 이 목록에 섞이면 안 된다
    assert "script_driven" not in sentence.split("실측 그대로")[0]


def test_no_subagent_arms_does_not_claim_measured_attribution():
    """rv3처럼 서브에이전트 암이 0개면(topology가 전부 direct/template/pack_based),
    '실측 그대로 집계됐다'는 주장을 하지 않는다 — Finding 2가 지적한 거짓 주장."""
    profile = Profile(
        name="rv3-like",
        cells=[_cell("flat", "direct"), _cell("flat_template", "template")],
        default_reps=[41], n=8, run_id_template="{arm}-n{n}-r{rep}",
        view_groups={"A": [{"label": "flat × opus", "run_ids": ["flat-n8-r41"],
                            "model": "opus", "attribution": "heuristic", "markers": "flat"}]})
    sentence = _attribution_sentence(profile)
    assert "실측 그대로" not in sentence
    assert "서브에이전트 암이 없어" in sentence
    assert "휴리스틱 귀속" in sentence


def test_no_heuristic_groups_does_not_claim_flat_heuristic():
    """flat 마커-휴리스틱 그룹이 없으면(view_groups.A 비어있음), 없는 flat 계열을
    언급하지 않는다 — 대칭적인 오류를 막는다."""
    profile = Profile(
        name="all-subagent",
        cells=[_cell("batched", "subagent")],
        default_reps=[1], n=8, run_id_template="{arm}-n{n}-r{rep}", view_groups={})
    sentence = _attribution_sentence(profile)
    assert "batched" in sentence
    assert "실측 그대로" in sentence
    # 없는 flat 그룹이 실제로 휴리스틱 귀속을 "했다"고 단언하지 않는다 (없다는 사실 언급은 허용)
    assert "휴리스틱 귀속**했다" not in sentence


def test_neither_present_yields_neutral_sentence():
    profile = Profile(name="empty", cells=[], default_reps=[1], n=8,
                      run_id_template="{arm}-n{n}-r{rep}", view_groups={})
    sentence = _attribution_sentence(profile)
    assert "실측 그대로" not in sentence
    assert "휴리스틱 귀속" not in sentence
