"""segmentation REQ-010/011 — [segmentation] 선언 검증·하위호환.
segmentation REQ-012/013/015 — MarkerRule 확장 어휘 + 뷰 A 캐논 턴 통일.
segmentation REQ-014 — rules 평가 알고리즘 + stage CLI 소비.
segmentation REQ-016 — llm 모드 소비(boundaries.json 재검증) + stage CLI 소비.
segmentation REQ-024 — 하이브리드(llm 라벨링→rules 굳힘) 결정성."""
import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from tokenstats.core.domain import DEFAULT_PRICING, MarkerRule, MarkerSet, marker_sets_from_toml
from tokenstats.core.profile import ProfileError, load_profile
from tokenstats.views.a_stage import _segment_session

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")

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
    runs, run_id = _write_transcript_a_r_a(tmp_path, "run1")
    rule = MarkerRule(stage="verify", after_turn=1)  # 경계 턴 2(= r 턴)에서 열림

    # ① _segment_session 결과 dict에 그 stage 키가 존재
    per = _segment_session(runs, run_id, [rule], DEFAULT_PRICING)
    assert "verify" in per

    # ② rules 경로(MarkerRule.matches)가 같은 물리적 턴(캐논 턴 2)에서 열리는지
    assert rule.matches("", "", turn_idx=2) is True


def test_seg_req014_declaration_order_beats_block_order(tmp_path):
    """segmentation REQ-014: _segment_session의 규칙 매칭은 **규칙 선언 순서**가
    우선순위다(도구 호출 블록 순서가 아니다) — rules 평가 알고리즘("규칙을 선언
    순서로 평가, 첫 매칭 승")과 통일하는 의도적 동작(컨트롤러 판정, fix round 1
    Important 1). 한 턴에 tool_use 블록 2개: 블록1은 규칙 뒤쪽에 선언된 stage
    ('late')에, 블록2는 규칙 앞쪽에 선언된 stage('early')에 매칭 — 블록 순서가
    이겼다면 'late'가 채택됐을 것이다."""
    d = tmp_path / "run1"
    d.mkdir()
    line = json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                       "message": {"id": "m1", "model": "claude-sonnet-4-5-20260101",
                                   "usage": {"output_tokens": 7},
                                   "content": [
                                       {"type": "tool_use", "id": "t1", "name": "Bash",
                                        "input": {"command": "run marker-late"}},
                                       {"type": "tool_use", "id": "t2", "name": "Bash",
                                        "input": {"command": "run marker-early"}},
                                   ]}})
    (d / "transcript.jsonl").write_text(line + "\n")

    rules = [MarkerRule(stage="early", cmd_contains=("marker-early",)),  # 규칙 1번째 선언
             MarkerRule(stage="late", cmd_contains=("marker-late",))]    # 규칙 2번째 선언 (블록은 1번째)

    per = _segment_session(tmp_path, "run1", rules, DEFAULT_PRICING)

    assert "early" in per       # 선언 순서상 앞 규칙 채택
    assert "late" not in per    # 블록 순서(1번째 블록이 late 매칭)가 이기지 않음


def test_seg_req001_after_turn_index_precision(tmp_path):
    """segmentation REQ-001: after_turn의 캐논 인덱스가 정확히 1-기준(a/r 포함해
    센 위치)인지 판별한다 — 기존 REQ-015 교차 경로 테스트(after_turn=1, 경계 턴이
    항상 r 턴)는 alpha/beta 양쪽이 성립하는 off-by-one을 놓칠 수 있어 판별력이
    약했다(컨트롤러 리뷰 fix round 1 Important 2). 이 테스트는 두 경계가 서로 다른
    kind(a1/a3)를 가리키게 해 0-기준으로 어긋나면 beta가 부재하고 전부 alpha로
    쏠려 실패한다."""
    d = tmp_path / "run1"
    d.mkdir()
    lines = [
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                    "message": {"id": "m1", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 1}, "content": []}}),   # a1, 캐논 턴 1
        json.dumps({"type": "user", "timestamp": "2026-01-01T00:00:01Z",
                    "message": {"content": [{"type": "tool_result", "content": "x",
                                             "is_error": False}]}}),               # r2, 캐논 턴 2
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:02Z",
                    "message": {"id": "m2", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 9}, "content": []}}),   # a3, 캐논 턴 3
    ]
    (d / "transcript.jsonl").write_text("\n".join(lines) + "\n")

    rules = [MarkerRule(stage="alpha", after_turn=0),  # 캐논 턴 1(=a1)에서 열림
             MarkerRule(stage="beta", after_turn=2)]   # 캐논 턴 3(=a3)에서 열림

    per = _segment_session(tmp_path, "run1", rules, DEFAULT_PRICING)

    c1 = DEFAULT_PRICING.msg_cost({"output_tokens": 1}, "sonnet")
    c3 = DEFAULT_PRICING.msg_cost({"output_tokens": 9}, "sonnet")
    assert c1 != c3  # 두 비용이 달라야 오귀속을 식별할 수 있다
    assert "alpha" in per and "beta" in per
    assert per["alpha"][0] == pytest.approx(c1)  # a1의 비용이 alpha로
    assert per["beta"][0] == pytest.approx(c3)   # a3의 비용이 beta로 (alpha로 쏠리지 않음)


def _mk_seq():
    def a(tool=None, cmd="", path=""):
        blocks = ([{"type": "tool_use", "name": tool,
                    "input": {"command": cmd, "file_path": path}}] if tool else [])
        return {"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet",
                "blocks": blocks}
    return [a(),                                  # 1: 미귀속(첫 라벨 전)
            a("Bash", cmd="run-plan"),            # 2: plan (cmd_contains)
            a(),                                  # 3: 전방 귀속 plan
            a("Task"),                            # 4: delegate (subagent_boundary)
            a("Write", path="src/x.java"),        # 5: build (path_suffix)
            a()]                                  # 6: 전방 귀속 build


def test_seg_req014_declaration_order_first_match_and_forward_fill():
    from tokenstats.segment.rules import label_turns
    ms = MarkerSet(rules=(
        MarkerRule(stage="plan", cmd_contains=("run-plan",)),
        MarkerRule(stage="delegate", subagent_boundary=True),
        MarkerRule(stage="build", path_suffix=(".java",)),
    ), order=("plan", "delegate", "build"))
    assert label_turns(_mk_seq(), ms) == \
        [None, "plan", "plan", "delegate", "build", "build"]


def test_seg_req014_declaration_order_wins_on_conflict():
    from tokenstats.segment.rules import label_turns
    # 턴 4(Task)에 경계 술어와 멤버십 술어가 동시에 맞음 — 선언 순서가 우선
    ms = MarkerSet(rules=(
        MarkerRule(stage="first", tool_names=("Task",)),
        MarkerRule(stage="second", subagent_boundary=True),
    ), order=("first", "second"))
    labels = label_turns(_mk_seq(), ms)
    assert labels[3] == "first"


def test_seg_req014_label_turns_evaluates_boundary_on_r_turn():
    """label_turns가 r 턴에서도 ("", "", "") 1회 평가를 수행하는지 판별하는
    테스트(컨트롤러 리뷰 fix round 1 Important 2) — a(도구 없음)-r-a 3턴에
    after_turn=1(캐논 턴 2 = r 턴에서 경계가 열림) 규칙을 넣는다. r 턴 평가가
    빠지면 경계가 열리지 않아 [None, None, None]이 되어 이 단언이 깨진다."""
    from tokenstats.segment.rules import label_turns
    seq = [{"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet", "blocks": []},
           {"kind": "r"},
           {"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet", "blocks": []}]
    ms = MarkerSet(rules=(MarkerRule(stage="mid", after_turn=1),), order=("mid",))
    assert label_turns(seq, ms) == [None, "mid", "mid"]


def test_seg_req014_rules_mode_e2e_stage_stats(tmp_path):
    """rules 모드 E2E — run-plan(Bash) → Task → .java write 순의 3턴
    transcript.jsonl run과 [segmentation] mode="rules" 프로파일(TOML)을 tmp_path에
    만들고 stage-stats를 서브프로세스로 실행 — exit 0이며 리포트에
    plan·delegate·build 단계 행이 알고리즘 예측 순서로 존재함을 단언한다."""
    run_id = "solo-n1-r1"
    run_dir = tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True)
    lines = [
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                    "message": {"id": "m1", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 1},
                                "content": [{"type": "tool_use", "id": "t1", "name": "Bash",
                                            "input": {"command": "run-plan"}}]}}),
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                    "message": {"id": "m2", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 2},
                                "content": [{"type": "tool_use", "id": "t2", "name": "Task",
                                            "input": {}}]}}),
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:02Z",
                    "message": {"id": "m3", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 3},
                                "content": [{"type": "tool_use", "id": "t3", "name": "Write",
                                            "input": {"file_path": "src/X.java",
                                                      "content": "class X {}"}}]}}),
    ]
    (run_dir / "transcript.jsonl").write_text("\n".join(lines) + "\n")

    profile_toml = textwrap.dedent("""\
        name = "rulestest"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [[cells]]
        label = "solo"
        arm = "solo"
        model = "sonnet"
        topology = "direct"
        template_like = false
        pack_based = false

        [stage_schema]

        [[stage_schema.stages]]
        id = "plan"
        role = "계획"

        [[stage_schema.stages]]
        id = "delegate"
        role = "위임"

        [[stage_schema.stages]]
        id = "build"
        role = "구현"

        [segmentation]
        mode = "rules"
        marker_set = "ms"

        [[marker_sets.ms.rules]]
        stage = "plan"
        cmd_contains = ["run-plan"]

        [[marker_sets.ms.rules]]
        stage = "delegate"
        subagent_boundary = true

        [[marker_sets.ms.rules]]
        stage = "build"
        path_suffix = [".java"]
        """)
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(profile_toml)

    out = tmp_path / "r.md"
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_path),
         "--runs", str(tmp_path / "runs"), "--out", str(out)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr

    md = out.read_text()
    assert "| plan |" in md and "| delegate |" in md and "| build |" in md
    # 알고리즘 예측 순서(선언 순서 = plan, delegate, build)로 등장
    assert md.index("| plan |") < md.index("| delegate |") < md.index("| build |")


# ---------------------------------------------------------------- REQ-016: llm 모드 소비

def _write_llm_run(tmp_path, run_id, texts):
    """3턴(kind='a')짜리 transcript.jsonl run — llm 모드 boundaries evidence_quote가
    부분 문자열로 매칭될 텍스트를 각 턴에 심는다(빈 문자열이면 tool_use 블록 없는
    맨몸 턴). 반환: runs 부모 디렉터리."""
    run_dir = tmp_path / "runs" / run_id
    run_dir.mkdir(parents=True)
    lines = []
    for i, text in enumerate(texts, start=1):
        content = [{"type": "text", "text": text}] if text else []
        lines.append(json.dumps({
            "type": "assistant", "timestamp": f"2026-01-01T00:00:0{i}Z",
            "message": {"id": f"m{i}", "model": "claude-sonnet-4-5-20260101",
                        "usage": {"output_tokens": i}, "content": content}}))
    (run_dir / "transcript.jsonl").write_text("\n".join(lines) + "\n")
    return run_dir.parent


def _write_boundaries(tmp_path, target_id, n_turns, segments, name="b.json"):
    doc = {"target": {"platform": "cc", "id": target_id, "n_turns": n_turns},
           "profile": "llmtest", "runner": "manual",
           "generated_at": "2026-01-01T00:00:00Z", "segments": segments}
    p = tmp_path / name
    p.write_text(json.dumps(doc, ensure_ascii=False))
    return p


_LLM_PLAN_BUILD_SEGMENTS = [
    {"stage": "plan", "start_turn": 1, "end_turn": 2, "evidence_quote": "plan work"},
    {"stage": "build", "start_turn": 3, "end_turn": 3, "evidence_quote": "build work"},
]


def _llm_profile_toml(*, stage_schema, extra_cells=""):
    return textwrap.dedent(f"""\
        name = "llmtest"
        default_reps = [1]
        n = 1
        run_id_template = "{{arm}}-n{{n}}-r{{rep}}"

        [[cells]]
        label = "solo"
        arm = "solo"
        model = "sonnet"
        topology = "direct"
        template_like = false
        pack_based = false
        {extra_cells}
        [stage_schema]
        {stage_schema}
        [segmentation]
        mode = "llm"
        boundaries = "b.json"
        """)


_PLAN_BUILD_SCHEMA = textwrap.dedent("""\
    [[stage_schema.stages]]
    id = "plan"
    role = "계획"

    [[stage_schema.stages]]
    id = "build"
    role = "구현"
    """)


def test_seg_req016_valid_boundaries_consumed_with_llm_label(tmp_path):
    """boundaries.json(Task 7 산출물 형식)을 손으로 작성 → stage-stats mode=llm.
    단언: exit 0 + 단계 표가 boundaries 구간대로 렌더 + 리포트 머리말에 `llm`
    라벨이 병기(segmentation REQ-016 잔여 — REQ-028이 배선한 머리말 줄)."""
    run_id = "solo-n1-r1"
    runs = _write_llm_run(tmp_path, run_id,
                          ["doing the plan work", "", "doing the build work"])
    _write_boundaries(tmp_path, run_id, 3, _LLM_PLAN_BUILD_SEGMENTS)
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(_llm_profile_toml(stage_schema=_PLAN_BUILD_SCHEMA))

    out = tmp_path / "r.md"
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_path),
         "--runs", str(runs), "--out", str(out)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr

    md = out.read_text()
    assert "| plan |" in md and "| build |" in md
    assert "세그먼테이션: mode=llm (라벨: llm)" in md


def test_seg_req016_turn_count_mismatch_exit1(tmp_path):
    """target.n_turns를 실제와 다르게 변조 → exit 1 + '턴 수 불일치' stderr."""
    run_id = "solo-n1-r1"
    runs = _write_llm_run(tmp_path, run_id,
                          ["doing the plan work", "", "doing the build work"])
    _write_boundaries(tmp_path, run_id, 99, _LLM_PLAN_BUILD_SEGMENTS)  # 실제 3턴인데 99로 변조
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(_llm_profile_toml(stage_schema=_PLAN_BUILD_SCHEMA))

    out = tmp_path / "r.md"
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_path),
         "--runs", str(runs), "--out", str(out)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 1
    assert "턴 수 불일치" in p.stderr


def test_seg_req016_schema_drift_exit1(tmp_path):
    """boundaries의 stage를 현행 프로파일 [stage_schema]에서 제거 → exit 1 + 사유."""
    run_id = "solo-n1-r1"
    runs = _write_llm_run(tmp_path, run_id,
                          ["doing the plan work", "", "doing the build work"])
    _write_boundaries(tmp_path, run_id, 3, _LLM_PLAN_BUILD_SEGMENTS)  # 'plan'/'build' 둘 다 참조
    # 현행 [stage_schema]에는 'build'만 선언 — 'plan'이 드리프트
    drifted_schema = textwrap.dedent("""\
        [[stage_schema.stages]]
        id = "build"
        role = "구현"
        """)
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(_llm_profile_toml(stage_schema=drifted_schema))

    out = tmp_path / "r.md"
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_path),
         "--runs", str(runs), "--out", str(out)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 1
    assert "plan" in p.stderr and "[stage_schema]" in p.stderr


def test_seg_req016_non_target_runs_skipped_with_reason(tmp_path):
    """2 run 분석, boundaries는 run1만 대상 → run2는 '**생략** — boundaries 대상
    아님' 사유(리포트 본문·stderr·stats.json 3면), exit 0."""
    target_run_id = "solo-n1-r1"
    other_run_id = "extra-n1-r1"
    runs = _write_llm_run(tmp_path, target_run_id,
                          ["doing the plan work", "", "doing the build work"])
    # other_run_id는 transcript조차 없다 — target.id 불일치는 seq 로드 전에 peek만으로
    # 걸러지므로 재검증(및 그 전제인 transcript 존재)이 필요 없다는 설계를 그대로 검증한다.
    _write_boundaries(tmp_path, target_run_id, 3, _LLM_PLAN_BUILD_SEGMENTS)
    extra_cell = textwrap.dedent("""\
        [[cells]]
        label = "extra"
        arm = "extra"
        model = "sonnet"
        topology = "direct"
        template_like = false
        pack_based = false
        """)
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(_llm_profile_toml(stage_schema=_PLAN_BUILD_SCHEMA, extra_cells=extra_cell))

    out = tmp_path / "r.md"
    json_out = tmp_path / "r.json"
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_path),
         "--runs", str(runs), "--out", str(out), "--json", str(json_out)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr

    # 면 1: 리포트 본문
    md = out.read_text()
    assert f"- **생략** — {other_run_id}: boundaries 대상 아님" in md
    # 면 2: stderr
    assert other_run_id in p.stderr and "boundaries 대상 아님" in p.stderr
    # 면 3: stats.json warnings
    stats = json.loads(json_out.read_text())
    assert any(other_run_id in w and "boundaries 대상 아님" in w for w in stats["warnings"])


# ---------------------------------------------------------------- REQ-028: 모드·라벨 항상 병기

def test_seg_req028_segmentation_field_always_present(tmp_path):
    """[segmentation] 미선언 프로파일 실행 → stats.json에 segmentation ==
    {"mode": "markers", "attribution": "measured"} + 리포트 머리말에
    '세그먼테이션: mode=markers' 줄. mode="rules" 프로파일 실행 →
    {"mode": "rules", "attribution": "heuristic"}. stage-stats·kiro-stats 양쪽
    모두 검증한다(브리프 지시 — Task 4/8이 [segmentation] 소비는 이미 배선했지만
    stats.json 필드·리포트 헤더 병기는 이 태스크 신설분)."""
    runs_empty = tmp_path / "runs_empty"
    runs_empty.mkdir()

    # --- stage-stats: [segmentation] 미선언 → markers/measured ---
    prof_default = _write(tmp_path, "")
    out1, js1 = tmp_path / "r1.md", tmp_path / "r1.json"
    p1 = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_default),
         "--runs", str(runs_empty), "--out", str(out1), "--json", str(js1)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p1.returncode == 0, p1.stderr
    stats1 = json.loads(js1.read_text())
    assert stats1["segmentation"] == {"mode": "markers", "attribution": "measured"}
    assert "세그먼테이션: mode=markers (라벨: measured)" in out1.read_text()

    # --- stage-stats: mode="rules" → rules/heuristic ---
    prof_rules = _write(tmp_path, "[segmentation]\nmode = 'rules'\nmarker_set = 'ms'\n")
    out2, js2 = tmp_path / "r2.md", tmp_path / "r2.json"
    p2 = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(prof_rules),
         "--runs", str(runs_empty), "--out", str(out2), "--json", str(js2)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p2.returncode == 0, p2.stderr
    stats2 = json.loads(js2.read_text())
    assert stats2["segmentation"] == {"mode": "rules", "attribution": "heuristic"}
    assert "세그먼테이션: mode=rules (라벨: heuristic)" in out2.read_text()

    # --- kiro-stats: [segmentation] 미선언(--profile 자체 없음) → markers/measured ---
    from tests.fixtures.kiro import build
    conv = build.plan_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    out3, js3 = tmp_path / "r3.md", tmp_path / "r3.json"
    p3 = subprocess.run(
        [PY, "-m", "tokenstats.cli_kiro", "--db", str(db), "--ledger", str(led),
         "--out", str(out3), "--json", str(js3)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p3.returncode == 0, p3.stderr
    stats3 = json.loads(js3.read_text())
    assert stats3["segmentation"] == {"mode": "markers", "attribution": "measured"}
    assert "세그먼테이션: mode=markers (라벨: measured)" in out3.read_text()

    # --- kiro-stats: mode="rules" → rules/heuristic ---
    prof_krules = tmp_path / "krules.toml"
    prof_krules.write_text(textwrap.dedent("""\
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [marker_sets.ms]
        rules = [{stage = "plan", cmd_contains = ["run-plan"]}]

        [segmentation]
        mode = "rules"
        marker_set = "ms"
        """))
    out4, js4 = tmp_path / "r4.md", tmp_path / "r4.json"
    p4 = subprocess.run(
        [PY, "-m", "tokenstats.cli_kiro", "--db", str(db), "--ledger", str(led),
         "--profile", str(prof_krules), "--out", str(out4), "--json", str(js4)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p4.returncode == 0, p4.stderr
    stats4 = json.loads(js4.read_text())
    assert stats4["segmentation"] == {"mode": "rules", "attribution": "heuristic"}
    assert "세그먼테이션: mode=rules (라벨: heuristic)" in out4.read_text()


# ---------------------------------------------------------------- REQ-024: 하이브리드 결정성

SEGMENT_BIN = REPO / ".venv" / "bin" / "tokenstats-segment"


def _seg_stub_env(bin_dir: Path) -> dict:
    """tests/e2e/test_segment_cli.py의 _stub_env와 동일한 PATH 완전 대체 방식 —
    원 PATH 뒤에 이어붙이면 이 머신에 실제 설치된 claude가 여전히 발견돼, 스텁 대신
    실 바이너리가 호출될(과금+대기) 위험이 있다."""
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin"
    return env


def _write_segment_stub(bin_dir: Path, stdout_json: dict):
    """PATH 상의 가짜 claude 실행파일 — 호출되면 고정 JSON을 stdout에 낸다."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "claude"
    script.write_text(
        "#!/bin/sh\n"
        "cat <<'EOF'\n"
        f"{json.dumps(stdout_json, ensure_ascii=False)}\n"
        "EOF\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _hybrid_run_dir(parent: Path, run_id: str) -> Path:
    """plan(Bash) → 무표식 중간 턴 → build(.java Write) 3턴 transcript.jsonl.
    rep1·rep2가 이 함수를 각각 호출해 **동일 내용**을 만든다."""
    d = parent / "runs" / run_id
    d.mkdir(parents=True)
    lines = [
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                    "message": {"id": "m1", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 1},
                                "content": [{"type": "tool_use", "id": "t1", "name": "Bash",
                                            "input": {"command": "do plan work"}}]}}),
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                    "message": {"id": "m2", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 2},
                                "content": [{"type": "text", "text": "middle turn"}]}}),
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:02Z",
                    "message": {"id": "m3", "model": "claude-sonnet-4-5-20260101",
                                "usage": {"output_tokens": 3},
                                "content": [{"type": "tool_use", "id": "t3", "name": "Write",
                                            "input": {"file_path": "src/X.java",
                                                      "content": "class X {}"}}]}}),
    ]
    (d / "transcript.jsonl").write_text("\n".join(lines) + "\n")
    return d.parent  # runs 부모


_HYBRID_SEGMENT_STUB = {"segments": [
    {"stage": "plan", "start_turn": 1, "end_turn": 1, "evidence_quote": "do plan work"},
    {"stage": "build", "start_turn": 2, "end_turn": 3, "evidence_quote": "src/X.java"},
]}


def _hybrid_schema_profile(tmp_path) -> Path:
    """tokenstats-segment 라벨링(①②)용 — [stage_schema]만 필요."""
    p = tmp_path / "seg_profile.toml"
    p.write_text(
        'name = "hybrid-seg"\n\n'
        "[stage_schema]\n\n"
        '[[stage_schema.stages]]\n'
        'id = "plan"\n'
        'role = "계획"\n\n'
        '[[stage_schema.stages]]\n'
        'id = "build"\n'
        'role = "구현"\n')
    return p


def _hybrid_rules_profile(tmp_path, after_turn: int) -> Path:
    """boundaries.json에서 유도한 after_turn 규칙 — 수동 굳힘 재현(③)."""
    p = tmp_path / "rules_profile.toml"
    p.write_text(textwrap.dedent(f"""\
        name = "hybridtest"
        default_reps = [1]
        n = 1
        run_id_template = "{{arm}}-n{{n}}-r{{rep}}"

        [[cells]]
        label = "solo"
        arm = "solo"
        model = "sonnet"
        topology = "direct"
        template_like = false
        pack_based = false

        [stage_schema]

        [[stage_schema.stages]]
        id = "plan"
        role = "계획"

        [[stage_schema.stages]]
        id = "build"
        role = "구현"

        [segmentation]
        mode = "rules"
        marker_set = "ms"

        [[marker_sets.ms.rules]]
        stage = "plan"
        cmd_contains = ["do plan work"]

        [[marker_sets.ms.rules]]
        stage = "build"
        after_turn = {after_turn}
        """))
    return p


def _stage_table_rows(md: str) -> str:
    """리포트에서 단계 귀속 표 행(| plan | ... / | build | ...)만 추출 — 두
    리포트를 비교할 때 표와 무관한 헤더 텍스트 차이에 흔들리지 않게 한다.

    코드 리뷰 fix round 1 Important 1: prefix 매칭이 0행이 되면(리포트 형식이
    바뀌어 "| plan |"/"| build |"로 시작하는 행이 사라지는 경우) 양쪽이 빈
    문자열끼리 비교돼 거짓 동등으로 조용히 통과할 수 있다 — 여기서 막는다."""
    rows = [line for line in md.splitlines()
            if line.startswith("| plan |") or line.startswith("| build |")]
    assert rows, "단계 표 행을 하나도 못 찾음 — 리포트 형식 변화 의심"
    return "\n".join(rows)


def test_seg_req024_hybrid_llm_to_rules_deterministic(tmp_path):
    """하이브리드 결정성(S-13) — 단언 계약:
    ① 동일 내용 transcript 2 rep 생성 ② rep1을 스텁 러너로 tokenstats-segment
    → boundaries.json ③ 그 경계 턴 idx에서 유도한 after_turn 규칙으로 rules
    프로파일 작성(수동 굳힘 재현) ④ rep1·rep2를 mode=rules로 stage-stats 실행 —
    두 리포트의 단계 귀속 표가 동일하고, 같은 명령 재실행 결과가 byte 동일."""
    # ① 동일 내용 transcript 2 rep
    rep1_dir, rep2_dir = tmp_path / "rep1", tmp_path / "rep2"
    rep1_dir.mkdir()
    rep2_dir.mkdir()
    run_id = "solo-n1-r1"
    runs1 = _hybrid_run_dir(rep1_dir, run_id)
    runs2 = _hybrid_run_dir(rep2_dir, run_id)

    # ② rep1을 스텁 러너로 tokenstats-segment → boundaries.json
    seg_profile = _hybrid_schema_profile(tmp_path)
    boundaries_path = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_segment_stub(bin_dir, _HYBRID_SEGMENT_STUB)
    p_seg = subprocess.run(
        [str(SEGMENT_BIN), "--runs", str(runs1), "--run-id", run_id,
         "--profile", str(seg_profile), "--out", str(boundaries_path)],
        capture_output=True, text=True, env=_seg_stub_env(bin_dir))
    assert p_seg.returncode == 0, p_seg.stderr
    boundaries = json.loads(boundaries_path.read_text())

    # ③ 경계 턴 idx에서 after_turn 유도(수동 굳힘 재현) — 두 번째 구간의
    # start_turn 직전 턴에서 열린다(label_turns의 "N+1에서 1회" 관례, REQ-013).
    segments = sorted(boundaries["segments"], key=lambda s: s["start_turn"])
    assert len(segments) == 2
    after_turn = segments[1]["start_turn"] - 1
    rules_profile = _hybrid_rules_profile(tmp_path, after_turn)

    # ④ rep1·rep2 각각을 mode=rules로 stage-stats 실행
    out1 = tmp_path / "r1.md"
    p1 = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(rules_profile),
         "--runs", str(runs1), "--out", str(out1)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p1.returncode == 0, p1.stderr

    out2 = tmp_path / "r2.md"
    p2 = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(rules_profile),
         "--runs", str(runs2), "--out", str(out2)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p2.returncode == 0, p2.stderr

    md1, md2 = out1.read_text(), out2.read_text()
    # 알고리즘 예측(수동 유도: 턴1→plan, 턴2-3→build, output_tokens 1 vs 2+3)과
    # 일치 — 행이 존재한다는 것만으로는 "귀속이 맞다"를 보증하지 않으므로 몫까지
    # 못박는다(턴1의 output_tokens=1 : 턴2+3의 2+3=5 → 1/6=17%, 5/6=83%).
    assert "| plan | 계획 | $0.00 (17%) |" in md1
    assert "| build | 구현 | $0.00 (83%) |" in md1
    rows1, rows2 = _stage_table_rows(md1), _stage_table_rows(md2)
    # 코드 리뷰 fix round 1 Important 1: 행 수가 기대치와 일치함을 명시적으로
    # 못박아, 두 표가 우연히 둘 다 비어(또는 형식이 바뀌어 부분적으로만 비어)
    # 거짓 동등이 되는 경로를 차단한다(_stage_table_rows의 비어있지 않음 가드와
    # 짝). 리포트 본문에는 "| plan |"/"| build |"로 시작하는 행이 단계 귀속 비용
    # 표(A′)와 마커-증거 대사 표(대사) 두 곳에 나오므로 선언 단계 수(2)의 2배.
    assert len(rows1.splitlines()) == 4
    assert rows1 == rows2  # 두 rep의 단계 귀속 표 동일

    # 같은 명령 재실행 → byte 동일 (결정성)
    out1_rerun = tmp_path / "r1_rerun.md"
    p1_rerun = subprocess.run(
        [PY, "-m", "tokenstats.cli_stage", "--profile", str(rules_profile),
         "--runs", str(runs1), "--out", str(out1_rerun)],
        cwd=tmp_path, capture_output=True, text=True)
    assert p1_rerun.returncode == 0, p1_rerun.stderr
    assert out1_rerun.read_bytes() == out1.read_bytes()


# ---------------------------------------------------------------- REQ-025: 문서 게이트

def test_seg_req025_docs_mention_new_contracts():
    """문서-동작 일치 단언(기존 tests/e2e/test_generalization.py 패턴) — 신
    계약(세그먼테이션 3모드·approx 층·tokenstats-segment)이 각 문서에 실재하는지
    핵심 문자열로 잠근다."""
    R = Path(__file__).resolve().parents[2]
    ps = (R / "docs/profile-schema.md").read_text()
    assert "[segmentation]" in ps and "after_turn" in ps and "subagent_boundary" in ps
    sc = (R / "docs/stats-json-contract.md").read_text()
    assert '"approx"' in sc and "attribution" in sc
    assert "llm" in sc and "heuristic" in sc
    gd = (R / "docs/guide.md").read_text()
    assert "tokenstats-segment" in gd and "하이브리드" in gd
    assert "tokenstats-segment" in (R / "README.md").read_text()
    for sk in ("token-stats", "kiro-stats", "token-stats-instrument"):
        text = (R / f".claude/skills/{sk}/SKILL.md").read_text()
        assert "segment" in text or "approx" in text, sk
    kiro_doc = (R / "tokenstats/core/kiro.py").read_text()
    assert "context_usage_percentage" in kiro_doc and "context_window_tokens" in kiro_doc
