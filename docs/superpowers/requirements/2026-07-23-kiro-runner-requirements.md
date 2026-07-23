# Kiro 실험 실행 러너 요구사항명세 (서브프로젝트 2)

> 출처(design spec): `docs/superpowers/specs/2026-07-23-kiro-runner-design.md`
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐
> (대상 매트릭스 전부 green). **E2E는 전부 가짜 invoker + fixture SQLite로 크레딧 0에서
> 검증** — 실 kiro-cli 실런(비용 게이트 뒤)은 완료 정의 이후의 별도 검증.

## 0. 배경 요약

`kiro-run` CLI가 실험 설정(TOML)에서 프롬프트를 합성해 실제 `kiro-cli`를 헤드리스로 구동하고,
크레딧(헤드리스 stderr에서 캡처 — 실측 확정)·chars·대화 링크를 모아 서브프로젝트 1 분석기
`kiro-stats`가 소비하는 `kiro_run_ledger.jsonl`을 생산한다. 실험: flat vs subagent_per_endpoint.
`invoker` 이음새로 전 파이프라인을 크레딧 0으로 E2E 검증한다.

---

## 1. 요구사항 목록

### 그룹 A — 실험 설정 & 프롬프트 합성

#### REQ-001 — 실험 설정 TOML을 로드·검증한다
- 유형: Functional
- 우선순위: Must
- 설명: `load_experiment(path)`가 arms(name/topology/model/agent/effort)·model·sut_hint·
  est_credits_per_run·timeout_s·execution·max_parallel을 Experiment로 로드한다.
- 수용기준:
  - Given 유효한 experiment.toml, When 로드하면, Then arms·기본값(execution=sequential,
    max_parallel=2 등)이 정확히 파싱된다.
  - Given 알 수 없는 topology / 빈 arms / 중복 arm name, When 로드하면,
    Then `ExperimentError`(정직한 진단, 트레이스백 아님).
  - **(실행 모드 검증)** Given 알 수 없는 `execution` 값(예: "prallel") 또는 `max_parallel<=0`,
    When 로드하면, Then `ExperimentError`(조용한 폴백 금지).
- 검증 레벨: unit

#### REQ-002 — 프롬프트에 계측 마커 프로토콜을 심는다
- 유형: Functional
- 우선순위: Must
- 설명: `build_prompt`가 런 시작 `echo "LEGACY_RUN_ID <run_id>"` 한 줄과 단계 마커
  (`LEGACY_STAGE_BEGIN <단계> <대상>`) 지시, 엔드포인트 표, 산출물 요구를 합성한다.
- 수용기준:
  - Given arm·endpoints·run_id, When `build_prompt`를 호출하면,
    Then 결과 문자열에 그 run_id를 담은 `LEGACY_RUN_ID` echo 지시와 단계 마커 규약이 포함된다.
- 검증 레벨: unit

#### REQ-003 — 토폴로지별 지시를 분기한다
- 유형: Functional
- 우선순위: Must
- 설명: topology가 `flat`이면 "위임 금지, 직접 수행", `subagent_per_endpoint`이면 "엔드포인트당
  use_subagent 위임" 지시를 프롬프트에 넣는다.
- 수용기준:
  - Given topology=flat, When 프롬프트를 합성하면, Then "위임 금지/직접 수행" 취지 문구가 있다.
  - Given topology=subagent_per_endpoint, When 합성하면, Then "엔드포인트당 서브에이전트 위임"
    문구가 있다.
- 검증 레벨: unit

### 그룹 B — kiro 구동 & 크레딧 캡처 & 암 순도

#### REQ-004 — kiro-cli를 헤드리스로 구동하고 결과를 수집한다
- 유형: Functional
- 우선순위: Must
- 설명: `run_once(prompt, arm, cwd, *, invoker, timeout_s)`가 invoker로 실행하고
  stdout/stderr/returncode/시작·종료 ms를 RunResult로 모은다.
- 수용기준:
  - Given 정상 invoker, When `run_once`, Then RunResult에 stdout·stderr·rc·ts_start_ms·
    ts_end_ms가 채워지고 ts_end_ms ≥ ts_start_ms.
- 검증 레벨: unit + E2E

#### REQ-005 — 헤드리스 stderr에서 크레딧을 캡처한다
- 유형: Functional
- 우선순위: Must
- 설명: stderr의 ` ▸ Credits: <f> • Time: <n>s`를 ANSI 제거 후 정규식으로 파싱해 float으로.
- 수용기준:
  - Given stderr에 `▸ Credits: 0.04 • Time: 2s`(ANSI 포함), When 파싱하면, Then `credits==0.04`.
- 검증 레벨: unit + E2E

#### REQ-006 — 크레딧 부재·손상을 정직하게 표기한다 (0으로 뭉개지 않음)
- 유형: Functional
- 우선순위: Must
- 설명: stderr에 크레딧 라인이 없거나(부재) 있어도 파싱 불가(손상: 예 `▸ Credits: N/A`)면
  `credits=None`. **표기 표면(고정):** RunResult.warnings + 원장 그 행 notes에
  `credit_capture_unavailable_headless` 문자열 + LedgerBundle.warnings에 동일 문자열. 트레이스백 없음.
- 수용기준:
  - Given 크레딧 라인 없는 stderr, When 파싱하면, Then `credits is None`이고 원장 notes와
    LedgerBundle.warnings에 `credit_capture_unavailable_headless`가 있으며 예외가 새지 않는다.
  - **(손상)** Given `▸ Credits: N/A • Time: 2s`처럼 숫자 파싱 불가한 라인,
    When 파싱하면, Then `credits is None` + 동일 표기, 트레이스백 없음.
- 검증 레벨: unit + E2E

#### REQ-007 — flat 암의 순도를 하드가드하고 위반을 표기한다
- 유형: Functional
- 우선순위: Must
- 설명: flat 암은 `--trust-tools`로 use_subagent를 배제하고, 사후 트랜스크립트/stdout에
  Task/use_subagent tool_use가 있으면 `used_subagent=True` + notes `arm_purity_violation`.
- 수용기준:
  - Given flat 암 invoker 인자, When kiro-cli를 부르면, Then `--trust-tools` 인자가
    use_subagent를 포함하지 않는다.
  - Given flat 런 트랜스크립트에 use_subagent tool_use가 있음, When 검사하면,
    Then `used_subagent==True`이고 notes에 `arm_purity_violation`이 남는다(조용히 넘기지 않음).
- 검증 레벨: unit + E2E

#### REQ-008 — 산출물 chars를 실측한다 (1차 비용신호)
- 유형: Functional
- 우선순위: Must
- 설명: `output_chars`=에이전트 fs_write 산출물 **UTF-8 바이트 길이** 합,
  `context_shared_chars`/`context_variable_chars`=프롬프트 머리말/가변부 UTF-8 바이트 길이.
  필드명은 `chars`이나 값은 **바이트**로 고정(멀티바이트 일관). 측정 불가는 null(0 아님).
- 수용기준:
  - Given fs_write 블록이 있는 런, When chars를 실측하면, Then output_chars가 그 산출물
    UTF-8 바이트 합과 같다.
  - **(멀티바이트)** Given 비ASCII(한글 등) 산출물, When 측정하면, Then codepoint 수가 아니라
    UTF-8 바이트 수로 집계된다.
- 검증 레벨: unit + E2E

### 그룹 C — 대화 링크 (내용 매칭)

#### REQ-009 — run_id 내용 매칭으로 대화를 링크한다 (타임스탬프만 신뢰하지 않음)
- 유형: Functional
- 우선순위: Must
- 설명: `link_conversation(db, project_key, run_id)`가 **해당 project_key로 스코프**하여 SQLite
  value에 run_id 문자열을 **포함**하는 대화를 찾아 conversation_id를 반환한다.
- 수용기준:
  - Given 같은 cwd에 run_id가 다른 대화 2건, When 특정 run_id로 링크하면,
    Then 그 run_id를 포함하는 대화의 conversation_id만 반환한다(오조인 없음).
  - **(cross-project 충돌)** Given 서로 다른 project_key 대화 2건이 같은 run_id 문자열을
    포함, When project_key=A로 링크하면, Then key A 대화만 반환한다.
- 검증 레벨: unit + E2E

#### REQ-010 — 대화 커밋 지연(flush lag)에 재시도한다
- 유형: Functional
- 우선순위: Must
- 설명: 매칭 대화가 없으면 짧은 백오프로 재시도(subprocess 종료 후 쓰기 지연 대응).
  **기본값: 최대 5회, 0.5초 간격**(파라미터로 override 가능).
- 수용기준:
  - Given 첫 조회엔 없다가 N번째(≤5)에 나타나는 대화, When 링크하면, Then 재시도로 찾아 반환한다.
- 검증 레벨: unit

#### REQ-011 — 링크 실패·모호를 정직하게 표기한다
- 유형: Functional
- 우선순위: Must
- 설명: 재시도 후에도 없으면 `conversation_id=None` + warning. 다수 매칭이면 `ambiguous=True`
  + warning(조용한 드롭 금지).
- 수용기준:
  - Given 매칭 대화 없음, When 링크하면, Then `conversation_id is None` + warning.
  - Given run_id 포함 대화 2건, When 링크하면, Then `ambiguous==True` + warning.
- 검증 레벨: unit + E2E

#### REQ-012 — 시간 단위를 ms로 일관 처리한다
- 유형: Non-functional
- 우선순위: Must
- 설명: SQLite created_at/updated_at은 ms. RunResult의 `ts_start_ms`/`ts_end_ms`는 원장 정본
  필드 `ts_start_epoch`/`ts_end_epoch`에 **변환 없이 그대로**(초로 나누지 않음) 기입된다.
- 수용기준:
  - Given ms 타임스탬프 fixture, When 원장 기록하면, Then `ts_start_epoch`/`ts_end_epoch`가
    RunResult의 ms 값과 같다(초 변환 없음). 링크 비교도 ms 대 ms.
- 검증 레벨: unit + E2E

### 그룹 D — 원장 기록 (서브프로젝트 1 계약)

#### REQ-013 — 정본 원장 스키마를 생산한다
- 유형: Functional
- 우선순위: Must
- 설명: `rows_for`가 서브프로젝트 1 §4 정본 필드셋(schema_version:1 포함)을 그대로 생산한다.
- 수용기준:
  - Given RunResult+Link, When 행을 만들면, Then 필드명·타입이 서브프로젝트 1 정본과 일치하고
    `schema_version==1`.
- 검증 레벨: unit + E2E

#### REQ-014 — 원장이 서브프로젝트 1 분석기에 그대로 소비된다 (파이프라인 관통)
- 유형: Functional
- 우선순위: Must
- 설명: 러너가 생산한 원장 + fixture SQLite를 `kiro-stats`가 종료코드 0으로 분석하고 그 대화가
  리포트에 나타난다.
- 수용기준:
  - Given 러너 원장 + fixture db, When `kiro-stats --db … --ledger … --endpoints …`을 실행하면,
    Then 종료코드 0이고 리포트에 그 런의 대화/암이 나타난다.
- 검증 레벨: E2E black-box

#### REQ-015 — subagent 암 원장 형태와 값이 중복집계를 유발하지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: subagent_per_endpoint 암은 orchestrator + role=subagent 행(들)을 emit하되,
  **role=subagent 행 credits=None**(총합은 orchestrator만), subagent 행 endpoints=위임받은
  단일 EP.
- 수용기준:
  - Given subagent 암 런, When 행을 만들면, Then role=subagent 행의 credits는 모두 None이고,
    orchestrator 행에만 크레딧 총합이 있으며, subagent 행 endpoints는 단일 EP이고,
    각 subagent 행의 `agent_name`은 non-null이며 orchestrator 행과 구별된다.
- 검증 레벨: unit + E2E

#### REQ-016 — 기본 원장 출력명이 스키마 충돌을 회피한다
- 유형: Functional
- 우선순위: Should
- 설명: 기본 출력명 `kiro_run_ledger.jsonl`(기존 `run_ledger.jsonl`과 구분), `--out`으로 override,
  실험 1회=원장 1개(overwrite).
- 수용기준:
  - Given `--out` 미지정, When 실행하면, Then `kiro_run_ledger.jsonl`에 기록된다.
  - Given 기존 파일 존재, When 재실행하면, Then overwrite된다(append 아님).
- 검증 레벨: unit + E2E

### 그룹 E — 오케스트레이션 & CLI & 비용 게이트

#### REQ-017 — 실험을 암×endpoint_set×rep로 오케스트레이션한다
- 유형: Functional
- 우선순위: Must
- 설명: `run_experiment`가 매트릭스 셀(arm, endpoint_set, rep)마다 프롬프트→구동→링크→행을 돌려
  LedgerBundle(rows/warnings/failures)로 조립. 셀=엔드포인트셋 한 런(EP당 독립 런 아님).
- 수용기준:
  - Given 2암 × endpoint_set(3EP) × 1rep, When 오케스트레이션하면, Then 2개 런이 돌고
    각 런 endpoint_count==3인 행이 생긴다.
- 검증 레벨: unit + E2E

#### REQ-018 — 실패 런을 조용히 누락하지 않는다 (비0 종료 · 타임아웃)
- 유형: Functional
- 우선순위: Must
- 설명: kiro-cli 비0 종료 또는 타임아웃(`timeout_s`, 기본 1800; 타임아웃 시 프로세스 kill/reap)
  런은 failures[]에 사유를 남기고, **원장에도 그 런의 행을 쓰되**(누락 아님) 측정 불가 지표
  (conversation_id/credits/output_chars 등)는 null로 두고 notes에 사유를 기록한다. 후속 런 계속,
  실패율을 요약에 보고.
- 수용기준:
  - **(비0 종료)** Given 한 런의 invoker가 비0 종료, When 오케스트레이션하면, Then 그 런이
    failures[]에 사유와 함께 남고, 원장에 그 런 행(측정 불가 지표 null + notes 사유)이 쓰이며,
    나머지 런은 계속되고 요약에 실패가 보고된다.
  - **(타임아웃)** Given invoker가 `timeout_s`를 초과, When 오케스트레이션하면, Then 프로세스가
    종료되고 그 런이 타임아웃 사유로 failures[]+원장에 기록되며 후속 런은 계속된다.
- 검증 레벨: unit + E2E

#### REQ-019 — 실 실행 전 비용 확인 게이트를 강제한다
- 유형: Functional
- 우선순위: Must
- 설명: 실 invoker 실런은 `예상 크레딧 = 런수 × est_credits_per_run`을 중심으로 **±50%
  범위 `[0.5×, 1.5×]`**와 런수·암을 stderr에 출력하고 `--yes` 없이는 실행 거부(종료코드 3,
  kiro-cli 미호출). `--dry-run`은 가짜 invoker(크레딧 0)로 게이트 없이 통과.
- 수용기준:
  - Given `--yes` 없이 실 invoker 경로 요청, When 실행하면, Then `런수 × est_credits_per_run`
    ±50% 범위와 런수가 출력되고 종료코드 3이며 실제 kiro-cli가 호출되지 않는다.
  - Given `--dry-run`, When 실행하면, Then 게이트 없이 가짜 invoker로 파이프라인이 돈다.
- 검증 레벨: E2E black-box
- 비고: **첫 실런 후 실측 크레딧으로 `est_credits_per_run`을 보정하고 나머지 실행 전 재게이트**하는
  절차(design §7·§9)는 실 크레딧을 소비하므로 크레딧 0 자동화 매트릭스 밖 — REQ-023(🔵 deferred)로
  분리해 §9 실런 체크리스트에서 수동 검증한다.

#### REQ-020 — CLI 입력 부재·손상을 정직하게 종료한다
- 유형: Functional
- 우선순위: Must
- 설명: --sut/--db/experiment.toml/**--endpoints** 경로 부재·설정 손상 → 종료코드 2 +
  진단(트레이스백 아님).
- 수용기준:
  - Given 존재하지 않는 --sut 또는 --db 경로, When 실행하면, Then 종료코드 2 + stderr 진단.
  - Given 손상 experiment.toml, When 실행하면, Then 종료코드 2 + 진단.
  - **(--endpoints)** Given 지정된 --endpoints 경로가 부재하거나 손상 JSON, When 실행하면,
    Then 종료코드 2 + 진단.
- 검증 레벨: E2E black-box

#### REQ-021 — 콘솔 스크립트 `kiro-run`으로 설치·실행된다
- 유형: Functional
- 우선순위: Should
- 설명: pyproject [project.scripts]에 `kiro-run = "tokenstats.cli_kiro_run:main"` 등록.
- 수용기준:
  - Given 패키지 설치, When `kiro-run --help`, Then 종료코드 0으로 사용법이 출력된다.
- 검증 레벨: E2E black-box

#### REQ-022 — 실행 모드를 지원한다 (순차 기본 · 병렬 옵션)
- 유형: Functional
- 우선순위: Must
- 설명: `execution` 설정으로 `sequential`(기본, 한 번에 하나) 또는 `parallel`(최대 max_parallel
  동시)로 셀을 구동한다. 크레딧 per-prompt·stderr 프로세스별·run_id 링크는 동시라도 안전(실측).
  병렬 위험은 두 가지 — (1) 공유 SUT fs_write 충돌(REQ-026 격리로 제거), (2) 전역 SQLite 동시
  write 경합(낮은 max_parallel + 재시도로 완화, design §7).
- 수용기준:
  - Given execution=sequential, When 오케스트레이션하면, Then 동시 실행 수가 항상 1(직전 런 종료
    후 다음 런 시작)이다.
  - Given execution=parallel, max_parallel=K, When 오케스트레이션하면, Then 여러 런이 동시에
    dispatch되고 동시 실행 수가 K를 넘지 않는다.
- 검증 레벨: unit + E2E

#### REQ-023 — (🔵 deferred) 첫 실런 후 est_credits_per_run 보정·재게이트
- 유형: Functional
- 우선순위: Should
- 설명: 첫 실런 1회의 실측 크레딧으로 `est_credits_per_run`을 보정하고 나머지 실행 전 비용
  게이트를 재실행(design §7·§9). **실 크레딧을 소비하므로 크레딧 0 자동화 매트릭스 밖** —
  §9 실런 체크리스트에서 수동 검증.
- 수용기준:
  - Given 첫 실런의 실측 크레딧, When 보정하면, Then 나머지 실행 전 갱신된 추정으로 재게이트된다.
- 검증 레벨: 수동(실런) — 🔵 deferred(분모 제외)

#### REQ-024 — 각 런을 클린·격리된 SUT에서 시작하고 준비 실패를 표기한다
- 유형: Functional
- 우선순위: Must
- 설명: 각 런은 클린 SUT에서 시작한다. **sequential**: 공유 SUT를 런 전 클린 리셋(git repo면
  checkout+clean). **parallel**: 런마다 격리 SUT 사본(git worktree 또는 디렉터리 복사)을 그 런의
  cwd로. 준비(리셋/사본) 실패 시 그 런을 시도하지 않고 failures[]에 사유 기록.
- 수용기준:
  - Given sequential, 각 런 전, When 실행하면, Then SUT 리셋이 그 런 프롬프트 구동 **전에** 일어난다.
  - Given parallel, When 각 런을 준비하면, Then 그 런의 cwd가 격리된 SUT 사본(공유 SUT와 다른 경로)이다.
  - **(준비 실패)** Given 리셋/사본 준비가 실패, When 오케스트레이션하면, Then 그 셀은 시도되지
    않고 failures[]에 사유와 함께 남으며 후속 런은 계속된다.
- 검증 레벨: unit + E2E

#### REQ-025 — 엔드포인트 슬라이스를 선택한다 (--n 기본 · 상위 N)
- 유형: Functional
- 우선순위: Must
- 설명: `--endpoints <json> --n <key>`에서 기본 키는 `n8`(실측: endpoints.json의 n1은 EP 1개뿐이라
  3-EP 실험엔 부족, n8은 8개), 기본 슬라이스는 그 키의 **상위 3 엔드포인트**. 키가 EP 3개 미만이면
  있는 만큼 쓴다. 분석 시 kiro-stats에 **동일 파일·동일 키**를 넘긴다.
- 수용기준:
  - Given --n 미지정, When 엔드포인트를 선택하면, Then `n8` 키의 상위 3 엔드포인트가 쓰인다.
  - Given `--n n1`(EP 1개), When 선택하면, Then 있는 1개만 쓰인다(3 미만 허용).
- 검증 레벨: unit + E2E

#### REQ-026 — 병렬 모드는 런별 SUT를 격리해 충돌을 막는다
- 유형: Functional
- 우선순위: Must
- 설명: execution=parallel에서 동시 실행되는 각 런은 **서로 다른 cwd**(격리 SUT 사본)에서 돌아
  fs_write가 충돌하지 않고, 그 결과 SQLite에서 런별 project_key가 구별돼 링크가 오조인되지 않는다.
- 수용기준:
  - Given parallel로 동시 실행되는 2런, When 준비하면, Then 두 런의 cwd(및 그에 따른 project_key)가
    서로 다르다.
  - Given 각 런이 자기 cwd에 산출물을 씀, When 병렬 실행하면, Then 한 런의 output_chars가 다른 런의
    산출물에 오염되지 않는다(각자 사본에서 집계).
- 검증 레벨: unit + E2E

#### REQ-027 — 격리 SUT 사본을 모든 종료 경로에서 정리한다
- 유형: Functional
- 우선순위: Must
- 설명: parallel 모드의 런별 격리 사본(git worktree/디렉터리)은 성공·실패·타임아웃 등 **모든 종료
  경로에서 teardown**한다(worktree remove / 사본 삭제). 또한 오케스트레이터 시작 시 이전 세션이
  남긴 고아 사본을 정리한다(`git worktree prune` / 알려진 접두어 스윕) — 고아 worktree가 있으면
  같은 경로 재사용 런의 `worktree add`가 실패하기 때문. (제 dev-workflow "테스트 자원 정리" 규율과
  일관.)
- 수용기준:
  - Given parallel 런이 성공 종료, When 정리하면, Then 그 격리 cwd 경로가 더 이상 존재하지 않는다.
  - **(실패 경로)** Given parallel 런이 실패/타임아웃, When 정리하면, Then 그래도 격리 사본이
    teardown되어 경로가 남지 않는다.
  - **(고아 prune)** Given 이전 세션의 고아 사본이 존재, When 오케스트레이터가 시작하면,
    Then 그 고아가 정리돼 같은 경로 재사용이 실패하지 않는다.
- 검증 레벨: unit + E2E

---

## 2. 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|---|---|---|---|---|
| REQ-001 | 실험 설정 로드·검증 | `test_load_experiment_ok`, `test_load_experiment_invalid_raises`, `test_load_experiment_invalid_execution_raises` | unit | 🟢 green |
| REQ-002 | 프롬프트 마커 프로토콜 | `test_build_prompt_has_run_id_and_stage_markers` | unit | 🟢 green |
| REQ-003 | 토폴로지 분기 | `test_build_prompt_flat_no_delegation`, `test_build_prompt_subagent_delegates` | unit | 🟢 green |
| REQ-004 | kiro 헤드리스 구동 수집 | `test_run_once_collects_result_and_purity_and_context_chars` + `test_e2e_pipeline_flat_consumed_by_analyzer` | unit+E2E | 🟢 green |
| REQ-005 | 크레딧 캡처 | `test_parse_credits_from_stderr` + `test_e2e_credits_captured` | unit+E2E | 🟢 green |
| REQ-006 | 크레딧 부재·손상 정직 | `test_parse_credits_absent_none`, `test_parse_credits_malformed_none` + `test_e2e_credits_absent_limit`, `test_e2e_credits_malformed_limit` | unit+E2E | 🟢 green |
| REQ-007 | flat 암 순도 하드가드 | `test_flat_trust_tools_excludes_subagent`, `test_run_once_collects_result_and_purity_and_context_chars` + `test_e2e_arm_purity` | unit+E2E | 🟢 green |
| REQ-008 | 산출물 chars(바이트) 실측 | `test_output_chars_sums_writes`, `test_output_chars_multibyte_utf8` + `test_e2e_pipeline_flat_consumed_by_analyzer` | unit+E2E | 🟢 green |
| REQ-009 | run_id 내용 매칭 링크 | `test_link_by_run_id_content_not_timestamp`, `test_link_scoped_by_project_key` + `test_e2e_link_content_match` | unit+E2E | 🟢 green |
| REQ-010 | flush lag 재시도 | `test_link_retries_until_present` | unit | 🟢 green |
| REQ-011 | 링크 실패·모호 정직 | `test_link_missing_none_warns`, `test_link_ambiguous_warns` + `test_e2e_link_missing` | unit+E2E | 🟢 green |
| REQ-012 | 시간 단위 ms 일관 | `test_rows_for_canonical_schema` + `test_e2e_epoch_ms` | unit+E2E | 🟢 green |
| REQ-013 | 정본 원장 스키마 | `test_rows_for_canonical_schema` + `test_e2e_ledger_schema` | unit+E2E | 🟢 green |
| REQ-014 | 분석기 파이프라인 관통 | `test_e2e_pipeline_flat_consumed_by_analyzer` | E2E | 🟢 green |
| REQ-015 | subagent 중복집계 방지 | `test_subagent_rows_credits_null_and_single_endpoint` + `test_e2e_subagent_ledger` | unit+E2E | 🟢 green |
| REQ-016 | 원장 출력명·overwrite | `test_default_ledger_filename`, `test_write_ledger_overwrites` (+ E2E `test_e2e_ledger_schema`로 기본 파일명 재확인) | unit | 🟢 green |
| REQ-017 | 오케스트레이션 매트릭스 | `test_run_id_format_arm_n_rep` + `test_e2e_pipeline_flat_consumed_by_analyzer` | unit+E2E | 🟢 green |
| REQ-018 | 실패 런 비은폐(종료·타임아웃) | `test_run_experiment_records_failed_run`, `test_timeout_run_recorded` + `test_e2e_failure_reported`, `test_e2e_timeout_reported` | unit+E2E | 🟢 green |
| REQ-019 | 비용 확인 게이트(±50%) | `test_e2e_cost_gate_blocks_without_yes`, `test_e2e_dry_run_no_gate` | E2E | 🟢 green |
| REQ-020 | CLI 입력 정직 실패 | `test_e2e_missing_sut_exit2`, `test_e2e_corrupt_toml_exit2`, `test_e2e_missing_endpoints_exit2`, `test_e2e_corrupt_endpoints_json_exit2` | E2E | 🟢 green |
| REQ-021 | 콘솔 스크립트 kiro-run | `test_e2e_console_script_help` | E2E | 🟢 green |
| REQ-022 | 실행 모드(순차·병렬) | `test_run_experiment_sequential_one_at_a_time`, `test_run_experiment_parallel_caps_at_max` + `test_e2e_pipeline_flat_consumed_by_analyzer`(순차), `test_e2e_parallel_isolation`(병렬) | unit+E2E | 🟢 green |
| REQ-023 | (deferred) est 보정·재게이트 | 수동(§9 실런) | manual | 🔵 deferred |
| REQ-024 | 클린·격리 SUT+준비 실패 | `test_reset_sut_restores_clean`, `test_parallel_runs_distinct_cwd`, `test_sut_prep_failure_recorded` + `test_e2e_pipeline_flat_consumed_by_analyzer`(순차 리셋), `test_e2e_parallel_isolation`(격리 사본) | unit+E2E | 🟢 green |
| REQ-025 | 엔드포인트 슬라이스 선택 | `test_endpoint_slice_default_n8_top3`, `test_endpoint_slice_n1_fewer_than_3` + `test_e2e_endpoint_slice_selected_via_cli` | unit+E2E | 🟢 green |
| REQ-026 | 병렬 격리(cwd/project_key) | `test_parallel_runs_distinct_cwd` + `test_e2e_parallel_isolation` | unit+E2E | 🟢 green |
| REQ-027 | 격리 사본 teardown+prune | `test_isolate_and_teardown_removes_worktree_entry`, `test_isolated_copy_torn_down_on_failure`, `test_orphan_prune_on_startup` + `test_e2e_parallel_isolation` | unit+E2E | 🟢 green |

**Coverage: 26/26 green (100%)**

커버리지 대상(분모) = Must + 미연기 Should = **26건**.
- Must (24): REQ-001~015, 017~020, 022, 024, 025, 026, 027
- Should 미연기 (2): REQ-016, 021
- 연기(🔵, 분모 제외): REQ-023(실 크레딧 소비 — §9 수동 검증)
- Could/Won't: 없음

> 실 kiro-cli 실런(§9 design)은 완료 정의 **이후**의 별도 검증이라 이 매트릭스(크레딧 0
> 자동화 E2E)의 분모에 넣지 않는다(REQ-023이 그 예). use_subagent 헤드리스 동작은 구현 첫
> task의 프로브가 확정하며, 미지원이면 §10 역전파로 REQ-003/007/015를 조정한다.
>
> **Task 11 매트릭스 마감 시 교정(실제 테스트명이 정본)**: 이전 계획 단계의 매트릭스는 아직
> 작성되지 않은 테스트를 이름으로만 예정해뒀다. 구현(Task 4~11) 과정에서 실제로 통과하는
> 단위 테스트의 이름이 계획과 달라진 경우(예: `test_run_once_collects_result`→
> `test_run_once_collects_result_and_purity_and_context_chars`, `test_orchestrator_sequential_
> one_at_a_time`→`test_run_experiment_sequential_one_at_a_time`, `test_sut_reset_before_each_
> run_sequential`→`test_reset_sut_restores_clean` 등) 위 표는 **실제로 존재하고 통과하는
> 테스트명으로 교정**했다. 계획에는 있었지만 실제로는 별도 테스트로 분리되지 않은 항목
> (`test_arm_purity_violation_flagged`, `test_subagent_row_single_endpoint`,
> `test_parallel_output_chars_not_cross_contaminated`, `test_timestamps_are_ms`,
> `test_run_experiment_matrix`, `test_default_ledger_filename`(구), `test_isolated_copy_torn_
> down_on_success`(구) 등)은 그 수용기준을 실제로 커버하는 기존/신규 테스트로 대체했다.
> 진짜 커버리지 공백으로 확인된 것(멀티바이트 UTF-8 chars, 기본 원장 파일명 상수, 병렬 실패
> 경로 teardown)은 Task 11에서 작은 단위 테스트 3건(`test_output_chars_multibyte_utf8`,
> `test_default_ledger_filename`, `test_isolated_copy_torn_down_on_failure`)을 새로 추가해
> 메꿨다 — 이름만 맞춘 눈속임(rubber-stamp)이 아니라 각 행을 실제 pytest 통과 결과와
> 대조해 교정한 것이다.

---

## 3. 요구사항 ↔ E2E(§8 design) 매핑

| design E2E | REQ-IDs |
|---|---|
| E2E-1 파이프라인 관통 | REQ-004, 008, 013, 014, 017, 022, 024, 025 |
| E2E-11 병렬 격리 | REQ-022(parallel), 024(사본), 026, 027 |
| E2E-2 크레딧 캡처 | REQ-005 |
| E2E-3 크레딧 부재·손상 정직 | REQ-006 |
| E2E-4 subagent 원장 형태·값 | REQ-015 |
| E2E-5 링크 내용매칭·실패 정직 | REQ-009, 011 |
| E2E-6 암 순도 | REQ-007 |
| E2E-7 비용 게이트 | REQ-019 |
| E2E-8 원장 스키마 계약 | REQ-013, 016 |
| E2E-9 epoch 단위 | REQ-012 |
| E2E-10 실패·타임아웃·입력검증 | REQ-018, 020 |

## 4. 비기능 · 환경

- **런타임: python3.12**(저장소 CLAUDE.md 고정, `requires-python >=3.12`). 러너·테스트는
  `.venv/bin/python -m pytest`로 구동한다. 프로덕션 코드는 stdlib-only.

## 5. 범위 확장 역전파

구현 중(특히 첫 프로브가 use_subagent 미지원·크레딧 형식 변화를 밝히면) STOP → REQ 추가/조정
→ design spec 갱신 → E2E 조정 → plan task 확장 → 재개. 갱신부만 design 리뷰 재실행.
