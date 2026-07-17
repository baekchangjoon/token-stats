"""REQ-006 / REQ-007 / REQ-026 — 프로파일.

REQ-007의 유닛 테스트가 특히 중요하다: pack_based는 마커가 0인 단계에서만
판정에 영향을 주는데, flat_template-n8-r41의 마커는 [1,1,8,8,8,7,8,8]로 0이
없다. 즉 pack_based를 '넓게' 잘못 구현해도 골든은 byte-identical로 통과한다.
골든의 탐지력이 오류 방향에 따라 비대칭이므로, 병합 결과를 여기서 직접 단언한다.
"""
import pytest

from tokenstats.core.profile import ProfileNotFound, load_profile


def test_req006_rv3_declares_ten_cells_in_order():
    p = load_profile("rv3")
    assert [c.label for c in p.cells] == [
        "flat/opus", "flat+template/opus", "flat/sonnet", "flat+template/sonnet",
        "prebundled/opus", "prebundled/sonnet", "graph_rag/opus", "graph_rag/sonnet",
        "ctx_clear/opus", "ctx_clear/sonnet",
    ]
    assert p.default_reps == [41, 42, 43]


@pytest.mark.parametrize("arm,template_like,pack_based", [
    ("flat", False, False),
    ("flat_sonnet", False, False),
    ("flat_template", True, False),           # ← 두 술어가 갈리는 지점
    ("flat_template_sonnet", True, False),    # ← 두 술어가 갈리는 지점
    ("prebundled", True, True),
    ("prebundled_sonnet", True, True),
    ("graph_rag", True, True),
    ("graph_rag_sonnet", True, True),
    ("ctx_clear", True, True),
    ("ctx_clear_sonnet", True, True),
])
def test_req007_two_predicates_are_independent(arm, template_like, pack_based):
    p = load_profile("rv3")
    cell = next(c for c in p.cells if c.arm == arm)
    assert cell.template_like is template_like, f"{arm}: template_like 불일치"
    assert cell.pack_based is pack_based, f"{arm}: pack_based 불일치"


def test_req007_predicates_are_not_derivable_from_each_other():
    """template_like ⊃ pack_based 이지만 동치가 아님을 명시적으로 못박는다."""
    p = load_profile("rv3")
    wide = {c.arm for c in p.cells if c.template_like}
    narrow = {c.arm for c in p.cells if c.pack_based}
    assert narrow < wide                                   # 진부분집합
    assert wide - narrow == {"flat_template", "flat_template_sonnet"}


def test_run_id_template():
    p = load_profile("rv3")
    cell = next(c for c in p.cells if c.arm == "prebundled")
    assert p.run_id(cell, 41) == "prebundled-n8-r41"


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
    assert "rv3" in str(ei.value) and "session1" in str(ei.value)
