"""범용화 ①·②·④ — 도메인 설정(가격표·분류표·마커·단계 체계·마커셋)의 프로파일 외부화.

세 축을 검증한다:
  1. 기본값 동등성 — 가격표·분류표는 섹션을 생략해도 범용 기본값으로 동작한다.
  2. 빈 기본값 — 마커 이름·단계 체계·marker_sets는 선언 없이는 빈 기본값이다
     (generalization REQ-004b/005) — 특정 실험의 단계·규칙을 강요하지 않는다.
     demo 프로파일은 이 섹션들을 실제로 선언해 빈 기본이 아닌 경로도 검증한다.
  3. 덮어쓰기 — TOML 섹션이 실제로 동작을 바꾸고, 잘못된 선언은 ProfileError로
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

def test_default_profile_uses_general_pricing_and_classify(tmp_path):
    """가격표·분류표는 섹션 생략 시 범용 기본값 — 도메인 무관이라 빈 기본이 아니다."""
    p = _load(tmp_path, "")
    assert p.pricing is domain.DEFAULT_PRICING
    assert p.classify_token is domain.DEFAULT_TOKEN_CLASSIFY
    assert p.classify_stage is domain.DEFAULT_STAGE_CLASSIFY


def test_default_profile_has_empty_marker_stage_domain(tmp_path):
    """generalization REQ-004b/005: 마커 이름·단계 체계·marker_sets는 빈 기본값 —
    특정 실험의 단계 이름·규칙을 다른 데이터셋에 강요하지 않는다."""
    p = _load(tmp_path, "")
    assert p.marker_re is domain.DEFAULT_MARKER_RE
    assert p.marker_name == domain.DEFAULT_MARKER_NAME == "STAGE_BEGIN"
    assert p.stage_schema is domain.DEFAULT_STAGE_SCHEMA
    assert p.stage_schema.stages == ()
    assert p.marker_sets == {} == domain.DEFAULT_MARKER_SETS


def test_default_stage_schema_is_empty():
    s = domain.DEFAULT_STAGE_SCHEMA
    assert s.ids == []
    assert s.units == []
    assert s.skill_stage == {}
    assert s.analysis_stages == frozenset()


def test_default_marker_re_matches_arbitrary_non_http_target():
    """generalization REQ-004: target 문법이 임의 비-개행 토큰열로 개방됐음을
    직접 검증한다 — demo 데이터의 마커 target은 우연히 GLOBAL뿐이라 기존 E2E
    (test_gen_req004_default_marker_neutral_target)는 마커 *이름* 교체만
    실측하지, "HTTP 메서드 접두 없는 임의 target도 매칭된다"는 REQ-004의 핵심
    문법 개방은 실측하지 못한다. 여기서 그 공백을 직접 메운다."""
    m = domain.DEFAULT_MARKER_RE.search("STAGE_BEGIN build widget-42")
    assert m is not None
    assert m.groups() == ("build", "widget-42")

    # 하위호환: HTTP 형태 target도 여전히 매칭된다 (REQ-004 "HTTP 형태 target도
    # 자연히 매칭 — 하위호환").
    m_http = domain.DEFAULT_MARKER_RE.search("STAGE_BEGIN build GET /items")
    assert m_http is not None
    assert m_http.groups() == ("build", "GET /items")

    # GLOBAL도 여전히 매칭된다.
    m_global = domain.DEFAULT_MARKER_RE.search("STAGE_BEGIN build GLOBAL")
    assert m_global is not None
    assert m_global.groups() == ("build", "GLOBAL")


def test_demo_profile_declares_marker_sets_and_stage_schema():
    """generalization REQ-004b: [marker_sets] 선언이 실제로 뷰 A 마커셋 귀속에
    쓰인다는 계약 — demo 프로파일의 'demo' 마커셋과 [stage_schema]가 실측 기준."""
    p = load_profile("demo")
    assert p.stage_schema.ids == ["plan", "build", "verify"]
    assert p.stage_schema.analysis_stages == frozenset({"plan"})
    assert set(p.marker_sets) == {"demo"}
    rules = {r.stage: r for r in p.marker_sets["demo"].rules}
    assert rules["plan"].matches("echo STAGE_BEGIN plan GLOBAL", "")
    assert not rules["plan"].matches("echo STAGE_BEGIN build GLOBAL", "")
    assert list(p.marker_sets["demo"].order) == ["plan", "build", "verify"]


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


# ------------------------------------------------------ [segmentation] acp_marker_set (kcal REQ-006)

def test_kcal_req006_acp_marker_set_key(tmp_path):
    """acp_marker_set은 mode/marker_set과 독립된 신규 키다."""
    seg = domain.segmentation_from_toml({"acp_marker_set": "grb"}, tmp_path)
    assert seg.acp_marker_set == "grb"


def test_kcal_req006_existing_keys_unchanged(tmp_path):
    """acp_marker_set 추가가 기존 mode/marker_set/boundaries 파싱을 깨지 않는다."""
    seg_default = domain.segmentation_from_toml(None, tmp_path)
    assert seg_default.mode == "markers"
    assert seg_default.marker_set is None
    assert seg_default.acp_marker_set is None

    seg_rules = domain.segmentation_from_toml(
        {"mode": "rules", "marker_set": "x"}, tmp_path)
    assert seg_rules.mode == "rules"
    assert seg_rules.marker_set == "x"
    assert seg_rules.acp_marker_set is None

    # demo 프로파일(기존 [segmentation] 무선언)도 회귀 없이 로드된다.
    p = _load(tmp_path, "")
    assert p.segmentation.mode == "markers"
    assert p.segmentation.acp_marker_set is None


def test_kcal_req006_profile_validates_undefined_set(tmp_path):
    """acp_marker_set이 [marker_sets]에 없는 이름을 가리키면 exit 2 사유로 실패한다."""
    with pytest.raises(ProfileError, match="acp_marker_set"):
        _load(tmp_path, """
[segmentation]
acp_marker_set = "nope"
""")


def test_kcal_req006_profile_validates_non_string_acp_marker_set(tmp_path):
    """acp_marker_set이 문자열이 아니면(예: 정수) profile.py 로드 시 정직하게
    실패한다 — [marker_sets]에 없는 이름과는 별개의 타입 검증 경로다(Task 2
    품질 리뷰 반영: 커버리지 갭). match는 타입 검증 분기 고유 문면("문자열이어야")
    으로 좁힌다 — "acp_marker_set"만으로는 존재 검증 분기(미정의 셋) 메시지도
    매칭돼 isinstance 분기를 삭제해도 통과하는 자기충족 테스트가 된다(리뷰
    fix wave 반영: 실증됨)."""
    with pytest.raises(ProfileError, match="문자열이어야"):
        _load(tmp_path, """
[segmentation]
acp_marker_set = 123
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
