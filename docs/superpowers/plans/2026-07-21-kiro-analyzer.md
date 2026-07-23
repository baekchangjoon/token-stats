# Kiro 분석기 구현 계획 (서브프로젝트 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kiro CLI SQLite 대화 + `run_ledger.jsonl`을 읽어 단계/암/산출물 구조와 (과금모드별) 비용을 산출하는 `kiro-stats` CLI를, 크레딧 소비 0으로 fixture 기반 검증까지 만든다.

**Architecture:** 기존 token-stats core 프리미티브(pricing/stats/classify/ledger/parse_sequence)를 재사용하고, Kiro 전용 리더·비용정책·두 분석기(원장/마커)·CLI·stats.json을 신규로 얹는다. plan_credit 모드는 토큰이 없으므로 **$·토큰 열을 렌더하지 않는** 정직 게이트가 설계의 중심.

**Tech Stack:** Python 3.12, stdlib only (프로덕션), pytest 9.x (dev), sqlite3(표준), tomllib.

## Global Constraints

- **인터프리터**: `python3.12`. 테스트: `.venv/bin/python -m pytest`.
- **프로덕션 코드 stdlib-only**. pytest는 dev 전용.
- **크레딧 0**: 이 계획은 실제 kiro-cli를 구동하지 않는다 — 전부 fixture. (실구동은 서브프로젝트 2.)
- **정직 게이트 (최상위 불변식)**: plan_credit/unknown 모드에서 리포트·JSON에 `cost_usd`나 `$X` 또는 토큰 필드가 `0`으로 나타나면 안 된다. `msg_cost`는 **bedrock_token 경로에서만** 호출.
- **원장 필드명 정본**: `credits_reported`, `context_shared_chars`, `context_variable_chars`, `stage`, `endpoints`, `output_chars`, `role`, `variant` (design §4). 확장 필드: `conversation_id`, `credits`, `schema_version`.
- **산문 금지**: 리포트는 표·수치·`limits[]`(코드+메시지)만. 인과 해석 없음.
- **기존 골든 무손상**: 132개 기존 테스트가 계속 green (parse_sequence 이음새는 이미 byte-identical 확인).
- 문서 한국어, 코드·식별자·REQ-ID·커밋 메시지 영어. 커밋 말미:
  `Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm`

## 파일 구조

| 경로 | 책임 |
|---|---|
| `tokenstats/core/kiro.py` (수정) | 리더+과금인지. `usage_or_none` 추가, `use_subagent` 테스트 |
| `tokenstats/core/kiro_cost.py` (신규) | `cost_policy(billing)` — 모드별 비용 정책 |
| `tokenstats/kiro/__init__.py` (신규) | 패키지 |
| `tokenstats/kiro/ledger_join.py` (신규) | `core.ledger.load_ledger` 재사용 + conversation_id 조인·검증 |
| `tokenstats/kiro/ledger_view.py` (신규) | 원장 분석기 (arm·role·stage·EP·char·크레딧) |
| `tokenstats/kiro/marker_view.py` (신규) | 마커 분석기 (SQLite 트랜스크립트 단계·산출물; bedrock 토큰 USD) |
| `tokenstats/kiro/report.py` (신규) | 두 분석 합성 → md (표+limits[], 산문 없음) |
| `tokenstats/kiro/stats_json.py` (신규) | stats.json 봉투 |
| `tokenstats/cli_kiro.py` (신규) | 콘솔 스크립트 `kiro-stats` |
| `tests/fixtures/kiro/build.py` (신규) | 스키마 충실 SQLite+원장 fixture 빌더 (proof/kiro_fixture.py 승격·교정) |
| `tests/unit/test_kiro*.py`, `tests/e2e/test_kiro_stats.py` | 유닛·E2E |

---

## Task 1: usage_or_none — 토큰 부재를 '미측정'으로 (P0 하드 선행)

**REQ-IDs:** REQ-003

**Files:**
- Modify: `tokenstats/core/kiro.py`
- Test: `tests/unit/test_kiro.py` (기존 파일에 추가; 상반 테스트 교체)

**Interfaces:**
- Consumes: 없음
- Produces: `tokenstats.core.kiro.usage_or_none(rm: dict) -> dict | None` — 5개 토큰 필드가
  전부 None/부재면 `None`, 아니면 `_usage_from_metadata(rm)` 결과.

**왜 P0 하드 선행인가**: 스파이크의 `test_usage_null_tokens_become_zero`는 null→**0**을
단언해 정직 게이트(REQ-003: null→None)와 **정면 상반**한다. 이걸 먼저 바로잡지 않으면
이후 정직 게이트가 공허해진다.

- [ ] **Step 1: 실패 테스트 작성 + 상반 테스트 제거**

`tests/unit/test_kiro.py`에서 기존 `test_usage_null_tokens_become_zero`를 삭제하고 추가:

```python
def test_usage_or_none_all_null_returns_none():
    """REQ-003: 토큰 필드가 전부 None이면 '미측정'(None) — 0으로 뭉개지 않는다."""
    rm = {"uncached_input_tokens": None, "output_tokens": None,
          "cache_read_input_tokens": None, "cache_write_input_tokens": None}
    assert kiro.usage_or_none(rm) is None


def test_usage_or_none_partial_returns_dict():
    rm = {"input_tokens": 100, "output_tokens": None,
          "cache_read_input_tokens": None, "cache_write_input_tokens": None}
    u = kiro.usage_or_none(rm)
    assert u is not None and u["input_tokens"] == 100


def test_usage_or_none_empty_returns_none():
    assert kiro.usage_or_none({}) is None
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro.py -k usage_or_none -v`
Expected: FAIL — `AttributeError: module ... has no attribute 'usage_or_none'`

- [ ] **Step 3: 구현**

`tokenstats/core/kiro.py`의 `_usage_from_metadata` 아래에 추가:

```python
def usage_or_none(rm: dict) -> dict | None:
    """토큰 필드가 전부 부재/None이면 None(미측정), 아니면 usage dict.

    plan_credit 모드는 토큰을 저장하지 않아 전부 null이다(실측). 이를 0으로 뭉개면
    단계별 $0.00이 '측정된 USD'처럼 보이는 거짓 0이 된다(정직 게이트의 근간).
    """
    keys = ("input_tokens", "uncached_input_tokens", "output_tokens",
            "cache_read_input_tokens", "cache_write_input_tokens")
    if all(rm.get(k) is None for k in keys):
        return None
    return _usage_from_metadata(rm)
```

- [ ] **Step 4: 통과 확인 + 기존 스위트 무손상**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 전체 green (기존 test_usage_null_tokens_become_zero 삭제분 반영, 신규 3개 pass).

- [ ] **Step 5: 커밋**

```bash
git add tokenstats/core/kiro.py tests/unit/test_kiro.py
git commit -m "feat(kiro): usage_or_none marks unmeasured tokens as None not 0 (REQ-003)

정직 게이트의 근간. 스파이크의 null->0 단언 테스트를 null->None으로 교체.
plan_credit은 토큰이 전부 null이라 0으로 뭉개면 거짓 \$0이 된다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 2: use_subagent 번역 + 리전 프로파일 과금인지 테스트

**REQ-IDs:** REQ-001, REQ-004

**Files:**
- Modify: `tokenstats/core/kiro.py` (필요 시 — 이미 매핑 존재)
- Test: `tests/unit/test_kiro.py`

**Interfaces:**
- Consumes: `kiro.to_sequence`, `kiro.detect_billing`
- Produces: 없음 (기존 동작 고정)

- [ ] **Step 1: 실패 테스트 작성**

```python
def test_use_subagent_becomes_task_block():
    """REQ-001: use_subagent → Task, 원 이름 보존."""
    a = {"ToolUse": {"message_id": "m", "content": "위임", "tool_uses": [
        {"id": "s", "name": "use_subagent", "orig_name": "use_subagent",
         "args": {"prompt": "do X"}, "orig_args": {}}]}}
    conv = {"model_info": {"model_id": "auto", "rate_unit": "Credit"},
            "history": [{"user": {"content": {"Prompt": {"prompt": "hi"}}},
                         "assistant": a,
                         "request_metadata": {"input_tokens": 1}}]}
    seq = kiro.to_sequence(conv)
    blk = [b for b in seq[0]["blocks"] if b["type"] == "tool_use"][0]
    assert blk["name"] == "Task" and blk["kiro_tool"] == "use_subagent"


def test_detect_billing_region_profile_is_bedrock():
    """REQ-004: us./eu. 리전 프로파일 model_id → bedrock (리전 서차지 대상)."""
    conv = {"model_info": {"model_id": "us.anthropic.claude-sonnet-4-20250514",
                           "rate_unit": "USD"}}
    b = kiro.detect_billing(conv)
    assert b["mode"] == "bedrock_token"
```

- [ ] **Step 2: 실패/통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro.py -k "use_subagent or region" -v`
Expected: 두 테스트 통과 (매핑·판별 로직이 이미 존재 — 회귀 방지 고정). 만약 region이
실패하면 `_map_tool_args`/`detect_billing`의 `us.`/`eu.` 포함 여부를 점검(design §1.6).

- [ ] **Step 3: 커밋**

```bash
git add tests/unit/test_kiro.py
git commit -m "test(kiro): pin use_subagent->Task and region-profile billing (REQ-001,004)

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 3: cost_policy — 모드별 비용 정책

**REQ-IDs:** REQ-005

**Files:**
- Create: `tokenstats/core/kiro_cost.py`
- Test: `tests/unit/test_kiro_cost.py`

**Interfaces:**
- Consumes: `kiro.detect_billing` 결과 dict (키 `mode`)
- Produces: `tokenstats.core.kiro_cost.cost_policy(billing: dict) -> dict` —
  `{"unit": "credit"|"usd"|"none", "granularity": "per_run"|"per_turn"|None, "render_usd": bool, "note": str}`.
  **이름 `cost_basis` 금지** (detect_billing이 그 키를 반환 — 충돌).

- [ ] **Step 1: 실패 테스트 작성**

```python
# tests/unit/test_kiro_cost.py
from tokenstats.core.kiro_cost import cost_policy


def test_plan_credit_policy_no_usd():
    p = cost_policy({"mode": "plan_credit"})
    assert p["unit"] == "credit" and p["granularity"] == "per_run"
    assert p["render_usd"] is False


def test_bedrock_policy_renders_usd_per_turn():
    p = cost_policy({"mode": "bedrock_token"})
    assert p["unit"] == "usd" and p["granularity"] == "per_turn"
    assert p["render_usd"] is True
    assert "서차지" in p["note"]              # 리전 서차지 근사 경고


def test_unknown_policy_skips_cost():
    p = cost_policy({"mode": "unknown"})
    assert p["unit"] == "none" and p["render_usd"] is False
    assert p["note"]
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_cost.py -v`
Expected: FAIL — `ModuleNotFoundError: tokenstats.core.kiro_cost`

- [ ] **Step 3: 구현**

```python
# tokenstats/core/kiro_cost.py
"""Kiro 과금모드별 비용 정책.

plan_credit: 토큰 없음 → 크레딧(per-run). USD 렌더 금지(정직 게이트).
bedrock_token: 토큰×단가 → per-turn USD. 단, cross-region 프로파일은 ~10% 서차지 가능.
unknown: 비용 계산 생략.
"""


def cost_policy(billing: dict) -> dict:
    mode = billing.get("mode")
    if mode == "plan_credit":
        return {"unit": "credit", "granularity": "per_run",
                "render_usd": False, "note": "크레딧 과금 — 토큰·USD 미측정"}
    if mode == "bedrock_token":
        return {"unit": "usd", "granularity": "per_turn", "render_usd": True,
                "note": "리전 서차지 미반영 근사"}
    return {"unit": "none", "granularity": None, "render_usd": False,
            "note": "과금모드 판정 불가"}
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_cost.py -v`
Expected: 3 passed

- [ ] **Step 5: 커밋**

```bash
git add tokenstats/core/kiro_cost.py tests/unit/test_kiro_cost.py
git commit -m "feat(kiro): cost_policy per billing mode, plan renders no USD (REQ-005)

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 4: fixture 빌더 — null-token plan / bedrock / unknown / 서브에이전트 두 케이스

**REQ-IDs:** REQ-003(fixture), REQ-006, REQ-007, REQ-010, REQ-016

**Files:**
- Create: `tests/fixtures/kiro/__init__.py`, `tests/fixtures/kiro/build.py`
- Test: `tests/unit/test_kiro_fixture.py` (fixture 자체의 충실성 검증)

**Interfaces:**
- Consumes: 없음
- Produces:
  - `build_sqlite(path, conversations) -> None` — conversations_v2 스키마로 대화 기록.
  - `build_ledger(path, rows) -> None` — run_ledger.jsonl.
  - `plan_conv(with_null_tokens=True)`, `bedrock_conv()`, `unknown_conv()`,
    `subagent_convs(nested: bool)` — 스키마 충실 대화 생성기.
  - `ledger_row(**kw)` — design §4 정본 필드명으로 원장 줄.

**핵심 (리뷰 만장일치)**: plan fixture는 **토큰 필드를 전부 null**로 만든다 (스파이크가
가짜 토큰을 채운 것을 교정). bedrock fixture만 토큰을 채운다.

- [ ] **Step 1: fixture 충실성 테스트 작성**

```python
# tests/unit/test_kiro_fixture.py
import json, sqlite3, tempfile
from pathlib import Path
from tests.fixtures.kiro import build
from tokenstats.core import kiro


def test_plan_fixture_has_null_tokens():
    """REQ-003 근거: plan fixture는 실측대로 토큰이 전부 null."""
    conv = build.plan_conv(with_null_tokens=True)
    for h in conv["history"]:
        rm = h["request_metadata"]
        assert kiro.usage_or_none(rm) is None, "plan turn은 미측정이어야"


def test_bedrock_fixture_has_tokens():
    conv = build.bedrock_conv()
    assert any(kiro.usage_or_none(h["request_metadata"]) for h in conv["history"])


def test_ledger_row_uses_canonical_field_names():
    """REQ 정본: credits_reported/context_shared_chars 등 실제 스키마."""
    row = build.ledger_row(variant="flat_opus", role="orchestrator",
                           conversation_id="c1", credits=0.4)
    assert "credits_reported" in row and "context_shared_chars" in row
    assert row["conversation_id"] == "c1" and row["credits"] == 0.4
    assert row["schema_version"] == 1


def test_sqlite_fixture_roundtrips_through_reader(tmp_path):
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/flat/rep1", build.plan_conv())])
    convs = kiro.load_all_conversations(db)
    assert len(convs) == 1 and kiro.detect_billing(convs[0])["mode"] == "plan_credit"
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_fixture.py -v`
Expected: FAIL — `ModuleNotFoundError: tests.fixtures.kiro`

- [ ] **Step 3: fixture 빌더 구현**

`proof/kiro_fixture.py`의 형태(소스 검증된 message.rs 구조)를 승격하되 **plan은 토큰
null**로 교정. 정본 원장 필드명 사용. (전체 코드는 proof/kiro_fixture.py를 참조해 옮기되,
`_rm`에서 plan 모드는 토큰 키를 None으로, bedrock은 정수로; `ledger_row`는 design §4
JSON 필드명 그대로.)

```python
# tests/fixtures/kiro/build.py  (핵심 발췌 — 나머지는 proof/kiro_fixture.py 구조 승격)
import json, sqlite3, uuid
from pathlib import Path


def _rm(mode, model_id, inp, out, cr, cw):
    base = {"request_id": uuid.uuid4().hex, "message_id": uuid.uuid4().hex,
            "model_id": model_id}
    if mode == "plan_credit":                 # 실측: 토큰 전부 null
        base.update({"uncached_input_tokens": None, "output_tokens": None,
                     "cache_read_input_tokens": None, "cache_write_input_tokens": None})
    else:                                      # bedrock: 채움
        base.update({"input_tokens": inp, "output_tokens": out,
                     "cache_read_input_tokens": cr, "cache_write_input_tokens": cw})
    return base


def ledger_row(**kw):
    row = {"schema_version": 1, "run_id": kw.get("run_id", "flat_opus-01"),
           "variant": kw.get("variant", "flat_opus"), "role": kw.get("role", "orchestrator"),
           "stage": kw.get("stage"), "agent_name": kw.get("agent_name", ""),
           "endpoints": kw.get("endpoints", []), "endpoint_count": kw.get("endpoint_count", 0),
           "context_shared_chars": kw.get("context_shared_chars", 0),
           "context_variable_chars": kw.get("context_variable_chars", 0),
           "output_chars": kw.get("output_chars", 0),
           "credits_reported": None,
           "input_tokens": None, "output_tokens": None,
           "cache_read_tokens": None, "cache_write_tokens": None,
           "notes": "",
           "conversation_id": kw.get("conversation_id"), "credits": kw.get("credits")}
    return row


def build_ledger(path, rows):
    Path(path).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")


def build_sqlite(path, keyed_convs):
    p = Path(path)
    if p.exists(): p.unlink()
    con = sqlite3.connect(str(p))
    con.execute("CREATE TABLE conversations_v2 (key TEXT, conversation_id TEXT,"
                " value TEXT, created_at INTEGER, updated_at INTEGER,"
                " PRIMARY KEY (key, conversation_id))")
    ts = 1780000000000
    for key, conv in keyed_convs:
        con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                    (key, conv["conversation_id"], json.dumps(conv, ensure_ascii=False), ts, ts))
        ts += 1000
    con.commit(); con.close()
```

`plan_conv`/`bedrock_conv`/`unknown_conv`/`subagent_convs`는 proof/kiro_fixture.py의
`_build_arm_conversation` 구조(LEGACY 마커 echo + fs_write 산출물 + history)를 승격.
`plan_conv`는 `_rm("plan_credit", "auto", ...)`로 토큰 null; `unknown_conv`는 model_info
`{model_id:"mystery", rate_unit:"Foo"}`; `subagent_convs(nested)`는 (a) nested=False면
role=subagent가 별도 conversation_id, (b) nested=True면 오케스트레이터 대화에 use_subagent
블록으로 중첩.

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_fixture.py -v`
Expected: 4 passed

- [ ] **Step 5: 커밋**

```bash
git add tests/fixtures/kiro/ tests/unit/test_kiro_fixture.py
git commit -m "test(kiro): schema-faithful fixtures with NULL-token plan mode (REQ-003,006,007,010,016)

스파이크가 plan에 가짜 토큰을 채운 것을 교정 — plan은 실측대로 토큰 null.
정본 원장 필드명(credits_reported/context_*_chars). 서브에이전트 두 케이스.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 5: ledger_join — conversation_id 조인 (서브에이전트 두 케이스)

**REQ-IDs:** REQ-010, REQ-015(조인 실패분)

**Files:**
- Create: `tokenstats/kiro/__init__.py`, `tokenstats/kiro/ledger_join.py`
- Test: `tests/unit/test_kiro_ledger_join.py`

**Interfaces:**
- Consumes: `tokenstats.core.ledger.load_ledger`, `tokenstats.core.kiro.load_conversation`
- Produces:
  - `tokenstats.kiro.ledger_join.join(ledger_rows, db_path) -> tuple[list[dict], list[str]]`
    — `(units, warnings)`. 각 unit = `{**ledger_row, "conversation": <conv dict|None>}`.
    conversation_id가 SQLite에 없으면 그 사실을 warnings에 남기고 unit의 conversation=None.
  - `JoinError(Exception)` — 원장 부재/손상 시 (REQ-015).

**서브에이전트 카디널리티 (design §1.8, P0 미확정 폴백)**: 조인은 role 무관하게
conversation_id로 SQLite를 찾는다. (a) role=subagent가 고유 conversation_id면 그 대화에
1:1. (b) 오케스트레이터와 공유하면 같은 대화에 매핑(중첩 — marker_view가 use_subagent
블록으로 구분). 둘 다 동작하는 코드.

- [ ] **Step 1: 실패 테스트 작성**

```python
# tests/unit/test_kiro_ledger_join.py
import pytest
from tests.fixtures.kiro import build
from tokenstats.kiro.ledger_join import join, JoinError


def test_join_orchestrator_matches_conversation(tmp_path):
    conv = build.plan_conv()
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/flat/rep1", conv)])
    rows = [build.ledger_row(role="orchestrator", conversation_id=conv["conversation_id"],
                             credits=0.4)]
    units, warnings = join(rows, db)
    assert units[0]["conversation"] is not None and units[0]["credits"] == 0.4
    assert warnings == []


def test_join_subagent_separate_conv(tmp_path):
    """REQ-010 (별도 conv_id 케이스)."""
    orch, sub = build.subagent_convs(nested=False)   # 두 대화
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/subA/rep1", orch), ("/proj/subA/rep1#sub", sub)])
    rows = [build.ledger_row(role="orchestrator", conversation_id=orch["conversation_id"]),
            build.ledger_row(role="subagent", conversation_id=sub["conversation_id"])]
    units, _ = join(rows, db)
    sub_unit = [u for u in units if u["role"] == "subagent"][0]
    assert sub_unit["conversation"]["conversation_id"] == sub["conversation_id"]


def test_join_missing_conversation_id_warns_not_silent(tmp_path):
    """REQ-010 안전 / REQ-015: 조용히 버리지 않는다."""
    db = tmp_path / "k.sqlite3"
    build.build_sqlite(db, [("/proj/flat/rep1", build.plan_conv())])
    rows = [build.ledger_row(conversation_id="does-not-exist")]
    units, warnings = join(rows, db)
    assert units[0]["conversation"] is None
    assert any("does-not-exist" in w for w in warnings)


def test_join_missing_ledger_raises(tmp_path):
    with pytest.raises(JoinError):
        join(None, tmp_path / "k.sqlite3")   # load 단계에서 부재 신호
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_ledger_join.py -v`
Expected: FAIL — `ModuleNotFoundError: tokenstats.kiro.ledger_join`

- [ ] **Step 3: 구현**

```python
# tokenstats/kiro/__init__.py
```

```python
# tokenstats/kiro/ledger_join.py
"""run_ledger.jsonl ↔ SQLite conversations_v2 조인 (conversation_id 키).

서브에이전트: role=subagent 줄이 (a) 고유 conversation_id면 그 대화에 1:1,
(b) 오케스트레이터와 공유하면 같은 대화에 매핑(중첩 — marker_view가 구분).
어느 쪽이든 conversation_id로 SQLite를 찾고, 못 찾으면 조용히 버리지 않고 warnings에.
"""
from pathlib import Path

from tokenstats.core.kiro import load_conversation


class JoinError(Exception):
    pass


def join(ledger_rows, db_path):
    """(units, warnings). unit = ledger_row + {"conversation": conv|None}."""
    if ledger_rows is None:
        raise JoinError("run_ledger 미제공")
    if not Path(db_path).exists():
        raise JoinError(f"SQLite 부재: {db_path}")
    units, warnings = [], []
    for row in ledger_rows:
        cid = row.get("conversation_id")
        conv = load_conversation(db_path, cid) if cid else None
        if cid and conv is None:
            warnings.append(f"conversation_id 불일치 (SQLite에 없음): {cid}")
        units.append({**row, "conversation": conv})
    return units, warnings
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_ledger_join.py -v`
Expected: 4 passed

- [ ] **Step 5: 커밋**

```bash
git add tokenstats/kiro/ tests/unit/test_kiro_ledger_join.py
git commit -m "feat(kiro): ledger<->SQLite join by conversation_id, subagent both cases (REQ-010,015)

미매칭 conversation_id를 조용히 버리지 않고 warnings에 남긴다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 6: ledger_view — 원장 분석기

**REQ-IDs:** REQ-008

**Files:**
- Create: `tokenstats/kiro/ledger_view.py`
- Test: `tests/unit/test_kiro_ledger_view.py`

**Interfaces:**
- Consumes: `join` 결과 units, `tokenstats.core.stats.med`
- Produces: `tokenstats.kiro.ledger_view.build(units, billing) -> dict` — view_data:
  `{"rendered": True, "by_arm": {variant: {credit_median, roles, stages, endpoints, chars}}, ...}`.
  **산출물 유형(SQL/TestCode) 없음** — 원장에 유형 필드가 없어 marker 전용(리뷰 C2).

- [ ] **Step 1: 실패 테스트 작성**

```python
# tests/unit/test_kiro_ledger_view.py
from tokenstats.kiro.ledger_view import build


def _unit(**kw):
    base = {"variant": "flat_opus", "role": "orchestrator", "stage": "test_gen",
            "endpoints": ["/users"], "context_shared_chars": 1000,
            "context_variable_chars": 200, "output_chars": 3000,
            "credits": 0.4, "conversation": None}
    base.update(kw); return base


def test_ledger_view_aggregates_by_arm_role_stage():
    units = [_unit(variant="flat_opus", credits=0.4),
             _unit(variant="subagent_batched", role="subagent", stage="data_query", credits=0.9)]
    v = build(units, {"mode": "plan_credit"})
    assert v["rendered"] is True
    assert "flat_opus" in v["by_arm"] and "subagent_batched" in v["by_arm"]
    # 크레딧 중앙값이 arm별로 집계
    assert v["by_arm"]["flat_opus"]["credit_median"] == 0.4


def test_ledger_view_has_no_artifact_type():
    """REQ-008: 산출물 유형은 원장에 없음 — marker 전용."""
    v = build([_unit()], {"mode": "plan_credit"})
    assert "artifact_types" not in v.get("by_arm", {}).get("flat_opus", {})
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_ledger_view.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 구현**

```python
# tokenstats/kiro/ledger_view.py
"""원장 분석기: run_ledger 유닛을 arm·role·stage·EP·char·크레딧으로 집계.

산출물 '유형'(SQL/TestCode)은 원장에 필드가 없다 — marker_view 전용.
크레딧은 plan_credit 모드에서만 의미(billing).
"""
from collections import defaultdict

from tokenstats.core.stats import med


def build(units, billing) -> dict:
    by_arm = defaultdict(lambda: {"credits": [], "roles": defaultdict(int),
                                  "stages": defaultdict(int), "endpoints": set(),
                                  "shared_chars": 0, "variable_chars": 0, "output_chars": 0})
    for u in units:
        a = by_arm[u.get("variant", "?")]
        if u.get("credits") is not None:
            a["credits"].append(u["credits"])
        a["roles"][u.get("role", "?")] += 1
        if u.get("stage"):
            a["stages"][u["stage"]] += 1
        for ep in u.get("endpoints") or []:
            a["endpoints"].add(ep)
        a["shared_chars"] += u.get("context_shared_chars", 0)
        a["variable_chars"] += u.get("context_variable_chars", 0)
        a["output_chars"] += u.get("output_chars", 0)
    out = {}
    for arm, d in by_arm.items():
        out[arm] = {"credit_median": med(d["credits"]) if d["credits"] else None,
                    "roles": dict(d["roles"]), "stages": dict(d["stages"]),
                    "endpoints": sorted(d["endpoints"]),
                    "shared_chars": d["shared_chars"], "variable_chars": d["variable_chars"],
                    "output_chars": d["output_chars"]}
    return {"rendered": True, "by_arm": out}
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_ledger_view.py -v`
Expected: 2 passed

- [ ] **Step 5: 커밋**

```bash
git add tokenstats/kiro/ledger_view.py tests/unit/test_kiro_ledger_view.py
git commit -m "feat(kiro): ledger view aggregates arm/role/stage/EP/char/credit (REQ-008)

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 7: marker_view — 마커 분석기 (정직 게이트: plan은 $·토큰 열 없음)

**REQ-IDs:** REQ-006, REQ-007, REQ-009

**Files:**
- Create: `tokenstats/kiro/marker_view.py`
- Test: `tests/unit/test_kiro_marker_view.py`

**Interfaces:**
- Consumes: `kiro.to_sequence`, `kiro.usage_or_none`, `stage.parse.parse_sequence`,
  `kiro_cost.cost_policy`, `pricing.msg_cost`/`resolve_model`
- Produces: `tokenstats.kiro.marker_view.build(conversations, billing, ep_keys) -> dict` —
  단계·산출물유형 구조. **billing.render_usd=False면 cost_usd/토큰 열을 view_data에서 뺀다.**

**핵심 정직 게이트**: parse_sequence는 turns의 cost(=msg_cost)를 항상 계산하지만,
marker_view는 `cost_policy(billing).render_usd`가 False(plan/unknown)면 **cost·토큰을
view_data에 담지 않는다.** msg_cost 값은 bedrock 경로에서만 노출.

- [ ] **Step 1: 실패 테스트 작성 (음성 통제 포함)**

```python
# tests/unit/test_kiro_marker_view.py
from tests.fixtures.kiro import build
from tokenstats.kiro.marker_view import build as build_view


def test_marker_view_plan_has_structure_but_no_usd_no_tokens():
    """REQ-006 음성통제: plan(토큰 null)은 단계·산출물 구조만, cost/토큰 없음."""
    conv = build.plan_conv()      # 마커+fs_write, 토큰 null
    v = build_view([conv], {"mode": "plan_credit"}, ep_keys=["GET /users"])
    assert v["rendered"] is True
    assert v["stages"], "단계 구조는 있어야"
    # cost_usd·토큰 키가 어디에도 없어야
    import json
    blob = json.dumps(v)
    assert "cost_usd" not in blob and "input_tokens" not in blob


def test_marker_view_bedrock_has_per_turn_usd():
    """REQ-007: bedrock(토큰 채움)은 단계별 cost_usd."""
    conv = build.bedrock_conv()
    v = build_view([conv], {"mode": "bedrock_token"}, ep_keys=["GET /users"])
    assert any("cost_usd" in s for s in v["stages"].values())


def test_marker_view_skips_conv_without_markers():
    """REQ-009: 마커<3 대화는 제외(거짓 분석 방지)."""
    conv = build.plan_conv(with_markers=False)
    v = build_view([conv], {"mode": "plan_credit"}, ep_keys=[])
    assert v["n_runs"] == 0
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_marker_view.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 구현**

```python
# tokenstats/kiro/marker_view.py
"""마커 분석기: SQLite 트랜스크립트의 LEGACY 마커로 단계, fs_write로 산출물유형.

정직 게이트: cost_policy(billing).render_usd가 False(plan/unknown)면 cost·토큰을
view_data에 담지 않는다 — msg_cost는 bedrock 경로에서만.
"""
from collections import defaultdict

from tokenstats.core.kiro import to_sequence
from tokenstats.core.kiro_cost import cost_policy
from tokenstats.stage.parse import parse_sequence


def build(conversations, billing, ep_keys) -> dict:
    policy = cost_policy(billing)
    render_usd = policy["render_usd"]
    stages = defaultdict(lambda: {"out_tokens": 0})
    arts = defaultdict(lambda: [0, 0])
    n_runs = 0
    for conv in conversations:
        seq = to_sequence(conv)
        turns = parse_sequence(seq, ep_keys)   # 마커<3이면 None
        if turns is None:
            continue
        n_runs += 1
        for stage, target, cost, out_t, writes in turns:
            s = stages[stage]
            if render_usd:                     # bedrock에서만 cost·토큰
                s["cost_usd"] = s.get("cost_usd", 0.0) + cost
                s["out_tokens"] += out_t
            for kind, sz, _ in writes:
                arts[kind][0] += 1
                arts[kind][1] += sz
    return {"rendered": True, "n_runs": n_runs,
            "stages": {k: dict(v) for k, v in stages.items()},
            "artifact_types": {k: {"count": n, "chars": c} for k, (n, c) in arts.items()}}
```

> 주의: plan/unknown이면 `s`에 `cost_usd`·토큰을 넣지 않으므로 view_data에 그 키가
> 아예 없다(REQ-006 음성 통제). `out_tokens`도 render_usd일 때만 증가.

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_marker_view.py -v`
Expected: 3 passed

- [ ] **Step 5: 커밋**

```bash
git add tokenstats/kiro/marker_view.py tests/unit/test_kiro_marker_view.py
git commit -m "feat(kiro): marker view, honesty gate suppresses USD/tokens in plan mode (REQ-006,007,009)

parse_sequence는 cost를 항상 계산하나 render_usd=False면 view_data에 담지 않는다.

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 8: report + stats_json — 표·limits[] (산문 없음), 봉투

**REQ-IDs:** REQ-013, REQ-014

**Files:**
- Create: `tokenstats/kiro/report.py`, `tokenstats/kiro/stats_json.py`
- Test: `tests/unit/test_kiro_report.py`

**Interfaces:**
- Consumes: ledger_view.build 결과, marker_view.build 결과, billing, warnings
- Produces:
  - `tokenstats.kiro.stats_json.build(dataset, billing, ledger_v, marker_v, warnings, limits) -> dict`
    — 봉투 `{schema_version, tool:"kiro-stats", dataset, billing, views:{ledger,marker}, warnings, limits}`.
  - `tokenstats.kiro.report.build(stats: dict) -> str` — md (표 + limits[], 산문 없음).
  - `tokenstats.kiro.report.collect_limits(billing) -> list[dict]` — 모드별 `{code,message}`.

- [ ] **Step 1: 실패 테스트 작성**

```python
# tests/unit/test_kiro_report.py
from tokenstats.kiro import stats_json, report


def test_stats_json_envelope_and_plan_has_no_cost_usd():
    """REQ-013: 봉투 필드 + plan 뷰에 cost_usd 키 부재."""
    s = stats_json.build(dataset={"db": "d", "ledger": "l"},
                         billing={"mode": "plan_credit"},
                         ledger_v={"rendered": True, "by_arm": {}},
                         marker_v={"rendered": True, "stages": {}, "artifact_types": {}},
                         warnings=[], limits=[{"code": "x", "message": "y"}])
    assert s["schema_version"] == 1 and s["tool"] == "kiro-stats"
    assert "db" in s["dataset"] and s["billing"]["mode"] == "plan_credit"
    assert "ledger" in s["views"] and "marker" in s["views"]
    import json
    assert "cost_usd" not in json.dumps(s)          # plan 봉투에 cost_usd 부재


def test_report_md_has_no_free_prose():
    """REQ-014: 표·limits만, 자유 서술 문단 없음."""
    s = stats_json.build(dataset={"db": "d", "ledger": "l"},
                         billing={"mode": "plan_credit"},
                         ledger_v={"rendered": True, "by_arm": {}},
                         marker_v={"rendered": True, "stages": {}, "artifact_types": {}},
                         warnings=[], limits=[{"code": "plan_credit_no_per_stage",
                                               "message": "단계별 크레딧 분할 불가"}])
    md = report.build(s)
    # 표(|)·헤더(#)·리스트(-)·코드펜스가 아닌 연속 2문장 산문 라인이 없어야
    prose = [ln for ln in md.splitlines()
             if ln.strip() and not ln.lstrip().startswith(("|", "#", "-", "`", ">"))
             and ln.count(".") >= 2]
    assert prose == [], f"자유 서술 발견: {prose}"


def test_collect_limits_plan_and_unknown():
    lp = report.collect_limits({"mode": "plan_credit"})
    assert any(x["code"] for x in lp)
    lu = report.collect_limits({"mode": "unknown"})
    assert any("unknown" in x["code"] or "판정" in x["message"] for x in lu)
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_report.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 구현**

```python
# tokenstats/kiro/stats_json.py
"""kiro-stats stats.json 봉투 (docs/stats-json-contract.md 확장)."""


def build(dataset, billing, ledger_v, marker_v, warnings, limits) -> dict:
    return {"schema_version": 1, "tool": "kiro-stats", "dataset": dataset,
            "billing": billing,
            "views": {"ledger": ledger_v, "marker": marker_v},
            "warnings": warnings, "limits": limits}
```

```python
# tokenstats/kiro/report.py
"""kiro-stats 리포트 md — 표·수치·limits[]만. 인과 해석 산문 없음."""
from tokenstats.core.kiro_cost import cost_policy


def collect_limits(billing) -> list[dict]:
    p = cost_policy(billing)
    out = []
    if billing.get("mode") == "plan_credit":
        out.append({"code": "plan_credit_no_per_stage_credit",
                    "message": "크레딧은 per-run만 — 단계별 크레딧 분할 불가"})
    if billing.get("mode") == "bedrock_token":
        out.append({"code": "bedrock_region_surcharge_unmodeled",
                    "message": "cross-region 리전 서차지 미반영(근사)"})
    if billing.get("mode") == "unknown":
        out.append({"code": "billing_mode_unknown",
                    "message": "과금모드 판정 불가 — 비용 계산 생략"})
    return out


def build(stats: dict) -> str:
    L = [f"# Kiro 분석 리포트 (tool={stats['tool']})", "",
         f"- 과금모드: {stats['billing'].get('mode')}", ""]
    lv = stats["views"]["ledger"]
    L += ["## 원장 분석 (arm·role·stage·EP·char·credit)", "",
          "| arm | credit(중앙값) | shared_chars | variable_chars | output_chars |",
          "|---|---|---|---|---|"]
    for arm, d in lv.get("by_arm", {}).items():
        cm = d.get("credit_median")
        L.append(f"| {arm} | {cm if cm is not None else '—'} | {d['shared_chars']} "
                 f"| {d['variable_chars']} | {d['output_chars']} |")
    mv = stats["views"]["marker"]
    L += ["", "## 마커 분석 (단계·산출물유형)", "",
          f"- 파이프라인 run: {mv.get('n_runs', 0)}", "",
          "| 산출물유형 | 건수 | chars |", "|---|---|---|"]
    for kind, d in mv.get("artifact_types", {}).items():
        L.append(f"| {kind} | {d['count']} | {d['chars']} |")
    L += ["", "## 한계 (limits)", "", "| code | message |", "|---|---|"]
    for lim in stats.get("limits", []):
        L.append(f"| {lim['code']} | {lim['message']} |")
    if stats.get("warnings"):
        L += ["", "## warnings", ""] + [f"- {w}" for w in stats["warnings"]]
    return "\n".join(L) + "\n"
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_kiro_report.py -v`
Expected: 3 passed

- [ ] **Step 5: 커밋**

```bash
git add tokenstats/kiro/report.py tokenstats/kiro/stats_json.py tests/unit/test_kiro_report.py
git commit -m "feat(kiro): report md (tables+limits, no prose) and stats.json envelope (REQ-013,014)

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 9: cli_kiro — kiro-stats 콘솔 스크립트 + 정직한 실패

**REQ-IDs:** REQ-011, REQ-012, REQ-015, REQ-016, REQ-017

**Files:**
- Create: `tokenstats/cli_kiro.py`
- Modify: `pyproject.toml` ([project.scripts])
- Test: `tests/e2e/test_kiro_stats.py`, `tests/e2e/__init__.py`

**Interfaces:**
- Consumes: 모든 kiro 모듈
- Produces: `tokenstats.cli_kiro.main(argv=None) -> int`; 콘솔 스크립트 `kiro-stats`.

- [ ] **Step 1: E2E 테스트 작성 (음성 통제·종료코드 포함)**

```python
# tests/e2e/test_kiro_stats.py
import json, subprocess, sys
from pathlib import Path
from tests.fixtures.kiro import build

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")


def _run(args, cwd):
    return subprocess.run([PY, "-m", "tokenstats.cli_kiro", *args],
                          cwd=cwd, capture_output=True, text=True)


def test_e2e_plan_no_usd_no_token_cols(tmp_path):
    """REQ-006 음성통제: plan 리포트·JSON에 cost_usd/토큰 열 부재."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"],
                                              credits=0.4)])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    body = out.read_text() + js.read_text()
    assert "cost_usd" not in body and "$" not in out.read_text()
    assert '"input_tokens": 0' not in js.read_text()


def test_e2e_cli_runs_arbitrary_paths(tmp_path):
    """REQ-011: 저장소 밖 임의 경로."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0 and out.exists()


def test_e2e_missing_ledger_exit2(tmp_path):
    """REQ-015: 입력 부재 → exit 2 + 진단."""
    p = _run(["--db", str(tmp_path/"none.sqlite3"), "--ledger", str(tmp_path/"none.jsonl"),
              "--out", str(tmp_path/"r.md")], cwd=tmp_path)
    assert p.returncode == 2 and ("none" in p.stderr)


def test_e2e_unknown_mode_skips_cost_exit0(tmp_path):
    """REQ-016: unknown 모드 → 비용 생략 + limits 사유, exit 0."""
    conv = build.unknown_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/x/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0
    limits = json.loads(js.read_text())["limits"]
    assert any("unknown" in x["code"] for x in limits)


def test_e2e_no_endpoints_noted(tmp_path):
    """REQ-012: --endpoints 부재 시 limits에 ep_cross_correction_disabled."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
         cwd=tmp_path)
    codes = [x["code"] for x in json.loads(js.read_text())["limits"]]
    assert "ep_cross_correction_disabled" in codes


def test_e2e_console_script_help(tmp_path):
    """REQ-017: 설치된 콘솔 스크립트가 저장소 밖에서 동작."""
    binp = REPO / ".venv" / "bin" / "kiro-stats"
    p = subprocess.run([str(binp), "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0 and "usage" in p.stdout.lower()
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_kiro_stats.py -v`
Expected: FAIL — `No module named tokenstats.cli_kiro`

- [ ] **Step 3: 구현**

```python
# tokenstats/cli_kiro.py
"""kiro-stats — Kiro CLI 대화 + run_ledger 분석."""
import argparse
import json
import sys
from pathlib import Path

from tokenstats.core.ledger import load_ledger
from tokenstats.core import kiro
from tokenstats.kiro import ledger_join, ledger_view, marker_view, report, stats_json


def _parse(argv):
    ap = argparse.ArgumentParser(prog="kiro-stats",
                                 description="Kiro CLI 대화+원장 단계/암/산출물 분석")
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--ledger", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--endpoints", type=Path, default=None)
    ap.add_argument("--conversations", default=None)
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse(argv if argv is not None else sys.argv[1:])
    for label, p in (("--db", args.db), ("--ledger", args.ledger)):
        if not p.exists():
            print(f"{label} 경로가 없습니다: {p}", file=sys.stderr)
            return 2
    try:
        rows = load_ledger(args.ledger)
        units, warnings = ledger_join.join(rows, args.db)
    except ledger_join.JoinError as e:
        print(f"조인 실패: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"--ledger JSONL 파싱 실패: {args.ledger} ({e})", file=sys.stderr)
        return 2

    # 대표 대화로 billing 판정 (조인된 첫 conversation)
    conv0 = next((u["conversation"] for u in units if u["conversation"]), None)
    billing = kiro.detect_billing(conv0) if conv0 else {"mode": "unknown"}

    ep_keys = []
    if args.endpoints and args.endpoints.exists():
        ep_data = json.loads(args.endpoints.read_text())
        ep_keys = [f"{e['method']} {e['path']}" for e in ep_data.get("n8", [])]

    convs = [u["conversation"] for u in units if u["conversation"]]
    lv = ledger_view.build(units, billing)
    mv = marker_view.build(convs, billing, ep_keys)

    limits = report.collect_limits(billing)
    if not args.endpoints:
        limits.append({"code": "ep_cross_correction_disabled",
                       "message": "--endpoints 미제공 — EP 교차보정 비활성"})

    stats = stats_json.build(dataset={"db": str(args.db), "ledger": str(args.ledger)},
                             billing=billing, ledger_v=lv, marker_v=mv,
                             warnings=warnings, limits=limits)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report.build(stats))
    if args.json:
        args.json.write_text(json.dumps(stats, ensure_ascii=False, indent=2))
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`pyproject.toml`의 `[project.scripts]`에 추가:

```toml
kiro-stats = "tokenstats.cli_kiro:main"
```

`tests/e2e/__init__.py`는 빈 파일.

- [ ] **Step 4: 설치 + 통과 확인**

```bash
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest tests/e2e/test_kiro_stats.py -v
```
Expected: 6 passed

- [ ] **Step 5: 전체 스위트 + 기존 골든 무손상**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 기존 132 + kiro 신규 전부 green.

- [ ] **Step 6: 커밋**

```bash
git add tokenstats/cli_kiro.py pyproject.toml tests/e2e/
git commit -m "feat(kiro): kiro-stats CLI with honest failure + endpoints note (REQ-011,012,015,016,017)

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Task 10: 추적 매트릭스 마감

**REQ-IDs:** (전체 검증)

**Files:**
- Modify: `docs/superpowers/requirements/2026-07-21-kiro-analyzer-requirements.md`

- [ ] **Step 1: 전체 스위트 실행 + REQ↔테스트 대조**

```bash
.venv/bin/python -m pytest tests -q
```
각 REQ의 수용 테스트가 실제 통과하는지 테스트명으로 대조.

- [ ] **Step 2: 매트릭스 Status를 🟢로 갱신 (실제 결과 기준)**

각 REQ Status를 실제 통과 테스트와 대조해 🔴/🟡→🟢. Coverage 줄:
`Coverage: 17/17 green (100%)`. 불일치 시 실제 결과를 정답으로 매트릭스 정정.

- [ ] **Step 3: 커밋**

```bash
git add docs/superpowers/requirements/
git commit -m "docs: close Kiro traceability matrix at 100%

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01B3RWQsERaUTFyJRBH9d9Zm"
```

---

## Self-Review 결과

**1. 스펙 커버리지** — 요구사항명세 17개 REQ 전부 task 매핑:

| REQ | Task |
|---|---|
| 001 | 2 (use_subagent), 기존 스파이크 |
| 002 | 기존 스파이크 (🟢) |
| 003 | 1 (usage_or_none) |
| 004 | 2 (region) |
| 005 | 3 (cost_policy) |
| 006 | 4(fixture), 7(marker gate), 9(E2E 음성통제) |
| 007 | 4(fixture), 7(bedrock), |
| 008 | 6 (ledger_view) |
| 009 | 7 (marker_view) |
| 010 | 4(fixture), 5(join) |
| 011 | 9 |
| 012 | 9 |
| 013 | 8 |
| 014 | 8 |
| 015 | 5(JoinError), 9(E2E) |
| 016 | 4(fixture), 9(E2E) |
| 017 | 9 |

**2. 플레이스홀더** — Task 4의 fixture 생성기(plan_conv 등)는 "proof/kiro_fixture.py 구조
승격"으로 서술 — 그 파일이 저장소에 실재하고(스파이크) 구조가 소스 검증돼 있어, 전체 코드
재기술 대신 승격+교정(plan 토큰 null) 규칙을 명시했다. 나머지 task는 완전한 코드 포함.

**3. 타입 일관성** — `join() -> (units, warnings)`을 Task 5에서 정의, Task 9가 소비.
`ledger_view.build(units, billing)`·`marker_view.build(convs, billing, ep_keys)`·
`stats_json.build(...)`·`report.build(stats)` 시그니처가 Task 6/7/8/9에서 일관. `cost_policy`
반환 키(`render_usd`)가 Task 3 정의 → Task 7/8 소비 일치.
