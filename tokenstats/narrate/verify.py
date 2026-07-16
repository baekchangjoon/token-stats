"""환각 가드 (REQ-018) — 서술기가 인용한 수치가 stats.json에 실재하는지 검증한다.

서술기(LLM)가 숫자를 지어내면 Task 11에서 없앤 '박제된 거짓 숫자' 병이 형태만 바꿔
재발한다. 이 가드는 산문에서 뽑은 모든 수치 토큰이 stats.json 리프 수치의 표시형
집합(허용 집합) ∪ 화이트리스트(날짜)에 속하는지 검사한다.

**보수적으로 실패한다.** 오탐(멀쩡한 산문 반려)은 프롬프트를 고치면 되지만, 미탐
(지어낸 수치를 통과시킴)은 이 설계의 존재 이유를 무너뜨린다. 그래서:

  - 산문 토크나이즈는 `core.numbers.TOKEN_RE`를 그대로 재사용한다 — 골든 게이트
    (`extract_table_numbers`)와 다른 정규식을 쓰면 "가드는 통과했지만 실제로는
    리포트에 나타날 수 없는 형태"류 불일치가 생긴다(공유 구현 요건, task-12 브리프).
  - 허용 집합은 stats.json의 실제 리프 수치에서**만** 유도한다 — 근사·구간 매칭
    (예: ±오차 허용) 없이, 표시 정밀도별 **정확한 문자열**만 허용한다.
  - 퍼센트 표시형(`54%`)은 리프가 0~1 구간의 소수(비율)일 때만 만든다 — 이
    코드베이스의 실제 렌더러(`views/*.py`, `stage/render.py`)가 `.0%`를 적용하는
    대상은 전부 `x/total` 꼴의 비율이기 때문이다. 정수 메타 필드(n, schema_version
    등)에까지 퍼센트형을 만들면 우연히 일치할 표면적만 늘어난다 — 보수적 실패
    원칙과 반대 방향이라 일부러 배제했다.
  - 화이트리스트는 날짜(YYYY-MM-DD) 하나뿐이다 — stats.json 리프가 아니면서도
    산문에 정당하게 나올 수 있는 유일한 수치 형태이기 때문이다.
"""
import re

from tokenstats.core.numbers import TOKEN_RE

_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _leaf_numbers(obj):
    """JSON 값 트리를 재귀적으로 훑어 수치 리프만 낸다.

    bool은 파이썬에서 int의 서브타입이라(`isinstance(True, int) == True`) 먼저
    걸러낸다 — 안 그러면 `"rendered": true` 같은 필드가 리프 수치 1로 새어든다.
    """
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        yield float(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _leaf_numbers(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _leaf_numbers(v)


def _forms(value: float) -> set[str]:
    """리프 수치 하나가 리포트 산문에 나타날 수 있는 표시형 전부.

    두 근거를 합친다:
      1. 이 리포지토리의 실제 렌더러가 쓰는 표시 규약(`:.2f`, `${:.2f}`, `:.0%`,
         `/1000:.1f`K, `/1e6:.1f`M, `{:,}` 콤마 정수) — `tokenstats/views/*.py`,
         `tokenstats/stage/render.py` 실측.
      2. **원본 그대로(전체 정밀도)** 인용하는 경우 — 실제 `claude` 러너로 1회
         수동 검증(task-12) 중 모델이 `cost_usd: 5.4321`을 반올림하지 않고
         "$5.4321"처럼 JSON에 적힌 정밀도 그대로 인용했다. `repr(value)`가 그
         원본 리터럴과 문자열이 같다(파이썬 float repr은 최단 왕복 표현이라
         JSON 파서가 만든 값과 왕복 일치한다) — 이 형태를 빠뜨리면 지어내지도
         않은 정확한 인용을 오탐(반려)하게 된다.
    """
    forms: set[str] = set()
    for nd in (0, 1, 2):
        plain = f"{value:.{nd}f}"
        forms.add(plain)
        forms.add(f"${plain}")
    # 뒤따르는 0·점 제거형 (예: "5.40" -> "5.4", "5.00" -> "5").
    trimmed = f"{value:.2f}".rstrip("0").rstrip(".")
    forms.add(trimmed)
    forms.add(f"${trimmed}")
    # 원본 정밀도 그대로 (예: 5.4321 -> "5.4321", "$5.4321").
    raw = repr(value)
    forms.add(raw)
    forms.add(f"${raw}")
    if 0.0 <= value <= 1.0:
        forms.add(f"{value:.0%}")
    for nd in (0, 1):
        forms.add(f"{value / 1000:.{nd}f}K")
        forms.add(f"{value / 1e6:.{nd}f}M")
    if value.is_integer():
        i = int(value)
        forms.add(str(i))
        forms.add(f"{i:,}")
    return forms


def build_allowed(stats: dict) -> set[str]:
    """stats.json 전체 리프 수치가 가질 수 있는 표시형의 합집합 (허용 집합)."""
    allowed: set[str] = set()
    for value in _leaf_numbers(stats):
        allowed |= _forms(value)
    return allowed


def verify(prose: str, stats: dict) -> list[tuple[str, int]]:
    """산문이 인용한 수치 중 stats.json에 없는 것의 (토큰, 1-기준 줄번호) 목록.

    빈 리스트면 통과. 날짜는 stats.json 리프가 아니므로 토크나이즈 전에 줄에서
    지운다 — 이 프로젝트에서 화이트리스트가 필요한 유일한 사례(브리프 근거).
    """
    allowed = build_allowed(stats)
    violations: list[tuple[str, int]] = []
    for lineno, line in enumerate(prose.splitlines(), 1):
        scrubbed = _DATE_RE.sub(" ", line)
        for token in TOKEN_RE.findall(scrubbed):
            if token not in allowed:
                violations.append((token, lineno))
    return violations
