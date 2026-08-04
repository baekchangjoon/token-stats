"""segmentation REQ-010/011 — [segmentation] 선언 검증·하위호환."""
import textwrap
import pytest
from tokenstats.core.profile import ProfileError, load_profile

BASE = textwrap.dedent("""\
    n = 1
    default_reps = [1]
    [marker_sets.ms]
    rules = [{stage = "plan", cmd_contains = ["run-plan"]}]
    """)


def _write(tmp_path, body):
    p = tmp_path / "p.toml"
    p.write_text(BASE + body)
    return p


def test_seg_req011_omitted_section_defaults_to_markers(tmp_path):
    prof = load_profile(str(_write(tmp_path, "")))
    assert prof.segmentation.mode == "markers"
    assert prof.segmentation.boundaries is None


def test_seg_req010_unknown_key_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'rules'\nmarker_set = 'ms'\nbogus = 1\n")
    with pytest.raises(ProfileError, match="모르는 키"):
        load_profile(str(p))


def test_seg_req010_rules_without_marker_set_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'rules'\n")
    with pytest.raises(ProfileError, match="marker_set"):
        load_profile(str(p))


def test_seg_req010_rules_with_undefined_marker_set_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'rules'\nmarker_set = 'nope'\n")
    with pytest.raises(ProfileError, match="nope"):
        load_profile(str(p))


def test_seg_req010_llm_without_boundaries_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'llm'\n")
    with pytest.raises(ProfileError, match="boundaries"):
        load_profile(str(p))


def test_seg_req010_boundaries_resolved_relative_to_toml(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'llm'\nboundaries = 'b.json'\n")
    prof = load_profile(str(p))
    assert prof.segmentation.boundaries == (tmp_path / "b.json").resolve()


def test_seg_req010_bad_mode_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'auto'\n")
    with pytest.raises(ProfileError, match="mode"):
        load_profile(str(p))
