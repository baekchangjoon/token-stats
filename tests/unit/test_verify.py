"""REQ-018 — 환각 가드."""
from tokenstats.narrate.verify import build_allowed, verify

STATS = {
    "schema_version": 1,
    "selection": {"n": 8, "reps": [1, 2, 3]},
    "views": {"A": {"rendered": True, "groups": [
        {"label": "batched", "stages": [
            {"stage": "step3", "cost_usd": 5.4321, "share": 0.41,
             "output_tokens": 12345}]}]}},
}


def test_passes_when_every_number_is_in_stats():
    prose = "| step3 | $5.43 | 41% |\n"
    assert verify(prose, STATS) == []


def test_rejects_fabricated_number():
    """음성 통제 — 가드가 실제로 문다."""
    prose = "step4가 99.9%를 차지한다.\n"
    violations = verify(prose, STATS)
    assert violations
    assert any("99.9%" in v[0] for v in violations)


def test_rounding_is_matched_at_display_precision():
    """stats엔 5.4321인데 산문은 $5.43 — 표시 정밀도로 일치 판정."""
    assert verify("비용은 $5.43이다.\n", STATS) == []


def test_meta_fields_pass_via_allowed_set_not_whitelist():
    """n=8·schema_version은 stats.json의 실제 리프라 허용 집합으로 통과한다."""
    assert verify("표본 n=8, schema_version 1.\n", STATS) == []


def test_dates_pass_via_whitelist():
    """날짜는 stats.json에 없다 — 화이트리스트가 필요한 유일한 사례."""
    assert verify("2026-07-16 측정.\n", STATS) == []


def test_bool_leaf_excluded_from_allowed():
    """bool은 파이썬에서 int의 서브타입이라(`isinstance(True, int)`) 리프 수치로
    새면 안 된다 — 새면 rendered=true뿐인 뷰에서도 "1"류 토큰이 허용돼버린다."""
    assert build_allowed({"rendered": True, "ok": False}) == set()


def test_output_tokens_k_and_comma_forms_allowed():
    """정수 리프(output_tokens=12345)의 K 표시형·콤마 정수형이 모두 허용된다."""
    prose_k = "출력은 12.3K 토큰이다.\n"
    prose_comma = "출력은 12,345 토큰이다.\n"
    assert verify(prose_k, STATS) == []
    assert verify(prose_comma, STATS) == []


def test_percent_not_generated_for_out_of_range_leaf():
    """0~1 밖의 리프(output_tokens=12345)에는 퍼센트형을 만들지 않는다 — 보수적 실패."""
    # 12345를 퍼센트로 잘못 표시한 임의의 문자열이 우연히 통과하면 안 된다.
    violations = verify("output_tokens는 1234500%가 아니다.\n", STATS)
    assert violations


def test_raw_full_precision_citation_passes():
    """실측 회귀 — 실제 claude 러너(task-12 수동 E2E)가 cost_usd:5.4321을 반올림
    없이 '$5.4321' 그대로 인용했는데, 표시-정밀도 반올림형만 있던 이전 구현은
    이를 미허용으로 잘못 반려했다. 지어내지 않은 정확한 인용을 오탐하면 안 된다."""
    assert verify("비용은 정확히 $5.4321이다.\n", STATS) == []
    assert verify("정확한 값은 5.4321이다.\n", STATS) == []
