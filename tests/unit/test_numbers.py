"""REQ-016 지원 — extract_table_numbers는 표 행·α 줄만 본다, 산문은 제외한다.

인벤토리 #10 승계(generalization REQ-024) — rv3/session1 골든(Task 2에서 삭제)의
특정 라인 번호를 읽어오던 회귀 재현 테스트들은, 그 골든 파일이 담고 있던(P3에서
소스 코드에서 이미 제거된) 정적 산문 예시를 리터럴 문자열로 인라인해 파일 의존을
없앤다 — 일부는 원 골든 라인과 완전히 동일하고, 일부는 문장을 줄이거나 다듬은
paraphrase다(검증 대상 숫자·표시형은 불변). extract_table_numbers의 판별 로직만
검증하므로 골든 파일이 실제로 그 문구를 담고 있는지는 이 유틸의 계약과 무관하다.
"""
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
    """Finding 1 회귀 재현 — legacy 골든(P3 이전 정적 산문)의 실제 문구를 인라인.
    α=1/α=0가 같은 줄에 있지만 r=이 없는 '설명' 산문이라 실측 줄이 아니다."""
    line = "  α=1이면 '코드 2배 → 비용 2배', α=0이면 '코드 크기 무관'"
    assert extract_table_numbers(line) == []


def test_prose_about_kn_estimator_default_is_excluded():
    """Finding 1 회귀 재현 — legacy 골든(P3 이전 정적 산문)의 실제 문구를 인라인.
    kn-estimator의 정적 기본값 α=0.5/α=0/n=8을 언급하는 산문이며 r=이 없어
    실측 줄이 아니다."""
    line = "**kn-estimator 함의**: 기본 α=0.5는 ... 단 n=8 ..."
    assert extract_table_numbers(line) == []


def test_prose_with_percent_numbers_yields_nothing():
    assert extract_table_numbers("산문에 83% 와 71%가 있다.\n") == []


def test_extracts_gen_total_line():
    """Finding 1 — views/b_artifacts.py의 '생성(write) 합계 ≈ …' 줄은 계산값이 산문에
    보간된다(legacy 골든의 실제 emitter 골격 문구를 인라인해 재현)."""
    line = "- 생성(write) 합계 ≈ 15K vs 추론/탐색 57K — output의 79%가 오케스트레이션·추론에 쓰임"
    assert extract_table_numbers(line) == ["15K", "57K", "79%"]


def test_extracts_w_span_line():
    """Finding 1 — views/c_endpoint.py의 'w 배수는 최대 **Nx**…비용 배수는 **Nx**…' 줄도
    계산값이 산문에 보간된다(legacy 골든의 실제 emitter 골격 문구를 인라인해 재현)."""
    line = "위 표에서 w 배수는 최대 **24x**까지 벌어지지만 비용 배수는 **2.5x** 안에 머문다"
    assert extract_table_numbers(line) == ["24", "2.5"]


def test_view_a_synthesis_bullet_still_excluded():
    """Finding 1 회귀 방지 — P3에서 삭제된 '뷰 A 종합 해설' 불릿(계산값이 아니라 세션1
    데이터를 사람이 해석해 소스에 타이핑했던 정적 산문, legacy 골든의 실제 문구를
    인라인)은 새로 넓힌 게이트에도 여전히 제외돼야 한다."""
    line = "- **어느 토폴로지든 저작 단계가 지배한다**: batched는 step3+step4가 83%, per_endpoint는 …"
    assert extract_table_numbers(line) == []


def test_gen_total_lookalike_prose_is_still_excluded():
    """'생성(write) 합계' 문구가 있어도 emitter의 고정 골격(vs 추론/탐색 … 오케스트레이션·
    추론에 쓰임)이 없으면 표 줄로 오인하지 않는다."""
    assert extract_table_numbers("생성(write) 합계는 이 문서에서 다루지 않는다 83%.\n") == []


def test_w_span_lookalike_prose_is_still_excluded():
    """'w 배수' 문구가 있어도 emitter의 고정 골격(비용 배수는 …안에 머문다)이 없으면
    표 줄로 오인하지 않는다."""
    assert extract_table_numbers("위 표에서 w 배수는 흥미로운 지표다 24개 있다.\n") == []


def test_km_boundary_survives_glued_hangul_particle():
    """task-15 — 파이썬 \\b는 \\w(한글 음절 포함) 기준이라 'K였다'처럼 조사가 바로
    붙으면 경계가 성립하지 않아 K/M 분기가 실패하고 소수 분기로 새어 '0.3'만
    뽑혔다(버그). K/M 뒤 경계를 부정 전방탐색으로 바꿔 조사가 붙어도 'K'까지
    통째로 뽑혀야 한다."""
    md = "| step3 | 탐색은 0.3K였다 |\n"
    assert extract_table_numbers(md) == ["0.3K"]


def test_km_with_trailing_space_unchanged():
    """공백이 뒤따르는 기존 케이스는 회귀 없이 그대로 'K'까지 뽑힌다."""
    assert extract_table_numbers("| 12.3K |") == ["12.3K"]


def test_km_not_matched_when_followed_by_letter():
    """'100Kb'처럼 K 뒤에 영숫자가 곧바로 이어지면 단위 표기가 아니므로 K를
    토큰에 포함시키면 안 된다(과다매치 방지)."""
    assert extract_table_numbers("| 파일은 100Kb다 |") == []
