"""리포트에서 '도구가 계산한 수치'만 뽑는다.

표 행(| 로 시작)과, 계산값이 산문에 보간되는 알려진 emitter 줄(α/r 실측 줄,
b_artifacts.py의 생성 합계 줄, c_endpoint.py의 w/비용 배수 줄)만 본다. 그 외
산문의 숫자는 제외한다 — P3에서 정적 산문을 제거하면 그 안의 숫자도 사라지는데,
그건 회귀가 아니라 의도된 변경이기 때문이다. 전체 텍스트로 비교하면 의도된
변경이 회귀로 오탐된다.

새 emitter 줄을 추가할 때는 "숫자가 있으면 아무 줄이나"가 아니라 그 emitter의
고정 어휘 골격에 반응하는 판별을 추가한다 — 그래야 골든에 남아있는 삭제된
정적 산문(예: "α=1이면 …")은 계속 걸러진다 (Finding 1, task-11 리뷰).

골든 게이트(REQ-003/004)와 환각 가드(REQ-018)가 이 한 구현을 공유한다.
"""
import re

_TOKEN_RE = re.compile(
    r"\$-?\d+\.?\d*"           # $5.43
    r"|-?\d+\.?\d*[KM](?![0-9A-Za-z])"  # 12.3K / 1.0M — 뒤에 영숫자가 오지 않을 때만
                               # (\b 대신: 파이썬 \b는 \w 기준인데 한글 음절도 \w라
                               # "0.3K였다"처럼 조사가 붙으면 \b가 K와 였 사이에서
                               # 성립하지 않아 매치가 실패했다 — task-15 브리프.
                               # 부정 전방탐색은 한글 뒤에서도 성립해 이 경계를 고친다.
    r"|-?\d+\.?\d*%"           # 41%
    r"|-?\d+\.\d+"             # 0.06 / -0.12 (α·r 소수)
    r"|-?\d{1,3}(?:,\d{3})+"   # 7,655 / 1,187 (콤마 구획 정수 — 쪼개지지 않게 먼저 매치)
    r"|-?\d+(?=x\b)"           # 24x (소수점 없는 배수 표기 — 뒤가 문자 'x'라 \b\d+\b가
                               # 안 먹는다: 숫자·문자 사이엔 단어 경계가 없다. w_span 등에서
                               # .0f로 정수 배수를 찍을 때 나온다. Finding 1 tamper로 발견.)
    r"|\b\d+\b"                # n=8
)
# 공개 별칭 — 환각 가드(tokenstats.narrate.verify, REQ-018)가 골든 게이트(이 모듈)와
# 동일한 정규식으로 산문을 토크나이즈하기 위해 재노출한다. 가드와 골든 게이트가 서로
# 다른 정규식을 쓰면 "가드는 통과했지만 실제 리포트엔 나타날 수 없는 형태"류 불일치가
# 생긴다 — 공유 구현 요건(task-12 브리프).
TOKEN_RE = _TOKEN_RE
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


# 표·α 줄 외에도, 계산값이 산문 문장 안에 보간되는 실제 산출 형식이 두 곳 더 있다
# (Finding 1 — P3 골든 게이트 전환 후 발견). 아래 두 판별은 각 실제 emitter의
# **문장 골격**(고정 어휘)에 반응한다 — "숫자가 있는 줄이면 아무거나"가 아니다.
# 그래야 골든에 남아있는 삭제된 정적 산문(예: "α=1이면 …", "kn-estimator 함의…",
# "뷰 A 종합 해설" 불릿)은 여전히 걸러진다 — 그 문장들은 이 골격을 갖지 않는다.


def _is_gen_total_line(line: str) -> bool:
    """views/b_artifacts.py의 '생성(write) 합계 ≈ …K vs 추론/탐색 …K — output의 …%…' 줄."""
    return (line.startswith("- 생성(write) 합계 ≈")
            and "vs 추론/탐색" in line
            and "오케스트레이션·추론에 쓰임" in line)


def _is_w_span_line(line: str) -> bool:
    """views/c_endpoint.py의 'w 배수는 최대 **Nx**까지 벌어지지만 비용 배수는 **Nx** 안에
    머문다' 줄 — log-log 탄성 α의 재료가 되는 w/비용 배수 실측값."""
    return (line.startswith("위 표에서 w 배수는 최대")
            and "비용 배수는" in line
            and "안에 머문다" in line)


def _is_computed_prose_line(line: str) -> bool:
    """표 행이 아니면서 계산된 수치가 보간된 산문 줄인지 (α 줄 + 위 두 emitter 줄)."""
    return _is_measured_alpha_line(line) or _is_gen_total_line(line) or _is_w_span_line(line)


def extract_table_numbers(md: str) -> list[str]:
    """표 행·계산값 보간 산문 줄의 수치 토큰을 순서대로."""
    out: list[str] = []
    for line in md.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") or _is_computed_prose_line(stripped)):
            continue
        if set(stripped) <= set("|- "):      # 표 구분선
            continue
        out.extend(_TOKEN_RE.findall(stripped))
    return out
