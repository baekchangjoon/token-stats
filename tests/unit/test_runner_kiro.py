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

def test_output_chars_multibyte_utf8(tmp_path):
    # 비ASCII(한글) 산출물은 codepoint 수가 아니라 UTF-8 바이트 수로 집계돼야 한다(REQ-008).
    db = tmp_path / "d.sqlite3"; con = sqlite3.connect(str(db))
    con.execute("CREATE TABLE conversations_v2 (key,conversation_id,value,created_at,updated_at)")
    text = "한글테스트"   # 5 codepoints, 완성형 한글 1글자=UTF-8 3바이트 → 15바이트
    hist = [{"user":{"content":{"Prompt":{"prompt":"go"}}},
        "assistant":{"ToolUse":{"message_id":"m","content":"c","tool_uses":[
            {"name":"fs_write","orig_name":"fs_write",
             "args":{"path":"a.sql","file_text":text},"orig_args":{}}]}},
        "request_metadata":{}}]
    con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                ("/c","cid",json.dumps({"history":hist}),1,1)); con.commit(); con.close()
    expected_bytes = len(text.encode("utf-8"))
    assert expected_bytes != len(text)          # 전제 확인: 바이트 수 ≠ 코드포인트 수
    assert output_chars_from_conversation(db, "cid") == expected_bytes
