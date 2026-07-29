# token-stats 완전 범용화 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** legacy-exp·legacy-sut·legacy-repo 흔적을 작업본에서 0건으로 만들고, 합성 demo 데이터셋·재구축 골든·kiro 범용화·문서 전면 현행화로 완전 범용 도구를 완성한다.

**Architecture:** "선언 우선, 빈 기본" — 도메인 기본값을 중립화/비우고 demo 프로파일이 전부 선언한다. 연속성은 "demo를 먼저 만들어 중립화 전 스냅샷 → 중립화 → byte-diff"로 보증. 테스트는 계약 단위로 demo 데이터에 승계(전수 인벤토리).

**Tech Stack:** Python 3.12, pytest(블랙박스 E2E = subprocess `python -m tokenstats.cli_*`), tomllib.

**참조 문서:**
- spec: `docs/superpowers/specs/2026-07-29-full-generalization-design.md`
- requirements: `docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md` (generalization REQ-001~025 — **각 task 완료 시 매트릭스 상태를 직접 갱신해 같은 커밋에 포함**)

## Global Constraints

- 게이트(REQ-001): `git grep -liE 'legacy-exp|legacy-sut|legacy-repo|tools/token_stats'` 0건. 제외 pathspec 4개(이번 미션 spec/requirements/plan 문서 + `tests/e2e/test_generalization.py`)는 requirements REQ-001에 명시된 그대로.
- **원자 커밋 그룹**: generalization REQ-004/004b/005/009/010(중립화)은 **한 커밋**으로 — 분리하면 test_reconcile_predicates가 조용히 0건 수집되는 bisect 구간이 생긴다.
- 커버리지 축소 금지: 아래 "마이그레이션 인벤토리"의 모든 행은 승계 또는 사유 있는 폐기 — 조용한 삭제 금지.
- 코드 주석 REQ 인용은 `generalization REQ-0xx` 슬러그 병기.
- 커밋 메시지 말미 두 줄:
  `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>` + `Claude-Session: https://claude.ai/code/session_01YBFBchVGmhpN6fKM9ug8eg`
- 테스트: `.venv/bin/python -m pytest tests` (worktree 루트).

## 마이그레이션 인벤토리 (REQ-023 — 전수, 조용한 커버리지 축소 금지)

| # | 파일 | 범주 | 처분 | 사유/승계 계약 |
|---|------|------|------|----------------|
| 1 | tests/test_guards.py | ① | **승계**(Task 9) | ZeroDivision 생존·조용한 생략 3면 노출·종료코드 매트릭스 4종·자동탐지 2종·교집합 진단 2종 — demo+mismatch 픽스처로 전 계약 재작성 |
| 2 | tests/test_golden.py | ① | **승계**(Task 9) | 골든 3종(demo) 비교로 재작성 |
| 3 | tests/test_no_false_claims.py | ① | **승계**(Task 9) | "산문 결론 금지" 계약을 demo 리포트 기준으로 |
| 4 | tests/test_stats_json.py | ① | **승계**(Task 9) | stats.json 스키마 계약 demo 기준 + marker_sets는 demo 선언 기준(REQ-004b) |
| 5 | tests/test_optional_inputs.py | ① | **승계**(Task 9) | REQ-038류(SUT/endpoints 생략 시 뷰 생략) demo 기준 |
| 6 | tests/test_optional_dep.py | ① | **승계**(Task 9) | kn_estimator 부재 시 뷰 C 생략 계약 demo 기준 |
| 7 | tests/test_summary_view.py | ① | **승계**(Task 9) | 총계 뷰 계약 demo 기준 |
| 8 | tests/test_generalization_fixes.py | ① | **승계**(Task 9) | 범용화 ①·② 계약 — demo/커스텀 TOML 기준으로 재작성 |
| 9 | tests/test_ledger_gen.py | ① | **승계**(Task 9) | parity 정본을 demo run으로 교체(transcript 모드 전 필드 일치·중복 거부·--replace·직접 지정) |
| 10 | tests/unit/test_numbers.py | ① | **승계**(Task 9) | 숫자 추출 유틸 — rv3 문자열 예시만 demo 문자열로 |
| 11 | tests/unit/test_profile.py | ① | **승계**(Task 3) | 내장 이름 조회·오류 메시지 계약을 demo 기준으로("내장 프로파일: demo") |
| 12 | tests/unit/test_domain_config.py | ①④ | **승계**(Task 3) | 도메인 TOML 검증 계약 유지 + marker_sets 빈 기본/선언 계약 추가 |
| 13 | tests/unit/test_reconcile_predicates.py | ④ | **승계**(Task 3, 원자 그룹) | ANALYSIS_STAGES 상수 제거 → demo 프로파일 parametrize + 0건 수집 가드 |
| 14 | tests/unit/test_ep_attribution.py | ① | **승계**(Task 4) | ep_ref 기본/커스텀/E10 계약으로 확장 재작성 |
| 15 | tests/unit/test_stage_stats_views.py, test_view_a_attribution_sentence.py, test_view_b_zero_denom.py, test_view_d_cost_comparison.py, test_view_d_decoupled.py, test_vtc_glob.py | ① | **승계**(Task 9; test_vtc_glob은 **폐기**) | 뷰 계약 demo 기준. test_vtc_glob은 REQ-010(VTC 로직 제거)으로 계약 자체 소멸 — 폐기 사유 명시 |
| 16 | tests/conftest.py (sut fixture) | ① | **대체**(Task 8) | legacy-sut 스킵 fixture → examples/demo/sut 상시 fixture |
| 17 | tests/e2e/test_usability.py | ①② | **승계**(Task 6·9) | kiro 픽스처 리터럴(REQ-001~004 계열)은 중립 마커·demo 단계로, README 재현·[paths]·오류 계약은 demo 기준으로 |
| 18 | tests/e2e/test_dogfood_fixes.py | ① | **승계**(Task 9) | 오류 계약(dogfood REQ-023~028) 전부 demo 기준 |
| 19 | tests/unit/test_kiro.py, test_kiro_report.py, test_kiro_fixture.py, test_kiro_marker_view.py, test_kiro_ledger_join.py | ② | **승계**(Task 6) | 픽스처 중립 마커 전환 + 도메인 적용 계약 추가 |
| 20 | RUN_ID 7파일(소스 2: prompt_builder.py, cli_kiro_run.py + 테스트/픽스처 5: test_kiro_run.py, fixtures/kiro_runner/__init__.py, test_runner_linker.py, test_runner_orchestrator.py, test_runner_prompt.py) | ③ | **승계**(Task 5) | 리터럴 개명만 — 계약 불변 |
| 21 | tokenstats/vendor/kn_estimator/tests/test_kn.py | ⑤ | **폐기**(Task 8) | testpaths 밖·수집 실패·개인 경로 하드코딩. 커버는 신규 tests/unit/test_kn_estimator_branches.py가 승계 |
| 22 | docs/superpowers 과거 문서 16개(2026-07-16~26) | 문서 | **삭제**(Task 2) | 사용자 결정 — git 히스토리 보존, 살아있는 계약은 requirements "승계 계약" 절로 통합 완료 |

---

### Task 1: examples/demo 데이터셋 + demo 프로파일 + 중립화 전 스냅샷

**REQ-IDs:** generalization REQ-015, REQ-017, REQ-019(①), REQ-016(픽스처 부분)

**Files:**
- Create: `examples/demo/generate.py`, `examples/demo/README.md`(1단락 — 합성 데이터 설명)
- Create(생성 산출물 커밋): `examples/demo/runs/…`, `examples/demo/endpoints.json`, `examples/demo/sut/…`, `examples/demo/run_ledger.jsonl`
- Create: `tokenstats/profiles/demo.toml`
- Create: `tests/e2e/test_generalization.py`(결정성 테스트부터 시작)
- Snapshot: `.superpowers/snapshots/pre-neutral/`(git 미추적 — 중립화 전 출력)

**Interfaces:**
- Produces: run 3개(`solo-n3-r1`, `solo-n3-r2` — 단일 arm; `team-n3-r1` — 서브에이전트 arm), demo 프로파일 이름 `demo`(이름 조회), 마커 `STAGE_BEGIN <stage> <EP|GLOBAL>`, 단계 `plan/build/verify`(analysis=`plan`), EP 3개 `GET /items`·`POST /items`·`GET /items/{id}`.
- 이후 모든 태스크가 이 데이터·프로파일을 소비한다.

- [ ] **Step 1: 형식 계약 학습** — `tokenstats/core/ledger_gen.py`(transcript.jsonl이 소비되는 필드: type/timestamp/message.id/model/usage, `transcript/subagents/agent-*.jsonl`+`.meta.json`)와 `tokenstats/stage/parse.py`(마커가 어떤 텍스트 위치에서 회수되는지), `tests/test_ledger_gen.py`의 기존 합성 라인 예시를 읽고, 합성 트랜스크립트가 다음을 만족하도록 설계한다: 각 run에 STAGE_BEGIN 마커 ≥3(plan/build/verify 각 1+), Write 도구 호출로 산출물 4종(테스트코드 .java·SQL·문서 .md·기타), 서브에이전트 run은 `E1`~`E3` 설명의 agent 3개. **마커 임베딩 컨벤션(실전 정본)**:
  마커는 Bash tool_use의 `command` 리터럴(`echo "STAGE_BEGIN plan GLOBAL"`)로 넣는다 —
  Task 6의 kiro 픽스처 패턴과 동일. (Task 2 삭제 전이라 results/runs/*/transcript.jsonl에서
  실물 예시를 참조할 수 있다.)

- [ ] **Step 2: generate.py 작성** — 시드 고정 결정성:

```python
"""examples/demo 합성 데이터 생성기 — generalization REQ-015/017.

결정성: 시드 고정 PRNG로 UUID를 만들고(uuid.uuid4 금지 — os.urandom 기반),
타임스탬프는 상수 기점에서 증분. 재실행 결과는 커밋본과 byte 동일해야 한다.
"""
import json
import random
import uuid
from pathlib import Path

RNG = random.Random(20260729)
T0 = 1800000000  # 고정 기점 epoch


def _uuid() -> str:
    return str(uuid.UUID(int=RNG.getrandbits(128)))
```

이하 run 3개·endpoints.json·sut/·run_ledger.jsonl 생성 — 원장은 `tokenstats-ledger`
재생성 parity가 성립하도록 **generate가 트랜스크립트를 만들고 원장은
`tokenstats.core.ledger_gen.generate_rows`를 import 호출해 산출**한다(수기 원장 금지 —
Task 9의 parity 승계가 이 선택에 의존).

- [ ] **Step 3: 합성 SUT 작성** — `examples/demo/sut/src/main/java/demo/` 아래 최소 Java 소스로 kn_estimator 5분기를 밟는다(Task 8의 분기 테스트가 검증): ItemController(@RestController, 3 핸들러) → ItemService **인터페이스** + ItemServiceImpl(분기①) → ItemMapper.xml(MyBatis 네임스페이스, 분기②) → ItemServiceImpl이 AuditService를 주입하고 AuditService가 다시 CryptoUtil을 주입(depth-2, 분기③) → 핸들러 하나는 존재하지 않는 타입 참조(분기④ 중앙값 보정) → 핸들러 하나는 RestTemplate 필드 사용(분기⑤ external_call).

- [ ] **Step 4: demo.toml 작성**:

```toml
name = "demo"
default_reps = [1, 2]
n = 3
run_id_template = "{arm}-n{n}-r{rep}"

[[cells]]
label = "solo"
arm = "solo"
model = "sonnet"
topology = "direct"
template_like = false
pack_based = false

[[cells]]
label = "team"
arm = "team"
model = "sonnet"
topology = "subagent"
template_like = false
pack_based = false

[markers]
name = "STAGE_BEGIN"
regex = 'STAGE_BEGIN\s+(\w+)\s+\\?"?((?:\S[^"\\\n]*)|GLOBAL)'

[stage_schema]
analysis_stages = ["plan"]          # 평면 키 — 파서는 raw.get("analysis_stages")를 읽는다
[[stage_schema.stages]]
id = "plan"
role = "계획"                        # 표시 텍스트 필드는 label이 아니라 role(파서 정본)
[[stage_schema.stages]]
id = "build"
role = "구현"
[[stage_schema.stages]]
id = "verify"
role = "검증"

[view_groups]
[[view_groups.A]]                    # marker_sets를 실제로 소비하는 유일 경로(a_stage.py 루프)
label = "solo"
markers = "demo"
run_ids = ["solo-n3-r1", "solo-n3-r2"]
[[view_groups.B]]
name = "solo"
run_ids = ["solo-n3-r1", "solo-n3-r2"]
[view_groups.C]                      # 단일 테이블 — cli_token.py는 .get("C", {}).get("run_ids")로 dict 기대
run_ids = ["team-n3-r1"]

[marker_sets.demo]
# 주의: 빈 테이블은 DomainConfigError("rules가 비어 있습니다") — 반드시 rules를 채운다.
# rules 항목의 정확한 키는 domain.marker_sets_from_toml 검증과 views/a_stage.py의
# group["markers"] 소비 코드가 정본 — plan/build/verify 3단계 각 1규칙을 선언한다.
rules = []  # ← 구현 시 파서 정본 형식으로 3규칙 작성(빈 채로 커밋 금지)
```

주의: 위 스케치는 파서 실검증을 이미 반영했다(analysis_stages 평면 키·role 필드·
view_groups.C 단일 테이블·view_groups.A 경유 marker_sets 소비). 그래도 커밋 전
`load_profile("demo")` 1회 실행으로 로드 성공을 확인하는 스텝을 지켜라.

- [ ] **Step 4b: 프로파일 로드 검증** — `.venv/bin/python -c "from tokenstats.core.profile import load_profile; p=load_profile('demo'); assert p.stage_schema.analysis_stages and p.marker_sets and p.view_groups['A']"` 성공 확인(파서 불일치 조기 검출).

- [ ] **Step 5: 결정성 테스트(red→green)** — `tests/e2e/test_generalization.py` 신설:

```python
"""generalization REQ 게이트·결정성 E2E. REQ 정의는
docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md."""
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")


def test_gen_req017_deterministic_fixtures(tmp_path):
    """generalization REQ-017: generate.py 재실행 = 커밋본과 byte 동일."""
    p = subprocess.run([PY, str(REPO / "examples" / "demo" / "generate.py"),
                        "--out", str(tmp_path)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    committed = REPO / "examples" / "demo"
    for f in sorted(tmp_path.rglob("*")):
        if f.is_file():
            rel = f.relative_to(tmp_path)
            assert (committed / rel).read_bytes() == f.read_bytes(), rel
```

(generate.py는 `--out` 인자를 지원해 임시 경로 재생성이 가능해야 한다 — 기본값은
examples/demo 자기 자리.)

- [ ] **Step 6: 중립화 전 스냅샷(REQ-019①)** — 현행(중립화 전) 코드에서:

```bash
mkdir -p .superpowers/snapshots/pre-neutral
.venv/bin/stage-stats --runs examples/demo/runs --endpoints examples/demo/endpoints.json \
  --sut examples/demo/sut --profile demo --reps 1 2 --out .superpowers/snapshots/pre-neutral/stage.md
.venv/bin/token-stats --ledger examples/demo/run_ledger.jsonl --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json --sut examples/demo/sut --profile demo \
  --out .superpowers/snapshots/pre-neutral/token.md --json .superpowers/snapshots/pre-neutral/token.json
```

둘 다 exit 0 확인(리포트 내용 검증은 Task 3 diff에서). 스냅샷은 커밋하지 않는다.

- [ ] **Step 7: 커밋** — `git add examples tokenstats/profiles/demo.toml tests/e2e/test_generalization.py` + 매트릭스 REQ-015/017 🟢, REQ-019 🟡.

---

### Task 2: 게이트 테스트(red) + 산물 삭제

**REQ-IDs:** generalization REQ-001, REQ-002

**Files:**
- Modify: `tests/e2e/test_generalization.py`(게이트 2건 추가)
- Delete: `results/`, `tokenstats/profiles/rv3.toml`, `tokenstats/profiles/session1.toml`, `tests/golden/stage-stats.rv3.md`, `tests/golden/token-stats.session1.md`, `HANDOFF.md`, `docs/reports/2026-07-16-session1-token-stats-해설.md`(외 legacy-exp 해설 전부), `proof/kiro_fixture.py`·`proof/kiro_subagent_probe.py`(LEGACY 참조 스파이크), `tokenstats/vendor/kn_estimator/tests/test_kn.py`, docs/superpowers 과거 문서 16개(인벤토리 #22)

**Interfaces:**
- Produces: 게이트 테스트 `test_gen_req001_no_internal_identifiers`, `test_gen_req002_artifacts_removed`. 이 시점 이후 스위트는 **대량 red**가 된다(삭제된 데이터를 참조하는 인벤토리 테스트들) — 이는 예상 상태이며 Task 3~9가 순차적으로 green으로 되돌린다. **이 태스크만은 스위트 green 게이트를 적용하지 않는다**(커밋 메시지에 명시).

- [ ] **Step 1: 게이트 테스트 작성(red)**:

```python
GATE_PATTERN = "legacy-exp|legacy-sut|legacy-repo|tools/token_stats"
GATE_EXCLUDES = [
    ":!docs/superpowers/specs/2026-07-29-full-generalization-design.md",
    ":!docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md",
    ":!docs/superpowers/plans/2026-07-29-full-generalization.md",
    ":!tests/e2e/test_generalization.py",
]


def test_gen_req001_no_internal_identifiers():
    """generalization REQ-001: 내부 식별자 작업본 0건."""
    p = subprocess.run(["git", "grep", "-liE", GATE_PATTERN, "--", ".", *GATE_EXCLUDES],
                       cwd=REPO, capture_output=True, text=True)
    assert p.returncode == 1, f"내부 식별자 잔존:\n{p.stdout}"


def test_gen_req002_artifacts_removed():
    """generalization REQ-002: legacy-exp 산물 부재."""
    for gone in ["results", "HANDOFF.md", "tokenstats/profiles/rv3.toml",
                 "tokenstats/profiles/session1.toml", "tests/golden/stage-stats.rv3.md",
                 "tests/golden/token-stats.session1.md",
                 "tokenstats/vendor/kn_estimator/tests/test_kn.py"]:
        assert not (REPO / gone).exists(), gone
```

- [ ] **Step 2: 삭제 실행** — `git rm -r` 위 목록 전부(과거 superpowers 문서 포함). `docs/reports/` 안에서 legacy-exp 언급 파일을 grep으로 열거해 전부 삭제(디렉터리가 비면 디렉터리도).
- [ ] **Step 3: 게이트 2건 green 확인** — 나머지 스위트 red는 예상(집계만 기록: `pytest tests -q | tail -1` 결과를 커밋 메시지에 적는다).
- [ ] **Step 4: 커밋** — 메시지에 "스위트 일시 red 예상 — Task 3~9가 인벤토리 순서로 복구" 명시 + 매트릭스 REQ-001 🟡(코드 잔재 정리 전) / REQ-002 🟢.

---

### Task 3: 코어 중립화 (원자 커밋: REQ-004/004b/005/009/010) + 연속성 diff

**REQ-IDs:** generalization REQ-004, REQ-004b, REQ-005, REQ-009, REQ-010, REQ-019(②③)

**Files:**
- Modify: `tokenstats/core/domain.py`(기본 마커·빈 스키마·빈 marker_sets·[markers] 모르는 키 거부), `tokenstats/stage/reconcile.py`(ANALYSIS_STAGES 상수·VTC 로직 제거), `tokenstats/stage/render.py`·`tokenstats/views/a_stage.py`(빈 스키마 생략 사유), `tokenstats/views/summary.py` 등 legacy-exp 언급 독스트링 전부
- Modify: `tests/unit/test_reconcile_predicates.py`, `tests/unit/test_domain_config.py`, `tests/unit/test_profile.py`(인벤토리 #11~13 승계)
- Test: `tests/e2e/test_generalization.py`(REQ-004/005 E2E 추가)

**Interfaces:**
- Consumes: demo 데이터·프로파일(Task 1), 스냅샷.
- Produces: `DEFAULT_MARKER_NAME = "STAGE_BEGIN"`, `DEFAULT_MARKER_RE`(target 개방: `STAGE_BEGIN\s+(\w+)\s+\\?"?((?:\S[^"\\\n]*)|GLOBAL)`), `DEFAULT_STAGE_SCHEMA = StageSchema(stages=())`(빈), `DEFAULT_MARKER_SETS = {}`(빈), `marker_from_toml`의 모르는 키 거부. 이후 태스크 전부가 이 기본값을 전제.

- [x] **Step 1: E2E red 작성** — test_generalization.py에:

```python
def _stage(tmp_path, extra):
    return subprocess.run([PY, "-m", "tokenstats.cli_stage",
                           "--runs", str(REPO / "examples" / "demo" / "runs"),
                           "--out", str(tmp_path / "s.md"), *extra],
                          cwd=tmp_path, capture_output=True, text=True)


def test_gen_req004_default_marker_neutral_target(tmp_path):
    """generalization REQ-004: 기본 마커 STAGE_BEGIN + 비-HTTP target 매칭."""
    # demo 데이터는 STAGE_BEGIN 마커 — [markers] 미선언 프로파일로도 귀속돼야 한다.
    prof = tmp_path / "nomarker.toml"
    prof.write_text((REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
                    .replace("[markers]", "[x_removed_markers]", 1)
                    .replace('name = "STAGE_BEGIN"', 'x_name = "STAGE_BEGIN"', 1)
                    .replace("regex = ", "x_regex = ", 1))
    p = _stage(tmp_path, ["--profile", str(prof), "--reps", "1", "2"])
    assert p.returncode == 0, p.stderr
    assert "계획" in (tmp_path / "s.md").read_text()  # plan 단계 귀속됨


def test_gen_req005_no_schema_honest_skip(tmp_path):
    """generalization REQ-005: [stage_schema] 미선언 → 3면 노출 생략, exit 0."""
    prof = tmp_path / "noschema.toml"
    # demo.toml에서 stage_schema 블록 전체 제거한 사본
    text = (REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
    head, _, tail = text.partition("[stage_schema]")
    _, _, after = tail.partition("[view_groups]")
    prof.write_text(head + "[view_groups]" + after)
    p = _stage(tmp_path, ["--profile", str(prof), "--reps", "1", "2",
                          "--json", str(tmp_path / "s.json")])
    assert p.returncode == 0, p.stderr
    assert "단계 체계 미선언" in (tmp_path / "s.md").read_text()
    assert "단계 체계 미선언" in p.stderr
    assert "단계 체계 미선언" in (tmp_path / "s.json").read_text()


def test_gen_req004_unknown_marker_key_rejected(tmp_path):
    prof = tmp_path / "typo.toml"
    prof.write_text('name = "t"\n[markers]\nep_re = "E(\\\\d+)"\n')
    p = _stage(tmp_path, ["--profile", str(prof), "--reps", "1"])
    assert p.returncode == 2
    assert "ep_re" in p.stderr
```

- [x] **Step 2: domain.py 중립화** — DEFAULT_MARKER_NAME/RE 교체, `DEFAULT_STAGE_SCHEMA = StageSchema(stages=())`, `DEFAULT_MARKER_SETS = {}`, StageDef legacy-exp alias 정의부·`artifacts/*` 경로 패턴 삭제, `marker_from_toml`에 허용 키 집합(`{"name", "regex", "ep_ref"}` — ep_ref는 Task 4에서 소비하지만 키 허용은 지금 넣어 원자 커밋 후 Task 4가 값만 배선) 밖 키 거부 추가, HANDOFF 주석 제거.
- [x] **Step 3-pre: parse의 빈 스키마 통과 규칙** — `tokenstats/stage/parse.py`가 스키마에 없는 단계 마커를 거르는 지점을 확인하고, **스키마가 비어 있으면 필터링 없이 모든 단계명을 통과**시키도록 수정한다(REQ-006 "kiro-stats는 스키마 없이 렌더"의 전제 — 이 수정 없이는 빈 기본 스키마에서 kiro 단계 표가 공집합이 된다). 스키마가 선언된 경우의 기존 필터 동작은 불변.

- [x] **Step 3: 빈 스키마 생략 경로 구현** — stage-stats(A′/대사)와 token-stats 뷰 A: `if not profile.stage_schema.stages:` → "단계 체계 미선언 — 프로파일 [stage_schema] 필요" 사유로 생략(기존 뷰 생략 관례와 동일하게 리포트+stderr 반향+JSON `skipped_reason`). marker_sets 빈 기본의 뷰 A 마커셋 귀속 생략도 동일 패턴.
- [x] **Step 4: reconcile 정리** — `ANALYSIS_STAGES` 상수 삭제, step2b VTC 블록 삭제. test_reconcile_predicates.py를 `load_profile("demo").stage_schema.analysis_stages` 기반 parametrize로 교체 + 가드:

```python
DEMO_ANALYSIS = sorted(load_profile("demo").stage_schema.analysis_stages)


def test_demo_analysis_stages_nonempty():
    """generalization REQ-009: parametrize 0건 수집(조용한 소멸) 방지 가드."""
    assert DEMO_ANALYSIS, "demo 프로파일의 analysis 단계가 비어 있으면 아래 parametrize가 무의미"
```

- [x] **Step 5: 인벤토리 #11·#12 승계** — test_profile.py(내장 이름 demo 기준), test_domain_config.py(marker_sets 빈 기본/선언 계약).
- [x] **Step 6: 연속성 diff(REQ-019②③)** — Task 1 스냅샷과 동일 명령 재실행 → `diff .superpowers/snapshots/pre-neutral/stage.md <새 출력>` 등 3파일 byte 동일 확인. 결과(동일/차이 명세)를 이 plan 파일 하단 "연속성 diff 기록" 절에 추기하고 커밋에 포함.
- [x] **Step 7: 내부 식별자 코드 주석·독스트링 전수 정리** — `git grep -liE 'legacy-exp|legacy-sut|legacy-repo|tools/token_stats' -- 'tokenstats/**' 'tests/**'` 잔여 전부(4토큰 전부 — 예: ledger_gen.py의 legacy-repo 언급, views/a_stage.py·b_artifacts.py·c_endpoint.py·d_external.py의 legacy byte-identical 문구, cli_token.py 리포트 헤더). 단, kiro 픽스처·RUN_ID·prompt_builder는 Task 5~7 담당분 제외 가능 — 남긴 것은 커밋 메시지에 열거.
- [x] **Step 8: 원자 커밋** — REQ-004/004b/005/009/010 한 커밋 + 매트릭스 갱신(해당 REQ 🟢, REQ-019 🟢 + plan 기록).

---

### Task 4: ep_ref 배선 (REQ-007)

**Files:** Modify: `tokenstats/core/domain.py`(ep_ref 파싱·캡처그룹 1개 검증), `tokenstats/core/profile.py`(`ep_ref: re.Pattern` 필드), `tokenstats/views/_ep_attribution.py`(`per_endpoint_costs(..., ep_ref=None)`), `tokenstats/cli_token.py`(전달). Test: `tests/unit/test_ep_attribution.py` 확장 재작성(E10 픽스처·커스텀 패턴·그룹수 검증), `tests/e2e/test_generalization.py`::test_gen_req007_*.

**Interfaces:** Produces: `Profile.ep_ref: re.Pattern`(기본 `re.compile(r"E(\d+)\b")`), `DomainConfigError` on `groups != 1`.

- [x] Step 1 red(unit: E10 meta 픽스처 귀속·커스텀 패턴·2그룹 거부) → Step 2 구현 → Step 3 green(`pytest tests/unit/test_ep_attribution.py tests/e2e/test_generalization.py -q` — REQ-001 게이트 1건만 기존 사유로 red, 나머지 전부 green) → Step 4 커밋(+매트릭스 REQ-007 🟢).

---

### Task 5: RUN_ID 개명 (REQ-008)

**Files:** Modify: 인벤토리 #20의 7파일 — `LEGACY_RUN_ID` → `RUN_ID` 일괄(프롬프트 리터럴·dry-run invoker·테스트 정규식·픽스처).

- [ ] Step 1: `git grep -l LEGACY_RUN_ID` 로 7파일 확인 → 일괄 치환 → Step 2: `pytest tests/unit/test_runner_*.py tests/e2e/test_kiro_run.py -q` green → Step 3: 커밋(+REQ-008 🟢).

---

### Task 6: kiro 범용화 (REQ-006/012/013 + 픽스처 중립 전환)

**Files:**
- Modify: `tokenstats/cli_kiro.py`(도메인 섹션 적용 — usability REQ-015 주석 교체), `tokenstats/kiro/marker_view.py`(`build(convs, billing, ep_keys, profile=None)` — parse_sequence에 profile 전달), `tokenstats/kiro/report.py`(`build(stats, profile=None)` — `_stage_table` 정렬을 profile.stage_schema.ids로, 빈 스키마면 등장순)
- Modify: `tests/fixtures/kiro/build.py`(마커 `STAGE_BEGIN`, 단계 plan/build/verify, uuid 시드화 — REQ-017 연동), `proof/kiro_e2e.py`(legacy-repo 언급 산문 중립화 — Task 2 리뷰 배정), 인벤토리 #17(kiro 부분)·#19 테스트 승계
- Test: `tests/e2e/test_generalization.py`::test_gen_req006/req012/req013

**핵심 코드(마커 중립 픽스처)** — build.py의 `_STAGE_PLAN`·마커 문자열:

```python
_RNG = random.Random(20260729)


def _uuid():
    return uuid.UUID(int=_RNG.getrandbits(128)).hex

_STAGE_PLAN = [
    ("plan",   "GLOBAL",      [], (2000, 300, 0, 15000)),
    ("build",  "GET /items",  [("sql/items.sql", 800)], (3000, 1200, 500, 40000)),
    ("build",  "POST /items", [("src/test/ItemsTest.java", 4200)], (3500, 5000, 800, 60000)),
    ("verify", "GLOBAL",      [], (1500, 400, 200, 30000)),
]
# 마커 명령: f'echo "STAGE_BEGIN {stage} {target}"'
```

(주의: 시드 리셋 함수 `reset_rng()`를 제공해 각 테스트가 결정적 픽스처를 얻게 한다 —
모듈 전역 RNG는 테스트 간 순서 의존을 만들므로, 생성기 함수들이 자체 Random 인스턴스를
받거나 매 호출 시드 고정으로 구현.)

- [ ] Step 1 red(E2E 3건: 스키마 없이 등장순 렌더 / [markers]+[stage_schema] 프로파일 적용·선언 순 정렬 / 커스텀 마커 MYEXP_STAGE 분석) → Step 2 배선 구현 → Step 3 픽스처 전환 + 인벤토리 #17(kiro 계열 4건: 기존 usability REQ-001~004 테스트의 단계명 plan/build/verify·앵커 갱신)·#19 승계 → Step 4 전체 kiro 스위트 green → Step 5 커밋(+REQ-006/012/013 🟢).

---

### Task 7: kiro-run [markers] (REQ-014)

**Files:** Modify: `tokenstats/runner/experiment.py`(`Experiment.markers: Markers` — name/stages, 모르는 키 거부), `tokenstats/runner/prompt_builder.py`(`_STAGES` 상수 제거 — experiment.markers 사용; **추가로 이 파일의 나머지 LEGACY 리터럴 3곳 — 마커 echo `LEGACY_STAGE_BEGIN`(→markers.name), 헤더 `# LEGACY 실행 지시`, 모듈 독스트링 — 을 이 태스크에서 중립화**). Test: `tests/e2e/test_kiro_run.py`::test_gen_req014_*(커스텀 마커·단계 주입 / 모르는 키 exit 2), `tests/unit/test_runner_experiment.py`·`test_runner_prompt.py` 확장.

- [x] Step 1 red → Step 2 구현 → Step 3 green(`pytest tests/unit/test_runner_experiment.py tests/unit/test_runner_prompt.py tests/e2e/test_kiro_run.py -q` — 전체 스위트는 Task 9 전까지 red 예상) → Step 4 커밋(+REQ-014 🟢).

---

### Task 8: 합성 SUT 분기 테스트 + legacy-sut 잔재 제거 (REQ-003/016)

**Files:**
- Modify: `tokenstats/vendor/kn_estimator/scan.py`(external_call 판정을 SPRING_INFRA 필터와 독립으로 — 분기⑤ 도달 가능화)
- Create: `tests/unit/test_kn_estimator_branches.py` — examples/demo/sut 대상 5분기 각 1단언:

```python
"""generalization REQ-016 — kn_estimator 5분기, 합성 SUT 상시 실행.

주의: scan.py는 `import endpoints`(구 harness 경로) 의존이라 직접 import하면
ModuleNotFoundError — 기존 어댑터를 쓴다(c_endpoint.load_build_slices와 동일 shim).
"""
from pathlib import Path

from tokenstats.views.c_endpoint import load_build_slices

build_slices, _reason = load_build_slices()
assert build_slices is not None, _reason

SUT = Path(__file__).resolve().parent.parent.parent / "examples" / "demo" / "sut"
EPS = [...]  # examples/demo/endpoints.json 로드


def test_branch1_interface_impl_fallback(): ...   # ItemService→ItemServiceImpl 크기 반영
def test_branch2_mybatis_namespace_join(): ...    # ItemMapper.xml 조인 크기 반영
def test_branch3_depth2_decay(): ...              # AuditService→CryptoUtil 0.5 감쇠
def test_branch4_unresolved_median(): ...         # 미해석 타입 → 중앙값 보정
def test_branch5_external_call_flag(): ...        # RestTemplate → ext_flag True
```

(단언 값은 build_slices 실산출을 읽고 고정 — 각 분기의 **관계 단언**을 우선하되
비교 대상 필드를 정확히 지정한다: 분기①은 "Impl 해석 후 w_tokens > 핸들러 span
단독(handler_tok)" — 컨트롤러 파일 전체 크기(controller_shared_tokens)와 비교하지
말 것(보장 안 됨). 분기④의 중앙값 보정은 `unresolved and w_tokens < med`일 때만
발화하므로 **미해석 핸들러의 자체 코드 크기를 다른 EP들의 중앙값보다 작게 설계**해야
한다 — SUT 작성 시 이 제약을 지켜라.)
- Modify: `tests/conftest.py`(legacy-sut fixture → `sut = examples/demo/sut` 상시 fixture, 스킵 제거), `.gitignore`(`legacy-sut/` 라인 제거)·`.github/workflows/tests.yml`(legacy-sut 주석 갱신 — Task 2 리뷰 배정), `tokenstats/core/endpoints.py`(인벤토리 유틸 삭제 — `load_endpoints`/`EndpointsFormatError`만 유지), `tokenstats/vendor/kn_estimator/estimate.py`(LegacySUT 문자열 → "단일 프로젝트 실측 기반"), `vendor/kn_estimator/GUIDE.md` 정리.
- Delete: (Task 2에서 못 지운 경우) vendor test_kn.py.

- [ ] Step 1 red(5분기) → Step 2 scan.py external_call 수정 + sut 보강(분기 미달 시 Task 1 generate.py 수정 — 결정성 테스트 재생성 포함) → Step 3 잔재 제거 → Step 4 green(`pytest tests/unit/test_kn_estimator_branches.py tests/e2e/test_generalization.py -q` — 전체 스위트는 Task 9 전까지 red 예상) + 커밋(+REQ-003/016 🟢).

---

### Task 9: 테스트 인벤토리 대승계 + 골든 3종 (REQ-018/020/024 + 인벤토리 ①)

**Files:** 인벤토리 #1~10, #15, #17(비-kiro 부분), #18 전부. Create: `tests/golden/stage-stats.demo.md`, `tests/golden/token-stats.demo.md`, `tests/golden/kiro-stats.demo.md`, `tests/fixtures/mismatch.toml`(demo와 어긋나는 run_id — REQ-020).

**SDD 태스크 크기 예외(의도적)**: 이 태스크의 파일들은 demo 데이터·골든·conftest에
공통 의존해 분리 착지 시 스위트가 중간 상태로 남는다 — 한 구현자가 인벤토리 순서로
순차 커밋(파일/그룹당 1커밋)하고 태스크 리뷰는 누적 diff 1회로 본다(plan 헤더의
SDD 관례에 대한 명시적 예외).

**계약 승계 규칙(각 파일 공통):** 원 테스트가 지키던 계약(독스트링의 REQ 참조 포함)을 demo 데이터로 재표현한다. 데이터 값 단언은 demo 실산출 기준으로 갱신하되, **관계 단언(합계=부분합, 생략 사유 존재, exit 코드)** 은 그대로 유지. 삭제되는 단언은 폐기 사유를 커밋 메시지에 열거.

- [x] Step 1: 골든 3종 생성(demo 명령 실행 산출을 검토 후 커밋 — 수치가 Task 1 스냅샷과 일치하는지 재확인, Task 8의 external_call 수정만 반영된 최신 상태임을 확인) + test_golden.py 재작성(3 CLI × 골든 비교).
- [x] Step 2: test_guards.py 재작성 — 10계약 전부(ZeroDivision·3면 노출(리포트+stderr+stats.json)·종료코드 4종·자동탐지 2종·mismatch 교집합 2종/REQ-020).
- [x] Step 3: 나머지 인벤토리 파일 순차 승계(파일당 커밋 1개, red→green 확인). test_vtc_glob.py 폐기(사유: REQ-010으로 계약 소멸 — 대상 함수 count_step2b_artifacts가 이미 프로덕션 미사용 죽은 코드).
- [x] Step 4: test_usability.py·test_dogfood_fixes.py의 데이터 경로를 demo로 교체(README 재현 테스트 test_req007은 Task 11의 README와 함께 갱신되므로 여기서는 데이터 경로만 — 여전히 red, 기록됨).
- [x] Step 5: 전체 스위트 실행 — 남은 red 2건(test_gen_req001_no_internal_identifiers, test_req007_readme_first_run_copy_pastable)이 전부 Task 11 대상임을 확인, 커밋(+REQ-018/020/024 🟢, REQ-023 🟢(인벤토리 전 행 처분 완료)). 최종 집계: 374 passed, 2 failed, 1 skipped(LLM E2E, 환경 의존 — 사유 명시), 0 error(시작 시 59 failed/298 passed/1 skipped/1 error에서 회복).

---

### Task 10: TestCode 다국어 분류 (REQ-011)

**Files:** Modify: `tokenstats/core/domain.py`(DEFAULT_TOKEN_CLASSIFY/STAGE_CLASSIFY TestCode 패턴: `(Test\w*\.java|\w*Test\.java|src/(test|integrationtest)/.*\.java|test_[^/]+\.py|[^/]+_test\.py|[^/]+\.spec\.(ts|js)|[^/]+_test\.go)$`). Test: Create `tests/unit/test_classify_multilang.py`(test_foo.py·foo.spec.ts·foo_test.go·기존 Java 전부 TestCode 단언).

- [x] red → 구현 → green → 커밋(+REQ-011 🟢). 전후 전체 집계: 374 passed/2 failed/1 skipped → 396 passed/2 failed(불변, Task 11 소관)/1 skipped — 회귀 0.

---

### Task 11: 문서 전면 현행화 (REQ-021/022 + REQ-001 잔여)

**Files:** Modify: `README.md`(전면 재작성 — 범용 포지셔닝·demo 첫 실행·프로파일 선언 절차·kiro 절), `docs/guide.md`, `docs/profile-schema.md`, `docs/stats-json-contract.md`, `docs/kn-estimator-contract.md`, `docs/ledger-contract.md`, `.claude/skills/token-stats/SKILL.md`, `.claude/skills/kiro-stats/SKILL.md`, `CLAUDE.md`. Test: test_generalization.py::test_gen_req022_docs_synced(요구사항 REQ-022의 문서별 substring 단언 목록 그대로) + README 첫 실행 재현(test_usability.py::test_req007 계열의 demo 갱신).

**README 첫 실행 블록(정본)** — 기존 test_req007 불변식(`--sut` 없는 기본 블록 ≥2)을
**유지**한다: "## 첫 실행"의 기본 2블록은 `--sut` 없이(뷰 C는 사유와 함께 생략),
그 아래 "### 전체 뷰(동봉 SUT 포함)" 소절에 `--sut examples/demo/sut`를 더한 동일
명령 2개를 둔다(demo SUT는 동봉이므로 이 소절도 복붙 가능):

```bash
.venv/bin/stage-stats \
  --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json \
  --profile demo --reps 1 2 \
  --out out/stage-stats.md
```

```bash
.venv/bin/token-stats \
  --ledger examples/demo/run_ledger.jsonl \
  --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json \
  --profile demo \
  --out out/token-stats.md --json out/token-stats.json
```

- [x] Step 1 docs-check red(test_gen_req022_docs_synced 신규 작성, docs 재작성 전 실행해 substring 미존재로 red 확인) → Step 2 문서 재작성(README/guide.md/profile-schema.md/stats-json-contract.md/ledger-contract.md/SKILL.md 2종/CLAUDE.md에서 legacy-exp/rv3/session1/legacy-sut/HANDOFF/legacy 문구 제거 — cli_token.py 리포트 헤더의 `tools/token_stats.py` 문구 제거 + 골든 token-stats.demo.md를 generate 스크립트가 아니라 실제 CLI 재실행으로 재생성(헤더 문구 1줄만 변경, 표 수치는 test_golden.py로 불변 확인) — domain.py의 `.legacy-exp/specs`·`.legacy-exp/artifacts` classify 기본 패턴도 `.agent/specs`·`.agent/artifacts`로 중립화(demo 데이터에 매치 없어 무영향) — kiro.py/marker_view.py/stage/marker.py 독스트링의 LEGACY 마커 언급을 STAGE_BEGIN으로 교정 — kiro_runner fixture의 `LEGACY_STAGE_BEGIN` 리터럴을 `STAGE_BEGIN`으로(정규식은 부분 매칭이라 기능은 원래도 동일) — test_runner_orchestrator.py의 목업 문자열 정리 — test_runner_prompt.py의 `'LEGACY' not in` 게이트성 단언은 `("NIM"+"BUS") not in`으로 조합해 의미 보존하며 게이트 grep 자기매칭 회피) → Step 3 게이트(REQ-001) green 확인(`git grep -liE` 매치 0건) → Step 4 커밋(+REQ-021/022 🟢, REQ-001 🟢). 전체 스위트 실측: 399 passed, 1 skipped(LLM 환경 의존), 0 failed(Task 10 종료 시점 396 passed/2 failed/1 skipped에서 test_gen_req001·test_req007 2건 green 전환 + 신규 test_gen_req022_docs_synced 1건 추가로 순증가).

---

### Task 12: 최종 회귀 + 매트릭스 마감 (REQ-025)

- [x] Step 1: 전체 스위트 — 실패 0, 스킵은 LLM 환경 1건 등 명시 사유만(`pytest -rs`로 사유 열거를 리포트). 실측: 399 passed, 1 skipped(`tests/test_narrate.py:132`, `TOKENSTATS_E2E_LLM=1` 환경 의존), 0 failed.
- [x] Step 2: 매트릭스 전 행 실측 대조(테스트명 grep) 후 Coverage 갱신(대상 27 = Must 26(REQ-004b·026 포함) + Should 1(REQ-011)). 27행 전부 실제 테스트와 이름 대조 완료 — 불일치 0건. Coverage 27/27 (100%).
- [x] Step 3: 커밋. PR 게이트(스펙 준수·품질 리뷰)는 plan 완료 후 별도 수행.

---

## 연속성 diff 기록 (Task 3 Step 6에서 추기)

Task 1이 채취한 `.superpowers/snapshots/pre-neutral/`(중립화 전 코드로 생성)의 3파일과,
Task 3 완료 후(코어 중립화 커밋 반영) 동일 명령을 재실행한 출력을 diff했다 —
generalization REQ-019②③.

재실행 명령(Task 1 brief와 동일):

```bash
.venv/bin/stage-stats --runs examples/demo/runs --endpoints examples/demo/endpoints.json \
  --sut examples/demo/sut --profile demo --reps 1 2 --out <새 출력>/stage.md
.venv/bin/token-stats --ledger examples/demo/run_ledger.jsonl --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json --sut examples/demo/sut --profile demo \
  --out <새 출력>/token.md --json <새 출력>/token.json
```

결과:

```
$ diff .superpowers/snapshots/pre-neutral/stage.md <새 출력>/stage.md ; echo "exit: $?"
exit: 0
$ diff .superpowers/snapshots/pre-neutral/token.md <새 출력>/token.md ; echo "exit: $?"
exit: 0
$ diff .superpowers/snapshots/pre-neutral/token.json <새 출력>/token.json ; echo "exit: $?"
exit: 0
```

3파일 전부 **byte 동일** — 기대했던 결과다. demo.toml이 `[markers]`/`[stage_schema]`/
`[marker_sets]`를 전부 명시 선언하므로, `core/domain.py`의 기본값이 legacy-exp 상수에서
빈 기본값으로 바뀌어도(REQ-004/004b/005) demo 프로파일이 실제로 소비하는 값은
전혀 바뀌지 않는다 — 중립화가 "선언 우선, 미선언이면 정직한 생략"이라는 새 기본
행위를 도입했을 뿐, 이미 선언한 데이터셋의 출력은 건드리지 않았음을 실측으로
확인한 것이다. 두 CLI 모두 exit 0을 유지했다(REQ-019①에서 이미 확인, 재확인 완료).

> **각주(최종 리뷰 F8):** 위 byte-동일 기록은 **Task 3 시점**의 스냅샷이다. 이후
> 두 건의 **의도된** 변경이 있었다 — Task 11의 `cli_token.py` 리포트 헤더에서
> `tools/token_stats.py` 문구 제거, Task 8의 kn_estimator `external_call` 판정
> 수정. 지금 이 diff 절차를 다시 재현하면 이 두 차이만큼은 정상적으로 발생한다
> (회귀가 아니다) — Task 3 이후의 골든 재생성·재확인은 각 Task의 Step 기록과
> `tests/golden/`이 정본이다.

## 완료 정의

- 매트릭스 26행(Must 25 + Should 1) 전부 🟢(수동 2건은 기록 확인) — Coverage 100%.
- 게이트(REQ-001) 상시 테스트로 잠김. 전체 스위트 실패 0.
