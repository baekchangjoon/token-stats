"""트랜스크립트 jsonl 로딩.

트랜스크립트는 한 assistant 메시지의 content 블록이 여러 줄에 흩어져 나온다.
message.id 단위로 병합해야 usage 이중계상을 피할 수 있다.

소비처가 셋이고 요구가 달라 include_tool_results로 흡수한다:
  - stage 파서: assistant + tool_result 순서대로 (루프 echo 마커 회수)
  - token 뷰 A/B: assistant만
"""
import json
from collections.abc import Iterator
from pathlib import Path


def load_sequence(path: Path, include_tool_results: bool) -> list[dict] | None:
    """message.id로 병합한 엔트리 시퀀스. 파일이 없으면 None."""
    path = Path(path)
    if not path.exists():
        return None
    seq: list[dict] = []
    seen: dict[str, dict] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        rec_type, message = rec.get("type"), rec.get("message") or {}
        if rec_type == "assistant":
            mid = message.get("id") or rec.get("uuid")
            content = message.get("content")
            if mid in seen:
                if isinstance(content, list):
                    seen[mid]["blocks"].extend(content)
                continue
            entry = {"kind": "a",
                     "usage": message.get("usage") or {},
                     "model": message.get("model") or "",
                     "blocks": list(content) if isinstance(content, list) else []}
            seen[mid] = entry
            seq.append(entry)
        elif include_tool_results and rec_type == "user" and isinstance(message.get("content"), list):
            outs = [json.dumps(b.get("content"), ensure_ascii=False)
                    for b in message["content"] if b.get("type") == "tool_result"]
            if outs:
                seq.append({"kind": "r", "text": "\n".join(outs)})
    return seq


def iter_transcripts(run_dir: Path) -> Iterator[Path]:
    """run 디렉터리의 메인 + 서브에이전트 트랜스크립트."""
    run_dir = Path(run_dir)
    main = run_dir / "transcript.jsonl"
    if main.exists():
        yield main
    subagents = run_dir / "transcript" / "subagents"
    if subagents.is_dir():
        yield from subagents.glob("agent-*.jsonl")
