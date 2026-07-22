import pytest
from tests.fixtures.kiro import build
from tokenstats.kiro.ledger_join import join, JoinError


def test_join_orchestrator_matches_conversation(tmp_path):
    conv = build.plan_conv()
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/flat/rep1", conv)])
    rows = [build.ledger_row(role="orchestrator", conversation_id=conv["conversation_id"],
                             credits=0.4)]
    units, warnings = join(rows, db)
    assert units[0]["conversation"] is not None and units[0]["credits"] == 0.4
    assert warnings == []


def test_join_subagent_separate_conv(tmp_path):
    """REQ-010 (별도 conv_id 케이스)."""
    orch, sub = build.subagent_convs(nested=False)   # 두 대화
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/subA/rep1", orch), ("/proj/subA/rep1#sub", sub)])
    rows = [build.ledger_row(role="orchestrator", conversation_id=orch["conversation_id"]),
            build.ledger_row(role="subagent", conversation_id=sub["conversation_id"])]
    units, _ = join(rows, db)
    sub_unit = [u for u in units if u["role"] == "subagent"][0]
    assert sub_unit["conversation"]["conversation_id"] == sub["conversation_id"]


def test_join_missing_conversation_id_warns_not_silent(tmp_path):
    """REQ-010 안전 / REQ-015: 조용히 버리지 않는다."""
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/flat/rep1", build.plan_conv())])
    rows = [build.ledger_row(conversation_id="does-not-exist")]
    units, warnings = join(rows, db)
    assert units[0]["conversation"] is None
    assert any("does-not-exist" in w for w in warnings)


def test_join_missing_ledger_raises(tmp_path):
    with pytest.raises(JoinError):
        join(None, tmp_path / "k.sqlite3")   # load 단계에서 부재 신호
