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
