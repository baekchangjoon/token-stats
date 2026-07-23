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

def test_default_ledger_filename():
    # 기존 token-stats run_ledger.jsonl(필드 unit/cost_usd/n)과 스키마가 달라 구분해야 한다(REQ-016).
    assert DEFAULT_LEDGER_NAME == "kiro_run_ledger.jsonl"

def test_write_ledger_overwrites(tmp_path):
    out = tmp_path / DEFAULT_LEDGER_NAME
    write_ledger([{"a": 1}], out); write_ledger([{"b": 2}], out)
    lines = out.read_text().strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0]) == {"b": 2}
