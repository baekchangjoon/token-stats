"""Kiro SQLite 어댑터 검증.

형태는 실제 로컬 DB + 오픈소스 aws/amazon-q-developer-cli로 확정한 것을 쓴다.
과금모드 자동 인지, 토큰 스키마 이중성 매핑, 도구 번역, 시퀀스 순서,
그리고 기존 파이프라인(parse_sequence)이 Kiro 유래 시퀀스에서 도는지를 고정한다.
"""
from tokenstats.core import kiro
from tokenstats.stage.parse import parse_sequence


# ── 과금모드 자동 인지 ──────────────────────────────────────────────────────
def test_detect_billing_plan_credit_not_inferred():
    conv = {"model_info": {"model_id": "auto", "rate_unit": "Credit", "rate_multiplier": 1.0}}
    b = kiro.detect_billing(conv)
    assert b["mode"] == "plan_credit"
    assert b["inferred"] is False          # rate_unit=Credit 은 확정 신호
    assert b["cost_basis"] == "plan_credit"


def test_detect_billing_bedrock_inferred():
    conv = {"model_info": {"model_id": "anthropic.claude-sonnet-4-20250514",
                           "rate_unit": "USD", "rate_multiplier": 1.0}}
    b = kiro.detect_billing(conv)
    assert b["mode"] == "bedrock_token"
    assert b["inferred"] is True           # Bedrock 판별은 추론임을 정직하게 라벨
    assert b["cost_basis"] == "bedrock_token"


def test_detect_billing_unknown():
    conv = {"model_info": {"model_id": "mystery-model", "rate_unit": "Foo"}}
    assert kiro.detect_billing(conv)["mode"] == "unknown"


# ── 토큰 스키마 이중성 → Claude usage 필드명 ────────────────────────────────
def test_usage_maps_old_schema_uncached():
    rm = {"uncached_input_tokens": 100, "output_tokens": 50,
          "cache_read_input_tokens": 30, "cache_write_input_tokens": 200}
    u = kiro._usage_from_metadata(rm)
    assert u == {"input_tokens": 100, "output_tokens": 50,
                 "cache_read_input_tokens": 30, "cache_creation_input_tokens": 200}


def test_usage_maps_new_schema_input_tokens():
    rm = {"input_tokens": 111, "output_tokens": 22,
          "cache_read_input_tokens": 3, "cache_write_input_tokens": 44}
    u = kiro._usage_from_metadata(rm)
    # cache_write → cache_creation 매핑이 핵심 (Anthropic 명명)
    assert u["input_tokens"] == 111 and u["cache_creation_input_tokens"] == 44


def test_usage_or_none_all_null_returns_none():
    """REQ-003: 토큰 필드가 전부 None이면 '미측정'(None) — 0으로 뭉개지 않는다."""
    rm = {"uncached_input_tokens": None, "output_tokens": None,
          "cache_read_input_tokens": None, "cache_write_input_tokens": None}
    assert kiro.usage_or_none(rm) is None


def test_usage_or_none_partial_returns_dict():
    rm = {"input_tokens": 100, "output_tokens": None,
          "cache_read_input_tokens": None, "cache_write_input_tokens": None}
    u = kiro.usage_or_none(rm)
    assert u is not None and u["input_tokens"] == 100


def test_usage_or_none_empty_returns_none():
    assert kiro.usage_or_none({}) is None


# ── 도구 번역: fs_write→Write, execute_bash→Bash ────────────────────────────
def _conv_one_turn(assistant, user_content=None):
    return {"model_info": {"model_id": "auto", "rate_unit": "Credit"},
            "history": [{"user": {"content": user_content or {"Prompt": {"prompt": "hi"}}},
                         "assistant": assistant,
                         "request_metadata": {"input_tokens": 10, "output_tokens": 5,
                                              "cache_read_input_tokens": 0,
                                              "cache_write_input_tokens": 0,
                                              "model_id": "auto"}}]}


def test_fs_write_becomes_canonical_write_block():
    a = {"ToolUse": {"message_id": "m", "content": "쓴다", "tool_uses": [
        {"id": "t1", "name": "fs_write", "orig_name": "fs_write",
         "args": {"command": "create", "path": "src/UserTest.java", "file_text": "abcde"},
         "orig_args": {}}]}}
    seq = kiro.to_sequence(_conv_one_turn(a))
    blk = [b for b in seq[0]["blocks"] if b["type"] == "tool_use"][0]
    assert blk["name"] == "Write"                    # 캐논명으로 번역
    assert blk["input"]["file_path"] == "src/UserTest.java"
    assert blk["input"]["content"] == "abcde"
    assert blk["kiro_tool"] == "fs_write"            # 원 이름 보존


def test_execute_bash_becomes_canonical_bash_block():
    a = {"ToolUse": {"message_id": "m", "content": "실행", "tool_uses": [
        {"id": "t1", "name": "execute_bash", "orig_name": "execute_bash",
         "args": {"command": "echo hi"}, "orig_args": {}}]}}
    seq = kiro.to_sequence(_conv_one_turn(a))
    blk = [b for b in seq[0]["blocks"] if b["type"] == "tool_use"][0]
    assert blk["name"] == "Bash" and blk["input"]["command"] == "echo hi"


def test_tooluseresults_emitted_before_assistant_as_r_kind():
    """ToolUseResults(직전 도구 결과)는 현재 assistant보다 먼저 {kind:r}로."""
    user = {"ToolUseResults": {"tool_use_results": [
        {"tool_use_id": "x", "content": [{"Text": "STDOUT LINE"}], "status": "Success"}]}}
    a = {"Response": {"message_id": "m", "content": "ok"}}
    seq = kiro.to_sequence(_conv_one_turn(a, user_content=user))
    assert seq[0]["kind"] == "r" and "STDOUT LINE" in seq[0]["text"]
    assert seq[1]["kind"] == "a"


# ── 기존 파이프라인이 Kiro 유래 시퀀스에서 도는가 (E2E 이음새) ──────────────
def _pipeline_conv(with_markers=True):
    """execute_bash 마커 echo + fs_write 산출물 3턴 대화."""
    hist = []
    stages = [("prestep", "GLOBAL", None), ("step3", "GET /users", "a.sql"),
              ("step4", "GET /users", "FooTest.java")]
    pending = []
    first = True
    for stage, target, artifact in stages:
        user = ({"Prompt": {"prompt": "go"}} if first
                else {"ToolUseResults": {"tool_use_results":
                      [{"tool_use_id": tid, "content": [{"Text": txt}], "status": "Success"}
                       for tid, txt in pending]}})
        first = False
        pending = []
        tus = [{"id": "b", "name": "execute_bash", "orig_name": "execute_bash",
                "args": {"command": f'echo "LEGACY_STAGE_BEGIN {stage} {target}"'
                         if with_markers else "echo hi"}, "orig_args": {}}]
        pending.append(("b", f"LEGACY_STAGE_BEGIN {stage} {target}" if with_markers else "hi"))
        if artifact:
            tus.append({"id": "w", "name": "fs_write", "orig_name": "fs_write",
                        "args": {"command": "create", "path": artifact, "file_text": "x" * 100},
                        "orig_args": {}})
            pending.append(("w", f"Created {artifact}"))
        hist.append({"user": {"content": user},
                     "assistant": {"ToolUse": {"message_id": "m", "content": stage,
                                               "tool_uses": tus}},
                     "request_metadata": {"input_tokens": 1000, "output_tokens": 500,
                                          "cache_read_input_tokens": 0,
                                          "cache_write_input_tokens": 5000,
                                          "model_id": "auto"}})
    return {"model_info": {"model_id": "auto", "rate_unit": "Credit"}, "history": hist}


def test_parse_sequence_runs_on_kiro_and_finds_stages_and_artifacts():
    seq = kiro.to_sequence(_pipeline_conv(with_markers=True))
    turns = parse_sequence(seq, ["GET /users"])
    assert turns is not None, "마커≥3이면 파이프라인이 통과해야"
    stages = {t[0] for t in turns}
    assert {"step3", "step4"} <= stages
    arts = [k for t in turns for (k, _, _) in t[4]]
    assert "SQL" in arts and "TestCode" in arts    # Classifier가 fs_write 경로를 분류


def test_parse_sequence_returns_none_without_markers():
    """마커 없는 Kiro 대화는 실험 run이 아니므로 필터(None) — 오탐 방지."""
    seq = kiro.to_sequence(_pipeline_conv(with_markers=False))
    assert parse_sequence(seq, ["GET /users"]) is None


# ── use_subagent 번역 + 리전 프로파일 과금인지 ──────────────────────────────
def test_use_subagent_becomes_task_block():
    """REQ-001: use_subagent → Task, 원 이름 보존."""
    a = {"ToolUse": {"message_id": "m", "content": "위임", "tool_uses": [
        {"id": "s", "name": "use_subagent", "orig_name": "use_subagent",
         "args": {"prompt": "do X"}, "orig_args": {}}]}}
    conv = {"model_info": {"model_id": "auto", "rate_unit": "Credit"},
            "history": [{"user": {"content": {"Prompt": {"prompt": "hi"}}},
                         "assistant": a,
                         "request_metadata": {"input_tokens": 1}}]}
    seq = kiro.to_sequence(conv)
    blk = [b for b in seq[0]["blocks"] if b["type"] == "tool_use"][0]
    assert blk["name"] == "Task" and blk["kiro_tool"] == "use_subagent"


def test_detect_billing_region_profile_is_bedrock():
    """REQ-004: us./eu. 리전 프로파일 model_id → bedrock (리전 서차지 대상)."""
    conv = {"model_info": {"model_id": "us.anthropic.claude-sonnet-4-20250514",
                           "rate_unit": "USD"}}
    b = kiro.detect_billing(conv)
    assert b["mode"] == "bedrock_token"
