"""실험 설정 TOML → Experiment. 실험을 코드에 박지 않고 선언적으로 로드·검증한다."""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_TOPOLOGIES = {"flat", "subagent_per_endpoint"}
_EXECUTIONS = {"sequential", "parallel"}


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
class Experiment:
    name: str
    arms: list
    model: str = "auto"
    sut_hint: str = ""
    est_credits_per_run: float = 0.05
    timeout_s: int = 1800
    execution: str = "sequential"
    max_parallel: int = 2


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
    return Experiment(
        name=raw.get("name", "experiment"), arms=arms,
        model=raw.get("model", "auto"), sut_hint=raw.get("sut_hint", ""),
        est_credits_per_run=float(raw.get("est_credits_per_run", 0.05)),
        timeout_s=int(raw.get("timeout_s", 1800)),
        execution=execution, max_parallel=max_parallel)
