"""REQ-016 지원 — extract_table_numbers는 표 행·α 줄만 본다, 산문은 제외한다."""
from tokenstats.core.numbers import extract_table_numbers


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
