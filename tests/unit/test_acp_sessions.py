"""ACP 세션 파일 어댑터 계약 테스트 (kcal REQ-001/002).

`tokenstats/kiro/acp_sessions.py`의 `load_session`/`list_sessions`가
design spec §배경 3 스냅샷 스키마를 정확히 파싱하는지 — 턴 경계·write/비-write
경로 우선순위·깨진 줄/미지 kind/파손 메타 방어(무크래시 + 카운터)를
`tests/fixtures/acp_sessions/build.py` 합성 픽스처로 검증한다.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.fixtures.acp_sessions import build as b
from tokenstats.kiro.acp_sessions import AcpSessionError, list_sessions, load_session

T0 = datetime(2026, 8, 6, 1, 0, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 8, 6, 1, 5, 0, tzinfo=timezone.utc)

_SNAPSHOT_PATH = Path(__file__).resolve().parent.parent / "fixtures/acp_sessions/schema_snapshot.json"


def test_kcal_req001_parse_contract(tmp_path):
    """3턴 + 깨진 줄 2 + 미지 kind 1 + write/비-write path 혼재."""
    b.write_session(tmp_path, "s1", [
        b.turn("GRB 지시", [{"name": "shell", "command": "echo hi"}]),
        b.turn("2턴", [{"name": "fs_write", "command": "", "path": "/w/a.md"},
                        {"name": "fs_read", "path": "/r/b.md"}]),
        b.turn("3턴", []),
    ], created_at=T0, updated_at=T1, broken_lines=2, unknown_kinds=1)
    s = load_session(tmp_path, "s1")
    assert len(s.turns) == 3 and s.turns[0].index == 1
    assert s.turns[1].tool_calls[0].path == "/w/a.md"      # write → 채움
    assert s.turns[1].tool_calls[1].path == ""             # 비-write → 빈 값
    assert s.n_skipped_lines == 2 and s.n_unknown_kind == 1
    assert s.created_at.tzinfo is not None                 # UTC aware


def test_kcal_req001_write_path_priority(tmp_path):
    """fs_write에 path/file_path 동시 존재 시 input.path 우선."""
    b.write_session(tmp_path, "s1", [
        b.turn("1턴", [{"name": "fs_write", "path": "/priority/path.md",
                        "file_path": "/fallback/path.md"}]),
    ], created_at=T0, updated_at=T1)
    s = load_session(tmp_path, "s1")
    assert s.turns[0].tool_calls[0].path == "/priority/path.md"


def test_kcal_req001_write_path_fallback_to_file_path(tmp_path):
    """fs_write에 file_path만 있으면 그 값을 쓴다 (우선순위 2위 확인)."""
    b.write_session(tmp_path, "s1", [
        b.turn("1턴", [{"name": "fs_write", "file_path": "/fallback/only.md"}]),
    ], created_at=T0, updated_at=T1)
    s = load_session(tmp_path, "s1")
    assert s.turns[0].tool_calls[0].path == "/fallback/only.md"


def test_kcal_req001_zero_prompt(tmp_path):
    """Prompt 0건 세션 — turns == [], 무크래시."""
    b.write_session(tmp_path, "s1", [], created_at=T0, updated_at=T1)
    s = load_session(tmp_path, "s1")
    assert s.turns == []
    assert s.n_skipped_lines == 0 and s.n_unknown_kind == 0


def test_kcal_req001_missing_session(tmp_path):
    """명시 세션 파일 부재 → AcpSessionError(무크래시가 아니라 명시적 예외)."""
    with pytest.raises(AcpSessionError):
        load_session(tmp_path, "does-not-exist")


def test_kcal_req001_missing_meta_only(tmp_path):
    """jsonl은 있으나 메타(.json)가 없는 경우도 AcpSessionError."""
    (tmp_path / "s1.jsonl").write_text(
        json.dumps({"version": "v1", "kind": "Prompt",
                    "data": {"content": [{"kind": "text", "data": "hi"}]}}) + "\n",
        encoding="utf-8")
    with pytest.raises(AcpSessionError):
        load_session(tmp_path, "s1")


def test_kcal_req001_meta_missing_required_field(tmp_path):
    """메타 JSON 자체는 유효하나 필수 필드 5종 중 하나(title)가 누락 → AcpSessionError."""
    b.write_session(tmp_path, "s1", [b.turn("1턴", [])], created_at=T0, updated_at=T1)
    meta = json.loads((tmp_path / "s1.json").read_text(encoding="utf-8"))
    del meta["title"]
    (tmp_path / "s1.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AcpSessionError):
        load_session(tmp_path, "s1")


def test_kcal_req001_meta_bad_date_raises(tmp_path):
    """필수 필드는 모두 있으나 created_at 값이 ISO 파싱 불가 — load_session은
    ValueError를 흘리지 않고 AcpSessionError로 재포장한다."""
    b.write_session(tmp_path, "s1", [b.turn("1턴", [])], created_at=T0, updated_at=T1)
    meta = json.loads((tmp_path / "s1.json").read_text(encoding="utf-8"))
    meta["created_at"] = "not-a-date"
    (tmp_path / "s1.json").write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(AcpSessionError):
        load_session(tmp_path, "s1")


def test_kcal_req002_bad_date_skipped_not_crash(tmp_path):
    """list_sessions에서 날짜값 손상 메타는 정상 세션을 유실시키지 않고
    스킵 + n_skipped_meta로만 카운트된다(정상 세션 유실 금지)."""
    b.write_session(tmp_path, "s1", [b.turn("1턴", [])], created_at=T0, updated_at=T1)
    b.write_session(tmp_path, "s2", [b.turn("1턴", [])], created_at=T0, updated_at=T1)
    meta = json.loads((tmp_path / "s2.json").read_text(encoding="utf-8"))
    meta["updated_at"] = "not-a-date"
    (tmp_path / "s2.json").write_text(json.dumps(meta), encoding="utf-8")

    metas, n_skipped_meta = list_sessions(tmp_path)

    assert n_skipped_meta == 1
    assert {m.session_id for m in metas} == {"s1"}


def test_kcal_req001_broken_meta_raises(tmp_path):
    """메타 파손(break_meta) → AcpSessionError."""
    b.write_session(tmp_path, "s1", [b.turn("1턴", [])], created_at=T0, updated_at=T1,
                    break_meta=True)
    with pytest.raises(AcpSessionError):
        load_session(tmp_path, "s1")


def test_kcal_req001_snapshot_schema_lock(tmp_path):
    """빌더 산출 키 구조 == schema_snapshot.json의 session_meta/jsonl_records
    하위 키(capture_metadata는 비교 제외)."""
    snapshot = json.loads(_SNAPSHOT_PATH.read_text(encoding="utf-8"))

    b.write_session(tmp_path, "s1", [
        b.turn("프롬프트", [{"name": "fs_write", "command": "", "path": "/a.md"}]),
    ], created_at=T0, updated_at=T1)

    meta = json.loads((tmp_path / "s1.json").read_text(encoding="utf-8"))
    assert set(meta.keys()) == set(snapshot["session_meta"].keys())

    records = [json.loads(line) for line in (tmp_path / "s1.jsonl").read_text(encoding="utf-8").splitlines()
               if line.strip()]
    kinds_seen = {r["kind"] for r in records}
    snapshot_kinds = {r["kind"] for r in snapshot["jsonl_records"]}
    assert kinds_seen == snapshot_kinds

    snap_by_kind = {r["kind"]: r for r in snapshot["jsonl_records"]}
    for r in records:
        snap_r = snap_by_kind[r["kind"]]
        assert set(r.keys()) == set(snap_r.keys())
        assert set(r["data"].keys()) == set(snap_r["data"].keys())


def test_kcal_req002_list_and_broken_meta(tmp_path):
    """정상 + 파손 메타 혼입 → 정상만 반환 + n_skipped_meta 일치."""
    b.write_session(tmp_path, "s1", [b.turn("1턴", [])], created_at=T0, updated_at=T1,
                    reason="subagent")
    b.write_session(tmp_path, "s2", [b.turn("1턴", [])], created_at=T0, updated_at=T1,
                    reason="user")
    b.write_session(tmp_path, "broken", [b.turn("1턴", [])], created_at=T0, updated_at=T1,
                    break_meta=True)

    metas, n_skipped_meta = list_sessions(tmp_path)

    assert n_skipped_meta == 1
    ids = {m.session_id for m in metas}
    assert ids == {"s1", "s2"}
    by_id = {m.session_id: m for m in metas}
    assert by_id["s1"].session_created_reason == "subagent"
    assert by_id["s2"].session_created_reason == "user"
    assert by_id["s1"].created_at.tzinfo is not None
