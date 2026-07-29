"""REQ-006 / REQ-007 / REQ-026 — 프로파일.

REQ-007의 유닛 테스트가 특히 중요하다: pack_based는 마커가 0인 단계에서만
판정에 영향을 주는데, 골든 뷰의 마커 집계는 0이 없는 셀도 있다. 즉 pack_based를
'넓게' 잘못 구현해도 골든은 byte-identical로 통과할 수 있다. 골든의 탐지력이
오류 방향에 따라 비대칭이므로, 병합 결과를 여기서 직접 단언한다.

generalization REQ-023 인벤토리 #11: 내장 이름 조회·오류 메시지 계약을 demo
기준으로 승계한다(더 이상 존재하지 않는 rv3/session1 대신). demo 프로파일의
두 셀(solo/team)은 둘 다 template_like=False, pack_based=False다 — 그래서
"두 술어가 실제로 갈리는" 속성(REQ-007 predicates_are_not_derivable)은 rv3처럼
다양한 조합을 가진 신설 프로파일 파일로 별도 검증한다(내장 프로파일 자체가
그 변주를 가질 필요는 없다 — 로더가 두 필드를 독립적으로 읽는지가 검증 대상).
"""
import pytest

from tokenstats.core.profile import ProfileNotFound, load_profile


def test_req006_demo_declares_two_cells_in_order():
    p = load_profile("demo")
    assert [c.label for c in p.cells] == ["solo", "team"]
    assert p.default_reps == [1, 2]


@pytest.mark.parametrize("arm,template_like,pack_based", [
    ("solo", False, False),
    ("team", False, False),
])
def test_req007_two_predicates_are_independent(arm, template_like, pack_based):
    p = load_profile("demo")
    cell = next(c for c in p.cells if c.arm == arm)
    assert cell.template_like is template_like, f"{arm}: template_like 불일치"
    assert cell.pack_based is pack_based, f"{arm}: pack_based 불일치"


def test_req007_predicates_are_not_derivable_from_each_other(tmp_path):
    """template_like ⊃ pack_based 이지만 동치가 아님을 명시적으로 못박는다.

    내장 demo 프로파일은 두 셀 다 (False, False)라 이 속성을 보여줄 변주가 없다 —
    합성 프로파일 파일로 template_like=True/pack_based=False인 셀 하나를 더해
    로더가 두 필드를 서로에게서 유도하지 않고 독립적으로 읽음을 확인한다.
    """
    toml = tmp_path / "mixed.toml"
    toml.write_text(
        'name = "mixed"\n'
        'default_reps = [1]\n'
        'n = 1\n'
        'run_id_template = "{arm}-n{n}-r{rep}"\n'
        '[[cells]]\n'
        'label = "wide/opus"\n'
        'arm = "wide"\n'
        'model = "opus"\n'
        'topology = "direct"\n'
        'template_like = true\n'
        'pack_based = false\n'
        '[[cells]]\n'
        'label = "narrow/opus"\n'
        'arm = "narrow"\n'
        'model = "opus"\n'
        'topology = "direct"\n'
        'template_like = true\n'
        'pack_based = true\n'
    )
    p = load_profile(str(toml))
    wide = {c.arm for c in p.cells if c.template_like}
    narrow = {c.arm for c in p.cells if c.pack_based}
    assert narrow < wide                                   # 진부분집합
    assert wide - narrow == {"wide"}


def test_run_id_template():
    p = load_profile("demo")
    cell = next(c for c in p.cells if c.arm == "solo")
    assert p.run_id(cell, 1) == "solo-n3-r1"


def test_req026_profile_from_file_path(tmp_path):
    toml = tmp_path / "custom.toml"
    toml.write_text(
        'schema_version = 1\n'
        'name = "custom"\n'
        'default_reps = [7]\n'
        'n = 4\n'
        'run_id_template = "{arm}-n{n}-r{rep}"\n'
        '[[cells]]\n'
        'label = "x/opus"\n'
        'arm = "x"\n'
        'model = "opus"\n'
        'topology = "direct"\n'
        'template_like = false\n'
        'pack_based = false\n'
    )
    p = load_profile(str(toml))
    assert p.name == "custom"
    assert p.run_id(p.cells[0], 7) == "x-n4-r7"


def test_req026_unknown_name_lists_builtins():
    with pytest.raises(ProfileNotFound) as ei:
        load_profile("rv4")
    assert "demo" in str(ei.value)
