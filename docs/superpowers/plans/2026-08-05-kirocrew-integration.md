# kirocrew 통합 구현 플랜 — 사용량 로그 어댑터 + ACP 라벨링 러너

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** kiro-stats에 kirocrew 사용량 로그 measured 층을, tokenstats-segment에
ACP 라벨링(크레딧 실측)을 추가한다 — kirocrew/ACP 부재 시 현행과 byte 동일.

**Architecture:** 새 모듈 `tokenstats/kiro/crew_ledger.py`(샤드 파싱)·
`tokenstats/kiro/crew_view.py`(집계·렌더)·`tokenstats/core/acp_runner.py`
(stdlib ACP 클라이언트). cli_kiro는 소스 선택 매트릭스로, cli_segment는
ACP-우선·chat-폴백으로 배선. 테스트는 autouse KIROCREW_HOME 격리 + 상태형
스텁 ACP 서버.

**Tech Stack:** Python 3.12 표준 라이브러리만. 테스트 `.venv/bin/python -m pytest`.

**정본 문서:**
- design spec: `docs/superpowers/specs/2026-08-05-kirocrew-integration-design.md`
- 요구사항명세: `docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md`
  — **구현자는 두 문서를 먼저 읽는다.** 워크드 예시(REQ-010)와 폴백 매트릭스가
  수치·동작의 정본이다.

## Global Constraints

- **워크트리 고정**: 첫 행동 `pwd` + `git branch --show-current` —
  `worktree-kirocrew-adapter` 아니면 STOP. `git add` 명시 경로만. 커밋 전
  부모 해시 확인.
- **REQ 인용 관례**: 테스트명 `test_kc_reqNNN_*`, 주석·docstring
  `kirocrew REQ-NNN`.
- **정직 게이트**: kirocrew 절은 measured(credits)·provider_reported(cost)
  라벨 분리. labeling_cost는 boundaries 메타 전용 — stats.json 어디에도 합산
  금지.
- **하위호환**: kirocrew/ACP 부재 시 byte 동일 — 기존 골든 3종 diff 0이
  전 태스크의 상시 게이트다(재생성 없음 — 이번 미션은 골든을 건드리지 않는다).
- **금지 토큰**: 과거 코드네임 denylist(조합식) — 어떤 파일에도 쓰지 않는다.
- **exit 규약**: 설정 오류 2, 가드 위반 1, 러너 실패 3.
- 각 task 완료 시 요구사항명세 매트릭스 상태 갱신(🔴→🟡→🟢)을 같은 커밋에.
- **테스트 스케치 정책**(전 미션과 동일): 스케치는 유효 파이썬 — 시그니처
  실제 파라미터 + docstring 단언 계약(정본) + `raise NotImplementedError`.
  기존 헬퍼 관례로 완성하고 단언 계약은 변경 금지. 완전 코드는 그대로 사용.

---

### Task 1: 헤르메틱 격리 + crew_ledger 파싱 + kirocrew 픽스처 빌더

**REQ-IDs:** REQ-001, REQ-002, REQ-011

**Files:**
- Modify: `tests/conftest.py` (autouse KIROCREW_HOME 격리)
- Create: `tokenstats/kiro/crew_ledger.py`
- Create: `tests/fixtures/kirocrew/__init__.py`(빈), `tests/fixtures/kirocrew/build.py`
- Test: `tests/unit/test_crew_ledger.py`

**Interfaces:**
- Produces:
  - `crew_ledger.default_usage_dir() -> Path` — `$KIROCREW_HOME` 우선, 없으면
    `Path.home() / ".kiro" / "crew"`; 반환은 `<home>/usage/tokens`.
  - `crew_ledger.load_records(dir: Path) -> tuple[list[dict], int, int]` —
    `(records, n_skipped_lines, n_skipped_shards)` (요구사항 REQ-001 계약).
  - `tests/fixtures/kirocrew/build.py::write_shards(dir: Path, records_by_date: dict[str, list[dict]]) -> None`
    — 날짜별 샤드 기록 헬퍼 + `token_record(**overrides) -> dict`(kirocrew
    스키마 기본값: `_type:"tokens"`, ts, slot, provider, model, input/output/
    cache_create/cache_read, cost, credits, turns, duration_ms, surface, agent,
    context_used, context_window, ctx_blocks, phase — design spec §배경 2 스냅샷).
  - conftest autouse 픽스처 `_isolate_kirocrew_home(monkeypatch)` —
    `monkeypatch.setenv("KIROCREW_HOME", str(tmp_path_factory... ))` 대신
    함수 스코프로 존재하지 않는 경로 고정(아래 코드).

- [ ] **Step 1: conftest 격리 (REQ-011)**

`tests/conftest.py`에 추가:

```python
@pytest.fixture(autouse=True)
def _isolate_kirocrew_home(monkeypatch, tmp_path):
    """kirocrew REQ-011 — 개발 머신·CI의 실존 ~/.kiro/crew가 어떤 테스트에도
    영향을 못 주도록 KIROCREW_HOME을 존재하지 않는 tmp 하위 경로로 고정한다.
    함수 스코프 monkeypatch라 테스트별 자동 복원된다(누수 없음). 개별 테스트는
    자기 monkeypatch.setenv/delenv로 덮어쓴다(REQ-002의 delenv 케이스 포함)."""
    monkeypatch.setenv("KIROCREW_HOME", str(tmp_path / "no-kirocrew-here"))
```

- [ ] **Step 2: 실패 테스트 작성 (REQ-001·002·011)**

`tests/unit/test_crew_ledger.py` (완전 코드 — 그대로 사용):

```python
"""kirocrew REQ-001/002/011 — 샤드 파싱·기본 위치·격리."""
import json
import os
from pathlib import Path

from tokenstats.kiro.crew_ledger import default_usage_dir, load_records


def _w(p: Path, lines):
    p.write_text("\n".join(lines) + "\n")


def test_kc_req001_parse_contract(tmp_path):
    d = tmp_path / "tokens"
    d.mkdir()
    ok = json.dumps({"_type": "tokens", "credits": 0.1, "provider": "acp"})
    other = json.dumps({"_type": "meta", "x": 1})       # 유효 비-tokens — 무카운트
    _w(d / "2026-08-01.jsonl", [ok, "not-json", other, json.dumps([1, 2])])
    _w(d / "notes.jsonl", [ok])                          # 비날짜 — 무시·무카운트
    (d / "2026-08-02.jsonl").symlink_to(d / "missing-target.jsonl")  # 깨진 심링크
    records, n_lines, n_shards = load_records(d)
    assert len(records) == 1 and records[0]["credits"] == 0.1
    assert n_lines == 2      # "not-json" + 비-dict([1,2])
    assert n_shards == 1     # 깨진 심링크 샤드


def test_kc_req002_default_dir_env(monkeypatch, tmp_path):
    monkeypatch.setenv("KIROCREW_HOME", str(tmp_path / "kc"))
    assert default_usage_dir() == tmp_path / "kc" / "usage" / "tokens"


def test_kc_req002_default_dir_home(monkeypatch):
    monkeypatch.delenv("KIROCREW_HOME", raising=False)
    assert default_usage_dir() == Path.home() / ".kiro" / "crew" / "usage" / "tokens"


def test_kc_req011_autouse_isolation():
    # autouse 픽스처가 이 테스트에도 적용돼 있어야 한다.
    v = os.environ.get("KIROCREW_HOME", "")
    assert v and "no-kirocrew-here" in v and not Path(v).exists()


def test_kc_req011_no_leak_between_tests():
    """autouse 픽스처가 매 테스트마다 새로 적용됨을 확인 — 앞선 테스트의
    setenv/delenv와 무관하게 이 테스트에서도 격리 경로다. (monkeypatch 함수
    스코프의 자동 복원 + autouse 재적용의 합성이 누수를 구조적으로 막는다 —
    리뷰 정정: 이 단언이 검증하는 것은 재적용이며, raw os.environ 변이가 없는
    한 복원은 monkeypatch가 보장한다.)"""
    v = os.environ.get("KIROCREW_HOME", "")
    assert "no-kirocrew-here" in v
```

- [ ] **Step 3: 실패 확인** — Run: `.venv/bin/python -m pytest tests/unit/test_crew_ledger.py -v` / Expected: FAIL(모듈 없음)

- [ ] **Step 4: crew_ledger.py 구현**

```python
"""kirocrew 사용량 로그 샤드 파싱 (kirocrew REQ-001/002).

kirocrew(<https://github.com/kirodotdev/kirocrew>)가 <data_home>/usage/tokens/
YYYY-MM-DD.jsonl 에 남기는 턴 단위 레코드를 읽는다 — 스키마 스냅샷은 design
spec §배경 2 (2026-08-05, kirocrew 0.1.2). 패키지 의존 없음(파일 포맷 소비).
"""
import json
import os
import re
from pathlib import Path

_SHARD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.jsonl$")


def default_usage_dir() -> Path:
    home = os.environ.get("KIROCREW_HOME")
    base = Path(home) if home else Path.home() / ".kiro" / "crew"
    return base / "usage" / "tokens"


def load_records(dir: Path) -> tuple[list[dict], int, int]:
    """(tokens 레코드, 파싱 불가 줄 수, 실패 샤드 수).

    유효한 비-tokens 레코드는 정상 무시(무카운트) — kirocrew가 같은 샤드에
    다른 타입을 쓸 여지. 파일 단위 실패(open/디코드)는 n_skipped_shards로
    분리(줄 수를 알 수 없는 실패를 줄 카운터에 뭉개지 않는다).
    """
    records: list[dict] = []
    n_lines = 0
    n_shards = 0
    if not dir.is_dir():                  # 방어 가드 — 독립 호출 안전 (리뷰 반영)
        return records, n_lines, n_shards
    for p in sorted(dir.iterdir()):
        if not _SHARD_RE.match(p.name):
            continue
        try:
            text = p.read_text()
        except (OSError, UnicodeDecodeError):
            n_shards += 1
            continue
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                n_lines += 1
                continue
            if not isinstance(obj, dict):
                n_lines += 1
                continue
            if obj.get("_type") != "tokens":
                continue
            records.append(obj)
    return records, n_lines, n_shards
```

- [ ] **Step 5: 픽스처 빌더 구현** — `tests/fixtures/kirocrew/build.py`:

```python
"""kirocrew 사용량 로그 합성 픽스처 (kirocrew 미션 — 결정적).

스키마 스냅샷: design spec §배경 2 (2026-08-05, kirocrew 0.1.2).
"""
import json
from pathlib import Path

_DEFAULTS = {
    "_type": "tokens", "ts": "2026-08-01T10:00:00+09:00", "slot": "s1",
    "provider": "acp", "model": "auto", "input": 0, "output": 0,
    "cache_create": 0, "cache_read": 0, "cost": 0.0, "credits": 0.0,
    "turns": 0, "duration_ms": 0, "surface": "poc", "agent": "",
    "context_used": 0, "context_window": 0, "ctx_blocks": {}, "phase": "",
}


def token_record(**overrides) -> dict:
    rec = dict(_DEFAULTS)
    rec.update(overrides)
    return rec


def write_shards(dir: Path, records_by_date: dict) -> None:
    """{"2026-08-01": [record, ...], ...} → 날짜별 샤드 기록."""
    dir.mkdir(parents=True, exist_ok=True)
    for date, records in records_by_date.items():
        with open(dir / f"{date}.jsonl", "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")
```

- [ ] **Step 6: 통과 + 전체 무회귀** — Run: `.venv/bin/python -m pytest tests/unit/test_crew_ledger.py -v && .venv/bin/python -m pytest -q` / Expected: 전부 PASS(474+신규)

- [ ] **Step 7: 매트릭스(REQ-001은 🟡 — E2E 절반은 Task 3에서, REQ-002·011 🟢) + 커밋**

```bash
git add tests/conftest.py tokenstats/kiro/crew_ledger.py tests/fixtures/kirocrew/ tests/unit/test_crew_ledger.py docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md
git commit -m "feat(kiro): kirocrew 사용량 로그 파싱 + 테스트 격리 (kirocrew REQ-001/002/011)"
```

---

### Task 2: crew_view 집계·렌더 (워크드 예시 유닛)

**REQ-IDs:** REQ-009, REQ-010 (유닛 절반 — E2E 마감은 Task 3)

**Files:**
- Create: `tokenstats/kiro/crew_view.py`
- Test: `tests/unit/test_crew_view.py`

**Interfaces:**
- Produces: `crew_view.build(records, n_skipped_lines, n_skipped_shards,
  source_dir: Path, auto_detected: bool) -> dict` — stats.json `kirocrew` 블록
  전체(요구사항 REQ-010 스키마 그대로: attribution/cost_basis/source_dir(절대
  경로 str)/auto_detected/카운터 3종/daily/slots/total).
  `crew_view.render(block: dict) -> list[str]` — 리포트 절 줄 목록(머리말
  라벨·자동 탐지 공시·일별×provider 표·합계·slot 상위 8 표 — REQ-009 구성).
- 집계 규칙: daily = ts의 로컬 날짜(`YYYY-MM-DD` — ts 파싱 실패 레코드는
  날짜 "unknown" 버킷) × provider(빈 문자열은 "unknown"). slots 정렬 credits
  내림차순·동률 시 slot id 오름차순, 상위 8. 표의 cache_write 컬럼 = 레코드
  cache_create 필드(표시 매핑 — 머리말 아님, REQ-009 명시).
  **turns = 버킷에 속한 레코드 개수(count)다** — 레코드의 raw `turns` 필드는
  이 미션에서 소비하지 않는다(kirocrew의 TurnUsage.num_turns 잔재 — 대부분 0.
  리뷰 반영 각주). **수치 coerce 책임은 crew_view에 있다**: 모든 수치 필드는
  `_num(rec, key)` 헬퍼로 접근 — `.get` + `int()/float()` 시도, **bool은 0
  취급**, 변환 실패(TypeError/ValueError)도 0 — kirocrew 자체의 `_coerce_int`
  계약과 동일한 0-강등(레코드 스킵 아님). load_records는 무가공 파싱 계층.

- [ ] **Step 1: 실패 테스트 — 요구사항 REQ-010 워크드 예시 verbatim**

```python
"""kirocrew REQ-009/010(유닛) — 집계·렌더 워크드 예시."""
from pathlib import Path

from tests.fixtures.kirocrew.build import token_record
from tokenstats.kiro.crew_view import build, render


def _worked_records():
    # 요구사항 REQ-010 워크드 예시 그대로: acp 2턴(slot s2) + claude_code 1턴(s1)
    return [
        token_record(slot="s2", provider="acp", credits=0.03, context_used=100,
                     context_window=200000, ts="2026-08-01T10:00:00+09:00"),
        token_record(slot="s2", provider="acp", credits=0.04, context_used=250,
                     context_window=200000, ts="2026-08-01T11:00:00+09:00"),
        token_record(slot="s1", provider="claude_code", input=10, output=5,
                     cost=0.01, ts="2026-08-01T12:00:00+09:00"),
    ]


def test_kc_req010_worked_example_block():
    block = build(_worked_records(), 0, 0, Path("/x"), auto_detected=False)
    assert block["attribution"] == "measured"
    assert block["cost_basis"] == "provider_reported"
    assert block["total"] == {"turns": 3, "credits": 0.07, "input": 10,
                              "output": 5, "cache_read": 0, "cache_create": 0,
                              "cost_usd": 0.01}
    assert block["slots"][0]["slot"] == "s2"
    assert block["slots"][0]["credits"] == 0.07
    assert block["slots"][0]["peak_context_used"] == 250
    day = block["daily"]["2026-08-01"]
    assert day["acp"]["credits"] == 0.07 and day["acp"]["turns"] == 2
    assert day["claude_code"]["cost_usd"] == 0.01


def test_kc_req010_slot_tiebreak_and_top8():
    recs = [token_record(slot=f"s{i}", credits=0.01) for i in (3, 1, 2)]
    recs += [token_record(slot=f"t{i}", credits=0.02) for i in range(8)]
    block = build(recs, 0, 0, Path("/x"), auto_detected=False)
    assert len(block["slots"]) == 8                      # 상위 8 캡
    assert [s["slot"] for s in block["slots"][:3]] == ["t0", "t1", "t2"]  # 동률 → id 오름차순


def test_kc_req010_numeric_coercion_bool_and_strings():
    """coerce 계약(리뷰 critical 반영): credits=True(bool)는 0으로, input="7"
    (숫자 문자열)은 7로, credits="x"(변환 불가)는 0으로 — 집계가 죽지 않는다."""
    recs = [token_record(slot="s1", credits=True, input="7"),
            token_record(slot="s1", credits="x", output=None)]
    block = build(recs, 0, 0, Path("/x"), auto_detected=False)
    assert block["total"]["credits"] == 0.0
    assert block["total"]["input"] == 7
    assert block["total"]["output"] == 0
    assert block["total"]["turns"] == 2          # turns = 레코드 개수


def test_kc_req009_render_components():
    block = build(_worked_records(), 1, 2, Path("/abs/dir"), auto_detected=True)
    text = "\n".join(render(block))
    assert "kirocrew 사용량 로그 (measured)" in text, "절 제목"
    assert "provider 보고값" in text, "cost 정직 라벨"
    assert "자동 탐지: /abs/dir" in text, "자동 탐지 공시"
    assert "원장 분석" not in text, "기존 절과의 혼동 방지 — 자체 절엔 그 명칭 없음"
    assert "| 2026-08-01 | acp |" in text, "일별×provider 행"
    assert "n_skipped_lines" in text and "n_skipped_shards" in text, "카운터 공시"
    assert "| s2 |" in text, "slot 표"
```

- [ ] **Step 2: 실패 확인 → crew_view.py 구현** — 집계는 워크드 예시가 정본.
  float 합산은 `round(x, 10)`으로 표시 전 안정화 — 이 워크드 쌍(0.03+0.04)은
  우연히 정확하지만 다른 credits 조합(예: 0.1+0.2)은 잔차가 생기므로 방어적
  적용(리뷰 정정 반영 — 잘못된 근거 서술 금지). ts 파싱은
  `datetime.fromisoformat`(Z 접미 처리 포함, 실패 시 "unknown").

- [ ] **Step 3: 통과 + 전체 무회귀 → 매트릭스(REQ-009·010 🟡) + 커밋**

```bash
git add tokenstats/kiro/crew_view.py tests/unit/test_crew_view.py docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md
git commit -m "feat(kiro): crew_view 집계·렌더 — 워크드 예시 유닛 (kirocrew REQ-009/010 유닛)"
```

---

### Task 3: cli_kiro 배선 — 소스 선택 매트릭스 + E2E 전체

**REQ-IDs:** REQ-003, REQ-004, REQ-005, REQ-006, REQ-007, REQ-008 (+ REQ-001·009·010 E2E 마감)

**Files:**
- Modify: `tokenstats/cli_kiro.py` (argparse `--kirocrew-usage` + apply_profile_paths
  키 + 소스 선택 + build/render 배선), `tokenstats/kiro/report.py`(절 삽입 —
  approx 절 뒤·한계 앞), `tokenstats/kiro/stats_json.py`(`kirocrew=None` 파라미터,
  None이면 키 생략)
- Test: `tests/e2e/test_kiro_stats.py` (추가)

**Interfaces:**
- Consumes: Task 1 `load_records`/`default_usage_dir`, Task 2 `build`/`render`.
- 소스 선택 로직(cli_kiro.main, 기존 인자 검증 뒤):

```python
    kirocrew_block = None
    kc_dir = args.kirocrew_usage          # CLI 또는 [paths] 해석 결과
    if kc_dir is not None:
        if not kc_dir.is_dir():           # 부재 + 파일 경로 모두 exit 2 (리뷰 반영)
            print(f"--kirocrew-usage 경로가 디렉터리가 아닙니다: {kc_dir}", file=sys.stderr)
            return 2
        recs, nl, ns = crew_ledger.load_records(kc_dir)
        kirocrew_block = crew_view.build(recs, nl, ns, kc_dir.resolve(),
                                         auto_detected=False)   # 레코드 0이어도 빈 블록
    else:
        auto_dir = crew_ledger.default_usage_dir()
        if auto_dir.is_dir():
            recs, nl, ns = crew_ledger.load_records(auto_dir)
            if recs:                       # 유효 레코드 ≥1 게이트 (REQ-006)
                kirocrew_block = crew_view.build(recs, nl, ns, auto_dir.resolve(),
                                                 auto_detected=True)
```

- [ ] **Step 1: 실패 테스트 — E2E 스케치 7종** (스케치 정책 — 기존
  test_kiro_stats.py의 DB/원장 헬퍼 + `tests.fixtures.kirocrew.build` 재사용,
  공통 전제: --db/--ledger/--out 최소 픽스처)

```python
def test_kc_req003_explicit_dir_renders_section(tmp_path):
    """명시 경로+유효 레코드 → 절 존재 + exit 0 (게이팅만 — 내용은 req009)."""
    raise NotImplementedError

def test_kc_req004_explicit_empty_dir_renders_empty_section(tmp_path):
    """명시 경로 존재·레코드 0 → n_records=0 절 렌더 + exit 0."""
    raise NotImplementedError

def test_kc_req005_explicit_missing_dir_exit2(tmp_path):
    """명시 경로 부재 → exit 2 + 사유."""
    raise NotImplementedError

def test_kc_req006_autodetect_and_precedence(tmp_path):
    """KIROCREW_HOME→유효 픽스처 + 미선언 → 자동 사용 + auto_detected true +
    머리말 공시. 명시 A + env B(둘 다 유효) → A 사용·auto_detected false.
    기본 위치 빈 샤드만 → 미발동."""
    raise NotImplementedError

def test_kc_req007_absent_byte_identical(tmp_path):
    """미선언+부재(autouse 격리) → 리포트·JSON이 kirocrew 도입 전과 동일:
    stats.json에 kirocrew 키 없음 + 기존 골든 테스트 green이 이를 잠금."""
    raise NotImplementedError

def test_kc_req008_paths_key_and_cli_precedence(tmp_path):
    """[paths] kirocrew_usage 상대경로 → TOML 기준 해석; CLI 동시 지정 시 CLI 승."""
    raise NotImplementedError

def test_kc_req001_e2e_mixed_shards_counters_propagate(tmp_path):
    """혼입 샤드(깨진 줄+깨진 심링크) 명시 → exit 0 + 카운터가 리포트·JSON에 전파."""
    raise NotImplementedError

def test_kc_req009_req010_e2e_worked_example(tmp_path):
    """워크드 예시 픽스처 → 리포트 구성 요소 전부(개별 assert 라벨) + JSON 스키마
    정확 일치 + 절 위치(근사 토큰 뒤·한계 앞) + 음성 통제: stats.json 직렬화
    문자열에 "labeling_cost"/"acp_metering" 부재(현재 구조상 유입 경로가 없어
    항진에 가깝지만, 향후 파이프라인 통합 시 회귀 신호로 존치 — 리뷰 판정)."""
    raise NotImplementedError
```

- [ ] **Step 2: 실패 확인 → 배선 구현** (argparse 등록, apply_profile_paths 키
  목록에 "kirocrew_usage", 위 소스 선택 로직, `stats_json.build(...,
  kirocrew=None)`(None이면 키 생략), `report.build`가 `stats.get("kirocrew")`
  존재 시 `crew_view.render` 절을 approx 절 뒤·한계 앞에 삽입)

- [ ] **Step 3: E2E 구현·통과 + 전체 스위트(기존 골든 diff 0 확인 — 이 시점이
  REQ-007의 실증) → 매트릭스(REQ-001·003~010 🟢) + 커밋**

```bash
git add tokenstats/cli_kiro.py tokenstats/kiro/report.py tokenstats/kiro/stats_json.py tests/e2e/test_kiro_stats.py docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md
git commit -m "feat(kiro): kirocrew 소스 선택·렌더 배선 + E2E (kirocrew REQ-003~010)"
```

---

### Task 4: ACP 러너 + 캡처 픽스처 + 스텁 서버

**REQ-IDs:** REQ-012, REQ-013, REQ-018

**Files:**
- Create: `tokenstats/core/acp_runner.py`
- Create: `tests/fixtures/acp/handshake.json` (실기기 캡처 — 아래 Step 1)
- Create: `tests/fixtures/acp/capture_handshake.py` (캡처 절차 스크립트 — 러너북)
- Create: `tests/helpers/acp_stub.py` (상태형 스텁 서버 — 테스트 인프라)
- Test: `tests/unit/test_acp_runner.py`

**Interfaces:**
- Produces: `acp_runner.run_kiro_acp(prompt: str, timeout: float = 300.0,
  grace: float = 2.0) -> tuple[str, dict]` — usage 메타 `{"credits",
  "turn_duration_ms", "context_usage_pct", "source": "acp_metering"}`. 실패는
  전부 `RunnerFailed`(core.runner의 것). 클라이언트발 요청 → -32601 즉시 응답.
  응답 수신 후 `grace`초 유예 드레인(후행 metadata 수집) — **큐가 비고 credits를
  이미 확보했으면 조기 반환**(리뷰 반영 — 스위트 지연 방지, 테스트는 grace를
  짧게 주입 가능). 리더 스레드는 `daemon=True` + 종료 시 짧은 join. 리더의
  JSON 파싱 실패 줄(비-JSON 로그 혼입)은 **무시하고 계속**(크래시 금지).
  finally: 프로세스 terminate→kill **및 tmp cwd `shutil.rmtree(...,
  ignore_errors=True)`**(자원 누수 방지 — 리뷰 반영).
- 스텁 서버(`acp_stub.py`): `write_acp_stub(bin_dir: Path, *, variant: str = "ok",
  chat_ok: bool = True)` — PATH용 가짜 `kiro-cli` 파이썬 스크립트 생성. variant:
  `"ok"`(정상 — 캡처 픽스처 값 재생, **비-JSON 로그 줄 1개를 섞어 방출**해
  무시-계속을 상시 검증), `"late_metadata"`(metadata를 prompt 응답 뒤에 방출),
  `"client_request"`(prompt 처리 중 id 있는 요청 1건 송신 후 -32601 응답을
  받으면 정상 완료 + 수신 마커 파일), `"acp_fails"`(acp 서브커맨드 즉시 exit 1),
  `"empty"`(빈 텍스트), `"hang"`(무응답 — 타임아웃 유도), `"die"`(세션 중 즉시
  종료). **`chat_ok`가 chat 서브커맨드 분기를 제어**한다(True: 성공 stdout /
  False: exit 1) — REQ-015의 "둘 다 실패"는 `variant="acp_fails",
  chat_ok=False`로 구성(리뷰 반영 — Task 5는 이 파라미터만 쓰고 acp_stub.py를
  수정하지 않는다). 스텁의 정상 응답 값(protocolVersion·meteringUsage 등)은
  `tests/fixtures/acp/handshake.json`에서 로드해 재생.

- [ ] **Step 1: 실기기 캡처 (REQ-18 — 이 머신에 kiro-cli 2.16.1 실재)**

`tests/fixtures/acp/capture_handshake.py` 작성(러너북 겸용): `kiro-cli acp`
스폰 → initialize 왕복 → session/new 왕복 → **프롬프트 없이** terminate.
"프롬프트 없이 = 과금 0"은 **프로토콜 의미론적 추론이며 실측 보장이 아니다**
(리뷰 반영) — 러너북에 이 사실을 명시하고, 확인이 필요하면 캡처 전후로
계정 사용량 API(GetUsageLimits — PoC-C 스크립트 참조)를 조회하는 선택 단계를
안내한다. 요청·응답 원문과 메타(`captured_at` 오늘 날짜, `kiro_cli_version`
`kiro-cli --version` 출력)를 `handshake.json`으로 기록. metadata 프레임 예시는
2026-08-05 PoC 실측값을 상수로 병기하되 **`metadata_captured_at:
"2026-08-05"` 필드로 캡처 시점을 initialize 캡처와 분리 기록**(리뷰 반영):
`{"contextUsagePercentage": 3.5739998817443848, "meteringUsage": [{"value":
0.02880384444444444, "unit": "credit", "unitPlural": "credits"}],
"turnDurationMs": 2700}` — 실행: `.venv/bin/python tests/fixtures/acp/capture_handshake.py`
후 산출 JSON 커밋. **실행이 실패하면(로그인 만료 등) STOP·보고** — 지어내지 않는다.

- [ ] **Step 2: 실패 테스트 (REQ-012·013·018 — 완전 코드에 준하는 스케치)**

```python
def test_kc_req012_happy_path_collects_usage(tmp_path):
    """ok 스텁 → (텍스트, usage) — credits·duration이 handshake.json 값과 일치,
    source=="acp_metering"."""
    raise NotImplementedError

def test_kc_req012_late_metadata_drained(tmp_path):
    """late_metadata 스텁 → credits 여전히 수집(유예 드레인)."""
    raise NotImplementedError

def test_kc_req013a_failure_modes(tmp_path):
    """acp_fails/empty/hang/die 각 스텁 + 실행 파일 부재 → RunnerFailed + 사유.
    (hang은 timeout= 짧게 주입해 스위트 지연 방지. ok variant의 비-JSON 로그
    혼입 줄은 무시-계속으로 req012 happy path에서 상시 검증됨.)"""
    raise NotImplementedError

def test_kc_req013b_client_request_rejected(tmp_path):
    """client_request 스텁 → 스텁이 -32601 응답을 수신했음을 마커 파일로 확인 +
    턴 정상 완료."""
    raise NotImplementedError

def test_kc_req018_fixture_meta_and_code_match(tmp_path):
    """handshake.json에 captured_at/kiro_cli_version 존재 + acp_runner가 보내는
    initialize 파라미터(protocolVersion·clientCapabilities)가 픽스처 캡처 요청과
    일치(주의: 이 게이트는 스냅샷 회귀용 — 업스트림 드리프트는 못 잡는다)."""
    raise NotImplementedError
```

- [ ] **Step 3: 실패 확인 → acp_runner.py + acp_stub.py 구현** (acp_runner는
  PoC-B v2 스크립트 구조 — 리더 스레드+큐, id 매칭, 클라이언트발 요청 -32601,
  응답 후 2초 드레인, finally terminate→kill. 스텁은 stdin 줄 단위 JSON-RPC
  응답기 + variant 분기 — design spec 스텁 사양 ①②③+변형 2종.)

- [ ] **Step 4: 통과 + 전체 무회귀 → 매트릭스(REQ-012·013·018 🟢) + 커밋**

```bash
git add tokenstats/core/acp_runner.py tests/fixtures/acp/ tests/helpers/acp_stub.py tests/unit/test_acp_runner.py docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md
git commit -m "feat(core): stdlib ACP 러너 + 실기기 캡처 픽스처 + 스텁 서버 (kirocrew REQ-012/013/018)"
```

---

### Task 5: cli_segment 배선 — ACP 디폴트·chat 폴백·labeling_cost

**REQ-IDs:** REQ-014, REQ-015, REQ-016, REQ-017

**Files:**
- Modify: `tokenstats/cli_segment.py`
- Test: `tests/e2e/test_segment_cli.py` (추가)

**Interfaces:**
- Consumes: Task 4 `run_kiro_acp`, 기존 `run_runner`/`_COST_NOTICE`(위치 불변).
- 배선 — **기존 외곽 `try/except RunnerFailed → return 3` 블록은 그대로 유지**하고
  그 안의 `stdout = run_runner(runner, build_prompt(seq, schema))` 한 줄만 아래로
  교체한다(리뷰 critical 반영 — 들여쓰기까지 포함한 전체 형태):

```python
    prompt = build_prompt(seq, schema)
    labeling_cost = {"source": "unavailable"}
    try:
        if runner == "kiro":
            try:
                stdout, usage = run_kiro_acp(prompt)
                labeling_cost = dict(usage)   # credits/turn_duration_ms/context_usage_pct/source
                print(f"라벨링 실측 비용: {usage['credits']} credits — 측정 대상 비용과 무관",
                      file=sys.stderr)
            except RunnerFailed as e:
                print(f"kiro ACP 불가({e}) — kiro-cli chat 폴백, 라벨링 비용 실측 없음",
                      file=sys.stderr)
                stdout = run_runner(runner, prompt)   # 재실패는 바깥 except가 잡는다
        else:
            stdout = run_runner(runner, prompt)
    except RunnerFailed as e:
        print(str(e), file=sys.stderr)
        return 3                              # 기존 exit 3 계약 보존 (K-10)
```

  (기존 코드의 except 블록 문구·형태가 위와 다르면 **기존 것을 유지**하고 이
  구조만 이식한다 — 계약은 "chat 폴백 재실패와 비-kiro 러너 실패가 모두 exit 3".)
  boundaries dict에 `"labeling_cost": labeling_cost` 추가(기존 키 뒤).

- [ ] **Step 1: 실패 테스트 — E2E 스케치 5종** (Task 4의 acp_stub 재사용,
  기존 `_stub_env` PATH 격리 관례)

```python
def test_kc_req014_acp_default_for_kiro(tmp_path):
    """kiro 입력 + ok 스텁: 러너 미지정과 --runner kiro 모두 ACP 경로 사용
    (스텁 acp 호출 마커) + boundaries에 labeling_cost.source=="acp_metering"."""
    raise NotImplementedError

def test_kc_req015_chat_fallback(tmp_path):
    """acp_fails 스텁 → chat 폴백 성공 + stderr 폴백 공시 +
    labeling_cost.source=="unavailable"."""
    raise NotImplementedError

def test_kc_req015_both_fail_exit3(tmp_path):
    """write_acp_stub(variant="acp_fails", chat_ok=False) → exit 3 (기존 외곽
    except가 폴백 재실패를 잡는다 — K-10)."""
    raise NotImplementedError

def test_kc_req016_labeling_cost_always_present(tmp_path):
    """claude 러너(CC 입력) → labeling_cost=={"source":"unavailable"}; 기존
    boundaries 키 불변(segmentation 소비 테스트 green 유지가 잠금)."""
    raise NotImplementedError

def test_kc_req017_cost_notice_lines(tmp_path):
    """ACP 성공: 기존 _COST_NOTICE 문구 + 별도 실측 줄. 폴백: 기존 문구만."""
    raise NotImplementedError
```

- [ ] **Step 2: 실패 확인 → 배선 구현 → 통과 + 전체 스위트(기존
  test_seg_req023 등 green 유지 확인) → 매트릭스(REQ-014~017 🟢) + 커밋**

```bash
git add tokenstats/cli_segment.py tests/e2e/test_segment_cli.py docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md
git commit -m "feat(segment): kiro 라벨링 ACP 디폴트 + chat 폴백 + labeling_cost (kirocrew REQ-014~017)"
```

---

### Task 6: 문서 동기화 + 매트릭스 마감

**REQ-IDs:** REQ-019

**Files:**
- Modify: `docs/profile-schema.md`([paths] kirocrew_usage — kiro-stats 소유 키
  목록), `docs/stats-json-contract.md`(kirocrew 블록 스키마 + dataset.ledger
  교차 참조 + labeling_cost는 boundaries 전용이라는 음성 명시),
  `docs/guide.md`(사용량 로그 절 — 데이터 출처(kirocrew/ACP 경유 실행 전제)·
  자동 탐지·ACP 라벨링·폴백·labeling_cost·재캡처 러너북 참조), `README.md`
  (연동 1~2줄), `.claude/skills/kiro-stats/SKILL.md`·
  `.claude/skills/token-stats-instrument/SKILL.md`(관련 절)
- Test: `tests/e2e/test_kiro_stats.py::test_kc_req019_docs_mention_new_contracts`

- [ ] **Step 1: 문서 갱신** (한국어 산문, writing-documentation 관례)
- [ ] **Step 2: 문서 게이트 테스트** — 각 문서에 핵심 문자열(`kirocrew_usage`,
  `"kirocrew"` 블록, `사용량 로그`, `labeling_cost`, `acp_metering`, README의
  kirocrew 언급, SKILL 2종의 관련 절) 단언 — 유효 파이썬 완전 코드로 작성.
- [ ] **Step 3: 전체 스위트 green + 매트릭스 19/19 100% 확인
  (`pytest --collect-only -q | grep kc_req` 대조) + 커밋**

```bash
git add docs/ README.md .claude/skills/ tests/e2e/test_kiro_stats.py docs/superpowers/requirements/2026-08-05-kirocrew-integration-requirements.md
git commit -m "docs: kirocrew 통합 계약 동기화 + 매트릭스 마감 (kirocrew REQ-019)"
```

---

### Task 7 (증분 1): `--no-kirocrew` 자동 탐지 억제

**REQ-IDs:** REQ-020

- `tokenstats/cli_kiro.py`: `--no-kirocrew` 플래그(`action="store_true"`) 추가.
  - CLI `--kirocrew-usage`와 동시 지정 → stderr 모순 사유 1줄 + `return 2`.
    **반드시 `apply_profile_paths`(프로파일 병합) 이전, 인자 파싱 직후에
    검사한다** — 병합 후에는 CLI 명시와 프로파일 유래를 구분할 수 없어
    K-15가 잘못 exit 2로 떨어진다(리뷰 반영).
  - 그 외 `--no-kirocrew` 지정 시: 프로파일 `[paths] kirocrew_usage` 해석
    결과를 무시하고(=`kc_dir = None` 취급) 자동 탐지 분기도 건너뛴다 —
    `kirocrew_block = None` 고정(부재와 동일 경로).
- E2E: `tests/e2e/test_kiro_stats.py::test_kc_req020_*` — K-13(억제),
  K-14(모순 exit 2), K-15(프로파일 대비 CLI 승). 픽스처는 기존
  `kcbuild.write_shards` + KIROCREW_HOME env 관례 재사용.
- 문서: guide §11 데이터 출처 3단계에 `--no-kirocrew` 항목 추가(**적용 범위
  포함** — kiro-stats의 자동 탐지만 억제, tokenstats-segment의 ACP 라벨링은
  미대상. `--help` 도움말에도 동일 취지 — 리뷰 반영),
  `docs/profile-schema.md`의 `[paths] kirocrew_usage` 설명에 상호작용 1줄.
- 매트릭스 REQ-020 🔴→🟢 갱신.

### Task 8 (증분 1): `acp_attempted` 회계 + 동승 정리

**REQ-IDs:** REQ-021

- `tokenstats/cli_segment.py`: `labeling_cost` 초기값을 러너에 따라
  `{"source":"unavailable","acp_attempted": runner=="kiro"}`로 구성. ACP 성공
  시 pass-through dict에 `"acp_attempted": True` 추가. 폴백 stderr 문구를
  "kiro ACP 불가(<사유>) — kiro-cli chat 폴백, 라벨링 비용 실측 불가(ACP
  턴이 이미 과금됐을 수 있음)"로 교체(기존 문구 단언 테스트 갱신).
- E2E: `tests/e2e/test_segment_cli.py::test_kc_req021_*` — K-16~18. 기존
  단언 갱신 대상(리뷰 반영 — **REQ-014 포함**): ① REQ-015/017 문구 단언 →
  새 문구, ② REQ-016 labeling_cost 단언 → acp_attempted 포함, ③
  `test_kc_req014_acp_default_for_kiro`의 **키 집합 정확일치 단언**
  (tests/e2e/test_segment_cli.py:468 부근 — 4키 → 5키
  `{"credits","turn_duration_ms","context_usage_pct","source","acp_attempted"}`).
- 문서 게이트(K-19, 리뷰 반영 — 명시 스텝): 기존
  `test_kc_req019_docs_mention_new_contracts`를 확장해 ① guide §11의
  `--no-kirocrew`/`acp_attempted`/최악 대기/재캡처 주기 문자열 존재, ②
  guide 전체에서 구 문구("라벨링 비용 실측 없음") **부재**, ③
  profile-schema.md의 `--no-kirocrew` 상호작용 문구 존재를 단언한다.
  guide §11의 `labeling_cost` 메타 단락(구 stderr 문구 인용 포함)은 신
  계약으로 **전체 교체**한다.
- stats.json 음성 통제 확장: 기존 REQ-010 음성 통제 테스트에
  `"acp_attempted"` 부재 단언 추가.
- 동승 정리:
  - guide §11: ACP 최악 대기 ~600초(ACP 300 + chat 폴백 300) 1줄, 재캡처
    러너북 주기(분기 1회 권고) 1줄.
  - `tokenstats/kiro/crew_ledger.py::load_records` 파라미터 `dir`→`usage_dir`
    rename + `tests/fixtures/kirocrew/build.py::write_shards` 동일(키워드
    호출부 부재 grep 확인 완료 — 2026-08-05).
  - `tokenstats/core/acp_runner.py::_wait_response`: 대상 id 프레임에
    result/error 둘 다 없으면 즉시 RunnerFailed. 단위 테스트는 **즉시
    실패**(전체 타임아웃 대기 없음 — 예: 짧은 벽시계 상한 단언)를 잠근다
    (리뷰 반영 — 지연시간 개선으로 분류).
- 매트릭스 REQ-021 🔴→🟢 갱신.

## 리뷰 기록 (2026-08-05, 3-벤더)

Sonnet(본)·Gemini·Sonnet(Cursor 인증 실패 폴백). 판정: 전 항목 채택, 기각 0.
반영: Task 5 배선 전면 재작성(외곽 try/except exit-3 계약 보존 + prompt 바인딩 —
critical), coerce 책임 crew_view 확정+테스트(critical)+REQ-001/010 역전파,
is_dir() 검증(+REQ-005 파일 케이스), load_records 방어 가드, acp_runner
정리(rmtree·daemon join·grace 파라미터·조기 반환·비-JSON 줄 무시), 스텁
chat_ok 파라미터(둘 다 실패 조합), turns=count 명시(raw turns 미소비 각주),
float 근거 정정, no_leak docstring 정정, 무과금 주장 추론 명시+선택 확인 절차,
metadata_captured_at 분리, 음성 통제 문자열 레벨 확정.

## 마감 게이트 (플랜 밖 파이프라인 — 참고)

전 태스크 후: 전체 스위트 green → 최종 전체 브랜치 리뷰(스펙 준수+품질) →
fix wave → PR → CI green → 리베이스 머지(인박스 1회 확인, safe_default=머지).

## 증분 1 리뷰 기록 (2026-08-05, 3-벤더)

design spec "증분 1 리뷰 기록" 참조 — Task 7/8에 반영된 항목: 모순검사 위치
제약(파싱 직후), REQ-014 키 집합 단언 갱신 편입, K-19 문서 게이트 명시
스텝(구 문구 부재·profile-schema 포함), guide labeling_cost 단락 전체 교체,
REQ-010 음성 통제 확장, _wait_response 즉시 실패 단언.
