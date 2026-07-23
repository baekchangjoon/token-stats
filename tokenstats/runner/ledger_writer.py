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
