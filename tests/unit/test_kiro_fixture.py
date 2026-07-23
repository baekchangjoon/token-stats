"""Kiro fixture 빌더(tests/fixtures/kiro) 자체의 충실성 검증.

REQ-003(fixture 교정) / REQ-006 / REQ-007 / REQ-010 / REQ-016 의 다운스트림
E2E들이 모두 이 fixture 위에서 돈다. plan fixture가 스파이크처럼 가짜 토큰을
채우면 정직 게이트(usage_or_none이 None을 반환해야 하는 지점)가 통째로 은폐되므로,
여기서 그 교정이 실제로 적용됐는지를 고정한다.
"""
import sqlite3

from tests.fixtures.kiro import build
from tokenstats.core import kiro


def test_plan_fixture_has_null_tokens():
    """REQ-003 근거: plan fixture는 실측대로 토큰이 전부 null."""
    conv = build.plan_conv(with_null_tokens=True)
    for h in conv["history"]:
        rm = h["request_metadata"]
        assert kiro.usage_or_none(rm) is None, "plan turn은 미측정이어야"


def test_bedrock_fixture_has_tokens():
    conv = build.bedrock_conv()
    assert any(kiro.usage_or_none(h["request_metadata"]) for h in conv["history"])


def test_unknown_fixture_billing_mode_is_unknown():
    conv = build.unknown_conv()
    assert kiro.detect_billing(conv)["mode"] == "unknown"


def test_ledger_row_uses_canonical_field_names():
    """REQ 정본: credits_reported/context_shared_chars 등 실제 스키마."""
    row = build.ledger_row(variant="flat_opus", role="orchestrator",
                           conversation_id="c1", credits=0.4)
    assert "credits_reported" in row and "context_shared_chars" in row
    assert row["conversation_id"] == "c1" and row["credits"] == 0.4
    assert row["schema_version"] == 1


def test_sqlite_fixture_roundtrips_through_reader(tmp_path):
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/flat/rep1", build.plan_conv())])
    convs = kiro.load_all_conversations(db)
    assert len(convs) == 1 and kiro.detect_billing(convs[0])["mode"] == "plan_credit"


def test_sqlite_fixture_bedrock_conv_roundtrips(tmp_path):
    db = tmp_path / "k2.sqlite3"
    build.build_sqlite(db, [("/proj/bedrock/rep1", build.bedrock_conv())])
    convs = kiro.load_all_conversations(db)
    assert len(convs) == 1 and kiro.detect_billing(convs[0])["mode"] == "bedrock_token"


def test_plan_and_bedrock_convs_have_at_least_3_legacy-exp_markers():
    """to_sequence/parse_sequence의 마커≥3 게이트를 fixture가 채우는지 고정.

    미달이면 하류 marker 분석기 E2E가 전부 None(필터됨)으로 조용히 죽는다.
    """
    from tokenstats.stage.marker import MARKER_RE

    for conv in (build.plan_conv(), build.bedrock_conv()):
        seq = kiro.to_sequence(conv)
        n_markers = sum(len(MARKER_RE.findall(e["text"]))
                        for e in seq if e["kind"] == "r")
        assert n_markers >= 3, f"markers={n_markers}"


def test_build_ledger_writes_jsonl(tmp_path):
    path = tmp_path / "run_ledger.jsonl"
    rows = [build.ledger_row(conversation_id="c1", credits=0.1),
            build.ledger_row(conversation_id="c2", credits=0.2)]
    build.build_ledger(path, rows)
    lines = path.read_text().splitlines()
    assert len(lines) == 2


def test_subagent_convs_separate_returns_two_conversations_with_own_ids():
    """REQ-010 (별도 conversation_id 케이스): 오케스트레이터·서브에이전트가
    각자 고유 conversation_id를 갖는 두 개의 독립 대화여야 한다."""
    orch, sub = build.subagent_convs(nested=False)
    assert orch is not None and sub is not None
    assert orch["conversation_id"] != sub["conversation_id"]


def test_subagent_convs_nested_embeds_use_subagent_block_in_orchestrator():
    """REQ-010 (중첩 케이스): 서브에이전트는 별도 대화가 아니라 오케스트레이터
    히스토리 안의 use_subagent tool_use 블록으로만 존재한다."""
    orch, sub = build.subagent_convs(nested=True)
    assert sub is None
    seq = kiro.to_sequence(orch)
    tool_names = [b.get("kiro_tool") for e in seq if e["kind"] == "a"
                  for b in e["blocks"] if b.get("type") == "tool_use"]
    assert "use_subagent" in tool_names


def test_measured_zero_tokens_is_not_none():
    """Task 1 리뷰 Minor 봉합: 5개 토큰 필드가 모두 '측정된 0'이면 usage_or_none은
    dict를 반환해야 한다 (all-None=미측정과 구분돼야 함 — 0으로 뭉개는 것과는 반대
    방향의 회귀: '측정된 0'을 실수로 미측정 취급하면 안 된다)."""
    rm = {"input_tokens": 0, "output_tokens": 0,
          "cache_read_input_tokens": 0, "cache_write_input_tokens": 0}
    u = kiro.usage_or_none(rm)
    assert u is not None and isinstance(u, dict)
    assert u["input_tokens"] == 0 and u["output_tokens"] == 0
