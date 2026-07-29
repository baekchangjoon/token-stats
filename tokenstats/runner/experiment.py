"""실험 설정 TOML → Experiment. 실험을 코드에 박지 않고 선언적으로 로드·검증한다."""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_TOPOLOGIES = {"flat", "subagent_per_endpoint"}
_EXECUTIONS = {"sequential", "parallel"}
_MARKERS_ALLOWED_KEYS = {"name", "stages"}


class ExperimentError(Exception):
    """설정 로드·검증 실패 — 정직한 진단(트레이스백 아님)."""


@dataclass(frozen=True)
class Arm:
    name: str
    topology: str
    model: str | None = None
    agent: str | None = None
    effort: str | None = None


@dataclass(frozen=True)
class Markers:
    """experiment.toml [markers] — kiro-run이 프롬프트에 주입하는 단계 마커 선언
    (generalization REQ-014). stages가 빈 목록(기본)이면 prompt_builder가 단계
    지시 절 자체를 생략한다(선언 우선, 빈 기본 철학 — REQ-004b/005와 일관)."""
    name: str = "STAGE_BEGIN"
    stages: tuple = ()


DEFAULT_MARKERS = Markers()


@dataclass(frozen=True)
class Experiment:
    name: str
    arms: list
    model: str = "auto"
    sut_hint: str = ""
    est_credits_per_run: float = 0.05
    timeout_s: int = 1800
    execution: str = "sequential"
    max_parallel: int = 2
    markers: Markers = DEFAULT_MARKERS


def _markers_from_toml(raw: dict | None) -> Markers:
    """(마커명, 단계 목록). [markers]는 모르는 키를 거부한다(profile [markers]의
    REQ-004/007 규칙과 대칭 — 오타 `stagess` 류가 조용히 기본값으로 폴백하는
    것을 막는다)."""
    if not raw:
        return DEFAULT_MARKERS
    if not isinstance(raw, dict):
        raise ExperimentError(f"[markers] 는 테이블이어야 합니다: {raw!r}")
    unknown = sorted(set(raw) - _MARKERS_ALLOWED_KEYS)
    if unknown:
        raise ExperimentError(
            f"[markers] 모르는 키: {unknown} — 허용된 키: {sorted(_MARKERS_ALLOWED_KEYS)}")
    name = raw.get("name", DEFAULT_MARKERS.name)
    if not isinstance(name, str):
        raise ExperimentError(f"[markers] name 은 문자열이어야 합니다: {name!r}")
    stages_raw = raw.get("stages", [])
    if isinstance(stages_raw, str) or not isinstance(stages_raw, (list, tuple)) \
            or not all(isinstance(s, str) for s in stages_raw):
        raise ExperimentError(f"[markers] stages 는 문자열 배열이어야 합니다: {stages_raw!r}")
    return Markers(name=name, stages=tuple(stages_raw))


def load_experiment(path) -> Experiment:
    p = Path(path)
    if not p.exists():
        raise ExperimentError(f"experiment.toml 없음: {p}")
    try:
        raw = tomllib.loads(p.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ExperimentError(f"experiment.toml 파싱 실패: {p} ({e})") from e
    arms_raw = raw.get("arms") or []
    if not arms_raw:
        raise ExperimentError("arms가 비어 있습니다")
    arms, seen = [], set()
    for a in arms_raw:
        name, topo = a.get("name"), a.get("topology")
        if not name or name in seen:
            raise ExperimentError(f"arm name 누락/중복: {name!r}")
        if topo not in _TOPOLOGIES:
            raise ExperimentError(f"알 수 없는 topology: {topo!r} (허용: {_TOPOLOGIES})")
        seen.add(name)
        arms.append(Arm(name=name, topology=topo, model=a.get("model"),
                        agent=a.get("agent"), effort=a.get("effort")))
    execution = raw.get("execution", "sequential")
    if execution not in _EXECUTIONS:
        raise ExperimentError(f"알 수 없는 execution: {execution!r} (허용: {_EXECUTIONS})")
    max_parallel = raw.get("max_parallel", 2)
    if not isinstance(max_parallel, int) or max_parallel <= 0:
        raise ExperimentError(f"max_parallel은 양의 정수여야 함: {max_parallel!r}")
    markers = _markers_from_toml(raw.get("markers"))
    return Experiment(
        name=raw.get("name", "experiment"), arms=arms,
        model=raw.get("model", "auto"), sut_hint=raw.get("sut_hint", ""),
        est_credits_per_run=float(raw.get("est_credits_per_run", 0.05)),
        timeout_s=int(raw.get("timeout_s", 1800)),
        execution=execution, max_parallel=max_parallel, markers=markers)
