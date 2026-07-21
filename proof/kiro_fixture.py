"""스키마 충실 합성 Kiro SQLite fixture 빌더.

로컬 실제 DB에는 실험 run(마커+채워진 토큰)이 없으므로, 실제 Kiro 스키마
(conversations_v2, history[], {Prompt|ToolUseResults}, {Response|ToolUse},
request_metadata MetadataUsage/TokenUsage, model_info)를 **그대로 모사**한
합성 데이터로 전체 파이프라인 E2E를 증명한다.

형태는 지어낸 것이 아니라:
  - 실제 로컬 data.sqlite3 (conversations_v2, history, model_info, request_metadata)
  - 오픈소스 aws/amazon-q-developer-cli (message.rs 의 enum/struct, _token_usage.rs,
    agent_loop/types.rs 의 MetadataUsage)
로 검증한 것을 재현한다.

두 암(arm)을 만든다:
  - flat            → plan_credit  모드 (model_info.rate_unit="Credit", model_id="auto")
                      request_metadata: uncached_input_tokens/cache_write_input_tokens (구 스키마)
  - subagent_batched→ bedrock_token 모드 (model_id="anthropic.claude-sonnet-4-...", Credit 아님)
                      request_metadata: input_tokens/cache_write_input_tokens (신 스키마)
"""
import json
import sqlite3
import uuid
from pathlib import Path


def _tool_use(tool_id, kiro_name, args):
    return {"id": tool_id, "name": kiro_name, "orig_name": kiro_name,
            "args": args, "orig_args": args}


def _assistant_tooluse(mid, text, tool_uses):
    return {"ToolUse": {"message_id": mid, "content": text, "tool_uses": tool_uses}}


def _assistant_response(mid, text):
    return {"Response": {"message_id": mid, "content": text}}


def _user_prompt(prompt):
    return {"content": {"Prompt": {"prompt": prompt}}, "additional_context": "",
            "images": None}


def _user_toolresults(results):
    """results: list of (tool_use_id, stdout_text)."""
    trs = [{"tool_use_id": tid,
            "content": [{"Text": text}],
            "status": "Success"} for tid, text in results]
    return {"content": {"ToolUseResults": {"tool_use_results": trs}},
            "additional_context": "", "images": None}


def _rm(mode, model_id, inp, out, cache_read, cache_write):
    """request_metadata. mode에 따라 토큰 필드명을 실제 관측 스키마대로 다르게."""
    base = {"request_id": uuid.uuid4().hex, "message_id": uuid.uuid4().hex,
            "model_id": model_id, "output_tokens": out,
            "cache_read_input_tokens": cache_read,
            "cache_write_input_tokens": cache_write}
    if mode == "plan_credit":       # 구 스키마: uncached_input_tokens
        base["uncached_input_tokens"] = inp
    else:                            # 신 스키마: input_tokens
        base["input_tokens"] = inp
    base["total_tokens"] = inp + out + cache_read + cache_write
    return base


def _model_info(mode, model_id):
    if mode == "plan_credit":
        return {"model_name": "auto", "model_id": model_id,
                "context_window_tokens": 1000000, "rate_multiplier": 1.0,
                "rate_unit": "Credit"}
    # bedrock: 구체 모델, Credit 단위 아님 (USD/token)
    return {"model_name": model_id, "model_id": model_id,
            "context_window_tokens": 200000, "rate_multiplier": 1.0,
            "rate_unit": "USD"}


def _build_arm_conversation(mode, model_id):
    """한 파이프라인 run을 Kiro history[] 로. ≥3 LEGACY 마커 + fs_write 산출물."""
    # (stage, target, bash로 echo할 마커, 이 턴의 fs_write 산출물 [(path, content_len)])
    #  토큰은 저작 단계(step3/step4)에 크게 실어 실측 프로파일 모사.
    plan = [
        ("prestep", "GLOBAL",     [], (2000, 300, 0, 15000)),
        ("step3",   "GET /users", [("sql/users.sql", 800)], (3000, 1200, 500, 40000)),
        ("step4",   "GET /users", [("src/test/UsersTest.java", 4200)], (3500, 5000, 800, 60000)),
        ("step5",   "GLOBAL",     [], (1500, 400, 200, 30000)),
    ]
    history = []
    pending_results = []   # 직전 assistant 도구들의 결과 → 다음 user 턴에 실린다
    first = True
    for stage, target, writes, (inp, out, cr, cw) in plan:
        # user 턴: 첫 턴은 Prompt, 이후는 직전 도구 결과(ToolUseResults)
        if first:
            user = _user_prompt("legacy-repo 파이프라인을 실행하라.")
            first = False
        else:
            user = _user_toolresults(pending_results)
        pending_results = []

        # assistant 턴: execute_bash로 마커 echo + (있으면) fs_write 산출물
        mid = uuid.uuid4().hex
        tool_uses = []
        marker_cmd = f'echo "LEGACY_STAGE_BEGIN {stage} {target}"'
        bash_id = uuid.uuid4().hex
        tool_uses.append(_tool_use(bash_id, "execute_bash", {"command": marker_cmd}))
        # 마커는 실행 결과(stdout)로도 echo된다 → 다음 user 턴 결과에 실림
        pending_results.append((bash_id, f"LEGACY_STAGE_BEGIN {stage} {target}"))
        for path, clen in writes:
            wid = uuid.uuid4().hex
            tool_uses.append(_tool_use(wid, "fs_write",
                                       {"command": "create", "path": path,
                                        "file_text": "x" * clen}))
            pending_results.append((wid, f"Created {path}"))
        assistant = _assistant_tooluse(mid, f"{stage} 실행", tool_uses)
        rm = _rm(mode, model_id, inp, out, cr, cw)
        history.append({"user": user, "assistant": assistant, "request_metadata": rm})

    # 마지막: 남은 도구 결과 + 종료 응답
    history.append({
        "user": _user_toolresults(pending_results),
        "assistant": _assistant_response(uuid.uuid4().hex, "파이프라인 완료."),
        "request_metadata": _rm(mode, model_id, 800, 200, 100, 20000),
    })
    return {
        "conversation_id": uuid.uuid4().hex,
        "history": history,
        "model_info": _model_info(mode, model_id),
        "transcript": [], "tools": {"native___": []},
    }


ARMS = [
    ("flat", "plan_credit", "auto"),
    ("subagent_batched", "bedrock_token", "anthropic.claude-sonnet-4-20250514"),
]


def build(db_path: Path, reps: int = 2) -> dict:
    """fixture DB 생성. 반환: {arm: [conversation_id,...]}."""
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(str(db_path))
    con.execute(
        "CREATE TABLE conversations_v2 (key TEXT NOT NULL, conversation_id TEXT NOT NULL,"
        " value TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,"
        " PRIMARY KEY (key, conversation_id))")
    made: dict = {}
    ts = 1780000000000
    for arm, mode, model_id in ARMS:
        made[arm] = []
        for rep in range(1, reps + 1):
            conv = _build_arm_conversation(mode, model_id)
            cid = conv["conversation_id"]
            key = f"/proj/{arm}/rep{rep}"
            con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                        (key, cid, json.dumps(conv, ensure_ascii=False), ts, ts))
            made[arm].append(cid)
            ts += 1000
    con.commit()
    con.close()
    return made


if __name__ == "__main__":
    import tempfile
    p = Path(tempfile.gettempdir()) / "kiro_fixture.sqlite3"
    made = build(p)
    print(f"fixture: {p}")
    for arm, cids in made.items():
        print(f"  {arm}: {len(cids)} convs")
