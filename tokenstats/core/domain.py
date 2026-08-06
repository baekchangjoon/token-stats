"""도메인 설정 — 실험 프로토콜에 묶여 있던 상수들의 선언화 (범용화 ①·②).

이 모듈이 들고 있는 것은 "이 데이터셋이 어떤 실험 도메인의 산물인가"이다:
가격표(어느 벤더 단가로 비용을 계산하나), 산출물 분류표(어느 경로 패턴이 어떤
산출물 유형인가), 마커(단계 시작 선언을 어떤 문자열로 회수하나), 단계 체계(단계
목록·역할·증거 글롭·스킬 매핑), 뷰 A 마커셋(단일 세션 구간 귀속 규칙).

가격표·분류표는 어느 도메인에나 통하는 범용 기본값을 갖는다. 반면 마커 이름·단계
체계·marker_sets는 **선언 없이는 아무 의미도 없는 빈 기본값**이다(완전 범용화
③④ — generalization REQ-004b/005) — 특정 실험의 단계 이름·마커 프로토콜을 다른
데이터셋에 강요하지 않는다. 프로파일이 [stage_schema]/[marker_sets]를 생략하면
그 뷰는 "미선언" 사유와 함께 정직하게 생략된다. 프로파일 TOML의
[pricing]/[markers]/[classify]/[stage_schema]/[marker_sets] 섹션으로 데이터셋별
선언·덮어쓰기가 가능하다 — 스키마는 docs/profile-schema.md 참고.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from tokenstats.core.classify import Classifier


class DomainConfigError(Exception):
    """프로파일의 도메인 섹션이 계약을 어겼다 — 사유를 담아 exit 2로 이어진다."""


def _str_list(val, ctx: str) -> tuple:
    """TOML 배열-of-문자열 검증. 스칼라 문자열을 tuple()에 넣으면 문자 단위
    튜플이 되어(`tuple("run-design")` → ('r','u','n',…)) 부분문자열 매칭이
    조용히 폭증한다 — 3벤더 리뷰(2026-07-17) C2 지적. 정직하게 거부한다."""
    if isinstance(val, str) or not isinstance(val, (list, tuple)) \
            or not all(isinstance(x, str) for x in val):
        raise DomainConfigError(f"{ctx} 는 문자열 배열이어야 합니다: {val!r}")
    return tuple(val)


def _dict_list(val, ctx: str) -> list:
    if not isinstance(val, (list, tuple)) or not all(isinstance(x, dict) for x in val):
        raise DomainConfigError(f"{ctx} 는 테이블 배열이어야 합니다: {val!r}")
    return list(val)


# ---------------------------------------------------------------- 가격 (①)

@dataclass(frozen=True)
class Pricing:
    """모델 가격표. models: key -> (input $/M, output $/M)."""
    models: dict
    cache_write_mult: float = 2.0
    cache_read_mult: float = 0.1
    fallback: str = "sonnet"

    def resolve(self, model_str: str) -> str:
        """모델 문자열에서 가격표 키를 고른다. 미매칭이면 fallback."""
        for key in self.models:
            if key in (model_str or ""):
                return key
        return self.fallback

    def out_price_per_tok(self, model_key: str) -> float:
        return self.models[model_key][1] / 1e6

    def msg_cost(self, usage: dict, model_key: str) -> float:
        price_in, price_out = self.models[model_key]
        return (usage.get("input_tokens", 0) * price_in
                + usage.get("output_tokens", 0) * price_out
                + usage.get("cache_creation_input_tokens", 0) * price_in * self.cache_write_mult
                + usage.get("cache_read_input_tokens", 0) * price_in * self.cache_read_mult) / 1e6


DEFAULT_PRICING = Pricing(models={"opus": (5, 25), "sonnet": (3, 15), "haiku": (1, 5)})


def pricing_from_toml(raw: dict | None) -> Pricing:
    """주의: [pricing.models]는 기본표와 **병합되지 않고 통째로 대체**된다 —
    일부 모델만 적으면 나머지 기본 모델은 사라지고 fallback으로 흡수된다
    (fallback은 models 안에 있어야 하므로 조용히 무너지지는 않는다)."""
    if not raw:
        return DEFAULT_PRICING
    try:
        models = {k: (float(v[0]), float(v[1]))
                  for k, v in (raw.get("models") or {}).items()}
    except (TypeError, ValueError, IndexError, KeyError) as e:
        raise DomainConfigError(
            f"[pricing.models] 값은 [input $/M, output $/M] 2원소 숫자 배열이어야 "
            f"합니다: {raw.get('models')!r} ({e})") from e
    models = models or dict(DEFAULT_PRICING.models)
    fallback = raw.get("fallback", "sonnet")
    if fallback not in models:
        raise DomainConfigError(
            f"[pricing] fallback '{fallback}' 이 models에 없습니다: {sorted(models)}")
    return Pricing(models=models,
                   cache_write_mult=float(raw.get("cache_write_mult", 2.0)),
                   cache_read_mult=float(raw.get("cache_read_mult", 0.1)),
                   fallback=fallback)


# ---------------------------------------------------------------- 분류 (①)

# 두 도구의 분류표는 catch-all이 달라 의도적으로 분리돼 있다 (core/classify.py 참고).
DEFAULT_TOKEN_CLASSIFY = Classifier([
    ("SQL", re.compile(r"\.sql$")),
    ("Stub(WireMock)", re.compile(r"(wiremock|stub).*\.json$|/stubs?/.*\.json$", re.I)),
    ("TestCode", re.compile(
        r"(Test\w*\.java|\w*Test\.java|src/(test|integrationtest)/.*\.java"
        r"|(^|/)test_[^/]+\.py|[^/]+_test\.py|[^/]+\.spec\.(ts|js)|[^/]+_test\.go)$")),
    ("Spec(template)", re.compile(r"\.agent/specs/.*\.json$")),
    ("분석 산출물(.agent)", re.compile(r"\.agent/artifacts/")),
    ("환경(docker 등)", re.compile(r"(docker|Dockerfile|\.yml$|\.properties$)")),
    ("계측(diagnostics)", re.compile(r"diagnostics/")),
], fallback="기타")

DEFAULT_STAGE_CLASSIFY = Classifier([
    ("SQL", re.compile(r"\.sql$")),
    ("Stub(WireMock)", re.compile(r"(wiremock|stub).*\.json$", re.I)),
    ("TestCode", re.compile(
        r"(Test\w*\.java|\w*Test\.java|src/(test|integrationtest)/.*\.java"
        r"|(^|/)test_[^/]+\.py|[^/]+_test\.py|[^/]+\.spec\.(ts|js)|[^/]+_test\.go)$")),
    ("Spec(template)", re.compile(r"\.agent/specs/.*\.json$")),
    ("분석 산출물(.agent)", re.compile(r"\.agent/artifacts/")),
    ("환경/기타 파일", re.compile(r".")),
], fallback="환경/기타 파일")


def classifier_from_toml(raw: dict | None, default: Classifier) -> Classifier:
    if not raw:
        return default
    rules = []
    for r in _dict_list(raw.get("rules", []), "[classify] rules"):
        try:
            flags = re.I if r.get("ignore_case") else 0
            rules.append((r["kind"], re.compile(r["pattern"], flags)))
        except (KeyError, re.error, TypeError) as e:
            raise DomainConfigError(f"[classify] 규칙이 잘못됐습니다 ({r}): {e}") from e
    if not rules:
        raise DomainConfigError("[classify] rules가 비어 있습니다 — 섹션을 생략하면 기본표를 씁니다.")
    # fallback 미지정 기본은 그 도구의 기본표 catch-all이다 — "기타"로 고정하면
    # stage_stats 쪽만 덮어쓸 때 기본("환경/기타 파일")과 달라진다 (3벤더 리뷰 U4).
    return Classifier(rules, fallback=raw.get("fallback", default.fallback))


# ---------------------------------------------------------------- 마커 (①)

# target 문법은 중립화돼 있다 — HTTP 메서드(GET|POST|…) 접두만 매칭하던 옛 문법은
# REST 실험에 결합돼 있었다(generalization REQ-004). 지금은 비-개행 임의 토큰열
# 또는 GLOBAL을 허용한다 — HTTP 형태 target도 여전히 이 문법으로 매칭된다(하위호환).
# 타깃은 모델에 따라 따옴표로 감싸거나(\"GET ...\") 그대로 emit — 둘 다 허용.
DEFAULT_MARKER_PATTERN = (
    r'STAGE_BEGIN\s+(\w+)\s+\\?"?((?:\S[^"\\\n]*)|GLOBAL)')
DEFAULT_MARKER_RE = re.compile(DEFAULT_MARKER_PATTERN)
DEFAULT_MARKER_NAME = "STAGE_BEGIN"  # 리포트 머리말 표기용

# [markers]가 허용하는 키.
_MARKER_ALLOWED_KEYS = {"name", "regex", "ep_ref"}

# 서브에이전트 meta description에서 EP 인덱스를 뽑는 기본 패턴 (generalization
# REQ-007) — 현행(과거) `E(\d)`는 캡처가 첫 숫자 한 자리로 끊겨 E10 이상을 E1로
# 오귀속했다. `\b`로 끊어 여러 자리를 온전히 잡는 게 **의도적 행위 변경**이다.
DEFAULT_EP_REF_PATTERN = r"E(\d+)\b"
DEFAULT_EP_REF = re.compile(DEFAULT_EP_REF_PATTERN)


def marker_from_toml(raw: dict | None) -> tuple[re.Pattern, str, re.Pattern]:
    """(compiled regex, 표기 이름, ep_ref 패턴).

    마커 정규식은 (stage, target) 2개 그룹 계약. ep_ref는 EP 인덱스 캡처 그룹이
    정확히 1개여야 한다(generalization REQ-007) — 0개면 `.group(1)`이 죽고, 2개
    이상이면 어느 그룹이 인덱스인지 모호해 조용히 잘못된 그룹을 골라 쓰게 된다.

    [markers]는 모르는 키를 거부한다(experiment.toml [markers]의 REQ-014 규칙과
    대칭) — 오타(예: `ep_re`)가 조용히 기본값으로 폴백하는 것을 막는다.
    """
    if not raw:
        return DEFAULT_MARKER_RE, DEFAULT_MARKER_NAME, DEFAULT_EP_REF
    unknown = sorted(set(raw) - _MARKER_ALLOWED_KEYS)
    if unknown:
        raise DomainConfigError(
            f"[markers] 모르는 키: {unknown} — 허용된 키: {sorted(_MARKER_ALLOWED_KEYS)}")
    pattern = raw.get("regex", DEFAULT_MARKER_PATTERN)
    try:
        compiled = re.compile(pattern)
    except re.error as e:
        raise DomainConfigError(f"[markers] regex 컴파일 실패: {e}") from e
    if compiled.groups != 2:
        # 정확히 2개여야 한다 — 3개 이상이면 findall()이 3원소 튜플을 내
        # `for s, t in …` 언패킹이 실행 중 ValueError로 죽는다 (3벤더 리뷰 C1).
        # 그룹핑이 더 필요하면 비캡처 그룹 (?:…) 을 쓴다.
        raise DomainConfigError(
            "[markers] regex는 (단계, 대상) 캡처 그룹이 정확히 2개여야 합니다 — "
            f"현재 {compiled.groups}개. 추가 그룹핑은 비캡처 (?:…) 를 쓰십시오.")
    ep_ref_pattern = raw.get("ep_ref", DEFAULT_EP_REF_PATTERN)
    try:
        ep_ref = re.compile(ep_ref_pattern)
    except re.error as e:
        raise DomainConfigError(f"[markers] ep_ref 컴파일 실패: {e}") from e
    if ep_ref.groups != 1:
        raise DomainConfigError(
            "[markers] ep_ref는 EP 인덱스 캡처 그룹이 정확히 1개여야 합니다 — "
            f"현재 {ep_ref.groups}개. 추가 그룹핑은 비캡처 (?:…) 를 쓰십시오.")
    return compiled, raw.get("name", DEFAULT_MARKER_NAME), ep_ref


# ---------------------------------------------------------------- 단계 체계 (②)

@dataclass(frozen=True)
class StageDef:
    id: str                     # 마커·대사·리포트 표의 단계 이름
    unit: str                   # 원장(ledger) 유닛 이름 (뷰 A 서브에이전트 행)
    role: str = ""              # stage-stats(A′/대사/B′)의 역할 라벨
    view_role: str = ""         # token-stats 뷰 A의 역할 라벨
    evidence_globs: tuple = ()  # snapshot/ 기준 산출물 증거 글롭 (대사용)
    skills: tuple = ()          # 이 단계로 집계할 스킬 실행 명령 부분문자열


@dataclass(frozen=True)
class StageSchema:
    stages: tuple
    alias: dict = field(default_factory=dict)         # 모델이 창작한 하위 라벨 정규화
    analysis_stages: frozenset = frozenset()          # pack_based 정상 판정 대상 단계

    @property
    def ids(self) -> list[str]:
        return [s.id for s in self.stages]

    @property
    def units(self) -> list[str]:
        return [s.unit for s in self.stages]

    @property
    def role_map(self) -> dict:
        return {s.id: s.role for s in self.stages}

    @property
    def unit_role_map(self) -> dict:
        """뷰 A용: 원장 유닛 이름 -> 역할 라벨."""
        return {s.unit: s.view_role for s in self.stages}

    @property
    def unit_display_map(self) -> dict:
        """뷰 A용: 원장 유닛 이름 -> 표시 이름(단계 id)."""
        return {s.unit: s.id for s in self.stages}

    @property
    def skill_stage(self) -> dict:
        return {sk: s.id for s in self.stages for sk in s.skills}

    def norm(self, stage: str) -> str:
        return self.alias.get(stage, stage)


# 빈 기본 — 특정 실험의 단계 이름·역할·증거 글롭·스킬 매핑을 다른 데이터셋에
# 강요하지 않는다(generalization REQ-005). [stage_schema]를 선언하지 않은
# 프로파일은 스키마 의존 뷰(stage-stats A′/대사, token-stats 뷰 A 단계 표)가
# "단계 체계 미선언" 사유와 함께 정직하게 생략된다 — stage/parse.py는 빈
# 스키마에서 필터링 없이 모든 단계명을 통과시킨다(kiro-stats처럼 스키마 없이도
# 마커 실측만으로 렌더하는 소비자를 위해, REQ-006).
DEFAULT_STAGE_SCHEMA = StageSchema(stages=())


def stage_schema_from_toml(raw: dict | None) -> StageSchema:
    if not raw:
        return DEFAULT_STAGE_SCHEMA
    stages = []
    for s in _dict_list(raw.get("stages", []), "[stage_schema] stages"):
        if "id" not in s:
            raise DomainConfigError(f"[stage_schema] 단계에 id가 없습니다: {s}")
        stages.append(StageDef(
            id=s["id"], unit=s.get("unit", s["id"]),
            role=s.get("role", ""), view_role=s.get("view_role", s.get("role", "")),
            evidence_globs=_str_list(s.get("evidence_globs", []),
                                     f"[stage_schema] {s['id']}.evidence_globs"),
            skills=_str_list(s.get("skills", []), f"[stage_schema] {s['id']}.skills")))
    if not stages:
        raise DomainConfigError(
            "[stage_schema] stages가 비어 있습니다 — 섹션 자체를 생략하면 빈 기본 "
            "스키마(스키마 의존 뷰 정직한 생략)로 처리됩니다.")
    ids = [s.id for s in stages]
    if len(set(ids)) != len(ids):
        raise DomainConfigError(f"[stage_schema] 단계 id가 중복됩니다: {ids}")
    units = [s.unit for s in stages]
    if len(set(units)) != len(units):
        raise DomainConfigError(f"[stage_schema] 단계 unit이 중복됩니다: {units} — "
                                "뷰 A 행이 마지막 선언으로 오귀속됩니다.")
    alias = dict(raw.get("alias", {}))
    bad_alias = sorted(v for v in alias.values() if v not in ids)
    if bad_alias:
        raise DomainConfigError(
            f"[stage_schema] alias가 존재하지 않는 단계 id를 가리킵니다: {bad_alias} — "
            "정규화된 마커가 조용히 폐기됩니다.")
    analysis = _str_list(raw.get("analysis_stages", []), "[stage_schema] analysis_stages")
    bad_analysis = sorted(set(analysis) - set(ids))
    if bad_analysis:
        raise DomainConfigError(
            f"[stage_schema] analysis_stages에 존재하지 않는 단계 id: {bad_analysis}")
    return StageSchema(stages=tuple(stages), alias=alias,
                       analysis_stages=frozenset(analysis))


# ---------------------------------------------------------------- 뷰 A 마커셋 (②)

@dataclass(frozen=True)
class MarkerRule:
    """도구 호출 → 구간 귀속 규칙 (segmentation REQ-012/013).

    멤버십 술어(cmd_contains/path_contains/path_suffix/path_regex/tool_names/
    cmd_regex)는 턴 내용, 경계 술어(subagent_boundary/after_turn)는 턴 위치·
    이벤트가 근거다. 경계 술어는 경계 턴에서만 참(구간 여는 트리거 — "이후
    전부"가 아니다). 나열된 술어 중 하나라도 맞으면 매칭(기존 OR 의미 유지)."""
    stage: str
    cmd_contains: tuple = ()
    path_contains: tuple = ()
    path_suffix: tuple = ()
    path_regex: str | None = None
    tool_names: tuple = ()
    cmd_regex: str | None = None
    subagent_boundary: bool = False
    after_turn: int | None = None

    def matches(self, cmd: str, path: str, tool_name: str = "",
                turn_idx: int = 0) -> bool:
        return (any(s in cmd for s in self.cmd_contains)
                or any(s in path for s in self.path_contains)
                or any(path.endswith(s) for s in self.path_suffix)
                or bool(self.path_regex and re.search(self.path_regex, path))
                or tool_name in self.tool_names
                or bool(self.cmd_regex and re.search(self.cmd_regex, cmd))
                or (self.subagent_boundary and tool_name == "Task")
                or (self.after_turn is not None and turn_idx == self.after_turn + 1))


@dataclass(frozen=True)
class MarkerSet:
    rules: tuple
    order: tuple


# 빈 기본 — 특정 실험의 도구 호출 규칙(cmd_contains 등)을 다른 데이터셋에
# 강요하지 않는다(generalization REQ-004b). [marker_sets] 미선언이면 뷰 A의
# 마커셋 귀속(view_groups.A가 참조하는 marker_sets 이름)이 "정의되지 않음" 사유와
# 함께 생략된다(views/a_stage.py의 기존 미정의-마커셋 생략 경로가 이 빈 기본에서도
# 그대로 동작한다). 데이터셋은 프로파일의 [marker_sets.<이름>]으로 직접 선언한다.
DEFAULT_MARKER_SETS = {}


def marker_sets_from_toml(raw: dict | None) -> dict:
    """기본 셋에 사용자 정의 셋을 더한다(같은 이름은 덮어씀)."""
    sets = dict(DEFAULT_MARKER_SETS)
    for name, spec in (raw or {}).items():
        rules = []
        for r in _dict_list(spec.get("rules", []), f"[marker_sets.{name}] rules"):
            if "stage" not in r:
                raise DomainConfigError(f"[marker_sets.{name}] 규칙에 stage가 없습니다: {r}")
            if r.get("path_regex"):
                try:
                    re.compile(r["path_regex"])
                except re.error as e:
                    raise DomainConfigError(
                        f"[marker_sets.{name}] path_regex 컴파일 실패: {e}") from e
            if r.get("cmd_regex"):
                try:
                    re.compile(r["cmd_regex"])
                except re.error as e:
                    raise DomainConfigError(
                        f"[marker_sets.{name}] cmd_regex 컴파일 실패: {e}") from e
            after_turn = r.get("after_turn")
            if after_turn is not None and (
                    not isinstance(after_turn, int) or isinstance(after_turn, bool)
                    or after_turn < 0):
                raise DomainConfigError(
                    f"[marker_sets.{name}] after_turn은 0 이상 정수: {after_turn!r}")
            ctx = f"[marker_sets.{name}] {r['stage']}"
            rules.append(MarkerRule(
                stage=r["stage"],
                cmd_contains=_str_list(r.get("cmd_contains", []), f"{ctx}.cmd_contains"),
                path_contains=_str_list(r.get("path_contains", []), f"{ctx}.path_contains"),
                path_suffix=_str_list(r.get("path_suffix", []), f"{ctx}.path_suffix"),
                path_regex=r.get("path_regex"),
                tool_names=_str_list(r.get("tool_names", []), f"{ctx}.tool_names"),
                cmd_regex=r.get("cmd_regex"),
                subagent_boundary=bool(r.get("subagent_boundary", False)),
                after_turn=after_turn))
        if not rules:
            raise DomainConfigError(f"[marker_sets.{name}] rules가 비어 있습니다.")
        # order 생략 시 규칙 선언 순서에서 유도한다 — 매칭된 구간은 order에 없어도
        # 렌더되지만(extra 폴백) 순서가 알파벳순으로 떨어지므로, 선언 순서가 더 낫다.
        order = _str_list(spec.get("order", []), f"[marker_sets.{name}] order") \
            or tuple(dict.fromkeys(r.stage for r in rules))
        sets[name] = MarkerSet(rules=tuple(rules), order=order)
    return sets


# ---------------------------------------------------------------- 세그먼테이션 (③)

_SEGMENTATION_ALLOWED_KEYS = {"mode", "marker_set", "boundaries", "acp_marker_set"}
# segmentation REQ-028: 모드 → 리포트/JSON에 병기하는 attribution 라벨. 이 dict가
# 허용 모드 집합의 유일한 정본이다(REQ-010 검증도 여기서 유도) — 별도
# _SEGMENTATION_MODES 튜플과 이중 관리하면 한쪽만 고치고 잊었을 때 조용히
# 어긋난다(둘째 갱신을 놓치면 검증은 통과하는데 attribution 조회가 KeyError).
# markers(실측 마커 파싱)만 measured, rules/llm은 추정이라는 사실을 병기한다.
_SEGMENTATION_ATTRIBUTION = {"markers": "measured", "rules": "heuristic", "llm": "llm"}
_SEGMENTATION_MODES = tuple(_SEGMENTATION_ATTRIBUTION)


@dataclass(frozen=True)
class Segmentation:
    """단계 귀속 모드 선언 (segmentation REQ-010) — 생략 시 markers(현행).

    `acp_marker_set`(kcal REQ-006)은 `mode`/`marker_set`과 완전 독립이다 —
    kiro 하이브리드 캘리브레이션(ACP 세션 턴 분류, `tokenstats/kiro/
    calibration.py`)이 참조하는 `[marker_sets.<이름>]`을 가리키며,
    tokenstats-segment의 대화 세그먼테이션(mode=rules가 쓰는 marker_set)과는
    같은 프로파일에서 서로 다른 셋을 동시에 쓸 수 있다."""
    mode: str = "markers"
    marker_set: str | None = None
    boundaries: "Path | None" = None
    acp_marker_set: str | None = None

    @property
    def attribution(self) -> str:
        """REQ-028: mode에 대응하는 attribution 라벨(measured/heuristic/llm)."""
        return _SEGMENTATION_ATTRIBUTION[self.mode]


def segmentation_from_toml(raw: dict | None, base_dir) -> Segmentation:
    if not raw:
        return Segmentation()
    unknown = sorted(set(raw) - _SEGMENTATION_ALLOWED_KEYS)
    if unknown:
        raise DomainConfigError(
            f"[segmentation] 모르는 키: {unknown} — 허용: {sorted(_SEGMENTATION_ALLOWED_KEYS)}")
    mode = raw.get("mode", "markers")
    if mode not in _SEGMENTATION_MODES:
        raise DomainConfigError(
            f"[segmentation] mode '{mode}' — 허용: {_SEGMENTATION_MODES}")
    marker_set = raw.get("marker_set")
    boundaries = raw.get("boundaries")
    if mode == "rules" and not marker_set:
        raise DomainConfigError("[segmentation] mode='rules'는 marker_set이 필수입니다")
    if mode == "llm" and not boundaries:
        raise DomainConfigError("[segmentation] mode='llm'은 boundaries가 필수입니다")
    bpath = None
    if boundaries is not None:
        if not isinstance(boundaries, str):
            raise DomainConfigError(f"[segmentation] boundaries는 문자열: {boundaries!r}")
        p = Path(boundaries).expanduser()
        bpath = p if p.is_absolute() else (Path(base_dir) / p).resolve()
    acp_marker_set = raw.get("acp_marker_set")
    return Segmentation(mode=mode, marker_set=marker_set, boundaries=bpath,
                        acp_marker_set=acp_marker_set)
