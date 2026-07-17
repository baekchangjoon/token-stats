"""범용화 ①·② — 도메인 설정(가격표·분류표·마커·단계 체계·마커셋)의 프로파일 외부화.

두 축을 검증한다:
  1. 기본값 동등성 — 섹션을 생략한 프로파일은 legacy 상수와 동일하게 동작한다
     (행위 보존 게이트의 유닛 레벨 방어선; E2E는 test_golden.py가 겸한다).
  2. 덮어쓰기 — TOML 섹션이 실제로 동작을 바꾸고, 잘못된 선언은 ProfileError로
     정직하게 실패한다(exit 2 경로).
"""
import json

import pytest

from tokenstats.core import domain
from tokenstats.core.profile import Cell, ProfileError, load_profile
from tokenstats.stage.parse import parse_run
from tokenstats.stage.reconcile import reconcile


def _load(tmp_path, body: str):
    f = tmp_path / "p.toml"
    f.write_text('schema_version = 2\nname = "t"\ndefault_reps = [1]\nn = 1\n' + body)
    return load_profile(str(f))


# ---------------------------------------------------------------- 기본값 동등성

def test_default_profile_uses_legacy_domain_constants(tmp_path):
    p = _load(tmp_path, "")
    assert p.pricing is domain.DEFAULT_PRICING
    assert p.marker_re is domain.DEFAULT_MARKER_RE
    assert p.classify_token is domain.DEFAULT_TOKEN_CLASSIFY
    assert p.classify_stage is domain.DEFAULT_STAGE_CLASSIFY
    assert p.stage_schema is domain.DEFAULT_STAGE_SCHEMA
    assert set(p.marker_sets) == {"flat", "template"}


def test_builtin_profiles_keep_legacy_domain(tmp_path):
    for name in ("rv3", "session1"):
        p = load_profile(name)
        assert p.pricing is domain.DEFAULT_PRICING
        assert p.stage_schema is domain.DEFAULT_STAGE_SCHEMA
        assert p.classify_token is domain.DEFAULT_TOKEN_CLASSIFY
        assert p.classify_stage is domain.DEFAULT_STAGE_CLASSIFY
        assert p.marker_re is domain.DEFAULT_MARKER_RE
        assert p.marker_sets == domain.DEFAULT_MARKER_SETS


def test_default_stage_schema_matches_legacy_constants():
    s = domain.DEFAULT_STAGE_SCHEMA
    assert s.ids == ["prestep", "step1", "step0", "step2", "step2b", "step3", "step4", "step5"]
    assert s.units == [f"legacy-exp-{i}" for i in s.ids]
    assert s.skill_stage["generate-vtc-from-red-params"] == "step2b"
    assert s.skill_stage["template-render"] == "step4"
    assert s.norm("step3b") == "step3"
    assert s.analysis_stages == frozenset({"step0", "step1", "step2", "step2b", "step3"})


def test_default_marker_rules_match_legacy_lambdas():
    flat = {r.stage: r for r in domain.DEFAULT_MARKER_SETS["flat"].rules}
    # legacy lambda: "generate-test-plan" in cmd or "test-plan" in path
    assert flat["legacy-exp-step2"].matches("run generate-test-plan", "")
    assert flat["legacy-exp-step2"].matches("", "artifacts/test-plan/x.json")
    assert not flat["legacy-exp-step2"].matches("other", "other")
    # legacy lambda: analyze 스킬 3종 or *.sql or /analyze- or external-calls
    assert flat["legacy-exp-step3"].matches("analyze-test-data", "")
    assert flat["legacy-exp-step3"].matches("", "sql/insert.sql")
    assert flat["legacy-exp-step3"].matches("", "artifacts/analyze-auth/x")
    # legacy lambda: path regex
    assert flat["legacy-exp-step4"].matches("", "src/test/java/FooTest.java")
    assert not flat["legacy-exp-step4"].matches("", "src/main/java/Foo.java")


# ---------------------------------------------------------------- [pricing]

def test_pricing_override_changes_cost_math(tmp_path):
    p = _load(tmp_path, """
[pricing]
fallback = "big"
cache_write_mult = 3.0
cache_read_mult = 0.5
[pricing.models]
big = [10, 100]
""")
    assert p.pricing.resolve("model-big-v1") == "big"
    assert p.pricing.resolve("unknown") == "big"
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
             "cache_creation_input_tokens": 1_000_000,
             "cache_read_input_tokens": 1_000_000}
    # 10 + 100 + 10*3.0 + 10*0.5 = 145
    assert p.pricing.msg_cost(usage, "big") == pytest.approx(145.0)


def test_pricing_fallback_must_exist_in_models(tmp_path):
    with pytest.raises(ProfileError, match="fallback"):
        _load(tmp_path, """
[pricing]
fallback = "nope"
[pricing.models]
big = [10, 100]
""")


# ---------------------------------------------------------------- [classify]

def test_classify_override_reroutes_kinds(tmp_path):
    p = _load(tmp_path, """
[classify.token_stats]
fallback = "etc"
rules = [
  {kind = "Terraform", pattern = '\\.tf$'},
  {kind = "Doc", pattern = '\\.mdx?$', ignore_case = true},
]
""")
    assert p.classify_token.classify("infra/main.tf") == "Terraform"
    assert p.classify_token.classify("README.MD") == "Doc"
    assert p.classify_token.classify("x.py") == "etc"
    # stage_stats 쪽은 건드리지 않았으므로 기본표 유지 — 두 표는 독립이다
    assert p.classify_stage is domain.DEFAULT_STAGE_CLASSIFY


def test_classify_bad_regex_is_honest_failure(tmp_path):
    with pytest.raises(ProfileError, match="classify"):
        _load(tmp_path, """
[classify.token_stats]
rules = [ {kind = "X", pattern = '('} ]
""")


# ---------------------------------------------------------------- [markers]

def test_marker_regex_override(tmp_path):
    p = _load(tmp_path, r"""
[markers]
regex = 'MYPROJ_PHASE\s+(\w+)\s+(\S+)'
name = "MYPROJ_PHASE"
""")
    m = p.marker_re.search("echo MYPROJ_PHASE designing GLOBAL")
    assert m and m.group(1) == "designing" and m.group(2) == "GLOBAL"
    assert p.marker_name == "MYPROJ_PHASE"


def test_marker_regex_needs_two_groups(tmp_path):
    with pytest.raises(ProfileError, match="캡처 그룹"):
        _load(tmp_path, r"""
[markers]
regex = 'ONLY_ONE\s+(\w+)'
""")


def test_marker_regex_rejects_more_than_two_groups(tmp_path):
    """3벤더 리뷰 C1 — 3그룹이면 findall 언패킹이 실행 중 크래시하므로 로드 시점에 거부."""
    with pytest.raises(ProfileError, match="캡처 그룹"):
        _load(tmp_path, r"""
[markers]
regex = '(FOO|BAR)_PHASE\s+(\w+)\s+(\S+)'
""")


def test_scalar_string_where_list_expected_is_honest_failure(tmp_path):
    """3벤더 리뷰 C2 — tuple("run-design")이 문자 튜플이 되어 카운트가 조용히 폭증하는
    것을 로드 시점에 거부한다."""
    with pytest.raises(ProfileError, match="문자열 배열"):
        _load(tmp_path, """
[[stage_schema.stages]]
id = "a"
skills = "run-design"
""")
    with pytest.raises(ProfileError, match="문자열 배열"):
        _load(tmp_path, """
[marker_sets.x]
rules = [ {stage = "a", cmd_contains = "run-design"} ]
""")


def test_wrong_toml_value_types_exit_as_profile_error(tmp_path):
    """3벤더 리뷰 C3/A2 — 타입 오류가 traceback(exit 1)이 아니라 ProfileError(exit 2)."""
    with pytest.raises(ProfileError):
        _load(tmp_path, """
[pricing]
fallback = "opus"
[pricing.models]
opus = 5
""")
    with pytest.raises(ProfileError):
        _load(tmp_path, """
[classify.token_stats]
rules = ["not-a-table"]
""")
    with pytest.raises(ProfileError):
        _load(tmp_path, """
[pricing]
cache_write_mult = "많이"
[pricing.models]
opus = [5, 25]
""")


# ---------------------------------------------------------------- [stage_schema] / [marker_sets]

_CUSTOM_SCHEMA = r"""
[markers]
regex = 'MYPROJ_PHASE\s+(\w+)\s+(\S+)'
name = "MYPROJ_PHASE"

[stage_schema]
analysis_stages = ["designing"]
[stage_schema.alias]
design2 = "designing"
[[stage_schema.stages]]
id = "designing"
role = "설계"
evidence_globs = ["artifacts/design/*"]
skills = ["run-design"]
[[stage_schema.stages]]
id = "building"
role = "구현"
evidence_globs = ["artifacts/build/*"]
skills = ["run-build"]
"""


def test_stage_schema_override(tmp_path):
    p = _load(tmp_path, _CUSTOM_SCHEMA)
    s = p.stage_schema
    assert s.ids == ["designing", "building"]
    assert s.units == ["designing", "building"], "unit 미지정이면 id가 유닛 이름"
    assert s.role_map["designing"] == "설계"
    assert s.skill_stage == {"run-design": "designing", "run-build": "building"}
    assert s.norm("design2") == "designing"


def test_stage_schema_duplicate_id_is_honest_failure(tmp_path):
    with pytest.raises(ProfileError, match="중복"):
        _load(tmp_path, """
[[stage_schema.stages]]
id = "a"
[[stage_schema.stages]]
id = "a"
""")


def test_stage_schema_cross_references_are_validated(tmp_path):
    """3벤더 리뷰 C7 — unit 중복, 미존재 id를 가리키는 alias/analysis_stages는 거부."""
    with pytest.raises(ProfileError, match="unit"):
        _load(tmp_path, """
[[stage_schema.stages]]
id = "a"
unit = "u"
[[stage_schema.stages]]
id = "b"
unit = "u"
""")
    with pytest.raises(ProfileError, match="alias"):
        _load(tmp_path, """
[stage_schema.alias]
a2 = "nope"
[[stage_schema.stages]]
id = "a"
""")
    with pytest.raises(ProfileError, match="analysis_stages"):
        _load(tmp_path, """
[stage_schema]
analysis_stages = ["nope"]
[[stage_schema.stages]]
id = "a"
""")


def test_marker_set_order_defaults_to_rule_declaration_order(tmp_path):
    """order 생략 시 규칙 선언 순서에서 유도된다 (3벤더 리뷰 C8/U3 개선)."""
    p = _load(tmp_path, """
[marker_sets.x]
rules = [
  {stage = "둘", cmd_contains = ["b"]},
  {stage = "하나", cmd_contains = ["a"]},
  {stage = "둘", path_contains = ["c"]},
]
""")
    assert p.marker_sets["x"].order == ("둘", "하나")


def test_stage_classify_override_keeps_per_tool_fallback_default(tmp_path):
    """3벤더 리뷰 U4 — fallback 미지정 기본은 그 도구 기본표의 catch-all이다."""
    p = _load(tmp_path, """
[classify.stage_stats]
rules = [ {kind = "SQL", pattern = '\\.sql$'} ]
""")
    assert p.classify_stage.classify("x.py") == "환경/기타 파일"
    p2 = _load(tmp_path, """
[classify.token_stats]
rules = [ {kind = "SQL", pattern = '\\.sql$'} ]
""")
    assert p2.classify_token.classify("x.py") == "기타"


def test_marker_set_rule_requires_stage(tmp_path):
    with pytest.raises(ProfileError, match="stage"):
        _load(tmp_path, """
[marker_sets.custom]
order = ["a"]
rules = [ {cmd_contains = ["x"]} ]
""")


# ------------------------------------------- 커스텀 마커+단계 체계 통합 (합성 run)

def _write_custom_run(runs, run_id):
    """커스텀 마커 3개(designing→building→designing alias)를 가진 합성 트랜스크립트."""
    d = runs / run_id
    d.mkdir(parents=True)
    def bash(mid, cmd, out=10):
        return {"type": "assistant",
                "message": {"id": mid, "model": "claude-opus-4-8",
                            "usage": {"output_tokens": out},
                            "content": [{"type": "tool_use", "name": "Bash",
                                         "input": {"command": cmd}}]}}
    lines = [
        bash("m1", "echo MYPROJ_PHASE designing GLOBAL && run-design"),
        bash("m2", "echo MYPROJ_PHASE building GLOBAL && run-build"),
        bash("m3", "echo MYPROJ_PHASE design2 GLOBAL"),
    ]
    (d / "transcript.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    (d / "snapshot" / "artifacts" / "design").mkdir(parents=True)
    (d / "snapshot" / "artifacts" / "design" / "a.md").write_text("x")


def test_custom_marker_and_schema_drive_parse_and_reconcile(tmp_path):
    p = _load(tmp_path, _CUSTOM_SCHEMA)
    runs = tmp_path / "runs"
    _write_custom_run(runs, "arm-n1-r1")

    turns = parse_run(runs, "arm-n1-r1", [], p)
    assert turns is not None, "커스텀 마커 3개가 회수돼야 한다 (마커<3이면 None)"
    stages = [t[0] for t in turns]
    assert stages == ["designing", "building", "designing"], "alias(design2)가 정규화돼야 한다"

    cell = Cell(label="arm", arm="arm", model="opus", topology="direct",
                template_like=False, pack_based=False)
    rows = reconcile(runs, "arm-n1-r1", cell, p)
    by_stage = {st: (mk, sk, ar, verdict) for st, mk, sk, ar, verdict in rows}
    assert set(by_stage) == {"designing", "building"}
    mk, sk, ar, verdict = by_stage["designing"]
    assert mk == 0, "command 텍스트 마커는 tool_result에서만 집계되므로 여기선 0"
    assert sk == 1 and ar == 1, "스킬 실행(run-design)과 증거(artifacts/design/*)가 잡혀야 한다"
    assert verdict == "△ 증거만 — 마커 누락"
