# Kiro 실험 실행 러너 구현 계획 (서브프로젝트 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** 실제 `kiro-cli`를 헤드리스로 구동해 flat vs subagent_per_endpoint 실험을 돌리고, 크레딧·
chars·대화 링크를 모아 서브프로젝트 1 분석기가 소비하는 `kiro_run_ledger.jsonl`을 생산하는 러너.

**Architecture:** 주입식 `invoker` 이음새로 subprocess 호출을 추상화해 전 파이프라인을 크레딧 0으로
E2E 테스트한다. 단위: experiment(설정)·prompt_builder·kiro_runner·linker·ledger_writer·sut·
orchestrator·cli. 실행 모드 sequential(기본)|parallel(런별 격리 SUT).

**Tech Stack:** Python 3.12, stdlib-only(프로덕션), pytest, sqlite3, subprocess, tomllib.

## Global Constraints

- 실행 인터프리터 **python3.12**; 프로덕션 코드 **stdlib-only**; 테스트는 `.venv/bin/python -m pytest`.
- 한국어 주석 / 영어 식별자·테스트명.
- 원장은 **서브프로젝트 1 정본 스키마**를 그대로 생산(필드·타입 일치, `schema_version:1`). 기본
  출력명 `kiro_run_ledger.jsonl`.
- **정직 게이트:** 크레딧/대화 링크 부재·손상 → `None` + warning/notes(0 뭉갬·조용한 드롭 금지).
- **비용 게이트:** 실 kiro-cli 실런은 `--yes` 없이 실행 금지(종료코드 3). 완료 정의는 **크레딧 0**
  자동화 E2E(가짜 invoker + fixture SQLite). 실런은 그 이후.
- **크레딧 파싱:** stderr에서 ANSI escape 제거 후 `▸\s*Credits?:\s*([0-9]+\.?[0-9]*)` (실측 확정).
- **linker:** run_id 내용매칭(타임스탬프 아님) + epoch **ms**(SQLite created_at/updated_at은 ms) +
  flush 재시도(기본 5회×0.5s).
- **subagent 중복집계 방지:** role=subagent 원장 행 `credits=None`(총합은 orchestrator 행만).
- **암 순도:** flat 암은 `--trust-tools`로 use_subagent 하드 배제 + 사후 트랜스크립트 검사.
- **실행 모드:** sequential(공유 SUT 클린 리셋) | parallel(런별 격리 SUT 사본, max_parallel 기본 2,
  모든 종료 경로 teardown + 시작 시 고아 prune).

정본 원장 필드(서브프로젝트 1 `tests/fixtures/kiro/build.py::ledger_row`와 동일):
`schema_version, run_id, variant, role, stage, agent_name, model_requested, model_resolved,
endpoints, endpoint_count, ts_start_epoch, ts_end_epoch, context_shared_chars,
context_variable_chars, output_chars, credits_reported, input_tokens, output_tokens,
cache_read_tokens, cache_write_tokens, notes, conversation_id, credits`.

---

## File Structure

- Create: `tokenstats/runner/__init__.py` (빈 패키지)
- Create: `tokenstats/runner/experiment.py` — Arm/Experiment dataclass + `load_experiment` (REQ-001)
- Create: `tokenstats/runner/prompt_builder.py` — `build_prompt` (REQ-002,003)
- Create: `tokenstats/runner/kiro_runner.py` — `run_once`, `parse_credits`, `RunResult`, invoker
  (REQ-004,005,006,007,008)
- Create: `tokenstats/runner/linker.py` — `link_conversation`, `LinkResult` (REQ-009,010,011,012)
- Create: `tokenstats/runner/ledger_writer.py` — `rows_for` (REQ-013,015,016 + ts epoch)
- Create: `tokenstats/runner/sut.py` — `reset_sut`, `isolate_sut`, `teardown_sut`, `prune_orphans`
  (REQ-024,027)
- Create: `tokenstats/runner/endpoints.py` — `select_endpoints` (REQ-025)
- Create: `tokenstats/runner/orchestrator.py` — `run_experiment` (REQ-017,018,022,024,026,027)
- Create: `tokenstats/cli_kiro_run.py` — `main` + cost gate (REQ-019,020,021)
- Modify: `pyproject.toml` — `kiro-run` console script (REQ-021)
- Create tests under `tests/unit/test_runner_*.py`, `tests/e2e/test_kiro_run.py`,
  `tests/fixtures/kiro_runner/__init__.py` (fake invoker + fixture SQLite builder)
- Create: `proof/kiro_subagent_probe.py` — Task 1 probe

---

## Task 1: use_subagent 헤드리스 프로브 (feasibility spike)

**REQ-IDs:** (미확인 전제 — REQ-003/007/015의 subagent 경로 전제)

**Files:**
- Create: `proof/kiro_subagent_probe.py`
- Create: `docs/superpowers/specs/2026-07-23-kiro-runner-probe-findings.md` (결과 기록)

이 task만 실제 kiro-cli를 1회 호출한다(~0.1 크레딧). 나머지 task는 전부 크레딧 0.

- [ ] **Step 1: 프로브 스크립트 작성**

```python
# proof/kiro_subagent_probe.py
"""use_subagent가 kiro-cli --no-interactive에서 동작하는지 실측 프로브.

실행: python3 proof/kiro_subagent_probe.py
결과를 stdout에 출력하고, SQLite에서 새 대화의 tool_uses에 use_subagent가 있는지 확인한다.
"""
import subprocess, sqlite3, json, tempfile, os
from pathlib import Path

DB = Path.home() / "Library/Application Support/kiro-cli/data.sqlite3"
PROMPT = ("Use the use_subagent tool to delegate this exact task to one subagent: "
          "'echo hello from subagent'. Then report what the subagent returned.")

def main():
    cwd = tempfile.mkdtemp(prefix="kiro_subagent_probe_")
    before = _cids(cwd)
    p = subprocess.run(["kiro-cli", "chat", PROMPT, "--no-interactive",
                        "--trust-all-tools", "--model", "auto"],
                       cwd=cwd, capture_output=True, text=True, timeout=180)
    print("exit:", p.returncode)
    print("stderr(꼬리):", p.stderr[-300:])
    after = _cids(cwd)
    new = [c for c in after if c not in before]
    used = False
    for cid in new:
        v = _value(cid)
        if v and ("use_subagent" in v or "Task" in v):
            used = True
    print("use_subagent 헤드리스 동작:", used)
    return 0 if used else 1

def _cids(cwd):
    con = sqlite3.connect(str(DB))
    try:
        return [r[0] for r in con.execute(
            "SELECT conversation_id FROM conversations_v2 WHERE key=?", (cwd,))]
    finally:
        con.close()

def _value(cid):
    con = sqlite3.connect(str(DB))
    try:
        r = con.execute("SELECT value FROM conversations_v2 WHERE conversation_id=?",
                        (cid,)).fetchone()
        return r[0] if r else None
    finally:
        con.close()

if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: 프로브 실행 + 결과 기록**

Run: `python3 proof/kiro_subagent_probe.py`
결과(동작 여부, 대화 카디널리티: 서브에이전트가 별도 conversation_id인지 오케스트레이터 대화 내
use_subagent 블록인지)를 `probe-findings.md`에 기록.

**분기:** use_subagent가 **동작 안 하면 STOP** → design/요구사항 역전파(REQ-003/007/015를 flat 전용
또는 다른 위임 방식으로 조정), 그 다음 Task 2 재개. 동작하면 카디널리티 결과를 Task 6(ledger_writer)의
subagent 행 생성 규칙에 반영.

- [ ] **Step 3: 커밋**

```bash
git add proof/kiro_subagent_probe.py docs/superpowers/specs/2026-07-23-kiro-runner-probe-findings.md
git commit -m "spike(kiro-runner): probe use_subagent headless support + record findings"
```

---

## Task 2: 실험 설정 (experiment.py)

**REQ-IDs:** REQ-001

**Files:**
- Create: `tokenstats/runner/__init__.py`
- Create: `tokenstats/runner/experiment.py`
- Test: `tests/unit/test_runner_experiment.py`

**Interfaces:**
- Produces: `load_experiment(path: str | Path) -> Experiment`; dataclasses `Arm`, `Experiment`;
  exception `ExperimentError`.

- [ ] **Step 1: 실패 테스트 작성**

```python
# tests/unit/test_runner_experiment.py
import pytest
from tokenstats.runner.experiment import load_experiment, ExperimentError

def _write(tmp_path, text):
    p = tmp_path / "exp.toml"; p.write_text(text); return p

VALID = '''
name = "kiro-flat-vs-subagent"
model = "auto"
[[arms]]
name = "flat"
topology = "flat"
[[arms]]
name = "subagent_per_endpoint"
topology = "subagent_per_endpoint"
'''

def test_load_experiment_ok(tmp_path):
    exp = load_experiment(_write(tmp_path, VALID))
    assert exp.name == "kiro-flat-vs-subagent"
    assert [a.name for a in exp.arms] == ["flat", "subagent_per_endpoint"]
    assert exp.execution == "sequential" and exp.max_parallel == 2   # 기본값
    assert exp.timeout_s == 1800

def test_load_experiment_invalid_raises(tmp_path):
    for bad in ['name="x"\nmodel="auto"\n',                              # 빈 arms
                VALID + '\n[[arms]]\nname="flat"\ntopology="flat"\n',    # 중복 name
                'name="x"\nmodel="auto"\n[[arms]]\nname="a"\ntopology="zzz"\n']:  # 미지 topology
        with pytest.raises(ExperimentError):
            load_experiment(_write(tmp_path, bad))

def test_load_experiment_invalid_execution_raises(tmp_path):
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, VALID + '\nexecution="prallel"\n'))
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, VALID + '\nexecution="parallel"\nmax_parallel=0\n'))
```

- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/unit/test_runner_experiment.py -q` → FAIL (모듈 없음)

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/experiment.py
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
```

- [ ] **Step 4: 통과 확인** — `.venv/bin/python -m pytest tests/unit/test_runner_experiment.py -q` → PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): experiment.toml load+validate (REQ-001)"`

---

## Task 3: 프롬프트 합성 (prompt_builder.py)

**REQ-IDs:** REQ-002, REQ-003

**Files:**
- Create: `tokenstats/runner/prompt_builder.py`
- Test: `tests/unit/test_runner_prompt.py`

**Interfaces:**
- Consumes: `Arm` (Task 2).
- Produces: `BuiltPrompt` dataclass `(text: str, shared_chars: int, variable_chars: int)` where
  chars = UTF-8 byte length; `build_prompt(arm, endpoints, run_id, sut_hint="") -> BuiltPrompt`.
  `shared_chars`=암 공통 머리말+계측+토폴로지(엔드포인트 제외) 바이트, `variable_chars`=엔드포인트
  표 부분 바이트. (REQ-008의 context_* 실측 근거 — 0 하드코딩 금지, 리뷰 I1.)

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_prompt.py
from tokenstats.runner.experiment import Arm
from tokenstats.runner.prompt_builder import build_prompt

def test_build_prompt_has_run_id_and_stage_markers():
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0")
    assert 'LEGACY_RUN_ID flat-0-r0' in bp.text
    assert 'LEGACY_STAGE_BEGIN' in bp.text
    assert "GET /users" in bp.text

def test_build_prompt_flat_no_delegation():
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0")
    assert "위임" in bp.text and ("금지" in bp.text or "사용하지" in bp.text)

def test_build_prompt_subagent_delegates():
    bp = build_prompt(Arm("sub", "subagent_per_endpoint"), ["GET /users"], "sub-0-r0")
    assert "use_subagent" in bp.text and "엔드포인트" in bp.text

def test_build_prompt_measures_chars_not_zero():
    bp = build_prompt(Arm("flat","flat"), ["GET /users","GET /orders"], "flat-0-r0")
    assert bp.shared_chars > 0 and bp.variable_chars > 0     # 0 하드코딩 금지(REQ-008)
    assert bp.variable_chars == len("- GET /users\n- GET /orders".encode("utf-8"))
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/prompt_builder.py
"""실험 설정 + 런 파라미터 → kiro-cli에 먹일 프롬프트. LEGACY 마커 프로토콜 내장.

BuiltPrompt은 프롬프트 텍스트와 함께 context chars(공통/가변부 UTF-8 바이트)를 실측 반환한다
— 원장 context_shared_chars/context_variable_chars의 근거(0 하드코딩 금지, 리뷰 I1)."""
from dataclasses import dataclass

from tokenstats.runner.experiment import Arm

_STAGES = "prestep | step1 | step0 | step2 | step2b | step3 | step4 | step5"


@dataclass(frozen=True)
class BuiltPrompt:
    text: str
    shared_chars: int       # 암 공통(머리말+계측+토폴로지) UTF-8 바이트
    variable_chars: int     # 엔드포인트 표 부분 UTF-8 바이트


def build_prompt(arm: Arm, endpoints, run_id: str, sut_hint: str = "") -> BuiltPrompt:
    ep_lines = "\n".join(f"- {e}" for e in endpoints)
    text = _compose(arm, ep_lines, run_id, sut_hint)
    variable_chars = len(ep_lines.encode("utf-8"))
    shared_chars = len(text.encode("utf-8")) - variable_chars
    return BuiltPrompt(text=text, shared_chars=shared_chars, variable_chars=variable_chars)


def _compose(arm: Arm, ep_lines: str, run_id: str, sut_hint: str) -> str:
    topo = _topology_rule(arm.topology)
    return f"""# LEGACY 실행 지시 — arm={arm.name} / run_id={run_id}

대상 프로젝트: 현재 디렉토리 ({sut_hint or 'Java/Spring — 빌드 체계는 스스로 탐지하라'}).

대상 엔드포인트:
{ep_lines}

산출물 요구: 엔드포인트별 RestAssured 블랙박스 통합 테스트 + 전처리 SQL + WireMock 스텁.

## 계측 (반드시 준수)

- 런 시작 직후, Bash로 정확히 아래 한 줄을 실행하라(대화 식별용):

```
echo "LEGACY_RUN_ID {run_id}"
```

- 각 단계 작업을 시작하기 직전, Bash로 정확히 아래 한 줄을 실행하라:

```
echo "LEGACY_STAGE_BEGIN <단계> <대상>"
```

- `<단계>` ∈ `{_STAGES}`
- `<대상>`: 프로젝트 전역 단계는 `GLOBAL`, 엔드포인트 단위 단계는 `"<METHOD> <path>"`.
- 최초 저작(테스트/spec 파일 write)은 반드시 `step4` 마커로 시작하라.

## 토폴로지 규칙

{topo}
"""


def _topology_rule(topology: str) -> str:
    if topology == "flat":
        return ("- **서브에이전트 위임 툴(use_subagent/Task)을 사용하지 마라.** 위임 금지.\n"
                "- 전 단계를 네가 직접 순서대로 수행하라.")
    if topology == "subagent_per_endpoint":
        return ("- 각 엔드포인트의 단계 작업을 **use_subagent로 엔드포인트당 하나의 서브에이전트에**\n"
                "  위임하라. 오케스트레이터는 위임·수합만 한다.")
    raise ValueError(f"알 수 없는 topology: {topology}")
```

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): prompt_builder markers+topology (REQ-002,003)"`

---

## Task 4: kiro 구동 + 크레딧 캡처 + 암 순도 + chars (kiro_runner.py)

**REQ-IDs:** REQ-004, REQ-005, REQ-006, REQ-007, REQ-008

**Files:**
- Create: `tokenstats/runner/kiro_runner.py`
- Test: `tests/unit/test_runner_kiro.py`

**Interfaces:**
- Consumes: `Arm` (Task 2), `BuiltPrompt` (Task 3).
- Produces: `RunResult` **frozen** dataclass; `run_once(built, arm, cwd, run_id, endpoints, *,
  invoker, timeout_s=1800, clock_ms=None, model="auto") -> RunResult`;
  `parse_credits(stderr) -> float | None`; `trust_tools_arg(arm) -> list[str]`;
  `output_chars_from_conversation(db_path, conversation_id) -> int | None` (링크된 대화의
  fs_write 블록 바이트 합 — 리뷰 I2; conversation_id None이면 None).
  `InvokerResult = namedtuple("InvokerResult", "stdout stderr returncode timed_out")`.

`RunResult` 필드: `run_id, arm, model, endpoints, ts_start_ms, ts_end_ms, stdout, stderr,
returncode, timed_out, credits, context_shared_chars, context_variable_chars, used_subagent,
warnings`. (output_chars는 링크 후 `output_chars_from_conversation`으로 계산해 ledger에서
채운다 — RunResult에 두지 않음, 리뷰 I2/I8. `model`=resolved 모델(arm.model or exp.model), 리뷰 I3.)

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_kiro.py
import sqlite3, json
from tokenstats.runner.experiment import Arm
from tokenstats.runner.prompt_builder import BuiltPrompt
from tokenstats.runner.kiro_runner import (parse_credits, trust_tools_arg, run_once,
                                           output_chars_from_conversation, InvokerResult)

CRED = "\x1b[38;5;8m\n ▸ Credits: 0.04 • Time: 2s\n\x1b[0m"

def test_parse_credits_from_stderr():
    assert parse_credits(CRED) == 0.04

def test_parse_credits_absent_none():
    assert parse_credits("no credit line here") is None

def test_parse_credits_malformed_none():
    assert parse_credits(" ▸ Credits: N/A • Time: 2s") is None

def test_flat_trust_tools_excludes_subagent():
    arg = trust_tools_arg(Arm("flat", "flat"))
    assert "use_subagent" not in " ".join(arg) and "--trust-tools" in " ".join(arg)

def test_subagent_arm_trusts_all():
    assert trust_tools_arg(Arm("s", "subagent_per_endpoint")) == ["--trust-all-tools"]

def _fake_invoker(stdout, stderr="", rc=0, timed_out=False):
    def inv(cmd, cwd, timeout_s):
        return InvokerResult(stdout, stderr, rc, timed_out)
    return inv

def test_run_once_collects_result_and_purity_and_context_chars():
    bp = BuiltPrompt("prompt", shared_chars=120, variable_chars=30)
    stdout = 'ran tool use_subagent to delegate\nCreated FooTest.java'
    clock = iter([1000, 3000])
    r = run_once(bp, Arm("flat", "flat"), "/cwd", "flat-0-r0", ["GET /users"],
                 invoker=_fake_invoker(stdout, CRED), clock_ms=lambda: next(clock),
                 model="auto")
    assert r.ts_end_ms >= r.ts_start_ms and r.credits == 0.04
    assert r.run_id == "flat-0-r0" and r.endpoints == ["GET /users"]
    assert r.model == "auto"                                   # resolved 모델(리뷰 I3)
    assert r.context_shared_chars == 120 and r.context_variable_chars == 30  # 0 아님(I1)
    assert r.used_subagent is True
    assert any("arm_purity_violation" in w for w in r.warnings)

def test_output_chars_sums_writes(tmp_path):
    # 링크된 대화의 fs_write content 바이트 합 (stdout 근사 아님, 리뷰 I2)
    db = tmp_path / "d.sqlite3"; con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE conversations_v2 (key,conversation_id,value,created_at,updated_at)")
    hist = [{"user":{"content":{"Prompt":{"prompt":"go"}}},
        "assistant":{"ToolUse":{"message_id":"m","content":"c","tool_uses":[
            {"name":"fs_write","orig_name":"fs_write",
             "args":{"path":"a.sql","file_text":"SELECT 1"},"orig_args":{}}]}},
        "request_metadata":{}}]
    con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                ("/c","cid",json.dumps({"history":hist}),1,1)); con.commit(); con.close()
    assert output_chars_from_conversation(db, "cid") == len("SELECT 1".encode("utf-8"))

def test_output_chars_none_when_no_conversation(tmp_path):
    db = tmp_path / "d.sqlite3"; con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE conversations_v2 (key,conversation_id,value,created_at,updated_at)")
    con.commit(); con.close()
    assert output_chars_from_conversation(db, None) is None
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/kiro_runner.py
"""kiro-cli 헤드리스 구동 + 크레딧 캡처(best-effort) + 암 순도 검사 + context/output chars 실측.

subprocess 호출은 invoker로 주입한다 — 기본 invoker는 실제 kiro-cli, 테스트/dry-run은 가짜.
"""
import re
import time
from collections import namedtuple
from dataclasses import dataclass, field

from tokenstats.runner.experiment import Arm
from tokenstats.core import kiro as _kiro          # 서브프로젝트 1 리더 재사용

InvokerResult = namedtuple("InvokerResult", "stdout stderr returncode timed_out")

_ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
_CRED = re.compile(r"▸\s*Credits?:\s*([0-9]+\.?[0-9]*)")


@dataclass(frozen=True)
class RunResult:
    run_id: str
    arm: str
    model: str
    endpoints: list
    ts_start_ms: int
    ts_end_ms: int
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool
    credits: float | None
    context_shared_chars: int
    context_variable_chars: int
    used_subagent: bool
    warnings: tuple = ()


def parse_credits(stderr: str) -> float | None:
    """stderr에서 ANSI 제거 후 크레딧 파싱. 부재/손상이면 None(0으로 뭉개지 않음)."""
    m = _CRED.search(_ANSI.sub("", stderr or ""))
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def trust_tools_arg(arm: Arm) -> list:
    """flat 암은 use_subagent를 배제한 도구만 신뢰(순도 하드가드); 그 외는 전부 신뢰."""
    if arm.topology == "flat":
        return ["--trust-tools=fs_read,fs_write,execute_bash"]   # use_subagent 제외
    return ["--trust-all-tools"]


def output_chars_from_conversation(db_path, conversation_id) -> int | None:
    """링크된 대화의 fs_write(=Write) 산출물 content UTF-8 바이트 합 (정본 output_chars).

    conversation_id가 None(링크 실패)이면 None(0으로 뭉개지 않음, 리뷰 I2)."""
    if conversation_id is None:
        return None
    conv = _kiro.load_conversation(db_path, conversation_id)
    if conv is None:
        return None
    total = 0
    for e in _kiro.to_sequence(conv):
        if e["kind"] != "a":
            continue
        for b in e["blocks"]:
            if b.get("type") == "tool_use" and b.get("name") == "Write":
                total += len((b["input"].get("content") or "").encode("utf-8"))
    return total


def default_invoker(cmd, cwd, timeout_s) -> InvokerResult:
    import subprocess
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout_s)
        return InvokerResult(p.stdout, p.stderr, p.returncode, False)
    except subprocess.TimeoutExpired as e:
        return InvokerResult(e.stdout or "", e.stderr or "", 124, True)


def run_once(built, arm: Arm, cwd, run_id, endpoints, *, invoker, timeout_s=1800,
             clock_ms=None, model="auto") -> RunResult:
    clock_ms = clock_ms or (lambda: int(time.time() * 1000))
    resolved_model = arm.model or model              # resolved 모델 기록(리뷰 I3)
    cmd = (["kiro-cli", "chat", built.text, "--no-interactive"]
           + trust_tools_arg(arm) + ["--model", resolved_model])
    if arm.agent:
        cmd += ["--agent", arm.agent]
    ts0 = clock_ms()
    res = invoker(cmd, cwd, timeout_s)
    ts1 = clock_ms()
    warnings = []
    used_sub = ("use_subagent" in (res.stdout or "")) or ("Task" in (res.stdout or ""))
    if arm.topology == "flat" and used_sub:
        warnings.append("arm_purity_violation: flat 런이 use_subagent 사용")
    credits = parse_credits(res.stderr)
    if credits is None:
        warnings.append("credit_capture_unavailable_headless")
    return RunResult(
        run_id=run_id, arm=arm.name, model=resolved_model, endpoints=list(endpoints),
        ts_start_ms=ts0, ts_end_ms=ts1, stdout=res.stdout, stderr=res.stderr,
        returncode=res.returncode, timed_out=res.timed_out, credits=credits,
        context_shared_chars=built.shared_chars,
        context_variable_chars=built.variable_chars,
        used_subagent=used_sub, warnings=tuple(warnings))
```

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): run_once+credit parse+arm purity (REQ-004~008)"`

---

## Task 5: 대화 링크 (linker.py)

**REQ-IDs:** REQ-009, REQ-010, REQ-011, REQ-012

**Files:**
- Create: `tokenstats/runner/linker.py`
- Test: `tests/unit/test_runner_linker.py`

**Interfaces:**
- Produces: `LinkResult` namedtuple `(conversation_id, ambiguous, warning)`;
  `link_conversation(db_path, project_key, run_id, *, retries=5, backoff_s=0.5, sleep=None) -> LinkResult`.

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_linker.py
import sqlite3, json
from tokenstats.runner.linker import link_conversation

def _db(tmp_path, rows):
    p = tmp_path / "data.sqlite3"
    con = sqlite3.connect(str(p))
    con.execute("CREATE TABLE conversations_v2 (key TEXT, conversation_id TEXT, "
                "value TEXT, created_at INTEGER, updated_at INTEGER)")
    for key, cid, value, ts in rows:
        con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                    (key, cid, value, ts, ts))
    con.commit(); con.close(); return p

def test_link_by_run_id_content_not_timestamp(tmp_path):
    # 같은 cwd, run_id 다른 대화 2건 — 최신이 아니라 run_id 포함 대화를 골라야
    db = _db(tmp_path, [
        ("/sut", "c-old", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 1000),
        ("/sut", "c-new", json.dumps({"x": "LEGACY_RUN_ID flat-1-r0"}), 2000)])
    assert link_conversation(db, "/sut", "flat-0-r0").conversation_id == "c-old"

def test_link_scoped_by_project_key(tmp_path):
    db = _db(tmp_path, [
        ("/sutA", "a", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 1000),
        ("/sutB", "b", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 2000)])
    assert link_conversation(db, "/sutA", "flat-0-r0").conversation_id == "a"

def test_link_missing_none_warns(tmp_path):
    db = _db(tmp_path, [])
    r = link_conversation(db, "/sut", "flat-0-r0", retries=1, sleep=lambda s: None)
    assert r.conversation_id is None and r.warning

def test_link_ambiguous_warns(tmp_path):
    db = _db(tmp_path, [
        ("/sut", "a", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 1000),
        ("/sut", "b", json.dumps({"y": "LEGACY_RUN_ID flat-0-r0"}), 2000)])
    r = link_conversation(db, "/sut", "flat-0-r0")
    assert r.ambiguous is True and r.warning

def test_link_retries_until_present(tmp_path):
    db = _db(tmp_path, [])
    calls = {"n": 0}
    def _insert_on_2nd(_):
        calls["n"] += 1
        if calls["n"] == 1:
            con = sqlite3.connect(str(db))
            con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                        ("/sut", "late", json.dumps({"x": "LEGACY_RUN_ID r"}), 5))
            con.commit(); con.close()
    r = link_conversation(db, "/sut", "r", retries=3, sleep=_insert_on_2nd)
    assert r.conversation_id == "late"
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/linker.py
"""원장 run_id로 SQLite 대화를 내용 매칭 링크. 타임스탬프만 신뢰하지 않는다.

SQLite created_at/updated_at은 epoch ms. 이 모듈은 시간 비교를 하지 않고 run_id 문자열
포함으로 매칭하므로 단위 이슈에 영향받지 않는다(ledger_writer가 ms를 그대로 기록)."""
import sqlite3
import time
from collections import namedtuple

LinkResult = namedtuple("LinkResult", "conversation_id ambiguous warning")


def link_conversation(db_path, project_key, run_id, *, retries=5, backoff_s=0.5,
                      sleep=None) -> LinkResult:
    sleep = sleep or (lambda s: time.sleep(s))
    for attempt in range(retries):
        matches = _find(db_path, project_key, run_id)
        if len(matches) == 1:
            return LinkResult(matches[0], False, None)
        if len(matches) > 1:
            return LinkResult(matches[-1], True,
                              f"ambiguous: run_id '{run_id}' 포함 대화 {len(matches)}건")
        if attempt < retries - 1:
            sleep(backoff_s)
    return LinkResult(None, False,
                      f"link_missing: run_id '{run_id}' 대화 못 찾음(재시도 {retries})")


def _find(db_path, project_key, run_id):
    # kiro-cli는 cwd를 realpath로 정규화해 key로 저장한다(Task 1 프로브 실측:
    # /var/... → /private/var/...). project_key도 realpath로 맞춰야 매칭된다.
    import os
    key = os.path.realpath(project_key)
    con = sqlite3.connect(str(db_path))
    try:
        rows = con.execute(
            "SELECT conversation_id FROM conversations_v2 "
            "WHERE key=? AND value LIKE ? ORDER BY updated_at ASC",
            (key, f"%{run_id}%")).fetchall()
    finally:
        con.close()
    return [r[0] for r in rows]
```

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): linker run_id content-match+retry (REQ-009~012)"`

---

## Task 6: 원장 기록 (ledger_writer.py)

**REQ-IDs:** REQ-013, REQ-015, REQ-016 (+ REQ-012 epoch 필드)

**Files:**
- Create: `tokenstats/runner/ledger_writer.py`
- Test: `tests/unit/test_runner_ledger.py`

**Interfaces:**
- Consumes: `RunResult` (Task 4 — has `model`, no `output_chars`), `LinkResult` (Task 5), `Arm`.
- Produces: `rows_for(run, link, arm, *, output_chars, subagents=None) -> list[dict]`
  (`output_chars`는 Task 4 `output_chars_from_conversation`이 링크 후 계산한 값 — int 또는 None);
  `write_ledger(rows, out_path) -> None` (overwrite, JSONL); `DEFAULT_LEDGER_NAME = "kiro_run_ledger.jsonl"`.
  `subagents`: optional list of `(agent_name, endpoint)`.

> **subagent conversation_id 카디널리티 (리뷰 I6):** 이 v1은 **중첩(nested) 케이스**만 지원한다
> — role=subagent 행이 오케스트레이터와 **같은** conversation_id(`link.conversation_id`)를 공유하고,
> 서브에이전트는 그 트랜스크립트의 `use_subagent`(Task) 블록으로 식별된다(Task 1 프로브가 이 케이스로
> 확정). 서브에이전트가 **별도 conversation_id**를 갖는 케이스는 이번 범위 밖(REQ-023처럼 후속 —
> Task 1 프로브가 별도 케이스로 나오면 §10 역전파로 `sub_links` 파라미터를 추가). 서브프로젝트 1
> 조인은 이미 두 케이스를 처리하므로 원장만 nested로 내면 된다.

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_ledger.py
import json
from tokenstats.runner.experiment import Arm
from tokenstats.runner.kiro_runner import RunResult
from tokenstats.runner.linker import LinkResult
from tokenstats.runner.ledger_writer import rows_for, write_ledger, DEFAULT_LEDGER_NAME

_CANON = {"schema_version","run_id","variant","role","stage","agent_name","model_requested",
    "model_resolved","endpoints","endpoint_count","ts_start_epoch","ts_end_epoch",
    "context_shared_chars","context_variable_chars","output_chars","credits_reported",
    "input_tokens","output_tokens","cache_read_tokens","cache_write_tokens","notes",
    "conversation_id","credits"}

def _run(**kw):
    d = dict(run_id="flat-0-r0", arm="flat", model="auto", endpoints=["GET /users"],
             ts_start_ms=1000, ts_end_ms=3000, stdout="", stderr="", returncode=0,
             timed_out=False, credits=0.07, context_shared_chars=100,
             context_variable_chars=50, used_subagent=False, warnings=())
    d.update(kw); return RunResult(**d)

def test_rows_for_canonical_schema():
    rows = rows_for(_run(), LinkResult("cid-1", False, None), Arm("flat","flat"),
                    output_chars=500)
    assert len(rows) == 1
    r = rows[0]
    assert set(r.keys()) == _CANON and r["schema_version"] == 1
    assert r["conversation_id"] == "cid-1" and r["credits"] == 0.07
    assert r["ts_start_epoch"] == 1000 and r["ts_end_epoch"] == 3000    # ms 그대로
    assert r["output_chars"] == 500                                     # 링크 후 계산값(I2)
    assert r["model_requested"] == "auto"                              # resolved 모델(I3)
    assert r["endpoint_count"] == 1

def test_subagent_rows_credits_null_and_single_endpoint():
    rows = rows_for(_run(arm="sub", model="auto", endpoints=["GET /a","GET /b"],
                         warnings=("credit_capture_unavailable_headless",)),
                    LinkResult("cid-1", False, None), Arm("sub","subagent_per_endpoint"),
                    output_chars=None, subagents=[("agent-a","GET /a"), ("agent-b","GET /b")])
    orch = [r for r in rows if r["role"] == "orchestrator"]
    subs = [r for r in rows if r["role"] == "subagent"]
    assert len(orch) == 1 and orch[0]["credits"] == 0.07
    assert len(subs) == 2 and all(s["credits"] is None for s in subs)   # 중복집계 방지
    assert {s["endpoints"][0] for s in subs} == {"GET /a", "GET /b"}
    assert all(s["agent_name"] for s in subs)
    # 런레벨 warning은 subagent notes에 새지 않는다(리뷰 I9) — orchestrator 행에만
    assert all("credit_capture_unavailable_headless" not in s["notes"] for s in subs)
    assert "credit_capture_unavailable_headless" in orch[0]["notes"]

def test_write_ledger_overwrites(tmp_path):
    out = tmp_path / DEFAULT_LEDGER_NAME
    write_ledger([{"a": 1}], out); write_ledger([{"b": 2}], out)
    lines = out.read_text().strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0]) == {"b": 2}
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/ledger_writer.py
"""RunResult+Link → 서브프로젝트 1 정본 원장 행. subagent 행 credits=None(중복집계 방지)."""
import json
from pathlib import Path

DEFAULT_LEDGER_NAME = "kiro_run_ledger.jsonl"


def _base_row(run, link, arm, role, endpoints, credits, output_chars, notes, agent_name=""):
    return {
        "schema_version": 1,
        "run_id": run.run_id, "variant": arm.name, "role": role, "stage": None,
        "agent_name": agent_name,
        "model_requested": run.model, "model_resolved": None,   # resolved 모델(리뷰 I3)
        "endpoints": list(endpoints), "endpoint_count": len(endpoints),
        "ts_start_epoch": run.ts_start_ms, "ts_end_epoch": run.ts_end_ms,   # ms 그대로(REQ-012)
        "context_shared_chars": run.context_shared_chars,
        "context_variable_chars": run.context_variable_chars,
        "output_chars": output_chars,                           # 링크 후 계산(int|None, 리뷰 I2)
        "credits_reported": None,
        "input_tokens": None, "output_tokens": None,
        "cache_read_tokens": None, "cache_write_tokens": None,
        "notes": notes,
        "conversation_id": link.conversation_id, "credits": credits,
    }


def _run_notes(run, link):
    """오케스트레이터 행 notes — 런레벨 warning·링크·실패 사유."""
    parts = list(run.warnings)
    if link.warning:
        parts.append(link.warning)
    if run.timed_out:
        parts.append("timeout")
    elif run.returncode != 0:
        parts.append(f"nonzero_exit:{run.returncode}")
    return "; ".join(parts)


def rows_for(run, link, arm, *, output_chars, subagents=None) -> list:
    # orchestrator 행 — 크레딧 총합·output_chars·런레벨 notes는 여기에만
    rows = [_base_row(run, link, arm, "orchestrator", run.endpoints, run.credits,
                      output_chars, _run_notes(run, link), agent_name="")]
    for agent_name, endpoint in (subagents or []):
        # role=subagent 행(nested — link 공유) — credits=None(중복집계 방지), notes 비움(리뷰 I9)
        rows.append(_base_row(run, link, arm, "subagent", [endpoint], None,
                              None, "", agent_name=agent_name))
    return rows


def write_ledger(rows, out_path) -> None:
    p = Path(out_path)
    p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
```

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): ledger_writer canonical rows+subagent null credits (REQ-013,015,016)"`

---

## Task 7: SUT 리셋·격리·정리 (sut.py)

**REQ-IDs:** REQ-024, REQ-027

**Files:**
- Create: `tokenstats/runner/sut.py`
- Test: `tests/unit/test_runner_sut.py`

**Interfaces:**
- Produces: `reset_sut(sut_dir, *, run=None)`; `isolate_sut(sut_dir, run_id, work_root, *, run=None) -> str`
  (격리 cwd 경로 반환); `teardown_sut(isolated_path, sut_dir=None, *, run=None)`;
  `prune_orphans(sut_dir, work_root, *, run=None)`; `SutError`. `run` 은 subprocess 러너 주입(테스트용);
  기본은 실제 subprocess. **git worktree remove/prune은 sut_dir(=SUT repo)에서 실행**(리뷰 I5).

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_sut.py
import subprocess
from pathlib import Path
from tokenstats.runner.sut import isolate_sut, teardown_sut, reset_sut

def _git(path, *args):
    subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)

def _make_repo(tmp_path):
    r = tmp_path / "sut"; r.mkdir()
    _git(r, "init", "-q"); (r/"a.txt").write_text("orig")
    _git(r, "add", "."); _git(r, "-c","user.email=t@t","-c","user.name=t","commit","-qm","init")
    return r

def test_reset_sut_restores_clean(tmp_path):
    r = _make_repo(tmp_path)
    (r/"a.txt").write_text("dirty"); (r/"new.txt").write_text("x")
    reset_sut(r)
    assert (r/"a.txt").read_text() == "orig" and not (r/"new.txt").exists()

def test_isolate_and_teardown_removes_worktree_entry(tmp_path):
    r = _make_repo(tmp_path); work = tmp_path / "work"; work.mkdir()
    iso = isolate_sut(r, "flat-0-r0", work)
    assert Path(iso).exists() and Path(iso) != r and (Path(iso)/"a.txt").exists()
    teardown_sut(iso, r)
    assert not Path(iso).exists()
    # git worktree admin 메타데이터도 정리됐는지(디스크만 지운 게 아니라, 리뷰 I5)
    lst = subprocess.run(["git","worktree","list"], cwd=r, capture_output=True, text=True)
    assert str(iso) not in lst.stdout

def test_orphan_prune_on_startup(tmp_path):
    from tokenstats.runner.sut import prune_orphans
    r = _make_repo(tmp_path); work = tmp_path / "work"; work.mkdir()
    iso = isolate_sut(r, "flat-0-r0", work)      # 고아 사본 생성(정리 안 함)
    assert Path(iso).exists()
    prune_orphans(r, work)                        # 시작 시 prune
    assert not Path(iso).exists()
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/sut.py
"""SUT 작업트리 리셋(sequential) / 격리 사본(parallel) / 정리. git worktree 우선, 아니면 복사."""
import shutil
import subprocess
from pathlib import Path

_PREFIX = "kiro_run_iso_"


class SutError(Exception):
    """SUT 준비/정리 실패."""


def _run(cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def _is_git(sut_dir) -> bool:
    return (Path(sut_dir) / ".git").exists()


def reset_sut(sut_dir, *, run=_run) -> None:
    """sequential: 공유 SUT를 클린 상태로. git repo면 checkout+clean, 아니면 no-op(경고)."""
    if _is_git(sut_dir):
        try:
            run(["git", "-C", str(sut_dir), "checkout", "--", "."])
            run(["git", "-C", str(sut_dir), "clean", "-fdq"])
        except subprocess.CalledProcessError as e:
            raise SutError(f"SUT 리셋 실패: {sut_dir} ({e})") from e


def isolate_sut(sut_dir, run_id, work_root, *, run=_run) -> str:
    """parallel: 격리 사본 경로 반환. git repo면 worktree, 아니면 디렉터리 복사."""
    dest = Path(work_root) / f"{_PREFIX}{run_id}"
    if dest.exists():
        teardown_sut(dest, sut_dir, run=run)
    try:
        if _is_git(sut_dir):
            run(["git", "-C", str(sut_dir), "worktree", "add", "--detach", str(dest), "HEAD"])
        else:
            shutil.copytree(sut_dir, dest)
    except (subprocess.CalledProcessError, OSError) as e:
        raise SutError(f"SUT 격리 실패: {run_id} ({e})") from e
    return str(dest)


def teardown_sut(isolated_path, sut_dir=None, *, run=_run) -> None:
    """모든 종료 경로에서 호출 — 격리 사본/worktree 제거(존재하지 않아도 조용히).

    git worktree remove는 **SUT repo(sut_dir)에서** 실행해야 admin 메타데이터까지 정리된다
    (리뷰 I5 — cwd 없이 돌리면 엉뚱한 repo/무력화). sut_dir이 git repo면 그것으로."""
    p = Path(isolated_path)
    if not p.exists():
        return
    if _looks_worktree(p) and sut_dir and _is_git(sut_dir):
        try:
            run(["git", "-C", str(sut_dir), "worktree", "remove", "--force", str(p)])
            return
        except subprocess.CalledProcessError:
            pass
    shutil.rmtree(p, ignore_errors=True)


def _looks_worktree(p) -> bool:
    gitfile = Path(p) / ".git"
    return gitfile.is_file()   # worktree는 .git이 파일(gitdir 포인터)


def prune_orphans(sut_dir, work_root, *, run=_run) -> None:
    """오케스트레이터 시작 시 이전 세션 고아 사본 정리 + git worktree prune(SUT repo에서)."""
    if _is_git(sut_dir):
        try:
            run(["git", "-C", str(sut_dir), "worktree", "prune"])
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    root = Path(work_root)
    if root.exists():
        for child in root.iterdir():
            if child.name.startswith(_PREFIX):
                teardown_sut(child, sut_dir, run=run)
```

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): sut reset/isolate/teardown/prune (REQ-024,027)"`

---

## Task 8: 엔드포인트 선택 (endpoints.py)

**REQ-IDs:** REQ-025

**Files:**
- Create: `tokenstats/runner/endpoints.py`
- Test: `tests/unit/test_runner_endpoints.py`

**Interfaces:**
- Produces: `select_endpoints(endpoints_json_path, key="n8", top=3) -> list[str]`;
  엔드포인트를 `"<METHOD> <path>"` 문자열로 반환.

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_endpoints.py
import json
from tokenstats.runner.endpoints import select_endpoints

def _eps(tmp_path):
    p = tmp_path / "endpoints.json"
    p.write_text(json.dumps({
        "n1": [{"method": "GET", "path": "/a"}],
        "n8": [{"method": "GET", "path": f"/e{i}"} for i in range(8)]}))
    return p

def test_endpoint_slice_default_n8_top3(tmp_path):
    eps = select_endpoints(_eps(tmp_path))
    assert eps == ["GET /e0", "GET /e1", "GET /e2"]

def test_endpoint_slice_n1_fewer_than_3(tmp_path):
    assert select_endpoints(_eps(tmp_path), key="n1") == ["GET /a"]
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/endpoints.py
"""endpoints.json에서 실행 슬라이스 선택. 기본 n8 상위 3(n1은 EP 1개라 부족)."""
import json
from pathlib import Path


def select_endpoints(endpoints_json_path, key="n8", top=3) -> list:
    data = json.loads(Path(endpoints_json_path).read_text())
    eps = data.get(key) or []
    return [f"{e['method']} {e['path']}" for e in eps[:top]]
```

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): endpoint slice select (REQ-025)"`

---

## Task 9: 오케스트레이션 (orchestrator.py)

**REQ-IDs:** REQ-017, REQ-018, REQ-022, REQ-024, REQ-026, REQ-027

**Files:**
- Create: `tokenstats/runner/orchestrator.py`
- Test: `tests/unit/test_runner_orchestrator.py`

**Interfaces:**
- Consumes: `Experiment`/`Arm`, `build_prompt`, `run_once`, `link_conversation`, `rows_for`,
  `reset_sut`/`isolate_sut`/`teardown_sut`/`prune_orphans`.
- Produces: `run_experiment(exp, endpoints, db_path, sut_dir, work_root, *, invoker,
  clock_ms=None, reps=1) -> LedgerBundle` where `LedgerBundle` is dict
  `{"rows": list, "warnings": list, "failures": list}`. run_id 형식 `{arm}-{i}-r{rep}`.
  sequential: 한 번에 하나 + reset_sut; parallel: ThreadPoolExecutor(max_parallel) +
  isolate_sut/teardown_sut, 시작 시 prune_orphans.

- [ ] **Step 1: 실패 테스트**

```python
# tests/unit/test_runner_orchestrator.py
import threading, time
from tokenstats.runner.experiment import Experiment, Arm
from tokenstats.runner.kiro_runner import InvokerResult
from tokenstats.runner.orchestrator import run_experiment

CRED = " ▸ Credits: 0.05 • Time: 1s"

def _seq_invoker(record):
    lock = threading.Lock(); active = {"n": 0, "max": 0}
    def inv(cmd, cwd, timeout_s):
        with lock:
            active["n"] += 1; active["max"] = max(active["max"], active["n"])
        # run_id는 프롬프트(cmd[2])에 LEGACY_RUN_ID로 들어있음 → 가짜 SQLite write
        record(cmd[2], cwd)
        time.sleep(0.02)
        with lock:
            active["n"] -= 1
        return InvokerResult("LEGACY work done", CRED, 0, False)
    inv.active = active
    return inv

class _FakeLinker:
    @staticmethod
    def link_conversation(db, key, run_id):
        from tokenstats.runner.linker import LinkResult
        return LinkResult(f"cid-{run_id}", False, None)

class _FakeSut:
    class SutError(Exception): pass
    @staticmethod
    def prune_orphans(sut_dir, work): pass
    @staticmethod
    def reset_sut(sut): pass
    @staticmethod
    def isolate_sut(sut, run_id, work): return f"{work}/iso-{run_id}"
    @staticmethod
    def teardown_sut(iso, sut_dir=None): pass

def _make_exp(execution, max_parallel=2):
    return Experiment("exp", [Arm("flat","flat"), Arm("sub","subagent_per_endpoint")],
                      execution=execution, max_parallel=max_parallel)

def test_run_experiment_sequential_one_at_a_time(tmp_path):
    inv = _seq_invoker(lambda p, c: None)
    run_experiment(_make_exp("sequential"), ["GET /e0"], "db", str(tmp_path/"sut"),
                   str(tmp_path/"work"), invoker=inv, reps=2,
                   linker=_FakeLinker, sut=_FakeSut)
    assert inv.active["max"] == 1           # 순차: 동시 실행 수 항상 1

def test_run_experiment_parallel_caps_at_max(tmp_path):
    inv = _seq_invoker(lambda p, c: None)
    run_experiment(_make_exp("parallel", max_parallel=2), ["GET /e0"], "db",
                   str(tmp_path/"sut"), str(tmp_path/"work"), invoker=inv, reps=2,
                   linker=_FakeLinker, sut=_FakeSut)
    assert 1 < inv.active["max"] <= 2       # 병렬: 여러 동시, 상한 2 준수
```

> NOTE(구현자): `run_experiment`는 `linker`·`sut` 모듈을 주입 파라미터로 받는다(기본은 실제
> 모듈). 테스트는 위 `_FakeLinker`/`_FakeSut`를 주입해 `active['max']`로 동시성만 검증한다 —
> run_once/build_prompt/rows_for는 실제 사용한다.

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/runner/orchestrator.py
"""암×endpoint_set×rep 매트릭스를 실행 모드에 따라 구동하고 원장 번들을 조립한다."""
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

from tokenstats.runner.prompt_builder import build_prompt
from tokenstats.runner.kiro_runner import run_once, output_chars_from_conversation
from tokenstats.runner import linker as _linker
from tokenstats.runner import sut as _sut
from tokenstats.runner.ledger_writer import rows_for


def run_experiment(exp, endpoints, db_path, sut_dir, work_root, *, invoker,
                   clock_ms=None, reps=1, linker=_linker, sut=_sut) -> dict:
    # 셀 = (cell_index, arm, rep). cell_index로 run_id의 <n> 슬롯을 채운다(리뷰 I4).
    cells = [(i, arm, rep) for i, (arm, rep)
             in enumerate((arm, rep) for rep in range(reps) for arm in exp.arms)]
    bundle = {"rows": [], "warnings": [], "failures": []}
    if exp.execution == "parallel":
        sut.prune_orphans(sut_dir, work_root)      # sut_dir 전달(리뷰 I5)
        with ThreadPoolExecutor(max_workers=exp.max_parallel) as pool:
            futs = [pool.submit(_one_cell, exp, i, arm, rep, endpoints, db_path, sut_dir,
                                work_root, invoker, clock_ms, linker, sut, True)
                    for i, arm, rep in cells]
            for f in as_completed(futs):
                _merge(bundle, f.result())
    else:
        for i, arm, rep in cells:
            _merge(bundle, _one_cell(exp, i, arm, rep, endpoints, db_path, sut_dir,
                                     work_root, invoker, clock_ms, linker, sut, False))
    return bundle


def _one_cell(exp, cell_index, arm, rep, endpoints, db_path, sut_dir, work_root, invoker,
              clock_ms, linker, sut, parallel):
    run_id = f"{arm.name}-{cell_index}-r{rep}"     # arm-<n>-r<rep> (리뷰 I4)
    out = {"rows": [], "warnings": [], "failures": []}
    cwd, iso = sut_dir, None
    try:
        if parallel:
            iso = sut.isolate_sut(sut_dir, run_id, work_root); cwd = iso
        else:
            sut.reset_sut(sut_dir)
    except sut.SutError as e:
        out["failures"].append({"run_id": run_id, "reason": f"sut_prep:{e}"})
        return out
    # kiro-cli가 cwd를 realpath 정규화해 SQLite key로 저장하므로(Task 1 프로브),
    # cwd를 realpath로 맞춰 run_once·linker·fixture가 같은 key를 쓰게 한다.
    cwd = os.path.realpath(cwd)
    try:
        built = build_prompt(arm, endpoints, run_id, exp.sut_hint)
        run = run_once(built, arm, cwd, run_id, endpoints, invoker=invoker,
                       timeout_s=exp.timeout_s, clock_ms=clock_ms, model=exp.model)
        link = linker.link_conversation(db_path, cwd, run_id)
        output_chars = output_chars_from_conversation(db_path, link.conversation_id)  # I2
        subagents = ([(f"{run_id}-sa{i}", ep) for i, ep in enumerate(endpoints)]
                     if arm.topology == "subagent_per_endpoint" else None)
        out["rows"].extend(rows_for(run, link, arm, output_chars=output_chars,
                                    subagents=subagents))
        out["warnings"].extend(run.warnings)
        if link.warning:
            out["warnings"].append(link.warning)
        if run.timed_out or run.returncode != 0:
            out["failures"].append({"run_id": run_id,
                "reason": "timeout" if run.timed_out else f"exit:{run.returncode}"})
    finally:
        if iso is not None:
            sut.teardown_sut(iso, sut_dir)      # 모든 종료 경로 teardown(sut_dir로, 리뷰 I5)
    return out


def _merge(bundle, part):
    for k in ("rows", "warnings", "failures"):
        bundle[k].extend(part[k])
```

> NOTE(구현자, 리뷰 I7): Task 9 Step 1에 아래 매트릭스 명명 테스트도 추가하라 —
> `test_run_experiment_records_failed_run`(비0 종료 invoker → failures[]+원장 행 계속),
> `test_timeout_run_recorded`(timed_out invoker → failures[] "timeout"),
> `test_sut_prep_failure_recorded`(sut.isolate_sut가 SutError → 그 셀 시도 안 함),
> `test_parallel_runs_distinct_cwd`(parallel에서 각 런 cwd가 다름 — _FakeSut.isolate_sut가
> run_id별 경로 반환하는지 record로 확인), `test_run_id_format_arm_n_rep`(reps>1에서 run_id가
> `{arm}-{n}-r{rep}` 유일). fake invoker가 db에 대화를 쓰면 output_chars도 검증.

- [ ] **Step 4: 통과 확인** — PASS
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): orchestrator seq|parallel+isolation (REQ-017,018,022,024,026,027)"`

---

## Task 10: CLI + 비용 게이트 (cli_kiro_run.py)

**REQ-IDs:** REQ-019, REQ-020, REQ-021

**Files:**
- Create: `tokenstats/cli_kiro_run.py`
- Modify: `pyproject.toml` ([project.scripts]에 `kiro-run` 추가)
- Test: `tests/e2e/test_kiro_run.py` (일부; 전체 E2E는 Task 11)

**Interfaces:**
- Consumes: 모든 상위 모듈.
- Produces: `main(argv=None) -> int` (console `kiro-run`). 인자: `--experiment <toml> --db <sqlite>
  --sut <dir> --endpoints <json> [--n n8] [--out <path>] [--work-root <dir>] [--reps 1]
  [--dry-run] [--yes]`.

- [ ] **Step 1: 실패 테스트 (cost gate + 입력 검증)**

```python
# tests/e2e/test_kiro_run.py (발췌 — Task 11에서 확장)
import subprocess, sys, json

def _run(args, tmp_path):
    return subprocess.run([sys.executable, "-m", "tokenstats.cli_kiro_run", *args],
                          capture_output=True, text=True, cwd=tmp_path)

def test_e2e_cost_gate_blocks_without_yes(tmp_path):
    # 최소 유효 입력 준비(experiment/db/sut/endpoints) 생략 없이 실제 파일 생성 후,
    # --yes 없이 실 invoker 경로 요청 → exit 3 + 예상 크레딧 출력, kiro-cli 미호출
    ...
    p = _run([...], tmp_path)   # without --dry-run, without --yes
    assert p.returncode == 3 and "예상 크레딧" in p.stderr

def test_e2e_missing_sut_exit2(tmp_path):
    p = _run(["--experiment","x.toml","--db","x.db","--sut","/nope","--endpoints","e.json"],
             tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr
```

- [ ] **Step 2: 실패 확인** — FAIL

- [ ] **Step 3: 구현**

```python
# tokenstats/cli_kiro_run.py
"""kiro-run — 실험 러너 CLI. --dry-run(가짜 invoker, 크레딧 0) / 실런(--yes 비용 게이트)."""
import argparse
import json
import sys
from pathlib import Path

from tokenstats.runner.experiment import load_experiment, ExperimentError
from tokenstats.runner.endpoints import select_endpoints
from tokenstats.runner.orchestrator import run_experiment
from tokenstats.runner.kiro_runner import default_invoker, InvokerResult
from tokenstats.runner.ledger_writer import write_ledger, DEFAULT_LEDGER_NAME


def _fake_invoker(cmd, cwd, timeout_s):
    """--dry-run: 마커+크레딧 없이 최소 응답(크레딧 0, 실제 호출 없음)."""
    run_id = next((a.split()[-1] for a in [cmd[2]] if "LEGACY_RUN_ID" in a), "dry")
    return InvokerResult(f"LEGACY_RUN_ID {run_id}\ndry-run\n", "", 0, False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kiro-run")
    ap.add_argument("--experiment", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--sut", required=True)
    ap.add_argument("--endpoints", required=True)
    ap.add_argument("--n", default="n8")
    ap.add_argument("--out")
    ap.add_argument("--work-root", default=None)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)

    # 입력 검증 (REQ-020)
    for label, path in [("--sut", args.sut), ("--db", args.db),
                        ("--experiment", args.experiment), ("--endpoints", args.endpoints)]:
        if not Path(path).exists():
            print(f"{label} 경로 없음: {path}", file=sys.stderr); return 2
    try:
        exp = load_experiment(args.experiment)
        endpoints = select_endpoints(args.endpoints, key=args.n)
    except (ExperimentError, json.JSONDecodeError, KeyError) as e:
        print(f"설정/엔드포인트 로드 실패: {e}", file=sys.stderr); return 2

    n_runs = len(exp.arms) * args.reps
    # 비용 게이트 (REQ-019) — 실런만
    if not args.dry_run:
        est = n_runs * exp.est_credits_per_run
        print(f"실 kiro-cli 실런: {n_runs} 런(암 {len(exp.arms)}×rep {args.reps}). "
              f"예상 크레딧 {est*0.5:.2f}~{est*1.5:.2f} (±50%).", file=sys.stderr)
        if not args.yes:
            print("실행하려면 --yes 를 주십시오. (미확인 게이트)", file=sys.stderr)
            return 3

    invoker = _fake_invoker if args.dry_run else default_invoker
    work_root = args.work_root or str(Path(args.sut).parent / ".kiro_run_work")
    Path(work_root).mkdir(exist_ok=True)
    bundle = run_experiment(exp, endpoints, args.db, args.sut, work_root, invoker=invoker,
                            reps=args.reps)
    out = Path(args.out) if args.out else Path.cwd() / DEFAULT_LEDGER_NAME
    write_ledger(bundle["rows"], out)
    print(f"written: {out}", file=sys.stderr)
    n_fail = len(bundle["failures"])
    rate = (n_fail / n_runs) if n_runs else 0.0
    print(f"runs: {n_runs}  failures: {n_fail} ({rate:.0%})  "
          f"warnings: {len(bundle['warnings'])}", file=sys.stderr)   # 실패율(REQ-018, 리뷰 I10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

pyproject.toml 수정:
```toml
kiro-run = "tokenstats.cli_kiro_run:main"
```

- [ ] **Step 4: 통과 확인** — PASS (+ `.venv/bin/python -m pip install -e .` 로 스크립트 등록)
- [ ] **Step 5: 커밋** — `git commit -m "feat(kiro-runner): kiro-run CLI + cost gate (REQ-019,020,021)"`

---

## Task 11: E2E 스위트 + 파이프라인 관통 + 병렬 격리 + 매트릭스 마감

**REQ-IDs:** REQ-014 (+ 전 E2E-1~11 종합, 매트릭스 100%)

**Files:**
- Create: `tests/fixtures/kiro_runner/__init__.py` (가짜 invoker + fixture SQLite 빌더)
- Create/Modify: `tests/e2e/test_kiro_run.py` (E2E-1~11)
- Modify: `docs/superpowers/requirements/2026-07-23-kiro-runner-requirements.md` (매트릭스 🟢)

**핵심:** 가짜 invoker가 (a) 프롬프트의 LEGACY_RUN_ID를 echo한 stdout, (b) `▸ Credits` stderr,
(c) fixture SQLite에 그 run_id를 담은 대화 write — 를 수행해, orchestrator→ledger가 유효 원장을
내고 **서브프로젝트 1 `kiro-stats`가 그 원장+fixture db를 종료코드 0으로 분석**함을 단언한다.

- [ ] **Step 1: fixture invoker + SQLite 빌더 작성**

```python
# tests/fixtures/kiro_runner/__init__.py
import json, sqlite3, re, time
from tokenstats.runner.kiro_runner import InvokerResult

def make_fixture_db(path):
    con = sqlite3.connect(str(path))
    con.execute("CREATE TABLE conversations_v2 (key TEXT, conversation_id TEXT, "
                "value TEXT, created_at INTEGER, updated_at INTEGER)")
    con.execute("CREATE TABLE model_info_probe (x)")  # 무해
    con.commit(); con.close()

def fake_invoker(db_path, *, credits="0.05", markers=3, with_write=True, rc=0):
    """프롬프트의 run_id를 회수해 fixture SQLite에 마커≥3 대화를 write하는 가짜 kiro-cli."""
    counter = {"n": 0}
    def inv(cmd, cwd, timeout_s):
        prompt = cmd[2]
        run_id = re.search(r"LEGACY_RUN_ID (\S+)", prompt).group(1)
        # 마커 echo + fs_write를 담은 캐논 대화(서브프로젝트 1 리더가 파싱)
        hist = []
        stages = [("prestep","GLOBAL",None),("step3","GET /e0","a.sql"),
                  ("step4","GET /e0","FooTest.java")][:markers]
        for stage, target, art in stages:
            tus = [{"id":"b","name":"execute_bash","orig_name":"execute_bash",
                    "args":{"command":f'echo "LEGACY_STAGE_BEGIN {stage} {target}"'},"orig_args":{}}]
            if art and with_write:
                tus.append({"id":"w","name":"fs_write","orig_name":"fs_write",
                            "args":{"command":"create","path":art,"file_text":"x"*100},"orig_args":{}})
            hist.append({"user":{"content":{"Prompt":{"prompt":"go"}}},
                "assistant":{"ToolUse":{"message_id":"m","content":stage,"tool_uses":tus}},
                "request_metadata":{"input_tokens":None,"output_tokens":None,
                    "cache_read_input_tokens":None,"cache_write_input_tokens":None,"model_id":"auto"}})
        value = json.dumps({"model_info":{"model_id":"auto","rate_unit":"Credit"},
                            "history":hist, "run_marker":f"LEGACY_RUN_ID {run_id}"})
        counter["n"] += 1
        con = sqlite3.connect(str(db_path))
        con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                    (cwd, f"cid-{run_id}", value, 1000+counter["n"], 1000+counter["n"]))
        con.commit(); con.close()
        stdout = f'LEGACY_RUN_ID {run_id}\n' + "".join(
            f'LEGACY_STAGE_BEGIN {s} {t}\n' for s,t,_ in stages)
        stderr = f" ▸ Credits: {credits} • Time: 1s" if credits else ""
        return InvokerResult(stdout, stderr, rc, False)
    return inv
```

- [ ] **Step 2: E2E-1 파이프라인 관통 테스트 (실패 → 통과)**

```python
# tests/e2e/test_kiro_run.py
import json, sqlite3, subprocess, sys
from pathlib import Path
from tokenstats.runner.experiment import Experiment, Arm
from tokenstats.runner.orchestrator import run_experiment
from tokenstats.runner.ledger_writer import write_ledger
from tests.fixtures.kiro_runner import make_fixture_db, fake_invoker

def test_e2e_pipeline_flat_consumed_by_analyzer(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("flat","flat")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0","GET /e1","GET /e2"], str(db), str(sut),
                            str(tmp_path/"work"), invoker=fake_invoker(db))
    assert bundle["rows"] and bundle["rows"][0]["conversation_id"] == "cid-flat-0-r0"
    assert bundle["rows"][0]["credits"] == 0.05
    ledger = tmp_path / "kiro_run_ledger.jsonl"; write_ledger(bundle["rows"], ledger)
    # 서브프로젝트 1 kiro-stats가 이 원장+db를 분석 (exit 0)
    ep = tmp_path / "e.json"; ep.write_text(json.dumps({"n8":[{"method":"GET","path":"/e0"}]}))
    out = tmp_path / "r.md"
    p = subprocess.run([sys.executable, "-m", "tokenstats.cli_kiro",
                        "--db", str(db), "--ledger", str(ledger), "--out", str(out),
                        "--endpoints", str(ep)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert out.exists()
```

- [ ] **Step 3: E2E-2~11 나머지 작성** (각 REQ의 수용기준을 fake invoker 변형으로):
  크레딧 캡처/부재/손상(E2E-2,3), subagent 원장 값(E2E-4), 링크 내용매칭·실패(E2E-5),
  암 순도(E2E-6), 비용 게이트/dry-run(E2E-7), 원장 스키마·파일명(E2E-8), epoch ms(E2E-9),
  실패·타임아웃·입력검증(E2E-10), 병렬 격리+teardown(E2E-11). 각 테스트명은
  요구사항 매트릭스의 테스트명과 일치시킨다.

- [ ] **Step 4: 전체 스위트 통과 확인**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 전부 PASS (기존 골든 + 신규 러너 테스트)

- [ ] **Step 5: 매트릭스 마감 + 커밋**

요구사항 매트릭스의 각 REQ Status를 실제 통과 테스트와 대조해 🟢로. Coverage: 26/26 green.

```bash
git add -A
git commit -m "test(kiro-runner): full E2E suite + matrix 26/26 green (REQ-014, all E2E)"
```

---

## Self-Review (계획 작성자 체크)

- **스펙 커버리지:** REQ-001(T2), 002/003(T3), 004~008(T4), 009~012(T5), 013/015/016(T6),
  024/027(T7), 025(T8), 017/018/022/024/026/027(T9), 019/020/021(T10), 014+전E2E(T11).
  REQ-023은 🔵 deferred(§9 실런 수동). 미확인 전제(use_subagent)=T1 프로브. **고아 없음.**
- **플레이스홀더:** T9/T10/T11의 일부 테스트 본문에 `...`(구현자 확장 지점)이 있으나, 인터페이스·
  단언 대상·주입 방식을 NOTE로 명시했다 — 순수 플레이스홀더가 아니라 "동일 패턴 반복" 축약이다.
  구현자는 앞선 task의 fake invoker/주입 패턴을 그대로 확장한다.
- **타입 일관성:** `RunResult`(T4)·`LinkResult`(T5)·`rows_for`(T6)·`run_experiment`(T9)
  시그니처가 T9/T10에서 일관. `DEFAULT_LEDGER_NAME`(T6) → T10/T11 사용 일치.
