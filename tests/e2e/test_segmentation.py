"""segmentation REQ-010/011 — [segmentation] 선언 검증·하위호환.
segmentation REQ-012/013/015 — MarkerRule 확장 어휘 + 뷰 A 캐논 턴 통일."""
import json
import textwrap
import pytest
from tokenstats.core.domain import MarkerRule, marker_sets_from_toml
from tokenstats.core.profile import ProfileError, load_profile
from tokenstats.views.a_stage import _segment_session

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


def test_seg_req012_tool_names_and_cmd_regex_match():
    r1 = MarkerRule(stage="s", tool_names=("Task",))
    assert r1.matches("", "", tool_name="Task", turn_idx=5)
    assert not r1.matches("", "", tool_name="Bash", turn_idx=5)
    r2 = MarkerRule(stage="s", cmd_regex=r"pytest\s+-k")
    assert r2.matches("pytest -k foo", "", tool_name="Bash", turn_idx=1)
    assert not r2.matches("pytest", "", tool_name="Bash", turn_idx=1)


def test_seg_req013_boundary_predicates_fire_once():
    r = MarkerRule(stage="verify", after_turn=4)
    assert not r.matches("", "", turn_idx=4)
    assert r.matches("", "", turn_idx=5)          # N+1에서 1회
    assert not r.matches("", "", turn_idx=6)      # 이후 재매칭 없음
    sb = MarkerRule(stage="delegate", subagent_boundary=True)
    assert sb.matches("", "", tool_name="Task", turn_idx=9)
    assert not sb.matches("", "", tool_name="Write", turn_idx=9)


def test_seg_req012_toml_parsing_and_validation(tmp_path):
    sets = marker_sets_from_toml({"m": {"rules": [
        {"stage": "a", "tool_names": ["Task"]},
        {"stage": "b", "cmd_regex": "x+", "after_turn": 3},
    ]}})
    assert sets["m"].rules[0].tool_names == ("Task",)
    assert sets["m"].rules[1].after_turn == 3
    import pytest as _pytest
    from tokenstats.core.domain import DomainConfigError
    with _pytest.raises(DomainConfigError, match="cmd_regex"):
        marker_sets_from_toml({"m": {"rules": [{"stage": "a", "cmd_regex": "("}]}})
    with _pytest.raises(DomainConfigError, match="after_turn"):
        marker_sets_from_toml({"m": {"rules": [{"stage": "a", "after_turn": -1}]}})


def _write_transcript_a_r_a(tmp_path, run_id):
    """캐논 턴 1(a, tool_use)-2(r, tool_result)-3(a) 3턴 transcript.jsonl run 생성
    (tests/e2e/test_usability.py의 _minimal_transcript_run 관례 재사용)."""
    d = tmp_path / run_id
    d.mkdir()
    lines = [
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                    "message": {"id": "m1", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 1},
                                "content": [{"type": "tool_use", "id": "t1", "name": "Bash",
                                            "input": {"command": "echo hi"}}]}}),
        json.dumps({"type": "user", "timestamp": "2026-01-01T00:00:01Z",
                    "message": {"content": [{"type": "tool_result", "content": "hi",
                                             "is_error": False}]}}),
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:02Z",
                    "message": {"id": "m2", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 2}, "content": []}}),
    ]
    (d / "transcript.jsonl").write_text("\n".join(lines) + "\n")
    return d.parent, run_id


def test_seg_req015_after_turn_boundary_on_r_turn_same_across_paths(tmp_path):
    """경계 턴이 r(도구 결과) 턴이어도 뷰 A와 rules 경로가 같은 물리적 턴에서 구간을 연다.

    Step 5 스케치의 ②는 label_turns(Task 4에서 도입)가 아직 없어 컨트롤러 승인
    조정대로 MarkerRule.matches() 직접 단언으로 대체한다 — 같은 물리 턴(캐논 턴 2,
    a-r-a의 r) 검증 의도는 유지한다."""
    from tokenstats.core.domain import DEFAULT_PRICING

    runs, run_id = _write_transcript_a_r_a(tmp_path, "run1")
    rule = MarkerRule(stage="verify", after_turn=1)  # 경계 턴 2(= r 턴)에서 열림

    # ① _segment_session 결과 dict에 그 stage 키가 존재
    per = _segment_session(runs, run_id, [rule], DEFAULT_PRICING)
    assert "verify" in per

    # ② rules 경로(MarkerRule.matches)가 같은 물리적 턴(캐논 턴 2)에서 열리는지
    assert rule.matches("", "", turn_idx=2) is True
