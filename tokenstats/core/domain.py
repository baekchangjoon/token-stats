"""도메인 설정 — 실험 프로토콜에 묶여 있던 상수들의 선언화 (범용화 ①·②).

이 모듈이 들고 있는 것은 "이 데이터셋이 어떤 실험 도메인의 산물인가"이다:
가격표(어느 벤더 단가로 비용을 계산하나), 산출물 분류표(어느 경로 패턴이 어떤
산출물 유형인가), 마커(단계 시작 선언을 어떤 문자열로 회수하나), 단계 체계(단계
목록·역할·증거 글롭·스킬 매핑), 뷰 A 마커셋(단일 세션 구간 귀속 규칙).

기본값은 legacy-repo/legacy-exp 실험의 현행 상수와 **동일**하다 — 프로파일이 해당
섹션을 생략하면 기존 출력이 그대로 보존된다(행위 보존 게이트, HANDOFF §4).
프로파일 TOML의 [pricing]/[markers]/[classify]/[stage_schema]/[marker_sets]
섹션으로 데이터셋별 덮어쓰기가 가능하다 — 스키마는 docs/profile-schema.md 참고.
"""
import re
from dataclasses import dataclass, field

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
    ("TestCode", re.compile(r"(Test\w*\.java|src/(test|integrationtest)/.*\.java)$")),
    ("Spec(template)", re.compile(r"\.legacy-exp/specs/.*\.json$")),
    ("분석 산출물(.legacy-exp)", re.compile(r"\.legacy-exp/artifacts/")),
    ("환경(docker 등)", re.compile(r"(docker|Dockerfile|\.yml$|\.properties$)")),
    ("계측(diagnostics)", re.compile(r"diagnostics/")),
], fallback="기타")

DEFAULT_STAGE_CLASSIFY = Classifier([
    ("SQL", re.compile(r"\.sql$")),
    ("Stub(WireMock)", re.compile(r"(wiremock|stub).*\.json$", re.I)),
    ("TestCode", re.compile(r"(Test\w*\.java|src/(test|integrationtest)/.*\.java)$")),
    ("Spec(template)", re.compile(r"\.legacy-exp/specs/.*\.json$")),
    ("분석 산출물(.legacy-exp)", re.compile(r"\.legacy-exp/artifacts/")),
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

# 타깃은 모델에 따라 따옴표로 감싸거나(\"GET ...\") 그대로 emit — 둘 다 허용
DEFAULT_MARKER_PATTERN = (
    r'LEGACY_STAGE_BEGIN\s+(\w+)\s+\\?"?((?:GET|POST|PUT|DELETE|PATCH)\s+[^"\\\n]+|GLOBAL)')
DEFAULT_MARKER_RE = re.compile(DEFAULT_MARKER_PATTERN)
DEFAULT_MARKER_NAME = "LEGACY_STAGE_BEGIN"  # 리포트 머리말 표기용


def marker_from_toml(raw: dict | None) -> tuple[re.Pattern, str]:
    """(compiled regex, 표기 이름). 정규식은 (stage, target) 2개 그룹 계약."""
    if not raw:
        return DEFAULT_MARKER_RE, DEFAULT_MARKER_NAME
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
    return compiled, raw.get("name", DEFAULT_MARKER_NAME)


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


DEFAULT_STAGE_SCHEMA = StageSchema(
    stages=(
        StageDef("prestep", "legacy-exp-prestep", "환경/스키마 파악", "테스트 환경 구성(1회)",
                 ("artifacts/test-env/*",), ("setup-test-env",)),
        StageDef("step1", "legacy-exp-step1", "스택 탐지", "스택 탐지(1회)",
                 ("artifacts/dev-stack/*",), ("detect-dev-stack",)),
        StageDef("step0", "legacy-exp-step0", "사전 확인", "dep-tree 확인",
                 ("artifacts/dep-tree/*", "artifacts/dependency-tree/*"), ("dependency-tree",)),
        StageDef("step2", "legacy-exp-step2", "정상 케이스 설계", "테스트 플랜",
                 ("artifacts/test-plan/*",), ("generate-test-plan",)),
        StageDef("step2b", "legacy-exp-step2b", "변조 케이스 설계", "VTC 변조 플랜",
                 ("artifacts/vtc*/*",), ("generate-vtc-from-red-params",)),
        StageDef("step3", "legacy-exp-step3", "분석(+SQL/스텁)", "분석+SQL+스텁",
                 ("**/sql/*.sql", "artifacts/analyze-*/*"),
                 ("analyze-auth-flow", "detect-external-calls", "analyze-test-data")),
        StageDef("step4", "legacy-exp-step4", "코드/spec 생성+렌더", "테스트 코드 생성",
                 ("**/*Test*.java", "artifacts/../.legacy-exp/specs/*", "specs/*"),
                 ("template-render",)),
        StageDef("step5", "legacy-exp-step5", "검증", "정적 검증",
                 ("artifacts/validation/*",), ("validate-test-code",)),
    ),
    alias={"step3a": "step3", "step3b": "step3", "step3c": "step3", "step3d": "step3"},
    analysis_stages=frozenset({"step0", "step1", "step2", "step2b", "step3"}),
)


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
        raise DomainConfigError("[stage_schema] stages가 비어 있습니다 — 섹션을 생략하면 기본 체계를 씁니다.")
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
    """도구 호출(cmd, path) → 구간 귀속 규칙. 나열된 조건 중 하나라도 맞으면 매칭."""
    stage: str
    cmd_contains: tuple = ()
    path_contains: tuple = ()
    path_suffix: tuple = ()
    path_regex: str | None = None

    def matches(self, cmd: str, path: str) -> bool:
        return (any(s in cmd for s in self.cmd_contains)
                or any(s in path for s in self.path_contains)
                or any(path.endswith(s) for s in self.path_suffix)
                or bool(self.path_regex and re.search(self.path_regex, path)))


@dataclass(frozen=True)
class MarkerSet:
    rules: tuple
    order: tuple


_FLAT_UNITS = DEFAULT_STAGE_SCHEMA.units

DEFAULT_MARKER_SETS = {
    "flat": MarkerSet(
        rules=(
            MarkerRule("legacy-exp-prestep", cmd_contains=("setup-test-env",)),
            MarkerRule("legacy-exp-step1", cmd_contains=("detect-dev-stack",)),
            MarkerRule("legacy-exp-step0", cmd_contains=("dependency-tree",)),
            MarkerRule("legacy-exp-step2", cmd_contains=("generate-test-plan",),
                       path_contains=("test-plan",)),
            MarkerRule("legacy-exp-step2b", cmd_contains=("generate-vtc",),
                       path_contains=("vtc",)),
            MarkerRule("legacy-exp-step3",
                       cmd_contains=("analyze-auth-flow", "detect-external-calls",
                                     "analyze-test-data"),
                       path_contains=("/analyze-", "external-calls"),
                       path_suffix=(".sql",)),
            MarkerRule("legacy-exp-step4", path_regex=r"(Test\w*\.java|src/(test|integrationtest)/)"),
            MarkerRule("legacy-exp-step5", cmd_contains=("validate-test-code",)),
        ),
        order=tuple(_FLAT_UNITS)),
    "template": MarkerSet(
        rules=(
            MarkerRule("스키마 학습", cmd_contains=("spec-schema",), path_contains=("spec-schema",)),
            MarkerRule("spec 작성", path_contains=(".legacy-exp/specs/",)),
            MarkerRule("렌더 실행", cmd_contains=("template-render",)),
        ),
        order=("스키마 학습", "spec 작성", "렌더 실행")),
}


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
            ctx = f"[marker_sets.{name}] {r['stage']}"
            rules.append(MarkerRule(
                stage=r["stage"],
                cmd_contains=_str_list(r.get("cmd_contains", []), f"{ctx}.cmd_contains"),
                path_contains=_str_list(r.get("path_contains", []), f"{ctx}.path_contains"),
                path_suffix=_str_list(r.get("path_suffix", []), f"{ctx}.path_suffix"),
                path_regex=r.get("path_regex")))
        if not rules:
            raise DomainConfigError(f"[marker_sets.{name}] rules가 비어 있습니다.")
        # order 생략 시 규칙 선언 순서에서 유도한다 — 매칭된 구간은 order에 없어도
        # 렌더되지만(extra 폴백) 순서가 알파벳순으로 떨어지므로, 선언 순서가 더 낫다.
        order = _str_list(spec.get("order", []), f"[marker_sets.{name}] order") \
            or tuple(dict.fromkeys(r.stage for r in rules))
        sets[name] = MarkerSet(rules=tuple(rules), order=order)
    return sets
