# token-stats 독립화 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `stage_stats`/`token_stats` 2종을 원 실험 저장소 결합 없이 독립 실행되는 패키지로 분리하고, 데이터에 없는 결론을 단언하지 않게 만든다.

**Architecture:** 3층 분리 — (1) 결정적 도구가 수치·표·`stats.json`을 산출하고 골든 게이트를 받는다, (2) 옵셔널 LLM 서술기가 그 JSON을 읽어 해설을 쓰되 환각 가드로 검증된다, (3) 리포트는 둘을 `cat`으로 잇는다. 리팩토링(P1, byte-identical 유지)과 의도된 변경(P3, 산문 제거)을 단계로 분리해 회귀와 개선이 diff에서 섞이지 않게 한다.

**Tech Stack:** Python 3.12 (표준 라이브러리만 — `tomllib` 포함), pytest 9.x (dev), uv (venv 관리)

## Global Constraints

- **인터프리터**: `python3.12` 고정. `pyproject.toml`에 `requires-python = ">=3.12"`. (HANDOFF §5 — 시스템 python3=3.9는 부족)
- **테스트 실행**: 시스템 python이 `EXTERNALLY-MANAGED`라 반드시 venv를 쓴다. `.venv/bin/python -m pytest`.
- **런타임 의존성 0개**: 프로덕션 코드는 표준 라이브러리만. pytest는 dev 의존.
- **골든 파일은 절대 갈아끼우지 않는다** — P3에서도 동일 골든과 비교한다(비교 방식만 표 행 한정으로 전환).
- **원 실험 저장소는 읽기 전용**: `../legacy-repo-rv3` 등 수정 금지.
- **문서는 한국어**, 코드·식별자·REQ-ID·커밋 메시지는 영어 관례 유지.
- **`legacy-sut/`는 저장소에 없다**(gitignore, 핀 전용 클론). 테스트는 `--sut` 인자로 경로를 넘긴다.
- 커밋 메시지 말미에 `Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>` 와 `Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm` 를 붙인다.

## 파일 구조

| 경로 | 책임 |
|---|---|
| `pyproject.toml` | 패키지 메타·콘솔 스크립트·dev 의존 |
| `tokenstats/core/pricing.py` | `PRICING`, `msg_cost(usage, model)`, `resolve_model(model_str)` |
| `tokenstats/core/stats.py` | `med(values)` |
| `tokenstats/core/transcript.py` | `load_sequence(path, include_tool_results)` — message.id 병합 |
| `tokenstats/core/ledger.py` | `load_ledger(path)` |
| `tokenstats/core/endpoints.py` | `harness/endpoints.py` 전체 이관 + `load_endpoints(path)` |
| `tokenstats/core/elasticity.py` | `loglog(pairs) -> (alpha, r, n)` |
| `tokenstats/core/classify.py` | `Classifier(rules)` — 규칙표는 주입 |
| `tokenstats/core/profile.py` | 프로파일 TOML 로드·병합, `Cell` 데이터클래스 |
| `tokenstats/core/dataset.py` | `Dataset(runs, endpoints, sut, ledger=None)` |
| `tokenstats/core/numbers.py` | `extract_table_numbers(md)` — 표 행 한정 수치 추출 (게이트·환각가드 공용) |
| `tokenstats/stage/*.py` | `stage_stats` 로직 (marker/parse/reconcile/sizes/render) |
| `tokenstats/views/*.py` | `token_stats` 뷰 A/B/C/D + `_ep_attribution.py` |
| `tokenstats/profiles/{rv3,session1}.toml` | 측정 매트릭스 선언 |
| `tokenstats/narrate/{runner,verify}.py` | LLM 서술기 + 환각 가드 |
| `tokenstats/vendor/kn_estimator/` | vendored 사본 (optional) |
| `tests/conftest.py` | `fake_root` 픽스처 등 |
| `tests/golden/*.md` | 커밋본 고정 정답지 |
| `tests/fixtures/` | 합성 run (vtc 중복집계용 등) |

---

## Task 1: 테스트 하네스 + 골든 고정 (P0)

**REQ-IDs:** REQ-003 (P0 AC), REQ-004 (P0 AC)

**Files:**
- Create: `pyproject.toml`
- Create: `tests/conftest.py`
- Create: `tests/golden/stage-stats.rv3.md` (커밋본 복사)
- Create: `tests/golden/token-stats.session1.md` (커밋본 복사)
- Create: `tests/test_golden.py`
- Create: `.gitignore` 수정 (`.venv/`)

**Interfaces:**
- Consumes: 없음 (첫 task)
- Produces (`tests/conftest.py`):
  - `session1_root(tmp_path, sut) -> Path` — 세션1 데이터를 `results/` 자리에 심링크한
    가짜 저장소 루트. `token_stats`가 `ROOT` 기준으로 읽으므로 필요하다. **Task 7에서
    경로를 인자로 받게 되면 이 픽스처는 제거된다** — 그게 독립화의 성과다.
  - `repo() -> Path`, `sut() -> Path` (SUT 없으면 skip), `run(args, cwd)`, `PY` 상수.

**왜 이 task가 먼저인가**: 이 저장소엔 테스트가 전무하다. 리팩토링 전에 정답지를 고정하지
않으면 무엇이 깨졌는지 알 방법이 없다.

- [ ] **Step 1: venv 만들고 pytest 설치**

```bash
cd /Users/changjoonbaek/workspace_claude-code/token-stats/.claude/worktrees/tokenstats-standalone
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python pytest
.venv/bin/python -m pytest --version
```

Expected: `pytest 9.1.1` (또는 그 이상)

- [ ] **Step 2: `pyproject.toml` 생성**

```toml
[project]
name = "tokenstats"
version = "0.1.0"
description = "실험 run 원장·트랜스크립트에서 단계별·산출물종류별 토큰 사용량을 추출하는 통계 도구"
requires-python = ">=3.12"
dependencies = []

[project.optional-dependencies]
dev = ["pytest>=8"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools]
packages = []

[tool.pytest.ini_options]
testpaths = ["tests"]
```

`packages = []`는 의도적이다 — Task 1 시점엔 `tokenstats/` 패키지가 아직 없다.
Task 3에서 실제 패키지 목록으로 바꾼다.

- [ ] **Step 3: 커밋본을 골든으로 고정**

```bash
mkdir -p tests/golden
cp results/stage-stats.md  tests/golden/stage-stats.rv3.md
cp results/token-stats.md  tests/golden/token-stats.session1.md
```

- [ ] **Step 4: `tests/conftest.py` 작성**

```python
"""테스트 공용 픽스처.

핵심: token_stats는 ROOT(=파일 위치의 부모의 부모) 기준으로 results/ 를 읽는다.
세션1 데이터로 골든을 재현하려면 세션1 데이터가 results/ 자리에 있는 '가짜 루트'가
필요하다. 심링크로 만든다 — 169MB 데이터를 복사하지 않기 위해서다.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PY = str(REPO / ".venv" / "bin" / "python")
SUT = REPO / "legacy-sut"


@pytest.fixture(scope="session")
def repo() -> Path:
    return REPO


@pytest.fixture(scope="session")
def sut() -> Path:
    if not (SUT / "pom.xml").exists():
        pytest.skip("legacy-sut SUT 없음 — gitignore된 핀 전용 클론이다. "
                    "HANDOFF §2 참조하여 7e21b18을 클론하라.")
    return SUT


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.symlink_to(src)


@pytest.fixture
def session1_root(tmp_path: Path, sut: Path) -> Path:
    """세션1 데이터를 results/ 자리에 놓은 가짜 저장소 루트."""
    root = tmp_path / "root"
    prior = REPO / "results" / "prior-e44fa24"
    _link(prior / "run_ledger.jsonl", root / "results" / "run_ledger.jsonl")
    _link(prior / "endpoints.json", root / "results" / "endpoints.json")
    _link(prior / "runs", root / "results" / "runs")
    _link(sut, root / "legacy-sut")
    _link(REPO / "tools" / "kn_estimator", root / "tools" / "kn_estimator")
    shutil.copy(REPO / "tools" / "token_stats.py", root / "tools" / "token_stats.py")
    return root


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    """서브프로세스로 도구를 실행한다 (out-of-process 블랙박스)."""
    return subprocess.run([PY, *args], cwd=cwd, capture_output=True, text=True)
```

- [ ] **Step 5: 실패하는 골든 테스트 작성**

```python
# tests/test_golden.py
"""REQ-003 / REQ-004 — 행위 보존 게이트 (P0: 현행 진입점).

이 테스트는 리팩토링의 안전그물이다. 커밋본 md를 정답지로 삼아, 도구 출력이
1바이트라도 달라지면 즉시 실패한다.
"""
from pathlib import Path

from conftest import run

GOLDEN = Path(__file__).parent / "golden"


def test_req003_stage_stats_rv3_byte_identical(repo, sut):
    """REQ-003 (P0): stage_stats가 rv3 데이터로 커밋본을 byte-identical 재현."""
    out = repo / "results" / "stage-stats.md"
    before = out.read_bytes()
    try:
        p = run(["tools/stage_stats.py", "41", "42", "43"], cwd=repo)
        assert p.returncode == 0, p.stderr
        assert out.read_bytes() == (GOLDEN / "stage-stats.rv3.md").read_bytes()
    finally:
        out.write_bytes(before)


def test_req004_token_stats_session1_byte_identical(session1_root):
    """REQ-004 (P0): token_stats가 세션1 데이터로 커밋본을 byte-identical 재현."""
    p = run(["tools/token_stats.py"], cwd=session1_root)
    assert p.returncode == 0, p.stderr
    produced = session1_root / "results" / "token-stats.md"
    assert produced.read_bytes() == (GOLDEN / "token-stats.session1.md").read_bytes()
```

- [ ] **Step 6: 테스트 실행 — 통과해야 한다 (이건 특수 케이스)**

Run: `.venv/bin/python -m pytest tests/test_golden.py -v`
Expected: **2 passed**

> 이 task는 TDD의 red-first 예외다. 골든 하네스는 **현재 동작을 고정**하는 것이 목적이라
> 처음부터 green이 정상이다. 만약 여기서 실패하면 하네스 자체가 잘못된 것이니 반드시
> 고치고 넘어간다 — 이후 모든 task가 이 그물에 의존한다.

- [ ] **Step 7: `.venv` 를 git에서 제외**

```bash
grep -qx '.venv/' .gitignore || printf '.venv/\n' >> .gitignore
git status --short   # .venv 가 안 보여야 한다
```

- [ ] **Step 8: 커밋**

```bash
git add pyproject.toml tests/ .gitignore
git commit -m "test: pin committed reports as golden regression baseline (REQ-003, REQ-004)

이 저장소엔 테스트가 전무했다. 리팩토링 전에 안전그물을 친다:
커밋본 md를 정답지로 고정하고, 두 도구가 byte-identical 재현함을 단언한다.

token_stats는 ROOT 기준으로 results/ 를 읽으므로 세션1 데이터를 그 자리에
심링크한 가짜 루트(session1_root 픽스처)로 재현한다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 2: HANDOFF §4 게이트 문구 동기화 (P0)

**REQ-IDs:** REQ-022

**Files:**
- Modify: `HANDOFF.md` §4

**Interfaces:**
- Consumes: 없음
- Produces: 없음 (문서 전용)

**왜 필요한가**: HANDOFF §4는 stage_stats에 "수치 동일(포맷 개선 허용)"을 요구하지만
설계는 byte-identical로 강화했다. 두 문서가 다른 게이트를 말하면 후속 세션이 어느 쪽을
적용할지 갈린다. HANDOFF는 이 저장소의 시작점(CLAUDE.md)이므로 정본이어야 한다.

- [ ] **Step 1: `HANDOFF.md` §4를 아래로 교체**

```markdown
## 4. 완료 정의 (행위 보존 게이트)

리팩토링 후에도 다음이 재현돼야 한다. **게이트는 단계별로 조인다** — 상세는
`docs/superpowers/specs/2026-07-16-tokenstats-standalone-design.md` §3.2·§5.

- **stage_stats**: rv3 데이터(rep 41/42/43)로 시딩 커밋본 `results/stage-stats.md`와
  - P1(리팩토링)까지: **byte-identical** — 기준선이 실제로 그렇게 재현됨을 확인했으므로
    더 약한 게이트를 쓸 이유가 없다.
  - P3(정적 산문 제거) 이후: **표 수치 순서열 동일**. 산문 diff는 의도된 변경으로 명시.
- **token_stats**: 세션1 데이터(`results/prior-e44fa24/`)로 시딩 커밋본
  `results/token-stats.md`와 동일 기준(P1 byte-identical → P3 수치 동일) +
  rv3 데이터 루트에서도 **죽지 않고** 유의미한 결과 또는 정직한 진단(exit 2).

> 2026-07-16 확인: 양 기준선 모두 byte-identical 재현됨. `prior-e44fa24/` 사본만으로
> token_stats 기준선이 닫히므로 게이트는 이 저장소 안에서 자족적이다.
```

- [ ] **Step 2: 모순이 남았는지 확인**

Run: `grep -n "수치 동일\|byte-identical" HANDOFF.md`
Expected: §4에 단계별 게이트가 보이고, "포맷 개선은 허용하되 diff로 명시"만 단독으로
남아 설계와 충돌하는 문장이 없다.

- [ ] **Step 3: 커밋**

```bash
git add HANDOFF.md
git commit -m "docs: sync HANDOFF gate wording with design spec (REQ-022)

HANDOFF §4는 '수치 동일(포맷 개선 허용)'이었으나 설계는 P1에서
byte-identical로 강화했다. 두 문서가 다른 게이트를 말하면 후속 세션이
어느 쪽을 적용할지 갈리므로 단계별 게이트로 통일한다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 3: core 추출 — pricing / stats / elasticity

**REQ-IDs:** REQ-012 (부분)

**Files:**
- Create: `tokenstats/__init__.py`, `tokenstats/core/__init__.py`
- Create: `tokenstats/core/pricing.py`
- Create: `tokenstats/core/stats.py`
- Create: `tokenstats/core/elasticity.py`
- Create: `tests/unit/test_core_pricing.py`
- Create: `tests/unit/test_core_elasticity.py`
- Modify: `pyproject.toml` (`packages` 채우기)

**Interfaces:**
- Consumes: 없음
- Produces:
  - `tokenstats.core.pricing.PRICING: dict[str, tuple[int, int]]`
  - `tokenstats.core.pricing.resolve_model(model_str: str) -> str` — 모델 문자열에서
    `"opus"|"sonnet"|"haiku"` 중 하나를 고른다. 미매칭 시 `"sonnet"`.
  - `tokenstats.core.pricing.msg_cost(usage: dict, model: str) -> float` — USD
  - `tokenstats.core.stats.med(values: list[float]) -> float` — 빈 리스트면 `0`
  - `tokenstats.core.elasticity.loglog(pairs: list[tuple[float, float]]) -> tuple[float, float, int]`
    — `(alpha, r, n)`

- [ ] **Step 1: 실패하는 유닛 테스트 작성**

```python
# tests/unit/test_core_pricing.py
import pytest

from tokenstats.core.pricing import PRICING, msg_cost, resolve_model


def test_pricing_table_matches_legacy():
    assert PRICING == {"opus": (5, 25), "sonnet": (3, 15), "haiku": (1, 5)}


@pytest.mark.parametrize("raw,expected", [
    ("claude-opus-4-8", "opus"),
    ("claude-sonnet-5", "sonnet"),
    ("claude-haiku-4-5-20251001", "haiku"),
    ("", "sonnet"),              # 미매칭 폴백 — legacy 동작 보존
    ("unknown-model", "sonnet"),
])
def test_resolve_model(raw, expected):
    assert resolve_model(raw) == expected


def test_msg_cost_applies_cache_multipliers():
    """cache_creation은 입력가 ×2.0, cache_read는 ×0.1 — legacy 공식 그대로."""
    usage = {"input_tokens": 1_000_000, "output_tokens": 0,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    assert msg_cost(usage, "opus") == pytest.approx(5.0)

    usage = {"input_tokens": 0, "output_tokens": 1_000_000,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    assert msg_cost(usage, "opus") == pytest.approx(25.0)

    usage = {"input_tokens": 0, "output_tokens": 0,
             "cache_creation_input_tokens": 1_000_000, "cache_read_input_tokens": 0}
    assert msg_cost(usage, "opus") == pytest.approx(10.0)   # 5 * 2.0

    usage = {"input_tokens": 0, "output_tokens": 0,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000}
    assert msg_cost(usage, "opus") == pytest.approx(0.5)    # 5 * 0.1


def test_msg_cost_missing_keys_default_to_zero():
    assert msg_cost({}, "sonnet") == 0.0
```

```python
# tests/unit/test_core_elasticity.py
import math

import pytest

from tokenstats.core.elasticity import loglog


def test_loglog_perfect_linear_gives_alpha_one():
    pairs = [(1.0, 2.0), (2.0, 4.0), (4.0, 8.0), (8.0, 16.0)]
    alpha, r, n = loglog(pairs)
    assert alpha == pytest.approx(1.0)
    assert r == pytest.approx(1.0)
    assert n == 4


def test_loglog_flat_gives_alpha_zero():
    """비용이 w와 무관하면 alpha=0 — 이 SUT의 실측 결론이 이 형태다."""
    pairs = [(1.0, 5.0), (2.0, 5.0), (4.0, 5.0), (8.0, 5.0)]
    alpha, r, n = loglog(pairs)
    assert alpha == pytest.approx(0.0)
    assert n == 4


def test_loglog_zero_variance_x_does_not_raise():
    """legacy는 분모에 `or 1`을 둬 ZeroDivision을 피한다 — 그 동작 보존."""
    pairs = [(2.0, 1.0), (2.0, 3.0)]
    alpha, r, n = loglog(pairs)
    assert math.isfinite(alpha)
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tokenstats'`

- [ ] **Step 3: `pyproject.toml`의 packages 채우기**

`[tool.setuptools]` 블록을 교체:

```toml
[tool.setuptools.packages.find]
include = ["tokenstats*"]
```

- [ ] **Step 4: 구현**

```python
# tokenstats/__init__.py
"""실험 run 원장·트랜스크립트에서 토큰 사용량 통계를 추출하는 도구."""
```

```python
# tokenstats/core/__init__.py
```

```python
# tokenstats/core/pricing.py
"""모델 가격표와 메시지 단위 비용 계산.

가격은 (input $/M, output $/M). cache_creation은 입력가의 2.0배,
cache_read는 0.1배로 과금된다.
"""

PRICING: dict[str, tuple[int, int]] = {
    "opus": (5, 25),
    "sonnet": (3, 15),
    "haiku": (1, 5),
}

_FALLBACK_MODEL = "sonnet"


def resolve_model(model_str: str) -> str:
    """모델 문자열에서 가격표 키를 고른다. 미매칭이면 sonnet으로 본다."""
    for key in PRICING:
        if key in (model_str or ""):
            return key
    return _FALLBACK_MODEL


def msg_cost(usage: dict, model: str) -> float:
    """한 메시지의 USD 비용."""
    price_in, price_out = PRICING[model]
    return (usage.get("input_tokens", 0) * price_in
            + usage.get("output_tokens", 0) * price_out
            + usage.get("cache_creation_input_tokens", 0) * price_in * 2.0
            + usage.get("cache_read_input_tokens", 0) * price_in * 0.1) / 1e6
```

```python
# tokenstats/core/stats.py
"""통계 헬퍼."""
import statistics


def med(values) -> float:
    """중앙값. 빈 입력은 0 — 미측정 셀을 표에서 '—'로 렌더하기 위한 legacy 동작."""
    return statistics.median(values) if values else 0
```

```python
# tokenstats/core/elasticity.py
"""log-log 탄성 회귀.

비용 ∝ w^alpha 를 가정하고 로그-로그 최소제곱으로 alpha를 추정한다.
alpha=1이면 '코드 2배 → 비용 2배', alpha=0이면 '코드 크기 무관'.
"""
import math


def loglog(pairs: list[tuple[float, float]]) -> tuple[float, float, int]:
    """(x, y) 쌍에서 (alpha, r, n)을 낸다. x·y는 양수여야 한다."""
    xs = [math.log(x) for x, _ in pairs]
    ys = [math.log(y) for _, y in pairs]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    var_x = sum((x - mean_x) ** 2 for x in xs)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    # legacy 동작 보존: 분모 0이면 1로 대체해 ZeroDivision을 피한다
    alpha = cov / (var_x or 1)
    r_den = math.sqrt(var_x * sum((y - mean_y) ** 2 for y in ys)) or 1
    return alpha, cov / r_den, len(pairs)
```

- [ ] **Step 5: 설치하고 테스트 통과 확인**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests/unit -v
```

Expected: **8 passed**

- [ ] **Step 6: 골든이 아직 안 깨졌는지 확인**

Run: `.venv/bin/python -m pytest tests -v`
Expected: **13 passed** (골든 2 + 유닛 11) — 이 task는 아직 legacy 도구를 안 건드렸으므로
골든은 당연히 통과해야 한다.

- [ ] **Step 7: 커밋**

```bash
git add pyproject.toml tokenstats/ tests/unit/
git commit -m "refactor: extract pricing/stats/elasticity into tokenstats.core (REQ-012)

두 도구에 문자 그대로 중복돼 있던 PRICING·_msg_cost·med와, 미묘하게 다른
두 벌의 log-log 회귀를 core로 추출한다. legacy 동작(미매칭 모델 → sonnet,
분모 0 → 1 대체)을 그대로 보존한다.

아직 legacy 도구는 건드리지 않았다 — 골든은 그대로 green.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 4: core 추출 — transcript / ledger / endpoints / classify

**REQ-IDs:** REQ-012 (부분)

**Files:**
- Create: `tokenstats/core/transcript.py`
- Create: `tokenstats/core/ledger.py`
- Create: `tokenstats/core/endpoints.py`
- Create: `tokenstats/core/classify.py`
- Create: `tests/unit/test_core_transcript.py`
- Create: `tests/unit/test_core_classify.py`
- Delete: `harness/endpoints.py`, `harness/` (Step 6)

**Interfaces:**
- Consumes: 없음
- Produces:
  - `tokenstats.core.transcript.load_sequence(path: Path, include_tool_results: bool) -> list[dict] | None`
    — 트랜스크립트 jsonl을 message.id 단위로 병합해 순서대로 반환.
    각 원소는 `{"kind": "a", "usage": dict, "model": str, "blocks": list}` 또는
    (`include_tool_results=True`일 때만) `{"kind": "r", "text": str}`.
    파일이 없으면 `None`.
  - `tokenstats.core.transcript.iter_transcripts(run_dir: Path) -> Iterator[Path]`
    — main `transcript.jsonl` + `transcript/subagents/agent-*.jsonl`
  - `tokenstats.core.ledger.load_ledger(path: Path) -> list[dict]`
  - `tokenstats.core.endpoints.load_endpoints(path: Path) -> tuple[list[str], list[dict]]`
    — `(keys, eps)`. `keys`는 `"GET /path"` 형태.
  - `tokenstats.core.endpoints._methods(src, class_pos)` — harness에서 이관 (시그니처 불변)
  - `tokenstats.core.endpoints.scan(root)`, `select_n8(inv, seed=42)` — 이관 (미사용이나 보존)
  - `tokenstats.core.classify.Classifier(rules: list[tuple[str, re.Pattern]], fallback: str)`
    — `.classify(path: str) -> str`

**중요 — `endpoints.py`는 전체를 이관한다**: vendored `kn_estimator/scan.py`가
`import endpoints`로 이 모듈을 **통째로** 기대한다(`sys.path.insert` 후). API를 쪼개면
Task 8의 어댑터가 깨진다.

**중요 — `Classifier`의 규칙표는 공유하지 않는다**: 두 도구의 분류 규칙이 실제로 다르다
(catch-all이 `환경/기타 파일` vs `기타`). 기계만 공유하고 규칙은 각자 주입한다. 억지로
통합하면 조용한 수치 변경이 난다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# tests/unit/test_core_transcript.py
import json

from tokenstats.core.transcript import load_sequence


def _write(path, records):
    path.write_text("\n".join(json.dumps(r) for r in records))


def test_load_sequence_merges_blocks_by_message_id(tmp_path):
    """같은 message.id의 content 블록이 여러 줄에 흩어져 있으면 하나로 병합한다."""
    tr = tmp_path / "transcript.jsonl"
    _write(tr, [
        {"type": "assistant", "message": {"id": "m1", "usage": {"output_tokens": 10},
                                          "model": "claude-opus-4-8",
                                          "content": [{"type": "text", "text": "a"}]}},
        {"type": "assistant", "message": {"id": "m1", "usage": {"output_tokens": 10},
                                          "model": "claude-opus-4-8",
                                          "content": [{"type": "tool_use", "name": "Bash"}]}},
    ])
    seq = load_sequence(tr, include_tool_results=False)
    assert len(seq) == 1
    assert len(seq[0]["blocks"]) == 2
    assert seq[0]["usage"] == {"output_tokens": 10}


def test_load_sequence_excludes_tool_results_when_asked(tmp_path):
    tr = tmp_path / "transcript.jsonl"
    _write(tr, [
        {"type": "assistant", "message": {"id": "m1", "usage": {}, "model": "x",
                                          "content": []}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "STDOUT"}]}},
    ])
    assert len(load_sequence(tr, include_tool_results=False)) == 1

    seq = load_sequence(tr, include_tool_results=True)
    assert len(seq) == 2
    assert seq[1]["kind"] == "r"
    assert "STDOUT" in seq[1]["text"]


def test_load_sequence_missing_file_returns_none(tmp_path):
    assert load_sequence(tmp_path / "nope.jsonl", include_tool_results=True) is None
```

```python
# tests/unit/test_core_classify.py
import re

from tokenstats.core.classify import Classifier


def test_classifier_first_match_wins_and_falls_back():
    rules = [("SQL", re.compile(r"\.sql$")),
             ("TestCode", re.compile(r"Test\w*\.java$"))]
    c = Classifier(rules, fallback="기타")
    assert c.classify("a/b/schema.sql") == "SQL"
    assert c.classify("src/FooTest.java") == "TestCode"
    assert c.classify("README.md") == "기타"


def test_classifier_rules_are_not_shared_between_tools():
    """두 도구의 catch-all이 다르다 — Classifier는 규칙을 주입받을 뿐이다."""
    stage_like = Classifier([], fallback="환경/기타 파일")
    token_like = Classifier([], fallback="기타")
    assert stage_like.classify("x") == "환경/기타 파일"
    assert token_like.classify("x") == "기타"
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_core_transcript.py tests/unit/test_core_classify.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tokenstats.core.transcript'`

- [ ] **Step 3: `transcript.py` 구현**

```python
# tokenstats/core/transcript.py
"""트랜스크립트 jsonl 로딩.

트랜스크립트는 한 assistant 메시지의 content 블록이 여러 줄에 흩어져 나온다.
message.id 단위로 병합해야 usage 이중계상을 피할 수 있다.

소비처가 셋이고 요구가 달라 include_tool_results로 흡수한다:
  - stage 파서: assistant + tool_result 순서대로 (루프 echo 마커 회수)
  - token 뷰 A/B: assistant만
"""
import json
from collections.abc import Iterator
from pathlib import Path


def load_sequence(path: Path, include_tool_results: bool) -> list[dict] | None:
    """message.id로 병합한 엔트리 시퀀스. 파일이 없으면 None."""
    path = Path(path)
    if not path.exists():
        return None
    seq: list[dict] = []
    seen: dict[str, dict] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        rec_type, message = rec.get("type"), rec.get("message") or {}
        if rec_type == "assistant":
            mid = message.get("id") or rec.get("uuid")
            content = message.get("content")
            if mid in seen:
                if isinstance(content, list):
                    seen[mid]["blocks"].extend(content)
                continue
            entry = {"kind": "a",
                     "usage": message.get("usage") or {},
                     "model": message.get("model") or "",
                     "blocks": list(content) if isinstance(content, list) else []}
            seen[mid] = entry
            seq.append(entry)
        elif include_tool_results and rec_type == "user" and isinstance(message.get("content"), list):
            outs = [json.dumps(b.get("content"), ensure_ascii=False)
                    for b in message["content"] if b.get("type") == "tool_result"]
            if outs:
                seq.append({"kind": "r", "text": "\n".join(outs)})
    return seq


def iter_transcripts(run_dir: Path) -> Iterator[Path]:
    """run 디렉터리의 메인 + 서브에이전트 트랜스크립트."""
    run_dir = Path(run_dir)
    main = run_dir / "transcript.jsonl"
    if main.exists():
        yield main
    subagents = run_dir / "transcript" / "subagents"
    if subagents.is_dir():
        yield from subagents.glob("agent-*.jsonl")
```

- [ ] **Step 4: `ledger.py` / `classify.py` 구현**

```python
# tokenstats/core/ledger.py
"""run 원장(jsonl) 로딩."""
import json
from pathlib import Path


def load_ledger(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]
```

```python
# tokenstats/core/classify.py
"""경로 → 산출물 유형 분류.

규칙표는 주입받는다. 두 도구의 분류 규칙이 실제로 다르므로(특히 catch-all)
기계만 공유하고 규칙은 각 도구가 소유한다 — 통합하면 조용한 수치 변경이 난다.
"""
import re


class Classifier:
    def __init__(self, rules: list[tuple[str, re.Pattern]], fallback: str):
        self._rules = rules
        self._fallback = fallback

    def classify(self, path: str) -> str:
        for name, pattern in self._rules:
            if pattern.search(path):
                return name
        return self._fallback
```

- [ ] **Step 5: `endpoints.py` 이관 (내용 변경 없이)**

```bash
mkdir -p tokenstats/core
git mv harness/endpoints.py tokenstats/core/endpoints.py
```

그 다음 `tokenstats/core/endpoints.py` 맨 아래에 로더를 **추가**한다 (기존 함수는
한 글자도 건드리지 않는다 — vendored kn_estimator가 이 API를 통째로 기대한다):

```python


# ── 이하 tokenstats 이관 시 추가 (기존 API는 불변 — vendored kn_estimator가 의존) ──
def load_endpoints(path):
    """endpoints.json → (keys, eps). keys는 "GET /path" 형태."""
    import json as _json
    from pathlib import Path as _Path
    eps = _json.loads(_Path(path).read_text())["n8"]
    return [f"{e['method']} {e['path']}" for e in eps], eps
```

- [ ] **Step 6: `harness/` 잔존 확인 후 제거**

```bash
ls harness/            # endpoints.py 외에 뭐가 남았는지 확인
grep -rn "harness" tools/ tokenstats/ --include=*.py
```

Expected: `tools/stage_stats.py`가 아직 `sys.path.insert(..., "harness")`를 한다 —
그건 Task 6에서 걷어낸다. 지금은 legacy가 계속 돌아야 하므로 **`harness/`를 아직
지우지 않는다.** 대신 이관본이 원본과 동일한지 확인한다:

```bash
git show HEAD:harness/endpoints.py > /tmp/orig_ep.py
head -141 tokenstats/core/endpoints.py | diff /tmp/orig_ep.py - && echo "이관 무손실 ✅"
```

> `harness/` 삭제는 Task 6(legacy 호출 제거) 이후다. 지금 지우면 골든이 즉시 깨진다.

- [ ] **Step 7: 테스트 실행**

Run: `.venv/bin/python -m pytest tests -v`
Expected: **골든 2 + 유닛 16 = 18 passed** (transcript 3 + classify 2 추가)

- [ ] **Step 8: 커밋**

```bash
git add tokenstats/ tests/unit/ harness/
git commit -m "refactor: extract transcript/ledger/endpoints/classify into core (REQ-012)

transcript 병합 로직이 두 벌(load_entries / _segment_session)이었고 소비처마다
요구가 달라 include_tool_results 플래그로 흡수한다.

endpoints.py는 내용 무변경으로 이관한다 — vendored kn_estimator/scan.py가
'import endpoints'로 이 모듈을 통째 기대하므로 API를 쪼개면 뷰 C가 깨진다.
harness/ 삭제는 legacy 호출을 걷어낸 뒤(Task 6).

Classifier는 기계만 공유하고 규칙표는 주입받는다 — 두 도구의 catch-all이
실제로 다르다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 5: 프로파일 스키마 + 두 술어 분리

**REQ-IDs:** REQ-006, REQ-007, REQ-026

**Files:**
- Create: `tokenstats/core/profile.py`
- Create: `tokenstats/profiles/__init__.py`
- Create: `tokenstats/profiles/rv3.toml`
- Create: `tokenstats/profiles/session1.toml`
- Create: `tests/unit/test_profile.py`

**Interfaces:**
- Consumes: 없음
- Produces:
  - `tokenstats.core.profile.Cell` — 데이터클래스:
    `label: str, arm: str, model: str, topology: str, template_like: bool, pack_based: bool`
  - `tokenstats.core.profile.Profile` — 데이터클래스:
    `name: str, cells: list[Cell], default_reps: list[int], n: int,`
    `run_id_template: str, view_groups: dict`
  - `tokenstats.core.profile.load_profile(name_or_path: str) -> Profile`
    — 내장 이름(`"rv3"`, `"session1"`)이면 패키지 내 TOML, 아니면 파일 경로로 본다.
    미존재 이름이면 `ProfileNotFound`(내장 목록 포함) 예외.
  - `tokenstats.core.profile.ProfileNotFound(Exception)`
  - `Profile.run_id(cell: Cell, rep: int) -> str`

**급소 — 두 술어는 독립 필드다.** `template_like`(넓음, 8/10 셀)와 `pack_based`(좁음,
6/10 셀)는 서로 다르다. `template_like`는 VTC-in-spec 카운팅을, `pack_based`는
마커부재=정상 판정을 켠다. 하나에서 파생시키면 골든의 `prebundled` step2b=144가
무너진다.

- [ ] **Step 1: 실패하는 유닛 테스트 작성**

```python
# tests/unit/test_profile.py
"""REQ-006 / REQ-007 / REQ-026 — 프로파일.

REQ-007의 유닛 테스트가 특히 중요하다: pack_based는 마커가 0인 단계에서만
판정에 영향을 주는데, flat_template-n8-r41의 마커는 [1,1,8,8,8,7,8,8]로 0이
없다. 즉 pack_based를 '넓게' 잘못 구현해도 골든은 byte-identical로 통과한다.
골든의 탐지력이 오류 방향에 따라 비대칭이므로, 병합 결과를 여기서 직접 단언한다.
"""
import pytest

from tokenstats.core.profile import ProfileNotFound, load_profile


def test_req006_rv3_declares_ten_cells_in_order():
    p = load_profile("rv3")
    assert [c.label for c in p.cells] == [
        "flat/opus", "flat+template/opus", "flat/sonnet", "flat+template/sonnet",
        "prebundled/opus", "prebundled/sonnet", "graph_rag/opus", "graph_rag/sonnet",
        "ctx_clear/opus", "ctx_clear/sonnet",
    ]
    assert p.default_reps == [41, 42, 43]


@pytest.mark.parametrize("arm,template_like,pack_based", [
    ("flat", False, False),
    ("flat_sonnet", False, False),
    ("flat_template", True, False),           # ← 두 술어가 갈리는 지점
    ("flat_template_sonnet", True, False),    # ← 두 술어가 갈리는 지점
    ("prebundled", True, True),
    ("prebundled_sonnet", True, True),
    ("graph_rag", True, True),
    ("graph_rag_sonnet", True, True),
    ("ctx_clear", True, True),
    ("ctx_clear_sonnet", True, True),
])
def test_req007_two_predicates_are_independent(arm, template_like, pack_based):
    p = load_profile("rv3")
    cell = next(c for c in p.cells if c.arm == arm)
    assert cell.template_like is template_like, f"{arm}: template_like 불일치"
    assert cell.pack_based is pack_based, f"{arm}: pack_based 불일치"


def test_req007_predicates_are_not_derivable_from_each_other():
    """template_like ⊃ pack_based 이지만 동치가 아님을 명시적으로 못박는다."""
    p = load_profile("rv3")
    wide = {c.arm for c in p.cells if c.template_like}
    narrow = {c.arm for c in p.cells if c.pack_based}
    assert narrow < wide                                   # 진부분집합
    assert wide - narrow == {"flat_template", "flat_template_sonnet"}


def test_run_id_template():
    p = load_profile("rv3")
    cell = next(c for c in p.cells if c.arm == "prebundled")
    assert p.run_id(cell, 41) == "prebundled-n8-r41"


def test_req026_profile_from_file_path(tmp_path):
    toml = tmp_path / "custom.toml"
    toml.write_text(
        'schema_version = 1\n'
        'name = "custom"\n'
        'default_reps = [7]\n'
        'n = 4\n'
        'run_id_template = "{arm}-n{n}-r{rep}"\n'
        '[[cells]]\n'
        'label = "x/opus"\n'
        'arm = "x"\n'
        'model = "opus"\n'
        'topology = "direct"\n'
        'template_like = false\n'
        'pack_based = false\n'
    )
    p = load_profile(str(toml))
    assert p.name == "custom"
    assert p.run_id(p.cells[0], 7) == "x-n4-r7"


def test_req026_unknown_name_lists_builtins():
    with pytest.raises(ProfileNotFound) as ei:
        load_profile("rv4")
    assert "rv3" in str(ei.value) and "session1" in str(ei.value)
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_profile.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tokenstats.core.profile'`

- [ ] **Step 3: `rv3.toml` 작성**

```toml
# tokenstats/profiles/rv3.toml
# stage_stats.CELLS 상수의 이사처.
# 5개 sonnet 셀은 데이터에 존재하지 않지만 '측정 의도'로 선언된다 — 빈 열 + WARNING으로
# 렌더된다. 그 부재 자체가 정보(측정하려 했으나 미측정)이며 데이터에서 유도 불가하다.
schema_version = 1
name = "rv3"
default_reps = [41, 42, 43]
n = 8
run_id_template = "{arm}-n{n}-r{rep}"

[[cells]]
label = "flat/opus"
arm = "flat"
model = "opus"
topology = "direct"
template_like = false
pack_based = false

[[cells]]
label = "flat+template/opus"
arm = "flat_template"
model = "opus"
topology = "template"
template_like = true
pack_based = false

[[cells]]
label = "flat/sonnet"
arm = "flat_sonnet"
model = "sonnet"
topology = "direct"
template_like = false
pack_based = false

[[cells]]
label = "flat+template/sonnet"
arm = "flat_template_sonnet"
model = "sonnet"
topology = "template"
template_like = true
pack_based = false

[[cells]]
label = "prebundled/opus"
arm = "prebundled"
model = "opus"
topology = "pack_based"
template_like = true
pack_based = true

[[cells]]
label = "prebundled/sonnet"
arm = "prebundled_sonnet"
model = "sonnet"
topology = "pack_based"
template_like = true
pack_based = true

[[cells]]
label = "graph_rag/opus"
arm = "graph_rag"
model = "opus"
topology = "pack_based"
template_like = true
pack_based = true

[[cells]]
label = "graph_rag/sonnet"
arm = "graph_rag_sonnet"
model = "sonnet"
topology = "pack_based"
template_like = true
pack_based = true

[[cells]]
label = "ctx_clear/opus"
arm = "ctx_clear"
model = "opus"
topology = "pack_based"
template_like = true
pack_based = true

[[cells]]
label = "ctx_clear/sonnet"
arm = "ctx_clear_sonnet"
model = "sonnet"
topology = "pack_based"
template_like = true
pack_based = true

# token-stats 뷰 A를 rv3에서 구동하려면 필요하다.
# 근거: rv3 원장의 role=subagent는 20건 전부 ctx_clear이고 unit 이름이
# seg00_global 형태라 STAGE_ORDER와 0건 매칭 → 서브에이전트 분기가 안 탄다.
# 유일한 경로가 마커-휴리스틱(_flat_stage_section)인데 그건 run_id를 받아야 한다.
[view_groups]
[[view_groups.A]]
label = "flat × opus"
run_ids = ["flat-n8-r41"]
model = "opus"
attribution = "heuristic"
markers = "flat"

[[view_groups.A]]
label = "flat+template × opus"
run_ids = ["flat_template-n8-r41"]
model = "opus"
attribution = "heuristic"
markers = "template"
```

- [ ] **Step 4: `session1.toml` 작성**

```toml
# tokenstats/profiles/session1.toml
# token_stats 본문에 박혀 있던 run_id 목록의 이사처.
schema_version = 1
name = "session1"
default_reps = [1, 2, 3]
n = 8
run_id_template = "{arm}-n{n}-r{rep}"

[[cells]]
label = "batched (스테이지당 1스폰)"
arm = "batched"
model = "sonnet"
topology = "subagent"
template_like = false
pack_based = false

[[cells]]
label = "per_endpoint (엔드포인트×스테이지, 스테이지 합산)"
arm = "per_endpoint"
model = "sonnet"
topology = "subagent"
template_like = false
pack_based = false

[[cells]]
label = "tiering (step0/1/5=haiku)"
arm = "tiering"
model = "sonnet"
topology = "subagent"
template_like = false
pack_based = false

[[cells]]
label = "script_driven (스테이지별 독립 headless 호출, 1회)"
arm = "script_driven"
model = "sonnet"
topology = "script_driven"
template_like = false
pack_based = false

[view_groups]
# 뷰 A — 마커 휴리스틱 귀속 그룹 (_flat_stage_section의 하드코딩 이사처)
[[view_groups.A]]
label = "flat × opus"
run_ids = ["flat-n8-r1", "flat-n8-r2", "flat-n8-r3"]
model = "opus"
attribution = "heuristic"
markers = "flat"

[[view_groups.A]]
label = "flat+template × sonnet"
run_ids = ["flat_template_sonnet-n8-r1", "flat_template_sonnet-n8-r2", "flat_template_sonnet-n8-r3"]
model = "sonnet"
attribution = "heuristic"
markers = "template"

# 뷰 B — 산출물 유형별 그룹 (view_artifacts의 groups 이사처)
[[view_groups.B]]
label = "flat × opus (직접 저작)"
run_ids = ["flat-n8-r1", "flat-n8-r2", "flat-n8-r3"]
model = "opus"

[[view_groups.B]]
label = "batched × sonnet(서브에이전트)"
run_ids = ["batched-n8-r1", "batched-n8-r2", "batched-n8-r3"]
model = "sonnet"

[[view_groups.B]]
label = "flat+template × sonnet"
run_ids = ["flat_template_sonnet-n8-r1", "flat_template_sonnet-n8-r2", "flat_template_sonnet-n8-r3"]
model = "sonnet"

# 뷰 C — EP 귀속 가능한 run (per_endpoint 토폴로지에서만 정확)
[view_groups.C]
run_ids = ["per_endpoint-n8-r1", "per_endpoint-n8-r2", "per_endpoint-n8-r3"]

# 뷰 D — 스텁 EP 탐지 소스 (view_external의 하드코딩 이사처)
[view_groups.D]
stub_manifest_runs = ["batched-n8-r3", "flat-n8-r1"]
```

- [ ] **Step 5: `profile.py` 구현**

```python
# tokenstats/core/profile.py
"""프로파일 — 측정 매트릭스의 선언.

왜 자동탐지가 아니라 선언인가: rv3의 CELLS 10개 중 5개(sonnet 계열)는 원장에도
runs/에도 없지만 골든은 그 열을 빈 값으로 렌더한다. '측정하려 했으나 미측정'이라는
사실은 데이터의 부재로부터 유도할 수 없다 — 실험 설계자만 아는 정보다.

두 술어(template_like / pack_based)는 독립 필드다. 하나에서 파생시키면 안 된다:
  - template_like (넓음): spec JSON의 VTC_ 케이스를 step2b 증거에 가산
  - pack_based   (좁음): 마커 부재 + 증거 존재 = 정상 판정
차이는 flat_template 계열 — template_like=True 이지만 pack_based=False 다.
"""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_BUILTIN_DIR = Path(__file__).resolve().parent.parent / "profiles"


class ProfileNotFound(Exception):
    pass


@dataclass(frozen=True)
class Cell:
    label: str
    arm: str
    model: str
    topology: str
    template_like: bool
    pack_based: bool


@dataclass(frozen=True)
class Profile:
    name: str
    cells: list[Cell]
    default_reps: list[int]
    n: int
    run_id_template: str
    view_groups: dict = field(default_factory=dict)

    def run_id(self, cell: Cell, rep: int) -> str:
        return self.run_id_template.format(arm=cell.arm, n=self.n, rep=rep)


def builtin_names() -> list[str]:
    return sorted(p.stem for p in _BUILTIN_DIR.glob("*.toml"))


def load_profile(name_or_path: str) -> Profile:
    """내장 이름이면 패키지 내 TOML, 아니면 파일 경로로 본다."""
    builtin = _BUILTIN_DIR / f"{name_or_path}.toml"
    if builtin.exists():
        path = builtin
    else:
        path = Path(name_or_path)
        if not path.exists():
            raise ProfileNotFound(
                f"프로파일 '{name_or_path}' 을 찾을 수 없습니다. "
                f"내장 프로파일: {', '.join(builtin_names())}. "
                f"또는 TOML 파일 경로를 주십시오.")
    raw = tomllib.loads(path.read_text())
    cells = [Cell(label=c["label"], arm=c["arm"], model=c["model"],
                  topology=c["topology"],
                  template_like=c["template_like"], pack_based=c["pack_based"])
             for c in raw.get("cells", [])]
    return Profile(name=raw["name"], cells=cells,
                   default_reps=raw.get("default_reps", []),
                   n=raw.get("n", 8),
                   run_id_template=raw.get("run_id_template", "{arm}-n{n}-r{rep}"),
                   view_groups=raw.get("view_groups", {}))
```

- [ ] **Step 6: TOML이 패키지에 포함되게 한다**

`pyproject.toml`에 추가:

```toml
[tool.setuptools.package-data]
"tokenstats.profiles" = ["*.toml"]
```

`tokenstats/profiles/__init__.py`는 빈 파일로 만든다.

- [ ] **Step 7: 테스트 실행**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests/unit/test_profile.py -v
```

Expected: **16 passed** (파라미터 10 + 나머지 6)

- [ ] **Step 8: 전체 스위트 확인**

Run: `.venv/bin/python -m pytest tests -v`
Expected: 골든 2 + 유닛 전부 passed

- [ ] **Step 9: 커밋**

```bash
git add tokenstats/ pyproject.toml tests/unit/test_profile.py
git commit -m "feat: profile schema with independent template_like/pack_based (REQ-006, REQ-007, REQ-026)

코드에 박힌 CELLS 상수와 run_id 목록을 TOML 프로파일로 이사시킨다.
프로파일이 정본이고 자동탐지는 폴백이다 — rv3의 5개 sonnet 셀은 데이터에
없지만 골든이 그 열을 렌더하므로, '미측정'이라는 정보는 데이터에서 유도 불가.

두 술어를 독립 필드로 둔다. pack_based는 마커 0인 단계에서만 판정에 영향을
주는데 flat_template-n8-r41엔 마커 0인 단계가 없어, 넓게 잘못 구현해도 골든이
못 잡는다(탐지력이 오류 방향에 비대칭). 유닛 테스트가 그 급소를 지킨다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 6: stage-stats CLI 이식 (P1 — byte-identical 유지)

**REQ-IDs:** REQ-001, REQ-002, REQ-003 (CLI AC), REQ-012, REQ-021, REQ-027

**Files:**
- Create: `tokenstats/stage/__init__.py`, `marker.py`, `parse.py`, `reconcile.py`, `sizes.py`, `render.py`
- Create: `tokenstats/cli_stage.py`
- Modify: `tests/test_golden.py` (CLI AC 추가)
- Modify: `pyproject.toml` (콘솔 스크립트)
- Delete: `tools/stage_stats.py`, `harness/`

**Interfaces:**
- Consumes: `tokenstats.core.*`, `tokenstats.core.profile.load_profile`
- Produces:
  - `tokenstats.cli_stage.main(argv: list[str] | None = None) -> int` — 종료코드 반환
  - 콘솔 스크립트 `stage-stats`

**이 task의 유일한 성공 기준은 "출력이 1바이트도 안 변한다"이다.** 구조는 바꾸되 동작은
그대로다. `tools/stage_stats.py`의 로직을 모듈로 나눠 옮기되, 계산에 관여하는 코드는
**한 줄도 의미를 바꾸지 않는다.**

**삭제 대상은 정확히 두 곳뿐이다** (REQ-021):
- `tools/stage_stats.py:262` — 즉시 덮어써지는 `fields` 첫 대입
- `tools/stage_stats.py:222-223` — `for f in (...).glob(...): pass`

**절대 삭제 금지**: `:221`의 `if is_template_like(arm):`와 `:224-229`의 VTC-in-spec
카운팅. `:224-229`가 골든의 `prebundled/opus` step2b=144를 만든다. `if` 블록 전체를
no-op으로 오인해 지우면 골든이 깨진다.

- [ ] **Step 1: 실패하는 CLI 골든 테스트 추가**

`tests/test_golden.py`에 append:

```python
def test_req003_stage_stats_cli_byte_identical(repo, sut, tmp_path):
    """REQ-003 (P1): 신규 CLI가 같은 골든을 여전히 byte-identical 재현."""
    out = tmp_path / "stage-stats.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "rv3",
             "--reps", "41", "42", "43",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert out.read_bytes() == (GOLDEN / "stage-stats.rv3.md").read_bytes()


def test_req001_stage_stats_runs_outside_repo(repo, sut, tmp_path):
    """REQ-001: 저장소 루트 가정 없이 임의 경로로 동작."""
    out = tmp_path / "deep" / "nested" / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "rv3", "--reps", "41",
             "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert out.exists()


def test_req002_stage_stats_needs_no_ledger(repo, sut, tmp_path):
    """REQ-002: 원장 없이도 동작한다 (stage_stats는 원장을 읽지 않는다)."""
    runs = tmp_path / "runs"
    runs.symlink_to(repo / "results" / "runs")
    # 원장 파일이 없는 디렉터리다 — --ledger 인자 자체가 존재하지 않아야 한다
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(runs),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(tmp_path / "r.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "r.md").read_bytes() == (GOLDEN / "stage-stats.rv3.md").read_bytes()


def test_req027_reps_override(repo, sut, tmp_path):
    """REQ-027: --reps가 프로파일 default_reps를 덮어쓴다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    # rep 41 단독이면 legacy가 "1회차 단일 측정" 취지 문구를 낸다
    assert "v2 — rep [41] 중앙값" in out.read_text()
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_golden.py -v`
Expected: 기존 2 passed, 신규 4 FAIL — `No module named tokenstats.cli_stage`

- [ ] **Step 3: stage 모듈로 로직 이식**

`tools/stage_stats.py`의 내용을 아래로 나눈다. **계산 로직은 복사하되 의미를 바꾸지
않는다.** 전역 `ROOT`/`RUNS` 상수를 인자로 바꾸는 것이 변경의 전부다.

```python
# tokenstats/stage/marker.py
"""LEGACY_STAGE_BEGIN 마커 인식."""
import re

STAGES = ["prestep", "step1", "step0", "step2", "step2b", "step3", "step4", "step5"]

STAGE_ROLE = {"prestep": "환경/스키마 파악", "step1": "스택 탐지", "step0": "사전 확인",
              "step2": "정상 케이스 설계", "step2b": "변조 케이스 설계",
              "step3": "분석(+SQL/스텁)", "step4": "코드/spec 생성+렌더", "step5": "검증"}

# 타깃은 모델에 따라 따옴표로 감싸거나(\"GET ...\") 그대로 emit — 둘 다 허용
MARKER_RE = re.compile(
    r'LEGACY_STAGE_BEGIN\s+(\w+)\s+\\?"?((?:GET|POST|PUT|DELETE|PATCH)\s+[^"\\\n]+|GLOBAL)')

# 모델이 창작한 하위 라벨(step3a/3b 등)은 모 단계로 정규화
STAGE_ALIAS = {"step3a": "step3", "step3b": "step3", "step3c": "step3", "step3d": "step3"}

SKILL_STAGE = {"setup-test-env": "prestep", "detect-dev-stack": "step1",
               "dependency-tree": "step0", "generate-test-plan": "step2",
               "generate-vtc-from-red-params": "step2b", "analyze-auth-flow": "step3",
               "detect-external-calls": "step3", "analyze-test-data": "step3",
               "validate-test-code": "step5", "template-render": "step4"}


def norm_stage(s: str) -> str:
    return STAGE_ALIAS.get(s, s)
```

나머지 모듈(`parse.py`, `reconcile.py`, `sizes.py`, `render.py`)은 원본의
`parse_run`/`reconcile`/`method_sizes`/`render`/`aggregate`를 각각 옮기되:
- `RUNS` 전역 → 함수 인자 `runs: Path`
- `ROOT / "results/endpoints.json"` → 인자 `endpoints: Path`
- `ROOT / "legacy-sut"` → 인자 `sut: Path`
- `is_template_like(arm)` → `cell.template_like`
- `pack_based = is_template_like(arm) and not ("template" in arm)` → `cell.pack_based`
- `CELLS` 전역 → `profile.cells`
- `classify` → `Classifier(ART_PATTERNS, fallback="환경/기타 파일")`
- `_msg_cost` → `core.pricing.msg_cost`, `med` → `core.stats.med`
- C′의 인라인 회귀 → `core.elasticity.loglog`
- `:222-223`의 no-op 루프는 **옮기지 않는다**
- `:262`의 첫 `fields` 대입은 **옮기지 않는다**
- `:224-229`의 VTC-in-spec 카운팅은 **반드시 옮긴다**

- [ ] **Step 4: `cli_stage.py` 작성**

```python
# tokenstats/cli_stage.py
"""stage-stats — 단계 구분자 기반 토큰 통계."""
import argparse
import sys
from pathlib import Path

from tokenstats.core.profile import ProfileNotFound, builtin_names, load_profile
from tokenstats.stage.render import build_report


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="stage-stats",
        description="명시적 단계 구분자(LEGACY_STAGE_BEGIN) 기반 단계별 토큰 통계 + 마커-증거 대사")
    ap.add_argument("--runs", required=True, type=Path, help="run 디렉터리들의 부모")
    ap.add_argument("--endpoints", required=True, type=Path, help="endpoints.json")
    ap.add_argument("--sut", required=True, type=Path, help="SUT 소스 루트 (method_sizes용)")
    ap.add_argument("--out", required=True, type=Path, help="리포트 md 출력 경로")
    ap.add_argument("--json", type=Path, default=None, help="stats.json 출력 경로")
    ap.add_argument("--profile", default=None,
                    help=f"프로파일 이름({', '.join(builtin_names())}) 또는 TOML 경로")
    ap.add_argument("--reps", nargs="+", type=int, default=None,
                    help="프로파일 default_reps를 덮어쓴다")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    try:
        profile = load_profile(args.profile)
    except ProfileNotFound as e:
        print(str(e), file=sys.stderr)
        return 2
    reps = args.reps or profile.default_reps
    report, warnings = build_report(
        runs=args.runs, endpoints=args.endpoints, sut=args.sut,
        profile=profile, reps=reps)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report)
    print(f"written: {args.out}")
    if warnings:
        print("WARNING missing:", warnings, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

> `--profile` 없는 순수 자동탐지(REQ-008)와 `--json`(REQ-016)은 각각 Task 9·10에서
> 채운다. 여기서는 인자만 받아두고 `--profile` 필수처럼 동작한다 — Task 9가 `None`
> 분기를 구현한다.

- [ ] **Step 5: 콘솔 스크립트 등록**

`pyproject.toml`에 추가:

```toml
[project.scripts]
stage-stats = "tokenstats.cli_stage:main"
```

- [ ] **Step 6: 테스트 — byte-identical 확인**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests/test_golden.py -v
```

Expected: **6 passed**

> 여기서 실패하면 **이식 중 무언가를 바꾼 것**이다. diff를 보고 원인을 찾을 때까지
> 다음 step으로 넘어가지 않는다. 이것이 P1 게이트의 전부다.

- [ ] **Step 7: legacy 제거**

```bash
git rm tools/stage_stats.py
git rm -r harness/
.venv/bin/python -m pytest tests -v
```

Expected: `test_req003_stage_stats_rv3_byte_identical`(P0 legacy AC)가 이제 실패한다 —
legacy 진입점을 지웠으므로. **그 테스트를 삭제한다** (CLI AC가 대체했다):

```python
# tests/test_golden.py 에서 test_req003_stage_stats_rv3_byte_identical 를 제거.
# 사유: P0의 legacy 진입점 AC는 CLI AC(test_req003_stage_stats_cli_byte_identical)로
# 대체됐다. 같은 골든을 같은 방식으로 비교하므로 게이트 강도는 동일하다.
```

Run: `.venv/bin/python -m pytest tests -v`
Expected: all passed

- [ ] **Step 8: sys.path 조작이 사라졌는지 확인**

```bash
grep -rn "sys.path.insert" tokenstats/ && echo "❌ 잔존" || echo "✅ 없음"
```

Expected: `✅ 없음` (vendored kn_estimator는 아직 `tools/` 아래라 대상 밖 — Task 8)

- [ ] **Step 9: 커밋**

```bash
git add -A
git commit -m "refactor: port stage_stats to tokenstats.cli_stage, byte-identical (REQ-001,002,003,012,021,027)

경로·셀 매트릭스·rep을 CLI/프로파일로 빼되 계산 로직의 의미는 한 줄도
바꾸지 않는다. 골든이 여전히 byte-identical임이 그 증거다.

죽은 코드는 정확히 두 곳만 지웠다: :262 덮어써지는 fields 대입,
:222-223 pass-only 루프. :224-229의 VTC-in-spec 카운팅은 살아있는
로직이라 유지했다 — 그게 prebundled step2b=144를 만든다.

harness/ 는 core/endpoints.py 로 이관 완료돼 제거한다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 7: token-stats CLI 이식 + 뷰 C↔D 결합 해체 (P1)

**REQ-IDs:** REQ-001, REQ-004 (CLI AC), REQ-012, REQ-014
> REQ-027(`--reps`)은 2026-07-16 사용자 결정으로 **stage-stats 전용**이 됐다 —
> token-stats는 view_groups에 run_id를 명시 나열하므로 rep이 선택의 축이 아니다.

**Files:**
- Create: `tokenstats/views/__init__.py`, `a_stage.py`, `b_artifacts.py`, `c_endpoint.py`, `d_external.py`, `_ep_attribution.py`
- Create: `tokenstats/cli_token.py`
- Modify: `tests/test_golden.py`
- Modify: `pyproject.toml`
- Delete: `tools/token_stats.py`

**Interfaces:**
- Consumes: `tokenstats.core.*`, `tokenstats.core.profile.Profile`
- Produces:
  - `tokenstats.views._ep_attribution.per_endpoint_costs(runs, keys, run_ids) -> tuple[dict, dict]`
    — `(per_ep, per_ep_out)`. **kn_estimator를 쓰지 않는다** — 서브에이전트 meta의 `E#`만 본다.
  - `tokenstats.views.c_endpoint.render(...) -> tuple[list[str], dict | None]`
    — `(md_lines, view_data)`. kn_estimator 부재 시 `([생략 사유], None)`
  - `tokenstats.views.d_external.render(runs, per_ep, ext_flag, profile) -> list[str]`
    — `ext_flag`가 `None`이면 external_call 줄만 생략
  - `tokenstats.cli_token.main(argv=None) -> int`
  - 콘솔 스크립트 `token-stats`

**핵심 구조 변경 — 뷰 D는 뷰 C에 의존하지 않는다.** 현재 `main()`은
`c_out, pairs, ext_flag, per_ep = view_per_endpoint(rows)` 후 `view_external(pairs,
ext_flag, per_ep)`를 부른다. 그리고 `import scan`이 `view_per_endpoint()` 본문 안에 있어
kn_estimator가 없으면 `main()` 전체가 죽는다. 해체:

| 데이터 | kn_estimator 의존 | 이사처 |
|---|---|---|
| `per_ep` | **없음** (meta의 `E#`만) | `views/_ep_attribution.py` — 뷰 C·D 공유 |
| `pairs` (w vs cost) | 있음 | 뷰 C 전용 |
| `ext_flag` | **있음, 대체 출처 없음** | 뷰 D에서 그 줄만 생략 |

- [ ] **Step 1: 실패하는 테스트 추가**

```python
def test_req004_token_stats_cli_byte_identical(repo, sut, tmp_path):
    """REQ-004 (P1): 신규 CLI가 세션1 골든을 byte-identical 재현."""
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "token-stats.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "session1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert out.read_bytes() == (GOLDEN / "token-stats.session1.md").read_bytes()
```

```python
# tests/unit/test_ep_attribution.py
"""REQ-014 — per_ep 계산은 kn_estimator와 무관해야 한다."""
import sys

from tokenstats.views import _ep_attribution


def test_per_endpoint_costs_does_not_import_scan(monkeypatch, repo):
    """kn_estimator를 import 불가로 막아도 per_ep 계산은 동작한다."""
    monkeypatch.setitem(sys.modules, "scan", None)   # import 시 ImportError 유발
    prior = repo / "results" / "prior-e44fa24"
    keys = ["GET /a"] * 8
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=prior / "runs", keys=keys,
        run_ids=["per_endpoint-n8-r1"])
    assert per_ep, "E# meta에서 EP별 비용이 나와야 한다"
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_golden.py tests/unit/test_ep_attribution.py -v`
Expected: FAIL — `No module named tokenstats.cli_token`

- [ ] **Step 3: `_ep_attribution.py` 분리**

`token_stats.view_per_endpoint()`의 앞부분(서브에이전트 meta 순회)만 떼어낸다:

```python
# tokenstats/views/_ep_attribution.py
"""엔드포인트별 비용 귀속 — 서브에이전트 meta의 E# 기준.

kn_estimator에 의존하지 않는다. 뷰 C(w 대비 분석)와 뷰 D(스텁 유무 비교)가
공유하므로, 여기가 kn_estimator에 묶이면 뷰 C 부재 시 뷰 D까지 죽는다.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

from tokenstats.core.pricing import msg_cost, resolve_model


def per_endpoint_costs(runs: Path, keys: list[str], run_ids: list[str]):
    """(per_ep, per_ep_out) — key -> run_id -> 비용/output."""
    per_ep = defaultdict(lambda: defaultdict(float))
    per_ep_out = defaultdict(lambda: defaultdict(float))
    for run_id in run_ids:
        sub = Path(runs) / run_id / "transcript" / "subagents"
        if not sub.is_dir():
            continue
        for meta_f in sub.glob("agent-*.meta.json"):
            meta = json.loads(meta_f.read_text())
            m = re.match(r"E(\d)\b", meta.get("description", ""))
            if not m:
                continue
            key = keys[int(m.group(1)) - 1]
            agg_f = meta_f.with_name(meta_f.stem.replace(".meta", "") + ".jsonl")
            seen, cost, out_t = set(), 0.0, 0
            for line in agg_f.read_text().splitlines():
                rec = json.loads(line)
                if rec.get("type") != "assistant":
                    continue
                message = rec.get("message") or {}
                if message.get("id") in seen:
                    continue
                seen.add(message.get("id"))
                usage = message.get("usage") or {}
                # legacy 동작 보존: 'opus' 포함 여부만 보고 나머지는 sonnet
                model = "opus" if "opus" in (message.get("model") or "") else "sonnet"
                cost += msg_cost(usage, model)
                out_t += usage.get("output_tokens", 0)
            per_ep[key][run_id] += cost
            per_ep_out[key][run_id] += out_t
    return per_ep, per_ep_out
```

> `resolve_model`이 아니라 legacy의 `"opus" if "opus" in model else "sonnet"`을 그대로
> 쓴다. 미묘하게 다르다(haiku가 sonnet으로 falls back) — 골든 보존이 우선이다.

- [ ] **Step 4: 뷰 모듈 이식 + `cli_token.py` 작성**

`view_stage`/`view_artifacts`/`view_per_endpoint`/`view_external`을 각 모듈로 옮긴다.
전역 상수를 인자로 바꾸고, 하드코딩 run_id를 `profile.view_groups`에서 읽는다.
**정적 산문은 이 task에서 아직 지우지 않는다** — P3(Task 11)의 일이다.

```python
# tokenstats/cli_token.py
"""token-stats — 다중 뷰 토큰 사용량 통계."""
import argparse
import sys
from pathlib import Path

from tokenstats.core.ledger import load_ledger
from tokenstats.core.profile import ProfileNotFound, builtin_names, load_profile
from tokenstats.views import a_stage, b_artifacts, c_endpoint, d_external
from tokenstats.core.endpoints import load_endpoints


def _parse_args(argv):
    ap = argparse.ArgumentParser(prog="token-stats",
                                 description="실험 산출물에서 다중 뷰 토큰 사용량 통계를 추출한다")
    ap.add_argument("--ledger", required=True, type=Path)
    ap.add_argument("--runs", required=True, type=Path)
    ap.add_argument("--endpoints", required=True, type=Path)
    ap.add_argument("--sut", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--profile", default=None,
                    help=f"프로파일 이름({', '.join(builtin_names())}) 또는 TOML 경로")
    ap.add_argument("--reps", nargs="+", type=int, default=None)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    try:
        profile = load_profile(args.profile)
    except ProfileNotFound as e:
        print(str(e), file=sys.stderr)
        return 2
    rows = load_ledger(args.ledger)
    keys, eps = load_endpoints(args.endpoints)

    parts = [...]   # legacy main()의 헤더 그대로
    parts += a_stage.render(rows, args.runs, profile)
    parts += b_artifacts.render(args.runs, profile)

    c_lines, c_data = c_endpoint.render(
        runs=args.runs, sut=args.sut, keys=keys, eps=eps, profile=profile)
    parts += c_lines + [""]
    parts += d_external.render(
        runs=args.runs, profile=profile, keys=keys,
        per_ep=(c_data or {}).get("per_ep") or c_endpoint.ep_costs_only(args.runs, keys, profile),
        ext_flag=(c_data or {}).get("ext_flag"))   # None이면 그 줄만 생략
    parts += [...]  # legacy 한계 섹션 그대로

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(parts) + "\n")
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`pyproject.toml`:

```toml
[project.scripts]
stage-stats = "tokenstats.cli_stage:main"
token-stats = "tokenstats.cli_token:main"
```

- [ ] **Step 5: 테스트 — byte-identical 확인**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests -v
```

Expected: all passed (세션1 골든 byte-identical 포함)

- [ ] **Step 6: legacy 제거 + P0 AC 대체**

```bash
git rm tools/token_stats.py
```

`tests/test_golden.py`에서 `test_req004_token_stats_session1_byte_identical`(P0 legacy AC)와
`tests/conftest.py`의 `session1_root` 픽스처를 제거한다 — CLI AC가 대체했고, 가짜 루트가
더 이상 필요 없다(경로를 인자로 주므로). **이게 이 작업의 성과다.**

Run: `.venv/bin/python -m pytest tests -v`
Expected: all passed

- [ ] **Step 7: 커밋**

```bash
git add -A
git commit -m "refactor: port token_stats to tokenstats.cli_token, decouple view C/D (REQ-001,004,012,014,027)

세션1 골든이 여전히 byte-identical이다.

뷰 D가 뷰 C의 반환값(ext_flag)을 먹고 import scan이 함수 본문에 있어
kn_estimator 부재 시 main() 전체가 죽었다. per_ep 계산(meta의 E#만 쓰는,
kn_estimator와 무관한 로직)을 _ep_attribution.py로 독립시켜 두 뷰가
공유하게 한다. ext_flag만 뷰 C 의존으로 남는다.

session1_root 가짜 루트 픽스처를 제거했다 — 경로를 인자로 주므로 더 이상
필요 없다. 이게 독립화의 성과다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 8: kn_estimator vendoring + 어댑터 (P1)

**REQ-IDs:** REQ-013

**Files:**
- Create: `tokenstats/vendor/__init__.py`, `tokenstats/vendor/kn_estimator/` (이동)
- Modify: `tokenstats/views/c_endpoint.py`
- Create: `tests/test_optional_dep.py`
- Delete: `tools/kn_estimator/`

**Interfaces:**
- Consumes: `tokenstats.core.endpoints`
- Produces:
  - `tokenstats.views.c_endpoint.load_build_slices() -> tuple[Callable | None, str | None]`
    — 성공 `(fn, None)`, 실패 `(None, reason)`. **양 경로가 같은 arity**다.

**숨은 결합**: vendored `scan.py:15-16`은 `sys.path.insert(0, HERE.parent.parent /
"harness")` 후 `import endpoints`를 한다 — 저장소 레이아웃을 가정한다. `harness/`는
Task 6에서 지웠으므로 그대로 두면 뷰 C가 "생략"이 아니라 `ImportError`로 크래시한다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# tests/test_optional_dep.py
"""REQ-013 — kn_estimator는 optional 의존이다."""
import subprocess
import sys
from pathlib import Path

from conftest import PY, run


def test_req013_view_c_skipped_without_kn_estimator(repo, sut, tmp_path, monkeypatch):
    """kn_estimator를 import 불가로 만들어도 뷰 C만 생략되고 나머지는 정상."""
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "r.md"
    # sitecustomize로 vendored kn_estimator import를 차단한 환경에서 실행
    blocker = tmp_path / "sitecustomize.py"
    blocker.write_text(
        "import sys\n"
        "class _Block:\n"
        "    def find_module(self, name, path=None):\n"
        "        if 'kn_estimator' in name: return self\n"
        "    def load_module(self, name):\n"
        "        raise ImportError('blocked for test')\n"
        "sys.meta_path.insert(0, _Block())\n")
    env = {"PYTHONPATH": str(tmp_path)}
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_token",
         "--ledger", str(prior / "run_ledger.jsonl"),
         "--runs", str(prior / "runs"),
         "--endpoints", str(prior / "endpoints.json"),
         "--sut", str(sut), "--profile", "session1",
         "--out", str(out)],
        cwd=repo, capture_output=True, text=True,
        env={**dict(__import__("os").environ), **env})
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "kn_estimator" in text, "생략 사유가 리포트에 명시돼야 한다"
    assert "## A." in text and "## B." in text, "뷰 A·B는 정상 렌더돼야 한다"


def test_req013_load_build_slices_returns_same_arity_both_paths():
    """성공/실패 경로의 반환 타입이 같아야 호출부가 언패킹할 수 있다."""
    from tokenstats.views.c_endpoint import load_build_slices
    fn, reason = load_build_slices()
    assert (fn is None) != (reason is None), "정확히 하나만 None이어야 한다"
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_optional_dep.py -v`
Expected: FAIL

- [ ] **Step 3: vendoring**

```bash
mkdir -p tokenstats/vendor
git mv tools/kn_estimator tokenstats/vendor/kn_estimator
printf '"""Vendored 서드파티 사본. 이웃 세션(../kn-estimator)에서 독립화가 병행 중이라\n인터페이스 계약만 유지하고 내용은 수정하지 않는다."""\n' > tokenstats/vendor/__init__.py
```

vendored `scan.py`의 `sys.path.insert` 두 줄은 **그대로 둔다** — 어댑터가
`sys.modules`를 선주입해 그 import를 무력화한다. 사본을 고치면 upstream과 갈라진다.

- [ ] **Step 4: 어댑터 구현**

`tokenstats/views/c_endpoint.py` 상단에 추가:

```python
def load_build_slices():
    """kn_estimator.scan.build_slices를 가져온다.

    vendored scan.py는 `sys.path.insert(..., "harness")` 후 `import endpoints`를 한다
    (저장소 레이아웃 가정). harness/ 는 core/endpoints.py로 이관돼 사라졌으므로,
    같은 이름의 모듈을 sys.modules에 미리 넣어 그 import를 충족시킨다.
    사본 자체는 고치지 않는다 — 이웃 세션의 upstream과 갈라지지 않기 위해서다.

    반환: (build_slices | None, reason | None) — 양 경로 동일 arity.
    """
    try:
        import sys

        from tokenstats.core import endpoints as _core_ep
        sys.modules.setdefault("endpoints", _core_ep)
        from tokenstats.vendor.kn_estimator import scan
        return scan.build_slices, None
    except Exception as e:
        return None, f"kn_estimator 사용 불가: {e}"
```

호출부:

```python
    build_slices, reason = load_build_slices()
    if build_slices is None:
        return ([f"## C. 엔드포인트별 비용 · SUT 코드 사이즈(w) 대비", "",
                 f"> **생략** — {reason}", ""], None)
```

- [ ] **Step 5: 테스트 통과 확인**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests -v
```

Expected: all passed — 골든(kn_estimator 있는 양성 경로)과 부재 경로 둘 다

- [ ] **Step 6: `sys.modules` 사용처가 하나뿐인지 확인 (REQ-012)**

```bash
grep -rn "sys.modules" tokenstats/ --include=*.py
```

Expected: `views/c_endpoint.py` 한 줄만. 그 위에 사유 주석이 있어야 한다.

- [ ] **Step 7: 커밋**

```bash
git add -A
git commit -m "refactor: vendor kn_estimator behind an adapter (REQ-013)

vendored scan.py는 sys.path.insert 후 'import endpoints'로 저장소 레이아웃을
가정한다. harness/를 이관·삭제했으므로 그대로 두면 뷰 C가 '생략'이 아니라
ImportError로 크래시한다. sys.modules에 core.endpoints를 선주입해 충족시킨다.

사본 자체는 고치지 않는다 — 이웃 세션(../kn-estimator)의 독립화 upstream과
갈라지지 않기 위해서다. 계약은 build_slices(root, eps) 한 함수뿐이다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 9: 빈 선택 가드 + 종료코드 규약 (P2)

**REQ-IDs:** REQ-005, REQ-008, REQ-009, REQ-010, REQ-011

**Files:**
- Create: `tokenstats/core/dataset.py`
- Modify: `tokenstats/cli_stage.py`, `tokenstats/cli_token.py`
- Modify: `tokenstats/views/*.py` (생략 사유 반환)
- Create: `tests/test_guards.py`

**Interfaces:**
- Consumes: `tokenstats.core.profile.Profile`
- Produces:
  - `tokenstats.core.dataset.autodetect(runs, ledger=None) -> dict` — 실재하는
    variant/rep/role/model
  - `tokenstats.core.dataset.SelectionEmpty(Exception)` — `.diagnostic() -> str`
  - `tokenstats.core.dataset.check_selection(profile, runs, reps) -> None` — 0건이면
    `SelectionEmpty`

**종료코드 규약** (두 CLI 공통):

| 상황 | 코드 |
|---|---|
| 전부 산출 / 일부 뷰 생략(사유 명시) | 0 |
| 선택된 run 0건 | 2 |
| 입력 경로 부재·손상 | 2 |

**진단은 run_id 수준으로 낸다.** arm 교집합은 0이 아니다 — rv3와 세션1은
`{flat, flat_template}`를 공유한다. 0인 것은 run_id다(`flat-n8-r1` vs `flat-n8-r41`).
"arm 교집합 0"이라고 쓰면 거짓 진단이다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# tests/test_guards.py
"""REQ-005/008/009/010/011 — 가드와 종료코드."""
from conftest import run


def test_req005_token_stats_survives_rv3(repo, sut, tmp_path):
    """REQ-005: rv3 데이터에서 ZeroDivisionError로 죽지 않는다 (HANDOFF §3-2 개선 1호)."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "ZeroDivisionError" not in p.stderr
    assert "ValueError" not in p.stderr
    text = out.read_text()
    assert "## A." in text, "rv3에도 flat/flat_template이 있으므로 뷰 A는 렌더된다"
    # rv3엔 per_endpoint arm이 없다 → 뷰 C·D 생략 + 사유
    assert "생략" in text


def test_req010_skip_reasons_in_body_and_stderr(repo, sut, tmp_path):
    """REQ-010: 조용한 생략 금지 — 사유가 본문과 stderr 양쪽에."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(out)], cwd=repo)
    assert "생략" in out.read_text()
    assert "생략" in p.stderr or "skip" in p.stderr.lower()


def test_req009_profile_mismatch_exits_2_with_runid_diagnostic(repo, sut, tmp_path):
    """REQ-009: rv3 데이터 + session1 프로파일 → exit 2 + run_id 수준 진단."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 2
    assert not out.exists(), "리포트를 만들면 안 된다"
    assert "batched-n8-r1" in p.stderr, "기대한 run_id를 보여야 한다"
    assert "flat-n8-r41" in p.stderr, "실재하는 run_id를 보여야 한다"
    # arm 교집합은 실제로 2건({flat, flat_template})이므로 거짓 진단 금지
    assert "arm 교집합" not in p.stderr


def test_req009_stage_stats_also_exits_2(repo, sut, tmp_path):
    """REQ-009: 종료코드 규약은 두 CLI 공통이다."""
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2


def test_req011_exit_code_matrix_missing_path(repo, sut, tmp_path):
    """REQ-011: 입력 경로 부재 → exit 2 + 어느 경로가 왜 실패했는지."""
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(tmp_path / "nope"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2
    assert "nope" in p.stderr


def test_req008_autodetect_without_profile(repo, sut, tmp_path):
    """REQ-008: --profile 없이도 동작하고 보류된 판정을 밝힌다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--reps", "41",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "보류" in text, "의미론이 필요한 판정을 보류했음을 밝혀야 한다"
    # 자동탐지는 존재하는 셀만 렌더 → sonnet 열이 없다
    assert "flat/sonnet" not in text
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_guards.py -v`
Expected: 대부분 FAIL

- [ ] **Step 3: `dataset.py` 구현**

```python
# tokenstats/core/dataset.py
"""데이터셋 자동탐지와 선택 검증."""
from collections import Counter
from pathlib import Path

from tokenstats.core.ledger import load_ledger


class SelectionEmpty(Exception):
    def __init__(self, expected: list[str], actual: list[str], profile_name: str):
        self.expected, self.actual, self.profile_name = expected, actual, profile_name
        super().__init__(self.diagnostic())

    def diagnostic(self) -> str:
        # 진단은 run_id 수준으로 낸다 — arm은 겹칠 수 있다(rv3 ∩ session1 =
        # {flat, flat_template}). 0인 것은 run_id다.
        lines = [
            "선택된 run 0건 — 리포트를 생성하지 않습니다.",
            f"  프로파일 '{self.profile_name}'이 기대한 run_id: "
            f"{', '.join(self.expected[:5])}{' …' if len(self.expected) > 5 else ''}"
            f"  (총 {len(self.expected)}건)",
            f"  runs/에 실재하는 run_id 표본: "
            f"{', '.join(self.actual[:5])}{' …' if len(self.actual) > 5 else ''}"
            f"  (총 {len(self.actual)}건)",
            "  교집합: 0건",
        ]
        exp_arms = {r.rsplit("-n", 1)[0] for r in self.expected}
        act_arms = {r.rsplit("-n", 1)[0] for r in self.actual}
        shared = exp_arms & act_arms
        if shared:
            lines.append(
                f"  힌트: arm은 {{{', '.join(sorted(shared))}}}가 겹치나 rep 대역이 다릅니다. "
                f"--profile 또는 --reps를 확인하십시오.")
        return "\n".join(lines)


def check_selection(profile, runs: Path, reps: list[int]) -> None:
    """선택된 run이 0건이면 SelectionEmpty."""
    expected = [profile.run_id(c, r) for c in profile.cells for r in reps]
    actual = sorted(p.name for p in Path(runs).iterdir() if p.is_dir())
    if not set(expected) & set(actual):
        raise SelectionEmpty(expected, actual, profile.name)


def autodetect(runs: Path, ledger: Path | None = None) -> dict:
    """실재하는 variant/rep/role/model. 프로파일 없을 때의 폴백."""
    info = {"run_ids": sorted(p.name for p in Path(runs).iterdir() if p.is_dir())}
    if ledger and Path(ledger).exists():
        rows = load_ledger(ledger)
        info["variants"] = sorted({r["variant"] for r in rows})
        info["roles"] = sorted({r.get("role") for r in rows if r.get("role")})
        info["reps"] = sorted({r["rep"] for r in rows if "rep" in r})
    return info
```

- [ ] **Step 4: CLI에 가드 연결**

두 CLI의 `main()`에 공통으로:

```python
    for label, p in (("--runs", args.runs), ("--endpoints", args.endpoints),
                     ("--sut", args.sut)):
        if not p.exists():
            print(f"{label} 경로가 없습니다: {p}", file=sys.stderr)
            return 2
    ...
    try:
        check_selection(profile, args.runs, reps)
    except SelectionEmpty as e:
        print(e.diagnostic(), file=sys.stderr)
        return 2
```

그리고 `token_stats.py:316`의 div/0을 고친다:

```python
        # legacy: rt/(rt+gen_total) — 둘 다 0이면 ZeroDivisionError (HANDOFF §3-2)
        denom = rt + gen_total
        if denom:
            out.append(f"- 생성(write) 합계 ≈ {gen_total/1000:.0f}K vs 추론/탐색 "
                       f"{rt/1000:.0f}K — output의 {rt/denom:.0%}가 산출물이 아닌 "
                       f"오케스트레이션·추론에 쓰임")
```

`:388`의 `min()`도:

```python
    if not rows_c:
        return ([f"## C. …", "", "> **생략** — EP 귀속 표본 0건 "
                 "(per_endpoint 토폴로지 arm이 이 데이터셋에 없습니다)", ""], None)
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests -v`
Expected: all passed — **골든 2개도 여전히 byte-identical이어야 한다**

- [ ] **Step 6: 커밋**

```bash
git add -A
git commit -m "feat: empty-selection guards and exit-code contract (REQ-005,008,009,010,011)

HANDOFF §3-2의 개선 1호: token_stats가 rv3 루트에서 ZeroDivisionError로
죽던 것을 고친다. rt+gen_total==0 분기와 빈 rows_c의 min() ValueError.

진단은 run_id 수준으로 낸다 — arm 교집합은 0이 아니다(rv3 ∩ session1 =
{flat, flat_template}). 0인 것은 run_id다. 'arm 교집합 0'은 거짓 진단이다.

조용한 생략 금지: 데이터 부족으로 뷰를 건너뛰면 본문과 stderr 양쪽에
사유를 남긴다. 이 도구의 존재 이유가 조용한 생략 탐지이므로.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 10: stats.json 산출 (P3)

**REQ-IDs:** REQ-016

**Files:**
- Create: `tokenstats/core/numbers.py`
- Modify: `tokenstats/cli_stage.py`, `tokenstats/cli_token.py`, `tokenstats/views/*.py`
- Create: `tests/test_stats_json.py`
- Create: `tests/unit/test_numbers.py`

**Interfaces:**
- Consumes: 모든 뷰
- Produces:
  - `tokenstats.core.numbers.extract_table_numbers(md: str) -> list[str]` — 표 행과
    `α(실측) =` 줄만 대상으로 수치 토큰을 순서대로.
  - `stats.json` — design spec §4.2 스키마

`extract_table_numbers`는 **두 곳에서 쓰인다**: P3 이후의 골든 게이트(REQ-003/004)와
환각 가드(REQ-018). 한 구현을 공유해야 두 판정이 갈리지 않는다.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# tests/unit/test_numbers.py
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
```

```python
# tests/test_stats_json.py
"""REQ-016 — stats.json 계약."""
import json

from conftest import run


def test_req016_token_stats_emits_stats_json(repo, sut, tmp_path):
    prior = repo / "results" / "prior-e44fa24"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    data = json.loads(js.read_text())
    assert data["schema_version"] == 1
    assert data["tool"] == "token-stats"
    for view in ("A", "B", "C", "D"):
        assert "rendered" in data["views"][view]


def test_req016_stage_stats_emits_stats_json(repo, sut, tmp_path):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    data = json.loads(js.read_text())
    assert data["schema_version"] == 1
    assert data["tool"] == "stage-stats"


def test_req016_skipped_view_records_reason(repo, sut, tmp_path):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    run(["-m", "tokenstats.cli_token",
         "--ledger", str(repo / "results" / "run_ledger.jsonl"),
         "--runs", str(repo / "results" / "runs"),
         "--endpoints", str(repo / "results" / "endpoints.json"),
         "--sut", str(sut), "--profile", "rv3",
         "--out", str(out), "--json", str(js)], cwd=repo)
    data = json.loads(js.read_text())
    assert data["views"]["C"]["rendered"] is False
    assert data["views"]["C"]["skipped_reason"]


def test_req016_attribution_marks_heuristic_vs_measured(repo, sut, tmp_path):
    prior = repo / "results" / "prior-e44fa24"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    run(["-m", "tokenstats.cli_token",
         "--ledger", str(prior / "run_ledger.jsonl"),
         "--runs", str(prior / "runs"),
         "--endpoints", str(prior / "endpoints.json"),
         "--sut", str(sut), "--profile", "session1",
         "--out", str(out), "--json", str(js)], cwd=repo)
    data = json.loads(js.read_text())
    groups = data["views"]["A"]["groups"]
    attrs = {g["label"]: g["attribution"] for g in groups}
    assert attrs["batched (스테이지당 1스폰)"] == "measured"
    assert any(v == "heuristic" for k, v in attrs.items() if "flat" in k)
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_numbers.py tests/test_stats_json.py -v`
Expected: FAIL

- [ ] **Step 3: `numbers.py` 구현**

```python
# tokenstats/core/numbers.py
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
```

- [ ] **Step 4: 각 뷰가 `view_data` dict를 함께 반환하게 하고 CLI가 조립**

각 뷰 `render()`가 `(md_lines, view_data)`를 반환하도록 통일하고, CLI가:

```python
    stats = {
        "schema_version": 1,
        "tool": "token-stats",
        "dataset": {"name": profile.name, "ledger": str(args.ledger),
                    "runs": str(args.runs), "profile": profile.name},
        "selection": {"arms": [c.arm for c in profile.cells], "reps": reps,
                      "n": profile.n},
        "views": {"A": a_data, "B": b_data, "C": c_data, "D": d_data},
        "warnings": warnings,
        "limits": limits,
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(stats, ensure_ascii=False, indent=2))
```

생략된 뷰는 `{"rendered": False, "skipped_reason": reason}`.

- [ ] **Step 5: 테스트 통과 + 골든 유지 확인**

Run: `.venv/bin/python -m pytest tests -v`
Expected: all passed — **골든은 여전히 byte-identical**(아직 산문을 안 지웠으므로)

- [ ] **Step 6: 커밋**

```bash
git add -A
git commit -m "feat: emit stats.json from both CLIs (REQ-016)

표에 렌더된 모든 수치를 기계가 읽을 수 있게 낸다. 서술기는 md를 재파싱하지
않고 이 JSON만 읽으며, 환각 가드의 허용 집합도 여기서 나온다.

rendered:false + skipped_reason으로 생략을 데이터 층에도 남긴다.
attribution(measured|heuristic)은 서술기가 '실측'과 '추정'을 뒤섞어 말하지
않게 하려는 것이다 — 지금은 md 주석으로만 있어 기계가 못 읽는다.

core/numbers.py의 extract_table_numbers는 골든 게이트와 환각 가드가
공유한다 — 두 판정이 갈리면 안 된다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 11: 정적 산문 제거 + 게이트 전환 (P3)

**REQ-IDs:** REQ-015, REQ-003 (P3 AC), REQ-004 (P3 AC), REQ-025

**Files:**
- Modify: `tokenstats/views/a_stage.py`, `c_endpoint.py` (정적 산문 삭제)
- Modify: `tests/test_golden.py` (byte-identical → 표 수치 순서열)
- Create: `docs/reports/2026-07-16-session1-token-stats-해설.md`
- Create: `tests/test_no_false_claims.py`

**Interfaces:**
- Consumes: `tokenstats.core.numbers.extract_table_numbers`
- Produces: 없음

**이것이 이 프로젝트의 본체다.** `view_stage()`의 "뷰 A 종합 해설"과 `view_per_endpoint()`의
"해설: 코드 크기와 비용은 거의 무관하다"는 계산값이 아니라 소스에 타이핑된 문자열이다.
rv3 원장엔 `batched`도 `per_endpoint`도 없는데 그 arm들의 수치를 단언한다.

**보존 의무**: 그 산문에는 사람이 트랜스크립트를 읽고 내린 인과 해석이 들어 있다.
도구에서 지우되 **문장 그대로** 리포트 문서로 옮긴다(REQ-025).

- [ ] **Step 1: 실패하는 테스트 작성**

```python
# tests/test_no_false_claims.py
"""REQ-015 — 도구는 데이터에 없는 결론을 단언하지 않는다."""
from conftest import run


def test_req015_no_claims_about_absent_arms(repo, sut, tmp_path):
    """rv3엔 batched/per_endpoint arm이 없다 — 그 수치를 단언하면 안 된다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    # 이 문장들은 정적 문자열이었고, batched arm이 없는 rv3에서도 출력됐다
    assert "batched는 step3+step4가 83%" not in text
    assert "per_endpoint의 낭비는" not in text
    assert "step2b(35배)" not in text
```

`tests/test_golden.py`의 두 골든 테스트를 표 수치 순서열 비교로 바꾼다:

```python
from tokenstats.core.numbers import extract_table_numbers


def test_req003_stage_stats_table_numbers_match_golden(repo, sut, tmp_path):
    """REQ-003 (P3): 산문은 빠졌지만 표의 수치는 골든과 동일하다.

    골든 파일은 갈아끼우지 않는다 — 산문 있는 골든과 산문 없는 출력을 표 행
    한정으로 비교해 일치하는 것이 '수치는 그대로, 산문만 빠졌다'의 증명이다.
    """
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert (extract_table_numbers(out.read_text())
            == extract_table_numbers((GOLDEN / "stage-stats.rv3.md").read_text()))
```

(`token-stats` 쪽도 동일 형태로.)

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_no_false_claims.py -v`
Expected: FAIL — 아직 정적 산문이 있다

- [ ] **Step 3: 해설을 리포트 문서로 이관 (지우기 전에!)**

`docs/reports/2026-07-16-session1-token-stats-해설.md` 생성. **문장을 그대로 옮긴다.**

```markdown
# 세션1 토큰 통계 해설

> 대상 데이터: `results/prior-e44fa24/` (세션1, 12암, n=8, r1~r3)
> 대응 리포트: `results/token-stats.md` (시딩 커밋본)
> 이 문서는 사람이 트랜스크립트를 읽고 내린 **인과 해석**이다. 도구는 수치·표만
> 산출하며 이런 결론을 단언하지 않는다 — 도구에 박아두면 다른 데이터셋에 물렸을 때
> 거짓이 되기 때문이다(실제로 그랬다).

## 뷰 A 종합 해설

- **어느 토폴로지든 저작 단계가 지배한다**: batched는 step3+step4가 83%, flat은
  step4(준비 read 포함)가 ~71%, per_endpoint도 step3+step4가 55%. 절감 노력이
  토폴로지가 아니라 저작 단계 자체(→템플릿화)로 향해야 하는 이유의 단계별 증거다.
- **per_endpoint의 낭비는 모든 단계에서 균등하게 발생하지 않는다**: batched 대비
  step2b(35배)·step5(10배)·step2(16배)처럼 '엔드포인트마다 반복된 가벼운 단계'의
  증폭이 크다 — 고정 스폰 오버헤드가 단계 수×엔드포인트 수만큼 곱해진 결과.
- **tiering의 절감 위치가 정확히 보인다**: haiku로 내린 step0/1/5가 $1.6→$0.16으로
  줄었고 저작 단계(step3/4)는 유지 — 의도한 대로 동작했다는 단계 수준 검증.
- **template의 구조 전환**: flat의 'step4 71%'가 template에서는 'spec 작성 82% +
  렌더 17%'로 재편된다. 저작이 사라진 게 아니라 **컴팩트한 spec 작성으로 압축**되고,
  Java/SQL 본문 생성은 토큰 0의 렌더러가 맡는다.

## 뷰 C 해설: 코드 크기와 비용은 거의 무관하다

(원문의 1·2·3 항목과 kn-estimator 함의 문단을 그대로 옮긴다 —
`git show <시딩커밋>:tools/token_stats.py` 의 `view_per_endpoint` 참조.)
```

- [ ] **Step 4: 정적 산문 삭제**

`views/a_stage.py`에서 `"### 뷰 A 종합 해설"` 블록 전체를 지운다.
`views/c_endpoint.py`에서 `"### 해설: 코드 크기와 비용은 거의 무관하다"` 이하의
**정적 문장**을 지운다. 단 **계산되는 부분은 남긴다**:

```python
        # 남긴다 — 이건 실측값에서 계산된다
        out += ["", f"- log-log 탄성 α={beta:.2f}, r={r:.2f} (n={len(pairs)})", ""]
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests -v`
Expected: all passed — 표 수치 순서열이 골든과 일치하고, 거짓 주장이 사라졌다

- [ ] **Step 6: 커밋**

```bash
git add -A
git commit -m "feat!: remove static interpretive prose from tools (REQ-015, REQ-025)

BREAKING: 리포트에서 해석 산문이 빠진다. 표의 수치는 그대로다.

token_stats의 '뷰 A 종합 해설'은 계산값이 아니라 소스에 타이핑된 문자열이었다.
rv3 원장엔 batched도 per_endpoint도 없는데 그 arm들의 수치를 단언했다 —
경로만 파라미터화했다면 이 결함은 더 위험해졌을 것이다(임의 데이터셋에서
거짓 리포트 양산).

게이트를 byte-identical → 표 수치 순서열 동일로 전환한다. 골든 파일은
갈아끼우지 않는다 — 산문 있는 골든과 산문 없는 출력을 표 행 한정으로 비교해
일치하는 것이 '수치는 그대로, 산문만 빠졌다'의 증명이다.

원 해설은 사람의 인과 해석이라 자동 재생성이 불가능하므로 문장 그대로
docs/reports/ 로 이관해 보존한다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 12: LLM 서술기 + 환각 가드 (P4)

**REQ-IDs:** REQ-017, REQ-018, REQ-019

**Files:**
- Create: `tokenstats/narrate/__init__.py`, `runner.py`, `verify.py`
- Create: `tokenstats/cli_narrate.py`
- Create: `tests/test_narrate.py`, `tests/unit/test_verify.py`
- Modify: `pyproject.toml`

**Interfaces:**
- Consumes: `tokenstats.core.numbers.extract_table_numbers`
- Produces:
  - `tokenstats.narrate.verify.build_allowed(stats: dict) -> set[str]` — 리프 수치의
    모든 표현형
  - `tokenstats.narrate.verify.verify(prose: str, stats: dict) -> list[tuple[str, int]]`
    — 위반 `(token, line_no)` 목록. 빈 리스트면 통과.
  - `tokenstats.narrate.runner.run_runner(name: str, prompt: str) -> str` — stdout
  - `tokenstats.narrate.runner.RunnerFailed(Exception)`
  - 콘솔 스크립트 `tokenstats-narrate`

**종료코드**: 0 통과 / **1** 가드 위반 / **2** 입력 문제 / **3** 러너 실패.
가드 위반과 러너 실패를 구분하는 이유: 전자는 프롬프트·모델 문제, 후자는 환경 문제다.

**가드는 보수적으로 실패한다.** 오탐(멀쩡한 산문 반려)은 프롬프트를 고치면 되지만,
미탐(거짓 숫자 통과)은 이 설계의 존재 이유를 무너뜨린다.

- [ ] **Step 1: 실패하는 유닛 테스트 작성**

```python
# tests/unit/test_verify.py
"""REQ-018 — 환각 가드."""
from tokenstats.narrate.verify import verify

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
```

- [ ] **Step 2: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_verify.py -v`
Expected: FAIL

- [ ] **Step 3: `verify.py` 구현**

```python
# tokenstats/narrate/verify.py
"""환각 가드 — 산문이 인용한 수치가 stats.json에 실재하는지 검증.

서술기가 숫자를 지어내면 '박제된 거짓 숫자' 병이 형태만 바꿔 재발한다.
보수적으로 실패한다: 오탐은 프롬프트를 고치면 되지만 미탐은 설계의 존재
이유를 무너뜨린다.
"""
import re

_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TOKEN_RE = re.compile(r"\$-?\d+\.?\d*|-?\d+\.?\d*[KM]\b|-?\d+\.?\d*%|-?\d+\.\d+|\b\d+\b")


def _leaf_numbers(obj):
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


def build_allowed(stats: dict) -> set[str]:
    """각 리프 수치가 리포트에 나타날 수 있는 모든 표현형."""
    allowed: set[str] = set()
    for value in _leaf_numbers(stats):
        allowed.add(f"{value:.2f}")
        allowed.add(f"${value:.2f}")
        allowed.add(f"{value:.0%}")
        allowed.add(f"{value*100:.0f}%")
        allowed.add(f"{value/1000:.1f}K")
        allowed.add(f"{value/1e6:.1f}M")
        allowed.add(f"{value/1000:.0f}K")
        if float(value).is_integer():
            allowed.add(str(int(value)))
        allowed.add(f"{value:.2f}".rstrip("0").rstrip("."))
    return allowed


def verify(prose: str, stats: dict) -> list[tuple[str, int]]:
    """(위반 토큰, 줄번호) 목록. 빈 리스트면 통과."""
    allowed = build_allowed(stats)
    violations: list[tuple[str, int]] = []
    for lineno, line in enumerate(prose.splitlines(), 1):
        scrubbed = _DATE_RE.sub(" ", line)          # 화이트리스트: 날짜
        for token in _TOKEN_RE.findall(scrubbed):
            if token in allowed:
                continue
            bare = token.lstrip("$").rstrip("%KM")
            try:
                if f"{float(bare):.2f}" in allowed:
                    continue
            except ValueError:
                pass
            violations.append((token, lineno))
    return violations
```

- [ ] **Step 4: `runner.py` + `cli_narrate.py` 구현**

```python
# tokenstats/narrate/runner.py
"""LLM 러너 — 비대화형 서브프로세스 1회 실행.

인증은 각 CLI의 기존 로그인 세션을 쓴다. 이 도구는 API 키를 읽지도 저장하지도
않는다.
"""
import shutil
import subprocess

RUNNERS = {
    "claude": lambda prompt: ["claude", "-p", prompt],
    "agy": lambda prompt: ["agy", "-p", prompt],
    "cursor-agent": lambda prompt: ["cursor-agent", "-p", prompt, "--model", "auto"],
    "gemini": lambda prompt: ["gemini", "-p", prompt],
}

TIMEOUT_S = 300


class RunnerFailed(Exception):
    pass


def run_runner(name: str, prompt: str) -> str:
    if name not in RUNNERS:
        raise RunnerFailed(f"알 수 없는 러너 '{name}'. 가능: {', '.join(RUNNERS)}")
    if shutil.which(name) is None:
        raise RunnerFailed(f"러너 '{name}' 가 이 머신에 없습니다 (PATH에서 못 찾음)")
    try:
        p = subprocess.run(RUNNERS[name](prompt), capture_output=True, text=True,
                           timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise RunnerFailed(f"러너 '{name}' 타임아웃 ({TIMEOUT_S}s)")
    if p.returncode != 0:
        raise RunnerFailed(f"러너 '{name}' 비0 종료({p.returncode}): {p.stderr[:400]}")
    if not p.stdout.strip():
        raise RunnerFailed(f"러너 '{name}' 가 빈 출력을 냈습니다")
    return p.stdout
```

```python
# tokenstats/cli_narrate.py
"""tokenstats-narrate — stats.json에서 해설 산문을 생성한다 (옵셔널)."""
import argparse
import json
import sys
from pathlib import Path

from tokenstats.narrate.runner import RunnerFailed, run_runner
from tokenstats.narrate.verify import verify

PROMPT = """다음은 토큰 사용량 통계 도구가 산출한 기계 판독용 JSON이다.
이것을 읽고 한국어 해설 마크다운을 써라.

규칙 (엄수):
- **JSON에 있는 수치만 인용한다.** 없는 숫자를 지어내면 자동 검증에서 반려된다.
- attribution이 "heuristic"인 그룹은 '추정'임을 밝히고 "measured"와 뒤섞지 마라.
- rendered=false인 뷰는 그 사유를 언급하되 없는 데이터로 결론을 내지 마라.
- 수치의 나열이 아니라 **왜 그런가**의 해석을 써라.

JSON:
```json
{stats}
```
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tokenstats-narrate")
    ap.add_argument("--json", required=True, type=Path, help="도구가 낸 stats.json")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--runner", default="claude",
                    choices=["claude", "agy", "cursor-agent", "gemini"])
    ap.add_argument("--no-verify", action="store_true",
                    help="환각 가드를 끈다 (권장하지 않음)")
    args = ap.parse_args(argv if argv is not None else sys.argv[1:])

    if not args.json.exists():
        print(f"--json 경로가 없습니다: {args.json}", file=sys.stderr)
        return 2
    try:
        stats = json.loads(args.json.read_text())
    except json.JSONDecodeError as e:
        print(f"--json 파싱 실패: {e}", file=sys.stderr)
        return 2
    if stats.get("schema_version") != 1:
        print(f"schema_version 불일치: {stats.get('schema_version')} (1을 기대)",
              file=sys.stderr)
        return 2

    try:
        prose = run_runner(args.runner,
                           PROMPT.format(stats=json.dumps(stats, ensure_ascii=False)))
    except RunnerFailed as e:
        print(f"러너 실패: {e}", file=sys.stderr)
        return 3

    if not args.no_verify:
        violations = verify(prose, stats)
        if violations:
            print("환각 가드 위반 — stats.json에 없는 수치를 인용했습니다:",
                  file=sys.stderr)
            for token, lineno in violations:
                print(f"  line {lineno}: {token}", file=sys.stderr)
            return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(prose)
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`pyproject.toml`:

```toml
tokenstats-narrate = "tokenstats.cli_narrate:main"
```

- [ ] **Step 5: E2E 테스트 작성 (러너 없이도 도는 것 위주)**

```python
# tests/test_narrate.py
"""REQ-017/018/019 — 서술기.

실제 LLM 호출은 비결정적이고 느리므로, 러너를 가짜로 바꿔 가드와 격리를 검증한다.
실제 러너를 쓰는 E2E-6은 수동 확인 대상이다(아래 마지막 테스트, 기본 skip).
"""
import json
import os

import pytest

from conftest import run

STATS = {"schema_version": 1, "tool": "token-stats",
         "views": {"A": {"rendered": True, "groups": [
             {"label": "g", "stages": [{"stage": "step3", "cost_usd": 5.4321,
                                        "share": 0.41}]}]}}}


def test_req019_runner_failure_does_not_touch_artifacts(tmp_path):
    """REQ-019: 러너 실패는 서술 단계만 죽인다 — 3층 분리의 실질적 이득."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    report = tmp_path / "r.md"
    report.write_text("# 리포트\n| a | $5.43 |\n")
    before = report.read_bytes()

    p = run(["-m", "tokenstats.cli_narrate", "--json", str(js),
             "--out", str(tmp_path / "c.md"), "--runner", "gemini"], cwd=tmp_path)
    # gemini가 없거나 실패하면 3. 있으면 통과할 수도 있으니 3 또는 0.
    assert p.returncode in (0, 1, 3)
    assert report.read_bytes() == before, "리포트가 훼손되면 안 된다"


def test_req018_guard_rejects_fabricated_via_cli(tmp_path, monkeypatch):
    """REQ-018 (E2E-7): 조작 산문 → exit 1 + 위반 토큰 보고."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    fake = tmp_path / "fakerunner"
    fake.write_text("#!/bin/sh\necho 'step4가 99.9%를 차지한다.'\n")
    fake.chmod(0o755)
    # PATH 앞에 가짜 claude를 놓는다
    shim_dir = tmp_path / "bin"
    shim_dir.mkdir()
    (shim_dir / "claude").write_text("#!/bin/sh\necho 'step4가 99.9%를 차지한다.'\n")
    (shim_dir / "claude").chmod(0o755)
    env = dict(os.environ, PATH=f"{shim_dir}:{os.environ['PATH']}")
    import subprocess

    from conftest import PY
    p = subprocess.run([PY, "-m", "tokenstats.cli_narrate", "--json", str(js),
                        "--out", str(tmp_path / "c.md")],
                       cwd=tmp_path, capture_output=True, text=True, env=env)
    assert p.returncode == 1, p.stderr
    assert "99.9%" in p.stderr
    assert not (tmp_path / "c.md").exists(), "반려된 산문을 쓰면 안 된다"


@pytest.mark.skipif(not os.environ.get("TOKENSTATS_E2E_LLM"),
                    reason="실제 LLM 호출 — TOKENSTATS_E2E_LLM=1 일 때만")
def test_req017_narrate_generates_and_passes_guard(tmp_path):
    """REQ-017 (E2E-6): 실제 러너로 해설 생성 + 가드 통과."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS, ensure_ascii=False))
    p = run(["-m", "tokenstats.cli_narrate", "--json", str(js),
             "--out", str(tmp_path / "c.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "c.md").read_text().strip()
```

- [ ] **Step 6: 테스트 실행**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests -v
```

Expected: all passed (E2E-6은 skip)

- [ ] **Step 7: 실제 러너로 E2E-6 한 번 확인 (수동)**

```bash
TOKENSTATS_E2E_LLM=1 .venv/bin/python -m pytest tests/test_narrate.py -v -k req017
```

Expected: PASS. 실패하면 프롬프트가 가드를 못 넘긴 것이니 프롬프트를 조인다 —
**가드를 느슨하게 만들지 않는다.**

- [ ] **Step 8: 커밋**

```bash
git add -A
git commit -m "feat: optional LLM narrator with hallucination guard (REQ-017,018,019)

3층의 마지막. 도구는 수치만 내고, 서술기가 그 JSON을 읽어 해설을 쓴다.

환각 가드가 핵심이다: 서술기가 숫자를 지어내면 우리가 방금 없앤
'박제된 거짓 숫자' 병이 형태만 바꿔 재발한다. 인용 수치가 stats.json의
허용 집합(표시 정밀도 기준) ∪ 화이트리스트(날짜)에 속하는지 검증하고,
위반 시 exit 1로 반려한다. 보수적으로 실패한다 — 미탐은 설계의 존재
이유를 무너뜨리므로.

종료코드: 0 통과 / 1 가드 위반 / 2 입력 문제 / 3 러너 실패.
가드 위반과 러너 실패를 구분하는 이유는 전자가 프롬프트 문제, 후자가
환경 문제라 대응이 완전히 다르기 때문이다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 13: vtc 중복집계 수정 (P6)

**REQ-IDs:** REQ-020

**Files:**
- Create: `tests/fixtures/vtc_double_count/` (합성 run)
- Create: `tests/unit/test_vtc_glob.py`
- Modify: `tokenstats/stage/reconcile.py`

**Interfaces:**
- Consumes: `tokenstats.stage.reconcile`
- Produces: 없음

**왜 맨 뒤에 별도 커밋인가**: §3.2의 "리팩토링과 의도된 변경을 분리" 원칙을 버그 수정에도
적용한다. 이 수정은 데이터에 따라 수치를 바꾼다.

**왜 골든으로 검증 못 하나**: rv3엔 `vtc-red/`가 0건이라 수정 전후 출력이 같다. 반면
세션1 `batched-n8-r3`엔 8건이 실재해 이미 이중집계 중이다. 골든 조합(rv3×stage_stats)이
이 경로를 안 탄다. 그래서 합성 fixture가 유일한 검증 수단이다.

- [ ] **Step 1: 합성 fixture 만들기**

```bash
mkdir -p tests/fixtures/vtc_double_count/snapshot/artifacts/vtc-red
mkdir -p tests/fixtures/vtc_double_count/snapshot/artifacts/vtc-other
for i in 1 2 3; do echo "vtc red $i" > tests/fixtures/vtc_double_count/snapshot/artifacts/vtc-red/r$i.md; done
for i in 1 2;   do echo "vtc other $i" > tests/fixtures/vtc_double_count/snapshot/artifacts/vtc-other/o$i.md; done
```

`vtc-red/`에 3개, `vtc-other/`에 2개 → 정답은 **5**. 버그가 있으면 `vtc-red/*`(3) +
`vtc*/*`(5) = **8**이 된다.

- [ ] **Step 2: 실패하는 테스트 작성**

```python
# tests/unit/test_vtc_glob.py
"""REQ-020 — vtc glob 중복집계.

골든으로는 원리적으로 검증 불가하다: rv3엔 vtc-red/가 0건이라 수정 전후 출력이
같다. 세션1 batched-n8-r3엔 8건이 실재해 이미 이중집계 중이지만, 골든 조합
(rv3 × stage_stats)이 그 경로를 안 탄다. 합성 fixture가 유일한 검증 수단이다.
"""
from pathlib import Path

from tokenstats.stage.reconcile import count_step2b_artifacts

FIXTURE = Path(__file__).parent.parent / "fixtures" / "vtc_double_count"


def test_req020_vtc_dirs_counted_once():
    """vtc-red 3 + vtc-other 2 = 5. 버그가 있으면 8(=3+5)이 된다."""
    snap = FIXTURE / "snapshot"
    assert count_step2b_artifacts(snap) == 5


def test_req020_session1_batched_r3_is_the_live_case(repo):
    """이 버그는 잠복이 아니다 — 세션1 데이터에서 이미 살아 있다."""
    snap = repo / "results" / "prior-e44fa24" / "runs" / "batched-n8-r3" / "snapshot"
    red = list(snap.glob("artifacts/vtc-red/*"))
    wide = list(snap.glob("artifacts/vtc*/*"))
    assert len(red) == 8 and len(wide) == 8, "전제 확인: red ⊂ wide"
    assert count_step2b_artifacts(snap) == 8, "합집합이지 합이 아니다"
```

- [ ] **Step 3: 테스트 실행 — 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_vtc_glob.py -v`
Expected: FAIL — `count_step2b_artifacts` 미존재, 또는 8 대신 5를 기대하는데 8이 나옴

- [ ] **Step 4: 수정**

`tokenstats/stage/reconcile.py`에서 legacy의

```python
        "step2b": len(list(snap.glob("artifacts/vtc-red/*"))) + len(list(snap.glob("artifacts/vtc*/*"))),
```

를 아래 함수로 교체한다:

```python
def count_step2b_artifacts(snap: Path) -> int:
    """vtc-* 디렉터리의 산출물 수.

    legacy는 `vtc-red/*` + `vtc*/*` 를 더했는데, 후자가 전자를 포함하므로
    vtc-red 안의 파일이 두 번 세졌다 (세션1 batched-n8-r3에서 8건 실측).
    set으로 합집합을 취한다.
    """
    return len({p.resolve() for p in snap.glob("artifacts/vtc*/*")})
```

- [ ] **Step 5: 테스트 통과 + 골든 유지 확인**

Run: `.venv/bin/python -m pytest tests -v`
Expected: all passed — **rv3 골든은 무변화**(vtc-red가 0건이므로)

- [ ] **Step 6: 커밋**

```bash
git add -A
git commit -m "fix: count vtc artifacts once, not twice (REQ-020)

legacy는 artifacts/vtc-red/* 와 artifacts/vtc*/* 를 더했는데 후자가 전자를
포함해 vtc-red 안의 파일이 두 번 세졌다.

'잠복 버그'가 아니다 — 세션1 batched-n8-r3에 vtc-red 8건이 실재해 이미
이중집계 중이었다. rv3엔 vtc-red가 0건이라 골든 수치는 영향이 없고, 그래서
골든으로는 이 수정을 검증할 수 없다. 합성 fixture가 유일한 검증 수단이다.

리팩토링과 분리해 맨 뒤 별도 커밋으로 둔다 — 데이터에 따라 수치를 바꾸는
변경이므로 회귀와 섞이면 안 된다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 14: 문서 (P5)

**REQ-IDs:** REQ-023, REQ-024

**Files:**
- Create: `README.md`
- Create: `docs/stats-json-contract.md`
- Create: `docs/kn-estimator-contract.md`
- Create: `docs/profile-schema.md`
- Modify: `CLAUDE.md`

**Interfaces:**
- Consumes: 없음
- Produces: 없음

- [ ] **Step 1: `README.md` 작성**

전제조건 → 설치 → 실행 → 첫 결과가 끊김 없이 이어져야 한다. `legacy-sut/`가 저장소에
없다는 사실을 반드시 포함한다 — 이게 신규 사용자가 막히는 첫 지점이다.

```markdown
# token-stats

실험 run 원장·트랜스크립트에서 **단계별·산출물종류별 토큰 사용량**을 추출하는 통계 도구.

- `stage-stats` — 단계별(prestep, step0~5) 토큰·비용 + 마커-증거 대사(조용한 생략 탐지)
- `token-stats` — 다중 뷰(단계별 / 산출물 유형별 / EP별·코드크기 대비 / 외부연동 유무별)
- `tokenstats-narrate` — (옵셔널) 위 산출물의 JSON을 LLM에 물려 해설 생성

## 전제조건

- **Python 3.12 이상** (시스템 python3가 3.9면 부족하다)
- SUT 소스 트리 — `method_sizes`/`build_slices` 계산에 쓰인다.
  **이 저장소엔 포함돼 있지 않다**(gitignore된 핀 전용 클론). 별도로 준비해 `--sut`로
  경로를 넘긴다.

## 설치

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
```

## 첫 실행

```bash
.venv/bin/stage-stats \
  --runs results/runs \
  --endpoints results/endpoints.json \
  --sut /path/to/legacy-sut \
  --profile rv3 --reps 41 42 43 \
  --out results/stage-stats.md
```

→ `results/stage-stats.md` 생성. 미측정 셀에 대한 `WARNING`은 정상이다 —
rv3 실험에서 sonnet 셀을 측정하지 않았다는 사실을 그대로 보고하는 것이다.

```bash
.venv/bin/token-stats \
  --ledger results/prior-e44fa24/run_ledger.jsonl \
  --runs results/prior-e44fa24/runs \
  --endpoints results/prior-e44fa24/endpoints.json \
  --sut /path/to/legacy-sut \
  --profile session1 \
  --out results/token-stats.md --json results/token-stats.json
```

## 새 데이터셋 쓰기

프로파일 TOML 하나를 추가하면 된다 — 코드를 고치지 않는다.
`docs/profile-schema.md` 참조.

```bash
.venv/bin/token-stats --profile /path/to/my-dataset.toml ...
```

`--profile` 없이 돌리면 자동탐지만으로 동작하되, 의미론이 필요한 판정(어느 arm이
프리번들인지 등)은 보류하고 그 사실을 리포트에 밝힌다.

## 종료코드

| 코드 | 뜻 |
|---|---|
| 0 | 산출 완료 (일부 뷰 생략 시 사유 명시) |
| 2 | 선택된 run 0건, 또는 입력 경로 부재·손상 |

## 테스트

```bash
.venv/bin/python -m pytest tests -v
```

골든 테스트는 커밋본 리포트를 정답지로 삼아 회귀를 잡는다.
`TOKENSTATS_E2E_LLM=1`을 주면 실제 LLM을 호출하는 서술기 E2E도 돈다.
```

- [ ] **Step 2: 계약 문서 3종 작성**

`docs/stats-json-contract.md` — design spec §4.2의 스키마를 실제 산출물 기준으로 확정.
`docs/profile-schema.md` — TOML 필드표. **두 술어가 독립인 이유**를 반드시 적는다.
`docs/kn-estimator-contract.md` — `build_slices(root, eps)` 계약 + 어댑터가 필요한 이유.

- [ ] **Step 3: `CLAUDE.md` 갱신**

```markdown
# token-stats

실험 run 원장·트랜스크립트에서 단계별·산출물종류별 토큰 사용량을 추출하는 통계 도구.

**시작점: `README.md`** — 설치·실행·프로파일.
**설계 근거**: `docs/superpowers/specs/2026-07-16-tokenstats-standalone-design.md`
**요구사항**: `docs/superpowers/requirements/2026-07-16-tokenstats-standalone-requirements.md`

- 실행은 `python3.12` (시스템 python3=3.9는 부족). 테스트는 `.venv/bin/python -m pytest`.
- **골든 테스트가 이 저장소의 안전그물이다** — `tests/golden/`의 커밋본 리포트를 정답지로
  회귀를 잡는다. 수치가 바뀌면 그건 회귀이거나 의도된 변경이며, 후자라면 사유를 커밋에
  명시한다.
- 도구는 **수치·표만** 산출한다. 해석 산문은 `tokenstats-narrate`(옵셔널)나
  `docs/reports/`가 담당한다 — 도구에 결론을 박으면 다른 데이터셋에서 거짓이 된다.
```

- [ ] **Step 4: 신규 사용자 워크스루 (REQ-024)**

프로젝트 컨텍스트가 없는 서브에이전트에게 README만 주고 따라 하게 한다. 막히는 지점이
있으면 README를 고친다.

- [ ] **Step 5: 커밋**

```bash
git add -A
git commit -m "docs: README, contracts, and CLAUDE.md (REQ-023, REQ-024)

신규 사용자가 전제조건 → 설치 → 실행 → 첫 결과까지 막힘 없이 가게 한다.
legacy-sut/가 저장소에 없다는 사실을 전제조건에 명시한다 — 첫 막히는 지점이다.

계약 3종(stats.json, 프로파일 TOML, kn_estimator)을 문서화한다.
프로파일 문서엔 두 술어가 독립인 이유를 적는다 — 그걸 모르면 골든이 깨진다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 15: 추적 매트릭스 마감 + PR 게이트

**REQ-IDs:** (전체 검증)

**Files:**
- Modify: `docs/superpowers/requirements/2026-07-16-tokenstats-standalone-requirements.md`

- [ ] **Step 1: 전체 스위트 실행**

```bash
.venv/bin/python -m pytest tests -v
TOKENSTATS_E2E_LLM=1 .venv/bin/python -m pytest tests/test_narrate.py -v -k req017
```

- [ ] **Step 2: 매트릭스를 실제 결과로 갱신**

각 REQ의 Status를 🔴→🟢로 바꾸되, **테스트명을 실제 통과 테스트와 대조**한다.
불일치하면 실제 결과를 정답으로 보고 매트릭스를 고친다.

Coverage 줄을 갱신: `Coverage: 26/26 green (100%) — Could: 1 deferred(🔵)`

- [ ] **Step 3: 컨테이너·프로세스 누수 확인**

이 프로젝트는 컨테이너를 띄우지 않는다. 다만 서술기 E2E가 서브프로세스를 띄우므로:

```bash
pgrep -fl "claude -p" || echo "잔존 프로세스 없음 ✅"
```

- [ ] **Step 4: 커밋**

```bash
git add -A
git commit -m "docs: close traceability matrix at 100% coverage

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Self-Review 결과

**1. 스펙 커버리지** — 요구사항명세의 27개 대상 REQ 전부가 task에 매핑된다:

| REQ | Task |
|---|---|
| 001, 002 | 6, 7 |
| 003, 004 | 1(P0), 6·7(CLI), 11(P3 전환) |
| 005, 008, 009, 010, 011 | 9 |
| 006, 007, 026 | 5 |
| 012 | 3, 4, 6, 8 |
| 013 | 8 |
| 014 | 7 |
| 015, 025 | 11 |
| 016 | 10 |
| 017, 018, 019 | 12 |
| 020 | 13 |
| 021 | 6 |
| 022 | 2 |
| 023, 024 | 14 |
| 027 | 6, 7 |
| 028 | 🔵 연기 |

**2. 플레이스홀더** — Task 6 Step 3과 Task 7 Step 4는 "원본 로직을 옮긴다"는 서술 +
정확한 변환 규칙 목록으로 돼 있다. 원본 코드 459/484줄을 계획에 통째로 복사하는 것은
실익이 없어(그대로 옮기는 것이 요구사항이고 파일이 저장소에 있다) **변환 규칙을 빠짐없이
열거**하는 형태를 택했다. 계산에 관여하는 모든 변경점(전역→인자, 술어→프로파일 필드,
삭제 대상 2곳, 삭제 금지 2곳)이 명시돼 있다.

**3. 타입 일관성** — `load_build_slices()`는 Task 8에서 정의되고 Task 7의 `c_endpoint`가
쓴다. Task 7이 먼저 오므로 Task 7 시점에는 아직 `tools/kn_estimator`를 보는 상태이고,
Task 8이 vendor로 옮기며 어댑터를 넣는다. `render()`의 `(md_lines, view_data)` 튜플
계약은 Task 7에서 도입돼 Task 10이 `view_data`를 채운다 — 일관된다.
