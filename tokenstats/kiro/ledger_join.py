"""run_ledger.jsonl ↔ SQLite conversations_v2 조인 (conversation_id 키).

서브에이전트: role=subagent 줄이 (a) 고유 conversation_id면 그 대화에 1:1,
(b) 오케스트레이터와 공유하면 같은 대화에 매핑(중첩 — marker_view가 구분).
어느 쪽이든 conversation_id로 SQLite를 찾고, 못 찾으면 조용히 버리지 않고 warnings에.
"""
from pathlib import Path

from tokenstats.core.kiro import load_conversation


class JoinError(Exception):
    pass


def join(ledger_rows, db_path):
    """(units, warnings). unit = ledger_row + {"conversation": conv|None}."""
    if ledger_rows is None:
        raise JoinError("run_ledger 미제공")
    if not Path(db_path).exists():
        raise JoinError(f"SQLite 부재: {db_path}")
    units, warnings = [], []
    for row in ledger_rows:
        cid = row.get("conversation_id")
        conv = load_conversation(db_path, cid) if cid else None
        if cid and conv is None:
            warnings.append(f"conversation_id 불일치 (SQLite에 없음): {cid}")
        units.append({**row, "conversation": conv})
    return units, warnings
