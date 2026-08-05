"""kirocrew REQ-009/010(유닛) — 집계·렌더 워크드 예시."""
from pathlib import Path

from tests.fixtures.kirocrew.build import token_record
from tokenstats.kiro.crew_view import build, render


def _worked_records():
    # 요구사항 REQ-010 워크드 예시 그대로: acp 2턴(slot s2) + claude_code 1턴(s1)
    return [
        token_record(slot="s2", provider="acp", credits=0.03, context_used=100,
                     context_window=200000, ts="2026-08-01T10:00:00+09:00"),
        token_record(slot="s2", provider="acp", credits=0.04, context_used=250,
                     context_window=200000, ts="2026-08-01T11:00:00+09:00"),
        token_record(slot="s1", provider="claude_code", input=10, output=5,
                     cost=0.01, ts="2026-08-01T12:00:00+09:00"),
    ]


def test_kc_req010_worked_example_block():
    block = build(_worked_records(), 0, 0, Path("/x"), auto_detected=False)
    assert set(block) == {"attribution", "cost_basis", "source_dir",
                          "auto_detected", "n_records", "n_skipped_lines",
                          "n_skipped_shards", "daily", "slots", "total"}
    assert block["attribution"] == "measured"
    assert block["cost_basis"] == "provider_reported"
    assert block["total"] == {"turns": 3, "credits": 0.07, "input": 10,
                              "output": 5, "cache_read": 0, "cache_create": 0,
                              "cost_usd": 0.01}
    assert block["slots"][0]["slot"] == "s2"
    assert block["slots"][0]["credits"] == 0.07
    assert block["slots"][0]["peak_context_used"] == 250
    day = block["daily"]["2026-08-01"]
    assert day["acp"]["credits"] == 0.07 and day["acp"]["turns"] == 2
    assert day["claude_code"]["cost_usd"] == 0.01


def test_kc_req010_peak_tiebreak_keeps_known_window():
    """peak_context_used 동률 시 먼저 관측된 context_window를 유지한다 —
    나중 레코드가 context_window를 미보고(0)해도 이미 아는 값을 잃지 않아야
    한다(8fe1714의 tie-break 수정에 대한 잠금 테스트 — >=로 되돌리면 나중
    레코드의 0이 덮어써 실패한다)."""
    recs = [
        token_record(slot="s1", context_used=250, context_window=200000),
        token_record(slot="s1", context_used=250, context_window=0),
    ]
    block = build(recs, 0, 0, Path("/x"), auto_detected=False)
    slot = block["slots"][0]
    assert slot["slot"] == "s1"
    assert slot["peak_context_used"] == 250
    assert slot["context_window"] == 200000


def test_kc_req010_slot_tiebreak_and_top8():
    recs = [token_record(slot=f"s{i}", credits=0.01) for i in (3, 1, 2)]
    recs += [token_record(slot=f"t{i}", credits=0.02) for i in range(8)]
    block = build(recs, 0, 0, Path("/x"), auto_detected=False)
    assert len(block["slots"]) == 8                      # 상위 8 캡
    assert [s["slot"] for s in block["slots"][:3]] == ["t0", "t1", "t2"]  # 동률 → id 오름차순


def test_kc_req010_numeric_coercion_bool_and_strings():
    """coerce 계약(리뷰 critical 반영): credits=True(bool)는 0으로, input="7"
    (숫자 문자열)은 7로, credits="x"(변환 불가)는 0으로 — 집계가 죽지 않는다."""
    recs = [token_record(slot="s1", credits=True, input="7"),
            token_record(slot="s1", credits="x", output=None)]
    block = build(recs, 0, 0, Path("/x"), auto_detected=False)
    assert block["total"]["credits"] == 0.0
    assert block["total"]["input"] == 7
    assert block["total"]["output"] == 0
    assert block["total"]["turns"] == 2          # turns = 레코드 개수


def test_kc_req009_render_components():
    block = build(_worked_records(), 1, 2, Path("/abs/dir"), auto_detected=True)
    text = "\n".join(render(block))
    assert "kirocrew 사용량 로그 (measured)" in text, "절 제목"
    assert "provider 보고값" in text, "cost 정직 라벨"
    assert "자동 탐지: /abs/dir" in text, "자동 탐지 공시"
    assert "원장 분석" not in text, "기존 절과의 혼동 방지 — 자체 절엔 그 명칭 없음"
    assert "| 2026-08-01 | acp |" in text, "일별×provider 행"
    assert "n_skipped_lines" in text and "n_skipped_shards" in text, "카운터 공시"
    assert "| s2 |" in text, "slot 표"
