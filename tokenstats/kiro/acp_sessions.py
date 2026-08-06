"""ACP 세션 파일(kirocrew가 구동하는 `kiro-cli acp` 서브프로세스) 어댑터
(kcal REQ-001/002).

`~/.kiro/sessions/cli/<id>.jsonl`(+`<id>.json` 메타)을 파싱해 턴 단위
`AcpSession`으로 변환한다. 스키마 정본은
`docs/superpowers/specs/2026-08-06-kiro-calibration-design.md` §배경 3 —
`<id>.jsonl`은 한 줄에 `{"version":"v1","kind":K,"data":{...}}`
(`kind ∈ {Prompt, AssistantMessage, ToolResults}`). Prompt 라인이 턴을 열고,
후속 AssistantMessage의 toolUse들이 그 턴에 귀속된다. usage/credit/metering
문자열은 이 파일에 등장하지 않는다 — 크레딧은 kirocrew 원장에서 조인한다
(`tokenstats/kiro/calibration.py`, kcal REQ-003 이후).

파싱은 stdlib-only, kiro-cli 패키지 의존 없음. 깨진 줄·미지 kind는 카운터로
스킵(무크래시) — 명시적으로 지정된 세션 파일 자체(jsonl 또는 meta)가
없거나 메타가 파손된 경우에만 `AcpSessionError`를 던진다(exit 2로의 변환은
cli 계층 책임).
"""
import dataclasses
import json
from datetime import datetime, timezone
from pathlib import Path

# write 계열 도구 allow-list — tokenstats/core/kiro.py의 _TOOL_MAP 선례(fs_write
# 하나만 확인됨; 추가 이름이 실측되면 이 상수를 확장한다).
WRITE_TOOLS = frozenset({"fs_write"})

# 서브에이전트 판정 기준(kcal REQ-008) — 정확 일치.
SUBAGENT_TOOL = "use_subagent"

_KNOWN_KINDS = frozenset({"Prompt", "AssistantMessage", "ToolResults"})


class AcpSessionError(Exception):
    """명시 세션 파일 부재 또는 메타 파손 — cli 계층이 exit 2 + 사유로 변환한다."""


@dataclasses.dataclass
class AcpToolCall:
    name: str
    command: str = ""      # input.command, 없으면 ""
    path: str = ""         # WRITE_TOOLS만: input.path → input.file_path, 그 외 ""


@dataclasses.dataclass
class AcpTurn:
    index: int                                 # 1기준
    prompt_text: str
    tool_calls: list = dataclasses.field(default_factory=list)   # list[AcpToolCall]
    n_tool_uses: int = 0


@dataclasses.dataclass
class AcpSession:
    session_id: str
    created_at: datetime                       # UTC aware
    updated_at: datetime                       # UTC aware
    turns: list = dataclasses.field(default_factory=list)        # list[AcpTurn]
    n_skipped_lines: int = 0                    # 비JSON·비dict 줄
    n_unknown_kind: int = 0                     # 미지 kind 라인


@dataclasses.dataclass
class SessionMeta:
    session_id: str
    created_at: datetime                        # UTC aware
    updated_at: datetime                        # UTC aware
    title: str
    session_created_reason: str


_META_REQUIRED_FIELDS = ("session_id", "created_at", "updated_at", "title",
                         "session_created_reason")


def _parse_dt(value: str) -> datetime:
    """ISO8601(Z 또는 오프셋, naive 포함)을 UTC aware datetime으로 정규화한다."""
    d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def _tool_call_from_tooluse(data: dict) -> AcpToolCall:
    name = data.get("name", "")
    input_ = data.get("input") or {}
    command = input_.get("command", "") or ""
    path = ""
    if name in WRITE_TOOLS:
        path = input_.get("path") or input_.get("file_path") or ""
    return AcpToolCall(name=name, command=command, path=path)


def _prompt_text(data: dict) -> str:
    content = data.get("content") or []
    parts = [item.get("data", "") for item in content
             if isinstance(item, dict) and item.get("kind") == "text"]
    return "".join(parts)


def _load_meta(meta_path: Path) -> dict:
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise AcpSessionError(f"세션 메타 파손: {meta_path} ({e})") from e
    if not isinstance(raw, dict):
        raise AcpSessionError(f"세션 메타 파손(dict 아님): {meta_path}")
    missing = [f for f in _META_REQUIRED_FIELDS if f not in raw]
    if missing:
        raise AcpSessionError(f"세션 메타 필수 필드 누락({missing}): {meta_path}")
    return raw


def load_session(sessions_dir: Path, session_id: str) -> AcpSession:
    """`<sessions_dir>/<session_id>.jsonl` + `<session_id>.json`을 파싱한다.

    jsonl·meta 중 하나라도 파일이 없거나 meta가 파손됐으면 `AcpSessionError`.
    jsonl 내부의 깨진 줄·미지 kind는 카운터(`n_skipped_lines`/`n_unknown_kind`)로
    스킵한다(무크래시). Prompt 0건이면 `turns == []`.
    """
    sessions_dir = Path(sessions_dir)
    jsonl_path = sessions_dir / f"{session_id}.jsonl"
    meta_path = sessions_dir / f"{session_id}.json"

    if not jsonl_path.is_file():
        raise AcpSessionError(f"세션 파일 없음: {jsonl_path}")
    if not meta_path.is_file():
        raise AcpSessionError(f"세션 메타 없음: {meta_path}")

    meta = _load_meta(meta_path)
    try:
        created_at = _parse_dt(meta["created_at"])
        updated_at = _parse_dt(meta["updated_at"])
    except ValueError as e:
        raise AcpSessionError(f"세션 메타 날짜값 파싱 실패: {meta_path} ({e})") from e

    turns: list = []
    n_skipped_lines = 0
    n_unknown_kind = 0
    current_turn = None

    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            rec = json.loads(s)
        except json.JSONDecodeError:
            n_skipped_lines += 1
            continue
        if not isinstance(rec, dict):
            n_skipped_lines += 1
            continue

        kind = rec.get("kind")
        data = rec.get("data") or {}

        if kind == "Prompt":
            current_turn = AcpTurn(index=len(turns) + 1, prompt_text=_prompt_text(data))
            turns.append(current_turn)
        elif kind == "AssistantMessage":
            if current_turn is None:
                continue  # toolUse가 Prompt보다 먼저 오는 손상 라인 — 조용히 무시
            for item in (data.get("content") or []):
                if isinstance(item, dict) and item.get("kind") == "toolUse":
                    tc = _tool_call_from_tooluse(item.get("data") or {})
                    current_turn.tool_calls.append(tc)
                    current_turn.n_tool_uses += 1
        elif kind == "ToolResults":
            pass  # REQ-001 계약에서 소비하지 않음 — 알려진 kind로만 인정
        elif kind not in _KNOWN_KINDS:
            # 미지 kind(또는 kind 필드 자체 부재)도 동일하게 카운트
            n_unknown_kind += 1

    return AcpSession(
        session_id=session_id,
        created_at=created_at,
        updated_at=updated_at,
        turns=turns,
        n_skipped_lines=n_skipped_lines,
        n_unknown_kind=n_unknown_kind,
    )


def list_sessions(sessions_dir: Path) -> tuple:
    """`(metas: [SessionMeta], n_skipped_meta: int)`.

    `<id>.json` 전부를 훑어 파싱 실패·필수 필드 누락 메타는 스킵하고
    `n_skipped_meta`로 카운트한다.
    """
    sessions_dir = Path(sessions_dir)
    metas = []
    n_skipped_meta = 0
    for meta_path in sorted(sessions_dir.glob("*.json")):
        try:
            raw = _load_meta(meta_path)
            created_at = _parse_dt(raw["created_at"])
            updated_at = _parse_dt(raw["updated_at"])
        except (AcpSessionError, ValueError):
            n_skipped_meta += 1
            continue
        metas.append(SessionMeta(
            session_id=raw["session_id"],
            created_at=created_at,
            updated_at=updated_at,
            title=raw.get("title", ""),
            session_created_reason=raw.get("session_created_reason", ""),
        ))
    return metas, n_skipped_meta
