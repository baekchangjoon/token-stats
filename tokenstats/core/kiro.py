"""Kiro CLI(구 Amazon Q Developer CLI) SQLite 대화 → 캐논 시퀀스 어댑터.

Kiro는 Claude Code의 JSONL 대신 SQLite에 대화를 저장한다:
  ~/Library/Application Support/kiro-cli/data.sqlite3
  테이블 conversations_v2: (key=프로젝트경로, conversation_id, value=JSON) 1행/대화.

value JSON 구조 (실제 DB + 오픈소스 aws/amazon-q-developer-cli로 검증):
  history[] = {user, assistant, request_metadata}
    user.content   = {Prompt:{prompt}} | {ToolUseResults:{tool_use_results:[...]}}
    assistant      = {Response:{message_id,content}}
                   | {ToolUse:{message_id,content,tool_uses:[{name,args,...}]}}
    request_metadata = {input_tokens|uncached_input_tokens, output_tokens,
                        cache_read_input_tokens, cache_write_input_tokens, model_id,
                        context_usage_percentage, response_size, ...}
  model_info = {model_id, rate_unit, rate_multiplier, context_window_tokens, ...}

이 모듈은 위를 core/transcript.load_sequence 와 **동일한 캐논 시퀀스**로 변환한다:
  {kind:"a", usage:{...Claude 필드명...}, model, blocks:[{type:"tool_use",name,input}|{type:"text",text}]}
  {kind:"r", text}
그러면 stage/parse.parse_sequence 등 하류가 형태만 보고 그대로 동작한다.

도구 이름 매핑 (Kiro → Claude 캐논, 하류 재사용 목적):
  execute_bash → "Bash"  (input.command)   ← 단계 마커(STAGE_BEGIN) echo 경로
  shell        → "Bash"  (ACP `kiro-cli acp` 세션의 셸 도구명 — kcal REQ-005)
  fs_write     → "Write" (input.file_path, input.content)  ← 산출물 경로 귀속
  use_subagent → "Task"  (서브에이전트 암)
  그 외(fs_read/grep/glob/web_*/use_aws/code) → 이름 보존
"""
import json
import sqlite3
from pathlib import Path

# Kiro 네이티브 도구 → Claude 캐논 도구명. 하류 marker/parse/classify가 캐논명에 의존.
# `shell`은 conversations_v2엔 등장하지 않고 ACP 세션 파일(tokenstats/kiro/
# calibration.py의 tool_names 술어 캐논 매핑, kcal REQ-005)에서만 쓰인다 —
# 여기 확장해 두 소비처가 같은 정본을 공유한다.
_TOOL_MAP = {"execute_bash": "Bash", "shell": "Bash", "fs_write": "Write",
            "use_subagent": "Task"}


def default_db_path() -> Path:
    """이 머신의 Kiro CLI 기본 DB 경로 (macOS)."""
    return Path.home() / "Library/Application Support/kiro-cli/data.sqlite3"


def list_conversations(db_path) -> list[dict]:
    """대화 메타 목록 (프로젝트 key, conversation_id, 크기). 최신 갱신순."""
    con = sqlite3.connect(str(db_path))
    try:
        rows = con.execute(
            "SELECT key, conversation_id, length(value) FROM conversations_v2 "
            "ORDER BY updated_at DESC"
        ).fetchall()
    finally:
        con.close()
    return [{"project_key": k, "conversation_id": cid, "value_bytes": n}
            for k, cid, n in rows]


def load_conversation(db_path, conversation_id: str) -> dict | None:
    """conversation_id로 value JSON을 파싱해 반환. 없으면 None."""
    con = sqlite3.connect(str(db_path))
    try:
        row = con.execute(
            "SELECT value FROM conversations_v2 WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
    finally:
        con.close()
    return json.loads(row[0]) if row else None


def load_all_conversations(db_path) -> list[dict]:
    """모든 대화의 파싱된 value + 메타를 반환."""
    con = sqlite3.connect(str(db_path))
    try:
        rows = con.execute(
            "SELECT key, conversation_id, value FROM conversations_v2 "
            "ORDER BY updated_at DESC"
        ).fetchall()
    finally:
        con.close()
    out = []
    for k, cid, v in rows:
        conv = json.loads(v)
        conv["_project_key"] = k
        conv["_conversation_id"] = cid
        out.append(conv)
    return out


# ── 과금 모드 자동 인지 ──────────────────────────────────────────────────────
# Kiro는 두 방식으로 과금될 수 있다:
#   1) plan_credit  — Kiro 자체 구독 플랜. model_info.rate_unit == "Credit".
#                     크레딧은 턴별로 저장되지 않고 실시간(_kiro.dev/metadata)으로만 노출.
#   2) bedrock_token — 사용자 자신의 AWS Bedrock 경유. 토큰×Bedrock 단가로 과금.
#                      Bedrock은 Claude를 Anthropic 리스트가와 동일 단가로 청구하므로
#                      pricing.msg_cost 가 실제 달러를 준다.
# 판별 신호(로컬은 credit 모드만 존재 — bedrock 판별은 추론이며 그렇게 라벨한다):
def detect_billing(conv: dict) -> dict:
    """대화의 과금 모드를 model_info에서 추론.

    반환: {mode, model_id, rate_unit, rate_multiplier, inferred, cost_basis}
      mode         = 'plan_credit' | 'bedrock_token' | 'unknown'
      cost_basis   = 하류가 비용을 어떻게 해석해야 하는지 라벨
    """
    mi = conv.get("model_info") or {}
    model_id = mi.get("model_id") or ""
    rate_unit = mi.get("rate_unit")
    rate_mult = mi.get("rate_multiplier")

    if rate_unit == "Credit":
        return {"mode": "plan_credit", "model_id": model_id, "rate_unit": rate_unit,
                "rate_multiplier": rate_mult, "inferred": False,
                "cost_basis": "plan_credit"}
    # rate_unit이 Credit이 아니고 model_id가 구체 Bedrock/Anthropic 모델이면 Bedrock 추정.
    looks_bedrock = any(s in model_id.lower()
                        for s in ("anthropic", "claude", "bedrock", "us.", "eu."))
    if looks_bedrock:
        return {"mode": "bedrock_token", "model_id": model_id, "rate_unit": rate_unit,
                "rate_multiplier": rate_mult, "inferred": True,
                "cost_basis": "bedrock_token"}
    return {"mode": "unknown", "model_id": model_id, "rate_unit": rate_unit,
            "rate_multiplier": rate_mult, "inferred": True, "cost_basis": "unknown"}


# ── request_metadata 토큰 → Claude usage 필드명 ─────────────────────────────
def _usage_from_metadata(rm: dict) -> dict:
    """Kiro request_metadata의 토큰 필드를 Claude usage dict로 매핑.

    Kiro는 두 스키마가 관측된다(버전차): input_tokens 또는 uncached_input_tokens.
    cache_write_input_tokens == Claude의 cache_creation_input_tokens.
    값이 null/부재면 0 (msg_cost가 .get(...,0)로 흡수하지만 명시적으로 정규화).
    """
    def num(*keys):
        for k in keys:
            v = rm.get(k)
            if isinstance(v, (int, float)):
                return int(v)
        return 0
    return {
        "input_tokens": num("input_tokens", "uncached_input_tokens"),
        "output_tokens": num("output_tokens"),
        "cache_read_input_tokens": num("cache_read_input_tokens"),
        "cache_creation_input_tokens": num("cache_write_input_tokens",
                                           "cache_creation_input_tokens"),
    }


def usage_or_none(rm: dict) -> dict | None:
    """토큰 필드가 전부 부재/None이면 None(미측정), 아니면 usage dict.

    plan_credit 모드는 토큰을 저장하지 않아 전부 null이다(실측). 이를 0으로 뭉개면
    단계별 $0.00이 '측정된 USD'처럼 보이는 거짓 0이 된다(정직 게이트의 근간).
    """
    keys = ("input_tokens", "uncached_input_tokens", "output_tokens",
            "cache_read_input_tokens", "cache_write_input_tokens")
    if all(rm.get(k) is None for k in keys):
        return None
    return _usage_from_metadata(rm)


def _blocks_from_assistant(assistant: dict) -> list[dict]:
    """assistant(Response|ToolUse) → 캐논 blocks."""
    blocks: list[dict] = []
    if not isinstance(assistant, dict):
        return blocks
    variant, payload = next(iter(assistant.items()), (None, {}))
    text = payload.get("content")
    if isinstance(text, str) and text:
        blocks.append({"type": "text", "text": text})
    if variant == "ToolUse":
        for tu in payload.get("tool_uses") or []:
            name = tu.get("name") or tu.get("orig_name") or ""
            canon = _TOOL_MAP.get(name, name)
            args = tu.get("args") or tu.get("orig_args") or {}
            blocks.append({"type": "tool_use", "name": canon,
                           "input": _map_tool_args(canon, args),
                           "kiro_tool": name})
    return blocks


def _map_tool_args(canon_name: str, args: dict) -> dict:
    """Kiro 도구 args → Claude 도구 input 키.

    execute_bash → Bash:  {command}
    fs_write     → Write: {file_path, content}  (Kiro: path/file_text/new_str 변형)
    그 외: args 원형 유지.
    """
    if not isinstance(args, dict):
        return {"raw": args}
    if canon_name == "Bash":
        return {"command": args.get("command", "")}
    if canon_name == "Write":
        return {"file_path": args.get("path") or args.get("file_path", ""),
                "content": (args.get("file_text") or args.get("content")
                            or args.get("new_str") or "")}
    return dict(args)


def _text_from_tool_results(tool_use_results: list) -> str:
    """ToolUseResults[].content 의 Text/Json 블록을 하나의 문자열로.

    단계 마커(STAGE_BEGIN) echo가 execute_bash 결과 stdout(Text)에 실린다 → 마커 회수 경로.
    """
    parts: list[str] = []
    for r in tool_use_results or []:
        for blk in r.get("content") or []:
            if not isinstance(blk, dict):
                continue
            if "Text" in blk:
                parts.append(str(blk["Text"]))
            elif "Json" in blk:
                parts.append(json.dumps(blk["Json"], ensure_ascii=False))
    return "\n".join(parts)


def to_sequence(conv: dict) -> list[dict]:
    """Kiro 대화 → core/transcript.load_sequence 와 동일한 캐논 시퀀스.

    Kiro history[i] = {user, assistant, request_metadata} 에서:
      - user.content 가 ToolUseResults 면, 그것은 **직전** assistant 도구들의 결과이므로
        현재 entry의 assistant보다 **먼저** {kind:"r"} 로 방출한다.
        (Claude Code 의 assistant→tool_result→assistant 인터리빙을 복원)
      - assistant 는 {kind:"a"} 로 방출. usage는 그 entry의 request_metadata에서.
    """
    seq: list[dict] = []
    model_id = (conv.get("model_info") or {}).get("model_id") or ""
    for h in conv.get("history") or []:
        user = h.get("user") or {}
        ucontent = user.get("content") or {}
        if isinstance(ucontent, dict) and "ToolUseResults" in ucontent:
            trs = ucontent["ToolUseResults"].get("tool_use_results") or []
            text = _text_from_tool_results(trs)
            if text:
                seq.append({"kind": "r", "text": text})
        rm = h.get("request_metadata") or {}
        seq.append({
            "kind": "a",
            "usage": _usage_from_metadata(rm),
            "model": rm.get("model_id") or model_id,
            "blocks": _blocks_from_assistant(h.get("assistant") or {}),
        })
    return seq
