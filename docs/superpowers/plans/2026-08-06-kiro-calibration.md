# kiro 하이브리드 캘리브레이션 구현 플랜

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** kiro-stats에 ACP 세션 파일 × kirocrew 원장 조인 기반 "하이브리드
캘리브레이션" 절을 추가하고, 해설서·초급 튜토리얼 2문서를 작성한다.

**Architecture:** 신규 모듈 `tokenstats/kiro/acp_sessions.py`(세션 파일 어댑터)·
`tokenstats/kiro/calibration.py`(조인·분류·계산·뷰 데이터), `domain.py`의
`[segmentation] acp_marker_set` 키 확장, `cli_kiro.py` 배선(옵션 4종 + 검사
2계층 + 렌더/JSON). 문서 2종 + 계약 문서 3종 동기화.

**Tech Stack:** Python 3.12 stdlib only. 테스트 `.venv/bin/python -m pytest`.

**정본 문서 (구현자는 반드시 먼저 읽는다):**
- design spec: `docs/superpowers/specs/2026-08-06-kiro-calibration-design.md`
- 요구사항명세: `docs/superpowers/requirements/2026-08-06-kiro-calibration-requirements.md`
  — 수치·동작·exit 규약·진리표의 정본. 플랜과 불일치 시 **문서가 이긴다**.

## Global Constraints

- **워크트리 고정**: 첫 행동 `pwd` + `git branch --show-current` —
  `/Users/changjoonbaek/github_token-stats/token-stats/.claude/worktrees/kiro-calibration`
  + `worktree-kiro-calibration` 아니면 STOP. `git add` 명시 경로만. 커밋 전
  부모 해시 확인.
- **REQ 인용 관례**: 테스트명 `test_kcal_reqNNN_*`, 주석·docstring `kcal REQ-NNN`.
- **정직 게이트**: measured/heuristic은 분류 경로에서 유도(하드코딩 금지),
  추정은 `estimate_basis: "calibrated"` + "실측 아님" 문구. labeling_cost·
  kirocrew 절과 합산 금지.
- **하위호환**: 신규 옵션 미지정 시 byte 동일(기존 골든 3종 diff 0 상시 게이트).
- **금지 토큰**: 과거 코드네임 denylist(조합식) — 어떤 파일에도 쓰지 않는다.
- **exit 규약**: 설정 오류 2 / 가드 1 / 러너 3.
- 각 task 완료 시 요구사항명세 매트릭스 상태 갱신(🔴→🟡→🟢)을 같은 커밋에.
- **테스트 스케치 정책**: 플랜의 테스트 코드는 단언 계약의 정본 — 기존 헬퍼
  관례로 완성하되 단언 내용 변경 금지.
- 산문 한국어. 문서는 writing-documentation 스킬 규칙 준수.

---

### Task 1: ACP 세션 어댑터 + 픽스처 빌더 + 스키마 스냅샷

**REQ-IDs:** REQ-001, REQ-002

**Files:**
- Create: `tokenstats/kiro/acp_sessions.py`
- Create: `tests/fixtures/acp_sessions/__init__.py`(빈),
  `tests/fixtures/acp_sessions/build.py`,
  `tests/fixtures/acp_sessions/schema_snapshot.json`
- Test: `tests/unit/test_acp_sessions.py`

**Interfaces (Produces — 이후 task가 그대로 소비):**
```python
# tokenstats/kiro/acp_sessions.py
WRITE_TOOLS = frozenset({"fs_write"})   # kcal REQ-001 — tokenstats/core/kiro.py _TOOL_MAP 선례
SUBAGENT_TOOL = "use_subagent"          # kcal REQ-008 판정 기준 (정확 일치)

@dataclasses.dataclass
class AcpToolCall:
    name: str
    command: str      # input.command, 없으면 ""
    path: str         # WRITE_TOOLS만: input.path → input.file_path, 그 외 ""

@dataclasses.dataclass
class AcpTurn:
    index: int                      # 1기준
    prompt_text: str
    tool_calls: list[AcpToolCall]
    n_tool_uses: int

@dataclasses.dataclass
class AcpSession:
    session_id: str
    created_at: datetime            # UTC aware
    updated_at: datetime            # UTC aware
    turns: list[AcpTurn]
    n_skipped_lines: int            # 비JSON·비dict 줄
    n_unknown_kind: int             # 미지 kind 라인

@dataclasses.dataclass
class SessionMeta:
    session_id: str
    created_at: datetime            # UTC aware
    updated_at: datetime            # UTC aware
    title: str
    session_created_reason: str

class AcpSessionError(Exception): ...   # 명시 세션 파일 부재/메타 파손 — cli가 exit 2로 변환

def load_session(sessions_dir: Path, session_id: str) -> AcpSession: ...
def list_sessions(sessions_dir: Path) -> tuple[list[SessionMeta], int]:
    """(metas, n_skipped_meta). 파손 .json 메타는 스킵+카운트."""
```
- 픽스처 빌더 `tests/fixtures/acp_sessions/build.py`:
```python
def turn(prompt_text, tool_calls=()) -> dict: ...      # jsonl 라인 dict 3종 생성 헬퍼
def write_session(dir, session_id, turns, *, created_at, updated_at,
                  reason="subagent", broken_lines=0, unknown_kinds=0,
                  break_meta=False) -> None:
    """design §배경 3 스냅샷 스키마 그대로 <id>.jsonl + <id>.json 기록.
    tool_calls 항목: {"name","command","path"|"file_path"} — write/비-write 구분 생성."""
```

- [ ] **Step 1**: `schema_snapshot.json` 작성 — 명시적 envelope 구조(리뷰 반영):
  `{"capture_metadata": {"captured_at": "2026-08-06", "kiro_cli_version":
  "2.16.x"}, "session_meta": {<메타 7필드 새니타이즈 예시>}, "jsonl_records":
  [<각 kind 1라인>]}`. 스키마 잠금 테스트는 `session_meta`/`jsonl_records`
  하위 키만 빌더 산출과 비교한다(capture_metadata는 비교 제외).
- [ ] **Step 2**: 실패 테스트 작성 (`tests/unit/test_acp_sessions.py`) — 핵심 단언:
```python
def test_kcal_req001_parse_contract(tmp_path):
    """3턴 + 깨진 줄 2 + 미지 kind 1 + write/비-write path 혼재."""
    b.write_session(tmp_path, "s1", [
        b.turn("GRB 지시", [{"name": "shell", "command": "echo hi"}]),
        b.turn("2턴", [{"name": "fs_write", "command": "", "path": "/w/a.md"},
                        {"name": "fs_read", "path": "/r/b.md"}]),
        b.turn("3턴", []),
    ], created_at=T0, updated_at=T1, broken_lines=2, unknown_kinds=1)
    s = load_session(tmp_path, "s1")
    assert len(s.turns) == 3 and s.turns[0].index == 1
    assert s.turns[1].tool_calls[0].path == "/w/a.md"      # write → 채움
    assert s.turns[1].tool_calls[1].path == ""             # 비-write → 빈 값
    assert s.n_skipped_lines == 2 and s.n_unknown_kind == 1
    assert s.created_at.tzinfo is not None                 # UTC aware

def test_kcal_req001_write_path_priority(tmp_path): ...    # path > file_path
def test_kcal_req001_zero_prompt(tmp_path): ...            # turns == [], 무크래시
def test_kcal_req001_missing_session(tmp_path): ...        # AcpSessionError
def test_kcal_req001_snapshot_schema_lock(): ...           # 빌더 산출 키 == snapshot 키
def test_kcal_req002_list_and_broken_meta(tmp_path): ...   # (metas, n_skipped_meta)
```
- [ ] **Step 3**: red 확인 → 구현 → green (`pytest tests/unit/test_acp_sessions.py -v`)
- [ ] **Step 4**: 매트릭스 REQ-001(unit 절반)·REQ-002 🟡→🟢(E2E 절반은 Task 3에서
  🟢 완성 — REQ-001은 🟡로 두고 사유 명기), 커밋
  `feat(kiro): ACP 세션 파일 어댑터 + 픽스처 (kcal REQ-001/002)`.

### Task 2: domain 키 확장 + 조인·분류·계산 코어

**REQ-IDs:** REQ-003/004(코어 — E2E는 Task 3), REQ-005(코어), REQ-006(unit —
E2E는 Task 3), REQ-007(코어), REQ-008/009(코어 계산 — 렌더·블록은 Task 3)

**Files:**
- Modify: `tokenstats/core/domain.py` (Segmentation·allow-list·from_toml —
  `acp_marker_set: str | None = None`, 형제 필드 `marker_set` 관례 통일)
- Modify: `tokenstats/core/profile.py` (로드 시 acp_marker_set 타입·
  marker_sets 존재 검증 — 기존 marker_set 검증(145-149행) 선례)
- Create: `tokenstats/kiro/calibration.py`
- Test: `tests/unit/test_domain_config.py`(추가),
  `tests/unit/test_calibration.py`(신규)

**Interfaces (Consumes):** Task 1의 AcpSession/AcpTurn/SessionMeta/list_sessions.
**Interfaces (Produces):**
```python
# tokenstats/kiro/calibration.py
@dataclasses.dataclass
class JoinedTurn:
    turn: AcpTurn
    record: dict                    # crew_ledger tokens 레코드 (provider=="acp")
    stage: str                      # 분류 라벨 or "unclassified"
    source: str                     # "marker" | "rules" | "" (unclassified)
    has_subagent: bool              # any(tc.name == SUBAGENT_TOOL)

class CalibrationError(Exception):  # cli가 exit 2 + 사유로 변환
    ...

def join_explicit(session: AcpSession, records: list[dict]) -> list[JoinedTurn]:
    """records는 이미 slot+provider=='acp' 필터·ts 정렬 완료 전제.
    수 불일치 → CalibrationError."""

def auto_match(metas, sessions_dir, records) -> tuple[AcpSession, SessionMeta, dict]:
    """메타 시간창 사전 필터 → 통과 후보만 load_session(그 스냅샷 재사용 —
    kcal REQ-004). 유일 후보의 (session, meta, diagnostics) 반환. 0건/2건+ →
    CalibrationError(진단: 탈락 사유/통과 후보 나열, 상한 20건+총건수)."""

def classify_turns(joined, marker_re, marker_set, stage_schema) -> list[JoinedTurn]:
    """지속형: 이벤트 턴부터 다음 이벤트 전까지 라벨·source 상속 (kcal REQ-005).
    rules 평가는 segment/rules.py::label_turns의 sentinel+any() 패턴 재사용
    (calls = tool_calls or [("","","")]) — 다중 호출 OR + 0-호출 턴 위치 술어
    보장. tool_name은 core/kiro.py _TOOL_MAP 캐논명으로 매핑 후 비교.
    after_turn은 AcpTurn.index(Prompt 1기준 — 의도적 이탈, 문서 명시)."""

def build_view(joined, calibration_total, session_id, slot,
               counters: dict) -> dict:
    """counters = {"n_skipped_lines": int, "n_unknown_kind": int,
    "n_skipped_meta": int}. 리포트 절+stats.json 블록용 view 데이터 —
    attribution 유도(rules 기여 시 heuristic), estimate 진리표(design §4),
    30% 경고 플래그, stage_schema 정렬. credits 등 수치 필드는
    crew_view._num류 방어 coerce로 합산(무가공 원장 전제 — 리뷰 반영)."""
```

- [ ] **Step 1**: `test_domain_config.py`에 실패 테스트 (시그니처는 실코드
  `segmentation_from_toml(raw, base_dir)` — 리뷰 반영) —
```python
def test_kcal_req006_acp_marker_set_key(tmp_path):
    seg = domain.segmentation_from_toml({"acp_marker_set": "grb"}, tmp_path)
    assert seg.acp_marker_set == "grb"

def test_kcal_req006_existing_keys_unchanged(tmp_path): ...  # 기존 로드 회귀 없음
def test_kcal_req006_profile_validates_undefined_set(): ...  # profile.py 로드 시 미정의 셋 거부
```
- [ ] **Step 2**: domain.py 확장(green) — `Segmentation(acp_marker_set: str = "")` +
  allow-list `{"mode", "marker_set", "boundaries", "acp_marker_set"}`.
- [ ] **Step 3**: `test_calibration.py` 실패 테스트 — join 수 불일치/provider 필터/
  auto_match 유일·0건(탈락 사유)·2건+(메타 시간창 사전 필터·진단 상한 포함)/
  지속형 상속·rules 폴백(캐논 tool_names·sentinel 0-호출 after_turn)·
  subagent_boundary exit 사유/진리표 3행/attribution 유도/30% 경계(30.0%
  경고 없음, 30.1% 경고)/path_* write 한정/수치 coerce(credits가 bool·문자열)/
  **시간 경계 단위 테스트**(Z vs +09:00 동치·양 끝 포함·1µs 밖 비겹침·naive
  거부 — 리뷰 반영). 각 단언은 요구사항명세 REQ-004~007 수용기준 문면을 따른다.
- [ ] **Step 4**: calibration.py 구현 → green → 매트릭스 REQ-005/006/007 전부
  🟡(코어·unit — E2E 마감은 Task 3, 리뷰 반영: REQ-006도 E2E 전까지 🟡), 커밋
  `feat(kiro): 캘리브레이션 코어(조인·분류·계산) + acp_marker_set 키 (kcal REQ-005~007)`.

### Task 3: cli_kiro 배선 — 옵션·검사 2계층·렌더·stats.json + E2E 전체

**REQ-IDs:** REQ-003, REQ-004, REQ-005, REQ-007, REQ-008, REQ-009, REQ-010,
REQ-011, REQ-012 (+REQ-001 E2E 절반 마감)

**Files:**
- Modify: `tokenstats/cli_kiro.py`, `tokenstats/kiro/report.py`(절 삽입 —
  kirocrew 절과 limits 사이, 리뷰 반영), `tokenstats/kiro/stats_json.py`
  (`kiro_calibration` 블록 전달), `calibration.py` 내 렌더 함수
- Modify: `tokenstats/core/cli_paths.py` 소비부(`[paths] acp_sessions` 키)
- Test: `tests/e2e/test_kiro_stats.py`(추가)

**Interfaces (Consumes):** Task 1·2의 전체 공개 함수. 기존
`crew_ledger.load_records`, `apply_profile_paths`, kirocrew 절 렌더 위치.

- [x] **Step 1**: CLI 옵션 4종 추가(`--acp-sessions`(Path)·`--acp-session`(str)·
  `--slot`(str)·`--calibration-total`(float)) + **파싱 직후 검사는 REQ-010 ①
  (CLI `--no-kirocrew` × CLI acp 옵션 모순)만**. `--no-kirocrew` 시 `[paths]`
  에서 `kirocrew_usage`와 함께 `acp_sessions`도 병합 제외(REQ-012). **의존
  검사 ②③은 병합 이후**([paths] acp_sessions 활성화 지원 — 리뷰 반영).
- [x] **Step 2**: **병합 후 의존 검사(②③) + 의미 검사**(kirocrew 블록 산출
  이후 — REQ-010 ④⑤⑥: total 유한 양수 검증 포함 C-19) → 조인·분류·계산 →
  절 렌더(report.py — kirocrew 절과 limits 사이, 머리말 문구·카운터 3종·
  ⚠표기·경고·"unclassified" 리터럴 행) → stats_json.py에 `kiro_calibration`
  블록 전달.
- [x] **Step 3**: E2E 테스트 일괄 작성 — `test_kcal_req003_*`(명시 조인·
  C-18 혼재·부재·수 불일치), `test_kcal_req004_*`(유일·0건·2건+·C-13),
  `test_kcal_req005_*`(C-14 상속·C-6 rules·술어 양음성·subagent_boundary),
  `test_kcal_req006_e2e_*`(미정의 셋 exit 2), `test_kcal_req007_*`(C-1 수치·
  C-2·C-11·C-19), `test_kcal_req008_*`(C-12 문구·C-15·C-16 양음성·C-17),
  `test_kcal_req009_*`(블록·attribution 유도·미활성 키 없음),
  `test_kcal_req010_*`(6종 위반·슬롯 목록), `test_kcal_req011_byte_identical`
  (md/stats.json/stderr 완전 비교 — test_kc_req007 방식),
  `test_kcal_req012_*`(paths 키·no-kirocrew 병합 제외),
  `test_kcal_req001_e2e_counters_propagate`(C-9). 픽스처는 acp_sessions 빌더 +
  kcbuild(kirocrew 샤드) + kiro fixture(db/ledger) 조합.
- [x] **Step 4**: green(17개 신규 E2E 전부 1회차 통과 — 코어가 Task 2에서 이미
  단위 테스트로 확정돼 있어 배선 구현이 명세와 바로 합치) → 전체 스위트
  581 passed/1 skipped(기준선 564+1 대비 +17) + 골든 3종 diff 0 확인 →
  매트릭스 REQ-001·003~012 🟢, 커밋
  `feat(kiro): kiro-stats 하이브리드 캘리브레이션 절 (kcal REQ-003~012)`.

### Task 4: 문서 2종 + 계약 문서 동기화 + 게이트

**REQ-IDs:** REQ-013, REQ-014, REQ-015

**Files:**
- Create: `docs/kiro-calibration-methodology.md`, `docs/kiro-calibration-tutorial.md`
- Modify: `docs/guide.md`(§12), `docs/profile-schema.md`,
  `docs/stats-json-contract.md`, `README.md`(1줄)
- Test: `tests/e2e/test_kiro_stats.py`(문서 게이트 3건 추가)

**Interfaces (Consumes):** Task 3의 확정된 CLI 옵션명·절 제목·블록 스키마·문구.

- [x] **Step 1**: methodology 작성 — 요구사항 REQ-013 목차(원리/데이터 흐름/실증
  수치(rep3-C 0.3111/1.3713/0.7100, 프레임 프로브 metering 배치, 서브에이전트
  프로브 0.3182)/한계(GetUsageLimits 한 줄 정의 포함)/로드맵). writing-documentation
  규칙 적용.
- [x] **Step 2**: tutorial 작성 — REQ-014 목차(전제(README 링크)→kirocrew 1~3회
  (프롬프트 템플릿 코드블록)→kiro-cli footer→kiro-stats 명령 1줄→표 해석→FAQ).
  전 명령 복붙 가능(실제 옵션명 그대로).
- [x] **Step 3**: guide §12·profile-schema(`[paths] acp_sessions`·
  `[segmentation] acp_marker_set`)·stats-json-contract(`kiro_calibration` 전체
  필드 + estimate_basis 별도 어휘 표, attribution 4종 표 불변)·README 1줄.
- [x] **Step 4**: 문서 게이트 테스트 3건(red→green) —
  `test_kcal_req013_docs_methodology`(문자열: calibrated·실측 아님·서브에이전트·
  30%·프레임 보존·GetUsageLimits), `test_kcal_req014_docs_tutorial`(전제 절·
  README 참조·명령 블록·FAQ), `test_kcal_req015_docs_contracts`(4문서 신 계약
  문자열 + attribution 4종 불변).
- [x] **Step 5**: 전체 스위트 green → 매트릭스 15/15 마감, 커밋
  `docs(kiro): 캘리브레이션 해설서·튜토리얼 + 계약 동기화 (kcal REQ-013~015)`.

## 마감 게이트 (플랜 밖 파이프라인 — 참고)

전 태스크 후: 전체 스위트 green → 최종 전체 브랜치 리뷰(스펙 준수+품질) →
fix wave → PR #4 → CI green → 인박스 1회(safe_default=리베이스 머지) →
리베이스 머지 → 워크트리 제거 → 문서 Drive/Evernote 업로드.

## 리뷰 기록 (2026-08-06, 3-벤더 — 신 지침 구성)

Sonnet(본) + Gemini(gemini-3.6-flash-high) + GPT(gpt-5.6-sol-high, cursor).
22건 판정: 21 채택 / 1 부분 기각(대규모 디렉터리 성능 테스트 — 비례성; 사전
필터·진단 상한은 채택). 주요 반영: 의존 검사 병합 후 이동([paths] 활성화
정합), tool_names 캐논 매핑, after_turn ACP 의미(Prompt 인덱스) 문서화 이탈,
segmentation_from_toml 시그니처 정정, report.py/stats_json.py 파일 목록 추가,
_num coerce·rules sentinel 패턴 인용, profile.py 로드 검증, REQ-011 결정적
기준 정정, 시간 경계 단위 테스트, 스냅샷 envelope, auto_match 메타 동반,
REQ-006 🟡 유지, Task 2 REQ-IDs 확장. design·requirements에 동일 역전파.
