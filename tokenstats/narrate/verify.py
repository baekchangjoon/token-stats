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
  - K/M 표시형(`12.3K`, `8.4M`)은 **반올림 결과가 실제로 0이 되지 않을 때만** 만든다
    (task-12 Fix round 1, Finding 1). 예전엔 리프 값 크기와 무관하게 무조건
    K/M형을 만들어서, `cost_usd=5.4321`처럼 애초에 K/M으로 렌더링될 일이 없는
    작은 리프가 `/1e6 ≈ 0` 이라 "0.0M"/"0M"을 허용 집합에 흘려보냈다 — 그러면
    전혀 무관한 거대 리프(`output_tokens=8_400_000`, 진짜 8.4M)를 "0.0M"이라
    부르는 지어낸 산문이 우연히 통과했다(리뷰어가 라이브 코드에서 재현). 반올림
    결과 문자열이 실제로 0인지(`float(formatted) == 0.0` — 음의 0도 이 비교로
    잡힌다)를 직접 검사해서 막는다 — 리프 크기에 고정 임계값(예: 500)을 매기는
    방식은 시도했으나 기각했다: 실측 리포트에는 `content_tokens=314.5`처럼
    500 미만이면서도 `.1f` 자리에서 "0.3K"로 **정당하게** 반올림되는 값이
    실제로 존재해(session1 token-stats.md 실측), 크기만 보는 임계값은 이런
    합법적 표시형까지 함께 막아 새로운 오탐(반려)을 만든다. 반올림 결과
    문자열 자체를 검사하면 nd=0/nd=1 두 자릿수 각각에서 "정말 0으로 반올림되는
    경우"만 정확히 골라 뺄 수 있다.
  - `$` 접두 표시형은 **음수가 아닌 값에만** 만든다(task-12 Fix round 1, Finding
    2) — 이 코드베이스에서 `$`로 렌더링되는 리프는 비용(`cost_usd`, 항상 ≥0)뿐이고,
    유일한 음수 리프인 상관계수 `r`은 `$`로 렌더링되는 일이 없다. 이전엔 무조건
    `$`형을 만들어 `"$-0.12"`같이 실제로 나타날 수 없는 표시형이 허용 집합에
    섞여 있었다(충돌은 없었지만 "일단 다 만들고 거르지 않는" 패턴 자체가 문제).
  - 화이트리스트는 날짜(YYYY-MM-DD) 하나뿐이다 — stats.json 리프가 아니면서도
    산문에 정당하게 나올 수 있는 유일한 수치 형태이기 때문이다.

**이 가드가 검증하지 않는 것 — 존재(presence)이지 귀속(attribution)이 아니다
(task-12 Fix round 1, Finding 3).** 이 가드는 산문에 나온 수치 토큰이
stats.json **어딘가**에 실재하는 리프의 표시형인지만 검사한다. 그 수치가
**올바른 대상**을 가리키는지는 검사하지 않는다 — 토큰 기반 검증의 본질적
한계다. 예: 지어낸 구간 "5-8"은 `5`가 (무관한 리프 `cost_usd`의 반올림에서)
유효하고 `8`이 (무관한 리프 `n`에서) 유효하다는 이유만으로 통과한다 — 실제로는
그 구간을 뒷받침하는 리프가 stats.json에 하나도 없어도 통과한다. 이를 고치려면
산문의 각 수치 인용을 특정 리프(경로)에 대응시켜야 하는데, 이는 자연어 문장에서
"이 숫자가 어느 리프를 가리키는지"를 파싱해야 하는 별개의(그리고 훨씬 어려운)
문제라 이번 라운드의 범위 밖이다. 이 가드를 유지보수하는 사람은 "허용 집합에
있다"가 "그 숫자가 실재한다"만 보장하지 "그 숫자가 그 문맥에 맞다"는 보장하지
않는다는 점을 반드시 알아야 한다.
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
    is_negative = value < 0.0
    for nd in (0, 1, 2):
        plain = f"{value:.{nd}f}"
        forms.add(plain)
        if not is_negative:
            forms.add(f"${plain}")
    # 뒤따르는 0·점 제거형 (예: "5.40" -> "5.4", "5.00" -> "5").
    trimmed = f"{value:.2f}".rstrip("0").rstrip(".")
    forms.add(trimmed)
    if not is_negative:
        forms.add(f"${trimmed}")
    # 원본 정밀도 그대로 (예: 5.4321 -> "5.4321", "$5.4321").
    raw = repr(value)
    forms.add(raw)
    if not is_negative:
        forms.add(f"${raw}")
    if 0.0 <= value <= 1.0:
        forms.add(f"{value:.0%}")
    for nd in (0, 1):
        k_str = f"{value / 1000:.{nd}f}"
        if float(k_str) != 0.0:
            forms.add(f"{k_str}K")
        m_str = f"{value / 1e6:.{nd}f}"
        if float(m_str) != 0.0:
            forms.add(f"{m_str}M")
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
