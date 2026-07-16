"""리포트에서 '도구가 계산한 수치'만 뽑는다.

표 행(| 로 시작)과 α 줄만 본다. 산문의 숫자는 제외한다 — P3에서 정적 산문을
제거하면 그 안의 숫자도 사라지는데, 그건 회귀가 아니라 의도된 변경이기 때문이다.
전체 텍스트로 비교하면 의도된 변경이 회귀로 오탐된다.

골든 게이트(REQ-003/004)와 환각 가드(REQ-018)가 이 한 구현을 공유한다.
"""
import re

_TOKEN_RE = re.compile(r"\$-?\d+\.?\d*|-?\d+\.?\d*[KM]\b|-?\d+\.?\d*%|-?\d+\.\d+|\b\d+\b")
_ALPHA_LINE_RE = re.compile(r"α\(?실측\)?\s*=|상관계수")


def extract_table_numbers(md: str) -> list[str]:
    """표 행·α 줄의 수치 토큰을 순서대로."""
    out: list[str] = []
    for line in md.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") or _ALPHA_LINE_RE.search(stripped)):
            continue
        if set(stripped) <= set("|- "):      # 표 구분선
            continue
        out.extend(_TOKEN_RE.findall(stripped))
    return out
