"""ACP 세션 파일(kirocrew/kiro-cli) 합성 픽스처 빌더 (kcal REQ-001/002).

스키마 정본: design spec §배경 3 실측 스냅샷(새니타이즈 커밋본은
`tests/fixtures/acp_sessions/schema_snapshot.json`) — `<id>.jsonl`에
`{"version":"v1","kind":K,"data":{...}}`(kind ∈ Prompt/AssistantMessage/
ToolResults) 한 줄씩, `<id>.json`에 세션 메타(session_id/cwd/created_at/
updated_at/title/session_created_reason/session_state) 7필드.

이 빌더는 실기기 캡처를 흉내 낸 **결정적** 합성 데이터만 만든다 — 실제 세션
파일을 커밋하지 않는다(공개 저장소, handshake.json 선례와 동일 방침).
"""
import json
from pathlib import Path


def turn(prompt_text: str, tool_calls=()) -> dict:
    """한 턴(Prompt + 그에 딸린 AssistantMessage의 toolUse 호출들)을 표현하는
    중간 표현을 만든다. `write_session`이 이를 jsonl 3종 kind 라인으로
    펼쳐 쓴다 — Prompt 1줄 + (tool_calls가 있으면) AssistantMessage 1줄 +
    ToolResults 1줄.

    tool_calls 항목은 `{"name": str, "command"?: str, "path"?: str,
    "file_path"?: str}` — 주어진 키만 그대로 toolUse.data.input에 실린다
    (write/비-write 구분은 파서(acp_sessions.py)의 WRITE_TOOLS allow-list가
    한다 — 빌더는 두 형태 모두 있는 그대로 기록만 한다).
    """
    return {"prompt_text": prompt_text, "tool_calls": list(tool_calls)}


def _prompt_record(prompt_text: str) -> dict:
    return {
        "version": "v1",
        "kind": "Prompt",
        "data": {"content": [{"kind": "text", "data": prompt_text}]},
    }


def _assistant_record(tool_calls: list) -> dict:
    content = []
    for tc in tool_calls:
        input_ = {}
        if "command" in tc:
            input_["command"] = tc["command"]
        if "path" in tc:
            input_["path"] = tc["path"]
        if "file_path" in tc:
            input_["file_path"] = tc["file_path"]
        content.append({"kind": "toolUse", "data": {"name": tc["name"], "input": input_}})
    return {"version": "v1", "kind": "AssistantMessage", "data": {"content": content}}


def _tool_results_record(tool_calls: list) -> dict:
    content = [{"kind": "text", "data": f"result for {tc['name']}"} for tc in tool_calls]
    return {"version": "v1", "kind": "ToolResults", "data": {"content": content}}


def write_session(dir: Path, session_id: str, turns: list, *, created_at, updated_at,
                  reason: str = "subagent", broken_lines: int = 0, unknown_kinds: int = 0,
                  break_meta: bool = False) -> None:
    """`<dir>/<session_id>.jsonl` + `<session_id>.json`을 design §배경 3 스냅샷
    스키마 그대로 기록한다.

    `broken_lines`개의 비-JSON(또는 비-dict) 잡음 줄, `unknown_kinds`개의 미지
    kind 줄을 jsonl 끝에 덧붙인다(파서의 카운터 계약 검증용). `break_meta=True`면
    `<id>.json`을 파싱 불가한 내용으로 기록한다(list_sessions/load_session의
    메타 파손 방어 경로 검증용) — 이 경우 created_at/updated_at 인자는 jsonl
    파일명 결정에만 쓰이고 메타 내용에는 반영되지 않는다.
    """
    dir = Path(dir)
    dir.mkdir(parents=True, exist_ok=True)

    lines = []
    for t in turns:
        lines.append(json.dumps(_prompt_record(t["prompt_text"])))
        if t["tool_calls"]:
            lines.append(json.dumps(_assistant_record(t["tool_calls"])))
            lines.append(json.dumps(_tool_results_record(t["tool_calls"])))
    for i in range(broken_lines):
        lines.append(f"not-valid-json-{i}")
    for i in range(unknown_kinds):
        lines.append(json.dumps({"version": "v1", "kind": f"FutureKind{i}", "data": {}}))

    (dir / f"{session_id}.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""),
                                             encoding="utf-8")

    if break_meta:
        (dir / f"{session_id}.json").write_text("{not valid json", encoding="utf-8")
        return

    meta = {
        "session_id": session_id,
        "cwd": "/redacted",
        "created_at": created_at.isoformat().replace("+00:00", "Z"),
        "updated_at": updated_at.isoformat().replace("+00:00", "Z"),
        "title": f"세션 {session_id}",
        "session_created_reason": reason,
        "session_state": "completed",
    }
    (dir / f"{session_id}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
