"""리포트에서 '도구가 계산한 수치'만 뽑는다.

표 행(| 로 시작)과 α 줄만 본다. 산문의 숫자는 제외한다 — P3에서 정적 산문을
제거하면 그 안의 숫자도 사라지는데, 그건 회귀가 아니라 의도된 변경이기 때문이다.
전체 텍스트로 비교하면 의도된 변경이 회귀로 오탐된다.

골든 게이트(REQ-003/004)와 환각 가드(REQ-018)가 이 한 구현을 공유한다.
"""
import re

_TOKEN_RE = re.compile(
    r"\$-?\d+\.?\d*"           # $5.43
    r"|-?\d+\.?\d*[KM]\b"      # 12.3K / 1.0M
    r"|-?\d+\.?\d*%"           # 41%
    r"|-?\d+\.\d+"             # 0.06 / -0.12 (α·r 소수)
    r"|-?\d{1,3}(?:,\d{3})+"   # 7,655 / 1,187 (콤마 구획 정수 — 쪼개지지 않게 먼저 매치)
    r"|\b\d+\b"                # n=8
)
# α/r 실측 값이 나오는 줄만 골라낸다. 두 실제 산출 형식(views/c_endpoint.py의
# "α(실측) = 0.06, 상관계수 r = -0.12", stage/render.py의 "α=0.47, r=0.57")은
# 공통적으로 "α...=<숫자>"와 "r...=<숫자>"가 **같은 줄**에 함께 나온다. 이 두
# 토큰을 모두 요구해야 "α=1이면 '코드 2배 → 비용 2배'"처럼 α가 무엇을 뜻하는지
# 설명하는 산문(같은 줄에 r= 없음)을 걸러낼 수 있다 — α 뒤에 아무 "="나 있으면
# 매치하던 이전 폭넓은 패턴은 이런 산문까지 잘못 집어냈다(Finding 1 회귀).
_ALPHA_EQ_RE = re.compile(r"α\(?[^()=\n]*\)?\s*=\s*-?\d")
_R_EQ_RE = re.compile(r"\br\s*=\s*-?\d")


def _is_measured_alpha_line(line: str) -> bool:
    """α=<숫자>와 r=<숫자>가 같은 줄에 함께 있어야 '실측 α/r 줄'로 인정한다."""
    return bool(_ALPHA_EQ_RE.search(line) and _R_EQ_RE.search(line))


def extract_table_numbers(md: str) -> list[str]:
    """표 행·α 줄의 수치 토큰을 순서대로."""
    out: list[str] = []
    for line in md.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") or _is_measured_alpha_line(stripped)):
            continue
        if set(stripped) <= set("|- "):      # 표 구분선
            continue
        out.extend(_TOKEN_RE.findall(stripped))
    return out
