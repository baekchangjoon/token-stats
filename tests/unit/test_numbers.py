"""REQ-016 지원 — extract_table_numbers는 표 행·α 줄만 본다, 산문은 제외한다."""
from pathlib import Path

from tokenstats.core.numbers import extract_table_numbers

_GOLDEN = (Path(__file__).parents[1] / "golden" / "token-stats.session1.md").read_text(
    encoding="utf-8"
).splitlines()


def test_extracts_from_table_rows_only():
    md = ("어떤 산문에 83% 같은 숫자가 있다.\n"
          "| step3 | 분석 | $5.43 | 41% | 12.3K |\n"
          "또 다른 산문 71%.\n")
    assert extract_table_numbers(md) == ["$5.43", "41%", "12.3K"]


def test_extracts_alpha_line_in_code_fence():
    md = "```\n  α(실측) = 0.06,  상관계수 r = -0.12  (n=8)\n```\n"
    got = extract_table_numbers(md)
    assert "0.06" in got and "-0.12" in got


def test_prose_only_document_yields_nothing():
    assert extract_table_numbers("산문 83% 뿐이다.\n") == []


def test_extracts_alpha_line_stage_render_format():
    """views/c_endpoint.py의 '실측'/'상관계수'가 없는 stage/render.py 형식도 잡아야 한다
    (Finding 1) — 정규식이 '실측'/'상관계수' 낱말이 아니라 α=/r= 토큰 모양에 반응한다."""
    md = "- log-log 탄성 α=0.47, r=0.57 (n=8)\n"
    assert extract_table_numbers(md) == ["0.47", "0.57", "8"]


def test_extracts_alpha_line_negative_values():
    md = "- log-log 탄성 α=-0.08, r=-0.13 (n=8)\n"
    assert extract_table_numbers(md) == ["-0.08", "-0.13", "8"]


def test_prose_with_alpha_char_but_no_equals_is_still_excluded():
    """α 문자가 산문에 등장해도 '='가 없으면 표 줄로 오인하지 않는다."""
    assert extract_table_numbers("α라는 그리스 문자가 있다 83%.\n") == []


def test_comma_grouped_integer_is_one_token():
    """7,655 / 1,187 같은 콤마 구획 정수가 두 토큰으로 쪼개지지 않는다 (Finding 2)."""
    assert extract_table_numbers("| GET /x | 7,655 | 6.2x |") == ["7,655", "6.2"]
    assert extract_table_numbers("| GET /y | 1,187 | 5.7x | $3.71 | 8.11x |") == [
        "1,187", "5.7", "$3.71", "8.11"]


def test_comma_grouped_integer_multi_group():
    assert extract_table_numbers("| EP | 23,258 | 18.7x |") == ["23,258", "18.7"]


def test_prose_explaining_alpha_meaning_is_excluded():
    """Finding 1 회귀 재현 — golden token-stats.session1.md 167행을 그대로 읽어와
    검증한다. α=1/α=0가 같은 줄에 있지만 r=이 없는 '설명' 산문이라 실측 줄이 아니다."""
    line = _GOLDEN[166]  # "  α=1이면 '코드 2배 → 비용 2배', α=0이면 '코드 크기 무관'"
    assert "α=1이면" in line  # 골든 파일 라인 번호가 밀리지 않았는지 확인
    assert extract_table_numbers(line) == []


def test_prose_about_kn_estimator_default_is_excluded():
    """Finding 1 회귀 재현 — golden token-stats.session1.md 176행을 그대로 읽어와
    검증한다. kn-estimator의 정적 기본값 α=0.5/α=0/n=8을 언급하는 산문이며 r=이
    없어 실측 줄이 아니다."""
    line = _GOLDEN[175]  # "**kn-estimator 함의**: 기본 α=0.5는 ... 단 n=8 ..."
    assert "kn-estimator" in line  # 골든 파일 라인 번호가 밀리지 않았는지 확인
    assert extract_table_numbers(line) == []


def test_prose_with_percent_numbers_yields_nothing():
    assert extract_table_numbers("산문에 83% 와 71%가 있다.\n") == []
