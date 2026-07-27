# token-stats 사용성 개선 요구사항명세

> 출처(design spec): docs/superpowers/specs/2026-07-26-usability-improvements-design.md
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐 (대상 매트릭스 전부 green)

## 요구사항 목록

### REQ-001 — kiro-stats MD에 단계 구조 표 렌더

- 유형: Functional
- 우선순위: Must
- 설명: `kiro-stats` MD 리포트의 "마커 분석" 절에 `views.marker.stages`의 단계 이름을
  행으로 갖는 표를 렌더한다. 비-bedrock 모드에서는 단일 열 표(`| 단계 |`)로,
  유효한 마크다운이어야 한다. 행 순서는 기본 단계 체계(`domain.py`의 stage_schema
  선언 순서)를 따르고, 체계 밖 단계는 그 뒤에 등장순으로 둔다(dict 삽입순 의존
  금지). JSON 스키마·분석 로직은 무변경.
- 수용기준:
  - Given bedrock 또는 plan fixture DB와 원장, When `kiro-stats`를 실행하면,
    Then MD 리포트에 단계 이름(`prestep`/`step3`/…)이 행으로 있는 표가 존재한다.
- 검증 레벨: E2E black-box

### REQ-002 — bedrock 모드에서 단계별 cost_usd·out_tokens 열

- 유형: Functional
- 우선순위: Must
- 설명: `billing.mode == "bedrock_token"`일 때만 단계 표에 `cost_usd`·`out_tokens`
  열을 추가한다. 열 헤더는 JSON 키 명칭 그대로, 값은 `views.marker.stages`와 동일.
- 수용기준:
  - Given bedrock fixture, When 실행하면, Then MD 단계 표에 `cost_usd`·`out_tokens`
    열이 있고 각 셀 값이 같은 실행의 stats.json 값과 일치한다.
- 검증 레벨: E2E black-box

### REQ-003 — 비-bedrock 모드 수치 열 부재(정직 게이트 유지)

- 유형: Functional
- 우선순위: Must
- 설명: `plan_credit`/`mixed`/`unknown` 모드에서는 단계 표에 수치 열(헤더 포함)이
  아예 생성되지 않는다. 기존 음성통제(negative control — `"$" not in md`,
  `"cost_usd" not in md`)가 변경 후에도 성립한다. 두 수용기준은 매트릭스에서 각각
  별도 테스트로 추적한다(혼합 케이스는 기존
  `test_e2e_mixed_billing_suppresses_usd_and_discloses`를 확장 재사용).
- 수용기준:
  - Given plan fixture(토큰 전부 null), When 실행하면, Then MD에 단계 표는 있으나
    `$`·`cost_usd`·토큰 열이 없다.
  - Given plan+bedrock 혼합 원장, When 실행하면, Then 위와 동일한 억제 +
    `mixed_billing_modes` 경고가 유지된다.
- 검증 레벨: E2E black-box

### REQ-004 — stages 빈 경우 표 생략과 사유 명시

- 유형: Functional
- 우선순위: Must
- 설명: 조인된 대화가 전부 마커<3이라 `stages`가 비면 단계 표를 생략하고 사유 한
  줄을 리포트에 남긴다. 사유 문구는 `단계 표 생략`을 부분 문자열로 포함해야 한다
  (E2E 단언 앵커 — 정확한 전체 문장은 구현이 정하되 이 앵커는 고정). exit 0.
  이를 트리거하는 fixture 생성기(`sparse_marker_conv()`)를
  `tests/fixtures/kiro/build.py`에 추가한다.
- 수용기준:
  - Given 마커 2개 이하 대화만 있는 DB, When 실행하면, Then exit 0이고 MD에 단계
    표가 없으며 생략 사유 한 줄이 있다.
- 검증 레벨: E2E black-box

### REQ-005 — Kiro CLI 호환 kiro-stats 스킬 신설

- 유형: Functional
- 우선순위: Must
- 설명: `.claude/skills/kiro-stats/SKILL.md`를 에이전트 무관 산문 지시서로 신설한다.
  흐름: DB 위치 확인(macOS 기본 경로 명시, 타 OS는 바로 질문) → 원장 확인/최소 원장
  생성 → CLI 실행(엔진 준비 포함) → 과금모드·limits 요약 전달(수치 창작 금지).
- 수용기준:
  - Given 프로젝트 컨텍스트가 없는 신선한 에이전트와 픽스처 DB, When SKILL.md만
    보고 절차를 따르면, Then 다음 4항목을 모두 수행해 완주한다(이진 판정
    체크리스트): ① DB 경로 확인(기본 경로 또는 질문) ② 원장 유무 확인/최소 원장
    생성 ③ `kiro-stats` CLI 실행 성공(exit 0) ④ 과금모드·limits를 수치 창작 없이
    요약 전달.
  - Given SKILL.md, When 프론트매터·구조를 검사하면, Then name/description이 있고
    Claude 전용 도구명이 본문에 없다.
- 검증 레벨: agent walkthrough + lint (산문 지시서 — 자동 E2E 불가, plan에 명시)

### REQ-006 — guide.md 타 에이전트 사용 절 + §7 모순 문구 정정

- 유형: Functional
- 우선순위: Must
- 설명: `docs/guide.md`에 "다른 에이전트(Kiro 등)에서 스킬 쓰기" 절을 추가하고,
  §7의 "트랜스크립트는 Claude Code 세션 JSONL 전용 — 다른 에이전트 로그는 못
  읽는다" 문구를 kiro-stats(SQLite)를 예외로 명시하도록 정정한다.
- 수용기준:
  - Given 갱신된 guide.md, When 검사하면, Then 타 에이전트 절이 존재하고 §7이
    kiro-stats SQLite 경로를 예외로 명시한다.
- 검증 레벨: docs check (grep 수준)

### REQ-007 — README 첫 실행 명령 복붙 가능화

- 유형: Functional
- 우선순위: Must
- 설명: README "첫 실행"의 기본 명령에서 `--sut`를 제거해 저장소 클론 직후 그대로
  복붙하면 exit 0이 나오게 하고, `--sut` 포함 변형을 바로 아래 부기한다.
- 수용기준:
  - Given 갱신된 README의 기본 명령 블록, When 그대로 실행하면, Then exit 0이고
    리포트가 생성된다.
- 검증 레벨: E2E black-box (README 명령 재현)

### REQ-008 — guide.md ledger 계약 범위·동시 실행 주의 명시

- 유형: Functional
- 우선순위: Must
- 설명: `docs/guide.md`에 ① `tokenstats-ledger` parity 정본은 세션1 트랜스크립트형
  run이며 하네스 세그먼트형 원장은 재생성 계약 밖임을, ② read-modify-write가 동시
  실행에 안전하지 않음을 명시한다.
- 수용기준:
  - Given 갱신된 guide.md, When 검사하면, Then 두 사실이 명시돼 있다.
- 검증 레벨: docs check

### REQ-009 — Profile.paths 필드와 [paths] 파싱(단일 메커니즘)

- 유형: Functional
- 우선순위: Must
- 설명: `Profile` 데이터클래스에 `paths: dict = field(default_factory=dict)`를
  추가하고 `load_profile()`이 `raw.get("paths", {})`를 담는다. 세 CLI가 같은
  `load_profile()`을 공유한다(별도 경량 리더 금지).
- 수용기준:
  - Given `[paths]` 섹션이 있는 TOML, When `load_profile()`로 로드하면, Then
    `profile.paths`에 해당 dict가 담기고 기존 필드는 영향이 없다.
- 검증 레벨: integration (unit)

### REQ-010 — 프로파일 name 옵셔널화

- 유형: Functional
- 우선순위: Must
- 설명: TOML에 `name`이 없으면 파일명 stem을 기본값으로 쓴다. `[paths]`만 있는
  TOML도 `load_profile()`을 통과한다. 내장 프로파일·기존 TOML 동작은 불변.
- 수용기준:
  - Given `[paths]`만 있는 TOML, When 로드하면, Then 에러 없이 name=파일 stem인
    Profile이 반환된다.
- 검증 레벨: integration (unit)

### REQ-011 — [paths]만으로 token-stats 단독 실행

- 유형: Functional
- 우선순위: Must
- 설명: `[paths]`에 필요한 경로가 모두 선언된 프로파일 TOML로
  `token-stats --profile p.toml`만 실행하면 리포트가 생성된다. 상대경로는 TOML
  파일 위치 기준으로 해석하고 `~`를 확장한다.
- 수용기준:
  - Given 상대경로를 포함한 `[paths]` 프로파일, When `--profile`만으로 실행하면,
    Then exit 0이고 out/json이 TOML 위치 기준 경로에 생성된다.
  - Given `[[cells]]` 없이 `[paths]`만 있는 프로파일을 `--profile`로 명시 지정,
    When 실행하면, Then 셀 선언이 비어 있다는 사실이 리포트 상단(또는 stderr)에
    명시된다 — 빈 리포트를 조용히 exit 0으로 내지 않는다(조용한 생략 금지 원칙).
- 검증 레벨: E2E black-box

### REQ-012 — CLI 인자가 [paths]에 우선

- 유형: Functional
- 우선순위: Must
- 설명: 같은 키가 CLI 인자와 `[paths]` 양쪽에 있으면 CLI 인자가 이긴다.
- 수용기준:
  - Given `[paths].out`과 다른 `--out`을 동시 지정, When 실행하면, Then `--out`
    경로에 산출물이 생긴다.
- 검증 레벨: E2E black-box

### REQ-013 — 경로 누락 시 병합 후 진단(exit 2)

- 유형: Functional
- 우선순위: Must
- 설명: argparse `required=True` 제거 후, `[paths]` 병합 직후(자동탐지 분기 진입
  이전)에 필수 경로 누락을 검증한다. 누락 시 어떤 키가 CLI에도 `[paths]`에도
  없는지 stderr에 나열하고 exit 2. **세 CLI 모두에 적용**되며 필수 키는 CLI별로
  다음과 같다 — `token-stats`: ledger/runs/out, `stage-stats`: runs/out,
  `kiro-stats`: db/ledger/out. `[paths]` 값이 문자열이 아니면(예: `out = 123`)
  raw 트레이스백 대신 `ProfileError` 계열 진단 + exit 2.
- 수용기준:
  - Given 필수 키가 어느 쪽에도 없는 호출(세 CLI 파라미터화), When 실행하면,
    Then stderr에 누락 키가 나열되고 exit 2다.
  - Given `--profile` 생략 + 필수 인자 직접 지정, When 실행하면, Then 기존 자동탐지
    동작이 그대로다(회귀 없음 — 별도 테스트로 추적).
  - Given `[paths]`에 비문자열 값, When 로드하면, Then 트레이스백 없이 진단 +
    exit 2.
- 검증 레벨: E2E black-box

### REQ-014 — stage-stats·kiro-stats의 [paths] 적용

- 유형: Functional
- 우선순위: Must
- 설명: `stage-stats`·`kiro-stats`도 같은 메커니즘으로 `[paths]`를 쓰며, 각 CLI는
  자기가 아는 키만 사용하고 모르는 키는 무시한다.
- 수용기준:
  - Given 세 CLI 키가 섞인 `[paths]`, When `stage-stats`/`kiro-stats`를 `--profile`
    만으로 실행하면, Then 각자 자기 키로 exit 0 산출하고 모르는 키에 에러가 없다.
- 검증 레벨: E2E black-box

### REQ-015 — kiro-stats --profile 플래그 추가

- 유형: Functional
- 우선순위: Must
- 설명: `kiro-stats`에 `--profile`을 추가하되 이 단계에서는 `[paths]` 해석 용도로만
  쓴다(도메인 섹션의 kiro 적용은 범위 밖).
- 수용기준:
  - Given `[paths]` 프로파일, When `kiro-stats --profile p.toml`만으로 실행하면,
    Then db/ledger/out을 `[paths]`에서 읽어 exit 0.
- 검증 레벨: E2E black-box

### REQ-016 — 5개 CLI --version

- 유형: Functional
- 우선순위: Must
- 설명: 5개 CLI 전부 `--version` 지원 — `importlib.metadata` 기반, 출력 후 exit 0.
  `PackageNotFoundError` 시 `"unknown"` 폴백(크래시 금지).
- 수용기준:
  - Given 설치된 5개 콘솔 스크립트 각각, When `--version`을 주면, Then exit 0과
    버전 문자열을 출력한다.
- 검증 레벨: E2E black-box

### REQ-017 — ledger 세그먼트형 입력 stderr 안내

- 유형: Functional
- 우선순위: Must
- 설명: `tokenstats-ledger`가 run 디렉터리에서 **정보손실 조건** — `transcript.jsonl`이
  존재하면서 동시에 스테이지 결과 파일(`{run_id}_*.json` 글롭 매치)이 1개 이상
  공존 — 을 감지하면 stderr 1줄 안내를 낸다(트랜스크립트를 우선하므로 재생성
  원장은 main/total 구조가 되며 스테이지 파일의 세그먼트 분해는 반영되지 않는다는
  안내). 파일명 부분 문자열(`seg`) 휴리스틱이 아니라 이 공존 조건이 정의다. 안내
  문구는 `main/total`을 부분 문자열로 포함한다(E2E 앵커). 산출 원장·종료코드는
  기존과 동일.
- 수용기준:
  - Given transcript.jsonl과 스테이지 결과 json이 공존하는 run, When 원장을
    생성하면, Then stderr에 안내 1줄이 있고 산출 파일·exit 코드는 기존과 동일하다.
- 검증 레벨: E2E black-box

### REQ-018 — 트랜스크립트형 run은 안내 없음(parity 불변)

- 유형: Functional
- 우선순위: Must
- 설명: 세션1 트랜스크립트형 run에는 REQ-017의 안내가 나오지 않으며, 기존 REQ-037
  parity 테스트가 불변 통과한다.
- 수용기준:
  - Given 세션1 트랜스크립트형 run, When 원장을 생성하면, Then stderr에 해당 안내가
    없고 parity 테스트가 green이다.
- 검증 레벨: E2E black-box

### REQ-019 — /token-stats 스킬 갱신

- 유형: Functional
- 우선순위: Must
- 설명: `.claude/skills/token-stats/SKILL.md`를 갱신한다 — "CLI 4종"→5종, 분석
  대상이 Kiro SQLite면 kiro-stats 스킬 절차로 라우팅하는 분기, `[paths]` 프로파일
  활용 권장 한 줄.
- 수용기준:
  - Given 갱신된 SKILL.md, When 검사하면, Then "4종" 문구가 없고 kiro 라우팅 분기와
    `[paths]` 언급이 있다.
- 검증 레벨: docs check

### REQ-020 — 문서 동기화(README·profile-schema·stats-json-contract)

- 유형: Functional
- 우선순위: Must
- 설명: ① README — kiro 단계 표 렌더 규칙(bedrock에서만 비용 열), 첫 실행 절 개편,
  `[paths]`·`--version` 소개, 스킬 2종 안내. ② `docs/profile-schema.md` — `[paths]`
  절 + 이식성 주의(`*.local.toml` 권고). ③ `docs/stats-json-contract.md` —
  kiro-stats stats.json 스키마 절(현행 기록, 스키마 무변경). ④ `docs/guide.md` —
  §4에 `[paths]` 활용 안내, 도입부에 `--version` 언급(design §6④ — REQ-006/008이
  다루지 않는 guide 항목).
- 수용기준:
  - Given 갱신된 세 문서, When 검사하면, Then 위 각 항목이 실제 구현 행위와
    일치하게 기술돼 있다.
- 검증 레벨: docs check

### REQ-021 — 기존 안전그물 불변(회귀 없음)

- 유형: Non-functional
- 우선순위: Must
- 설명: 기존 테스트 스위트와 골든 테스트가 전부 green(실패 0 — 스킵 사유는 SUT
  부재·LLM E2E 뿐)을 유지한다. 구체적 테스트 개수는 게이트 조건이 아니다(수치
  드리프트 방지).
  token-stats/stage-stats 리포트 출력(헤더의 `tools/token_stats.py` 문구 포함)은
  byte 불변. kiro-stats JSON 스키마 무변경.
- 수용기준:
  - Given 구현 완료 브랜치, When 전체 스위트를 돌리면, Then 실패 0건이고 골든
    테스트가 통과한다.
- 검증 레벨: 전체 회귀 스위트

### REQ-022 — 스킬 워크스루 검증

- 유형: Non-functional
- 우선순위: Should
- 설명: 신설 kiro-stats 스킬(REQ-005)에 대해 프로젝트 컨텍스트 없는 신선한
  서브에이전트가 SKILL.md만으로 픽스처 DB 분석을 완주하는 워크스루를 1회 수행하고
  결과를 기록한다.
- 수용기준:
  - Given 신선한 서브에이전트, When SKILL.md만 제공하면, Then REQ-005의 4항목
    체크리스트를 모두 통과해 완주하거나, 막힌 지점이 SKILL.md 수정으로 해소된 뒤
    재시도에서 통과한다.
- 검증 레벨: agent walkthrough

## 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-001 | 단계 구조 표 렌더 | tests/e2e/test_usability.py::test_req001_stage_table_rendered + tests/unit/test_kiro_report.py::test_req001_out_of_schema_stage_order | E2E+unit | 🟢 green |
| REQ-002 | bedrock 단계별 비용 열 | tests/e2e/test_usability.py::test_req002_bedrock_stage_cost_columns | E2E | 🟢 green |
| REQ-003 | 비-bedrock 수치 열 부재 | tests/e2e/test_usability.py::test_req003_plan_no_cost_columns + 기존 test_e2e_mixed_billing_suppresses_usd_and_discloses 확장 | E2E | 🟢 green |
| REQ-004 | 빈 stages 표 생략+사유 | tests/e2e/test_usability.py::test_req004_empty_stages_omitted_with_reason | E2E | 🟢 green |
| REQ-005 | Kiro 호환 스킬 신설 | REQ-022 워크스루 + skill lint | walkthrough | 🟢 green |
| REQ-006 | guide 타 에이전트 절+§7 정정 | tests/e2e/test_usability.py::test_req006_guide_other_agents_and_sqlite_fix | docs | 🟢 green |
| REQ-007 | README 복붙 명령 | tests/e2e/test_usability.py::test_req007_readme_first_run_copy_pastable | E2E | 🟢 green |
| REQ-008 | guide ledger 계약·동시성 | tests/e2e/test_usability.py::test_req008_guide_ledger_contract_notes | docs | 🟢 green |
| REQ-009 | Profile.paths 파싱 | tests/unit/test_profile_paths.py::test_req009_paths_parsed | unit | 🟢 green |
| REQ-010 | name 옵셔널화 | tests/unit/test_profile_paths.py::test_req010_name_optional_stem_default | unit | 🟢 green |
| REQ-011 | [paths] 단독 실행 | tests/e2e/test_usability.py::test_req011_paths_only_profile_runs | E2E | 🟢 green |
| REQ-012 | CLI 인자 우선 | tests/e2e/test_usability.py::test_req012_cli_args_override_paths | E2E | 🟢 green |
| REQ-013 | 누락 진단 exit 2 (3-CLI) | tests/e2e/test_usability.py::test_req013_missing_paths_diagnostic_exit2[3-CLI 파라미터화] + test_req013_autodetect_regression + tests/unit/test_profile_paths.py::test_req013_non_string_paths_value_profileerror | E2E+unit | 🟢 green |
| REQ-014 | stage/kiro 2개 CLI [paths] 적용(token-stats는 REQ-009~013) | tests/e2e/test_usability.py::test_req014_stage_and_kiro_use_paths | E2E | 🟢 green |
| REQ-015 | kiro --profile | tests/e2e/test_usability.py::test_req015_kiro_profile_flag | E2E | 🟢 green |
| REQ-016 | 5 CLI --version | tests/e2e/test_usability.py::test_req016_version_flag_all_clis | E2E | 🟢 green |
| REQ-017 | 세그먼트형 stderr 안내 | tests/e2e/test_usability.py::test_req017_coexistence_notice | E2E | 🟢 green |
| REQ-018 | 트랜스크립트형 무안내 | tests/e2e/test_usability.py::test_req018_transcript_only_no_notice + test_req018_session1_parity_no_notice | E2E | 🟢 green |
| REQ-019 | /token-stats 스킬 갱신 | tests/e2e/test_usability.py::test_req019_token_stats_skill_updated | docs | 🟢 green |
| REQ-020 | 문서 동기화 3종 | tests/e2e/test_usability.py::test_req020_docs_synced | docs | 🟢 green |
| REQ-021 | 안전그물 불변 | 기존 전체 스위트 + tests/golden (실패 0) | regression | 🟢 green |
| REQ-022 | 스킬 워크스루 | 신선한 서브에이전트 워크스루 기록 | walkthrough | 🟢 green |

Coverage: 22/22 green (100%) — target 100% (대상: Must 21 + 미연기 Should 1(REQ-022))

## 커버리지 규칙

- 분모 = Must 21건 + 미연기 Should 1건(REQ-022) = 22건.
- Could/Won't 없음. 연기 시 해당 REQ를 🔵로 표시하고 분모에서 제외하며 사유를
  이 문서에 남긴다.
- docs check 레벨 REQ(006/008/019/020)는 grep 수준 자동 검사를 E2E 파일에 포함해
  "문서가 실제로 그렇게 말하는지"를 기계로 잠근다. 문서 내용의 의미적 정확성은
  PR 문서동기화 게이트에서 사람이 본다.
- 스킬 REQ(005/022)는 산문 지시서라 자동 E2E가 불가 — 워크스루+lint로 대체하며,
  이 대체 사실을 plan에 명시한다(design spec E2E 절과 동일).
- **`[paths]` 적용 범위 한정 사유**: `tokenstats-ledger`/`tokenstats-narrate`는
  반복 실행 빈도가 낮은 셋업/옵션 도구라 이번 범위 밖이다(요구 시 후속).
- **REQ-ID 표기 규약**: 이 문서의 REQ-ID를 코드/테스트 주석에 남길 때는 다른
  요구사항명세(예: kiro-analyzer의 REQ-012/015)와의 충돌을 피하기 위해 슬러그를
  병기한다 — 예: `usability REQ-013`. 특히 `cli_kiro.py`에는 kiro-analyzer 문서의
  REQ 주석이 이미 있으므로 이번 작업 주석은 반드시 슬러그를 붙인다.

### REQ-022 워크스루 기록 (Task 9)

- **수행일**: 2026-07-27
- **수행 대상**: `kiro-stats` 스킬 (REQ-005) — 신선한 Sonnet 서브에이전트
- **환경**: bedrock fixture DB 및 원장
- **결과**: 4항목 체크리스트 전부 충족 ✓
  - ① DB 경로 확인(macOS 기본 경로 명시)
  - ② 원장 유무 확인/최소 원장 생성
  - ③ `kiro-stats` CLI 실행 성공 (exit 0)
  - ④ 과금모드·limits 수치 창작 없이 요약 전달
- **SKILL.md 개선 필요**: 없음 (마찰 0건)

## 독푸딩 후속 (2026-07-27 — 역전파)

2026-07-27 신선한 서브에이전트 독푸딩·탐색 테스트에서 발견된 결함 6건을 REQ로
역전파한다. 전부 오류 계약("손상 입력 → 진단 + exit 2", "조용한 생략 금지")의
**구현 결함 수정**이라 design spec의 구조 변경은 없다(설계 문서 무변경 사유 명시).
발견 시 사용한 재현 방법을 그대로 E2E 테스트로 편입한다
(`tests/e2e/test_dogfood_fixes.py`).

### REQ-023 — endpoints.json 스키마 검증 (Must)

- 유효 JSON이지만 기대 스키마(`{"n8": [{"method","path",...}]}`)가 아니면
  token-stats/stage-stats/kiro-stats 셋 다 raw 트레이스백 대신 진단 + exit 2.
- Given `[1,2,3]`·`{}`·`{"n8":[1]}` 형태의 endpoints, When 실행하면, Then stderr에
  스키마 진단이 있고 exit 2, "Traceback" 부재.

### REQ-024 — 불완전 SUT는 크래시 대신 뷰 생략 (Must)

- `--sut`가 존재하지만 기대 파일이 없으면 FileNotFoundError 크래시 대신 해당
  뷰(C/C′)만 "SUT 불완전" 사유와 함께 생략하고 exit 0 (기존 "사유와 함께 생략"
  설계와 정합).
- Given 빈 디렉터리 `--sut`, When token-stats/stage-stats 실행하면, Then exit 0 +
  뷰 생략 사유에 SUT 불완전 명시, 트레이스백 부재.

### REQ-025 — 출력 경로가 디렉터리면 진단 + exit 2 (Must)

- `--out`(및 `--json`)이 기존 디렉터리를 가리키면 IsADirectoryError 크래시 대신
  진단 + exit 2. 대상: token-stats/stage-stats/kiro-stats/tokenstats-ledger/
  tokenstats-narrate/kiro-run (동일 결함 클래스 일괄).
- Given `--out <기존 디렉터리>`, When 실행하면, Then stderr에 디렉터리 진단 + exit 2.

### REQ-026 — 빈 원장은 exit 2 (Must)

- 행이 0건인 `--ledger`는 "정상처럼 보이는" 부분 리포트를 exit 0으로 내는 대신
  진단("원장 행 0건") + exit 2 (token-stats. kiro-stats는 기존 "조인 0건" 게이트가
  이미 잡는다).
- Given 0바이트/공백뿐인 ledger, When token-stats 실행하면, Then exit 2 + 진단.

### REQ-027 — kiro-run --version + 문서 정합 (Must)

- `kiro-run`도 `--version` 지원(6종 전부). guide.md "다섯 CLI" 서술을 정정.
- Given `kiro-run --version`, When 실행하면, Then exit 0 + 버전 문자열.

### REQ-028 — default_reps 타입 검증 (Should)

- `default_reps`가 정수 배열이 아니면(예: 문자열) 글자 단위 순회로 무의미한 run_id
  진단을 내는 대신 ProfileError("정수 배열이어야") + exit 2.
- Given `default_reps = "not-a-list"` 프로파일, When 로드하면, Then exit 2 +
  default_reps 진단.

### 추적 매트릭스 (독푸딩 후속)

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-023 | endpoints 스키마 진단 | tests/e2e/test_dogfood_fixes.py::test_req023_* | E2E | 🟢 green |
| REQ-024 | 불완전 SUT 뷰 생략 | tests/e2e/test_dogfood_fixes.py::test_req024_* | E2E | 🟢 green |
| REQ-025 | 출력 디렉터리 진단 | tests/e2e/test_dogfood_fixes.py::test_req025_* | E2E | 🟢 green |
| REQ-026 | 빈 원장 exit 2 | tests/e2e/test_dogfood_fixes.py::test_req026_* | E2E | 🟢 green |
| REQ-027 | kiro-run --version | tests/e2e/test_dogfood_fixes.py::test_req027_* | E2E | 🟢 green |
| REQ-028 | default_reps 타입 진단 | tests/e2e/test_dogfood_fixes.py::test_req028_* | E2E | 🟢 green |

Coverage(독푸딩 후속): 6/6 green (100%) — Must 5 + Should 1
