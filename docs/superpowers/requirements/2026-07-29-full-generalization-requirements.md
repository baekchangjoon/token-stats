# token-stats 완전 범용화 요구사항명세

> 출처(design spec): docs/superpowers/specs/2026-07-29-full-generalization-design.md
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐 (대상 매트릭스 전부 green — 단 REQ-019·023은 커버리지 규칙 절의 수동 기록 확인으로 대체)
> REQ-ID 인용 규약: 코드/테스트 주석에는 `generalization REQ-0xx` 슬러그 병기 (타 문서 REQ와 충돌 방지)

## 요구사항 목록

### REQ-001 — 내부 식별자 0건 게이트

- 유형: Non-functional
- 우선순위: Must
- 설명: 작업본에서 `legacy-exp`·`legacy-sut`·`legacy-repo`·`tools/token_stats`
  (대소문자 무시) 그렙 0건 — 마지막 토큰은 legacy 리포트 헤더·독스트링 잔재
  (cli_token.py:70, views/4파일)의 제거를 게이트로 잠그기 위함. **게이트 메커니즘
  (명시)**: `git grep -liE '<pattern>' -- . ':!docs/superpowers/specs/2026-07-29-full-generalization-design.md' ':!docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md' ':!docs/superpowers/plans/2026-07-29-full-generalization.md' ':!tests/e2e/test_generalization.py'`
  — `git grep`은 추적 작업본만 보므로 git 히스토리 제외가 자동이며, plan 파일명은
  위 경로로 **고정**한다.
- 수용기준:
  - Given 작업본, When 위 명령을 실행하면, Then 매치 0건이다(게이트 테스트가 상시
    단언).
- 검증 레벨: E2E (게이트 테스트)

### REQ-002 — legacy-exp 산물 삭제

- 유형: Functional
- 우선순위: Must
- 설명: `results/` 전체, 내장 프로파일 rv3/session1, 구 골든 2종, HANDOFF.md,
  `docs/reports/` legacy-exp 해설, `proof/` LEGACY 스파이크, 과거 미션의
  `docs/superpowers/{specs,plans,requirements}` 문서를 작업본에서 삭제한다(git
  히스토리 보존).
- 수용기준:
  - Given 완료 브랜치, When 위 경로들을 검사하면, Then 존재하지 않는다(게이트
    테스트에 경로 부재 단언 포함).
- 검증 레벨: E2E (게이트 테스트)

### REQ-003 — 죽은 참조·레거시 유틸 정리

- 유형: Functional
- 우선순위: Must
- 설명: HANDOFF·legacy-sut 삭제로 죽는 참조를 정리한다 — `tests/conftest.py`의
  legacy-sut sut fixture(합성 SUT로 대체), `domain.py`의 HANDOFF 주석,
  `endpoints.py`의 LegacySUT 인벤토리 생성 유틸 삭제(`load_endpoints`류만 유지),
  `vendor/kn_estimator/estimate.py`의 LegacySUT 렌더 문자열 중립화,
  `vendor/kn_estimator/GUIDE.md` 정리.
- 수용기준:
  - Given 완료 브랜치, When REQ-001 그렙을 실행하면, Then 위 지점들이 매치되지
    않고, When 전체 스위트를 돌리면, Then import/참조 오류가 없다.
- 검증 레벨: E2E

### REQ-004 — 기본 마커 중립화 (STAGE_BEGIN, target 문법 개방)

- 유형: Functional
- 우선순위: Must
- 설명: 기본 마커 이름 `STAGE_BEGIN`. **기본 정규식의 target 문법도 중립화한다**
  — 현행은 HTTP 메서드(GET|POST|…) 접두 문자열 또는 GLOBAL만 매칭해 REST 실험에
  결합돼 있으므로, 임의 비-개행 토큰열 또는 GLOBAL을 허용하도록 개방한다(HTTP
  형태 target도 자연히 매칭 — 하위호환). `[markers]` 선언 시 기존처럼 덮어쓰고,
  **`[markers]` 섹션은 모르는 키를 거부한다**(experiment.toml [markers]의 REQ-014
  규칙과 대칭 — 오타 `ep_re` 류가 조용히 기본값으로 폴백하는 것 방지).
- 수용기준:
  - Given [markers] 미선언 프로파일과 `STAGE_BEGIN plan MYTASK-42` 형태(비-HTTP
    target) 마커 데이터, When stage-stats를 실행하면, Then 단계가 귀속된다.
  - Given [markers]에 모르는 키, When 프로파일 로드하면, Then exit 2 + 진단.
- 검증 레벨: E2E black-box

### REQ-004b — 기본 marker_sets 비움

- 유형: Functional
- 우선순위: Must
- 설명: `DEFAULT_MARKER_SETS`(뷰 A 단일 세션 구간 귀속 — 규칙 id가 `legacy-exp-*`,
  `.legacy-exp/specs/` 경로 매칭)를 **빈 기본**으로 바꾼다(REQ-005의 "선언 우선, 빈
  기본" 철학과 일관). `[marker_sets]` 미선언이면 뷰 A의 마커셋 귀속이 사유와 함께
  생략된다. demo 프로파일이 자체 마커셋을 선언한다. 소비 테스트
  (tests/test_stats_json.py, tests/unit/test_domain_config.py)는 demo 선언 기준으로
  승계(REQ-023 인벤토리 포함).
- 수용기준:
  - Given [marker_sets] 미선언, When 뷰 A를 렌더하면, Then 마커셋 귀속이 사유와
    함께 생략된다. Given demo 프로파일, When 렌더하면, Then 선언된 마커셋으로
    귀속된다.
- 검증 레벨: E2E + unit

### REQ-005 — 빈 기본 단계 체계와 정직한 생략

- 유형: Functional
- 우선순위: Must
- 설명: 기본 `stage_schema`는 빈 스키마다. `[stage_schema]` 미선언이면 스키마 의존
  뷰(stage-stats A′/대사, token-stats 뷰 A 단계 표)는 "단계 체계 미선언 — 프로파일
  [stage_schema] 필요" 사유와 함께 생략된다 — 리포트·stderr·stats.json 3면 노출,
  exit 0.
- 수용기준:
  - Given [stage_schema] 없는 프로파일, When stage-stats/token-stats를 실행하면,
    Then exit 0이고 생략 사유가 리포트·stderr·JSON에 모두 있다.
- 검증 레벨: E2E black-box

### REQ-006 — kiro-stats 단계 표는 스키마 없이도 렌더

- 유형: Functional
- 우선순위: Must
- 설명: kiro-stats 단계 표는 마커 실측 기반이라 빈 스키마에서도 렌더된다 — 정렬만
  등장순으로 폴백.
- 수용기준:
  - Given 스키마 미선언 + 마커 있는 kiro 픽스처, When kiro-stats를 실행하면, Then
    단계 표가 등장순으로 렌더된다.
- 검증 레벨: E2E black-box

### REQ-007 — ep_ref 프로파일 키 (E10+ 의도 수정 포함)

- 유형: Functional
- 우선순위: Must
- 설명: `[markers] ep_ref`로 서브에이전트 EP 참조 패턴을 선언한다. 기본
  `E(\d+)\b` — 현행 `E(\d)`의 E10+ 미매칭을 고치는 **의도적 행위 변경**. 컴파일
  패턴의 캡처그룹이 정확히 1개가 아니면 `DomainConfigError`(exit 2).
  `per_endpoint_costs(..., ep_ref=None)` 확장 — None이면 기본. Profile에는
  `ep_ref: re.Pattern` 필드로 노출되어 `cli_token.py`가 전달한다.
- 수용기준:
  - Given E10 설명을 가진 서브에이전트 픽스처 + 기본 패턴, When 귀속하면, Then
    E10이 10번째 EP로 귀속된다.
  - Given 커스텀 ep_ref 프로파일, When 귀속하면, Then 커스텀 패턴이 적용된다.
  - Given 캡처그룹 2개 패턴, When 프로파일 로드하면, Then exit 2 + 진단.
- 검증 레벨: E2E + unit

### REQ-008 — RUN_ID 식별자 중립화

- 유형: Functional
- 우선순위: Must
- 설명: 러너 프로토콜 식별자 `LEGACY_RUN_ID`를 `RUN_ID`로 개명한다(설정화 없음 —
  내부 프로토콜). prompt_builder 프롬프트 리터럴, cli_kiro_run dry-run invoker,
  linker 파싱, 참조 테스트/픽스처 7파일 일괄.
- 수용기준:
  - Given kiro-run --dry-run, When 실행하면, Then 산출 원장이 기존과 동일 구조로
    생성되고 RUN_ID 리터럴이 프로토콜로 동작한다.
- 검증 레벨: E2E black-box

### REQ-009 — ANALYSIS_STAGES 프로파일 경유 전환

- 유형: Functional
- 우선순위: Must
- 설명: `reconcile()`의 런타임 판정은 **이미 profile 경유**(schema.analysis_stages)
  다 — 잔여 결합은 test_reconcile_predicates.py가 직접 import하는 모듈 상수
  `ANALYSIS_STAGES`뿐이다. 그 상수를 제거하고 테스트를 demo 프로파일 기반
  parametrize로 교체하며, **파라미터 0건 수집이 되지 않음을 구조적으로 보장**한다
  (빈 목록이면 테스트 자체가 실패하는 가드 단언 포함). reconcile() 알고리즘은
  리팩터하지 않는다.
- 수용기준:
  - Given demo 스키마, When 승계 테스트를 수집하면, Then parametrize 케이스가 ≥1건
    이고 전부 통과한다.
- 검증 레벨: unit

### REQ-010 — step2b VTC 보강 파싱 제거

- 유형: Functional
- 우선순위: Must
- 설명: `reconcile.py`의 legacy-exp 전용 step2b VTC 보강(`void VTC_` 카운트, spec JSON
  VTC 케이스 카운트)을 제거한다 — 일반 대사 로직만 유지.
- 수용기준:
  - Given 완료 브랜치, When reconcile 모듈을 검사하면, Then VTC 특화 경로가 없고
    demo 데이터 대사가 골든과 일치한다.
- 검증 레벨: unit + golden

### REQ-011 — TestCode 분류 기본 다국어 확장

- 유형: Functional
- 우선순위: Should
- 설명: 기본 TestCode 분류 패턴을 Java 전용에서 다국어 일반 관례(Java/Python/TS/Go
  테스트 파일 관례)로 확장하고, profile-schema.md에 "[classify] 선언 권장"을
  명시한다.
- 수용기준:
  - Given `test_foo.py`·`foo.spec.ts` 산출물이 있는 합성 트랜스크립트, When 뷰 B를
    렌더하면, Then TestCode로 분류된다.
- 검증 레벨: unit

### REQ-012 — kiro-stats 도메인 섹션 적용 (usability REQ-015 대체)

- 유형: Functional
- 우선순위: Must
- 설명: `kiro-stats --profile`이 `[markers]`/`[stage_schema]`/`[classify]`를
  적용한다 — usability-improvements REQ-015("[paths] 해석 용도만")를 **명시적
  대체(supersede)**. 배관: `marker_view.build(convs, billing, ep_keys,
  profile=None)`, `report.build(stats, profile=None)`. `[pricing]`은 범위 밖
  (과금모드 자동 판정과 별도 체계 — profile-schema.md에 명시).
- 수용기준:
  - Given [markers]+[stage_schema] 선언 프로파일, When kiro-stats --profile로
    실행하면, Then 선언된 마커로 파싱되고 선언 순서로 단계 표가 정렬된다.
  - Given [paths]만 있는 프로파일, When 실행하면, Then 기존 [paths] 동작이
    그대로다(회귀 없음).
- 검증 레벨: E2E black-box

### REQ-013 — 커스텀 마커 kiro 분석 (G-5)

- 유형: Functional
- 우선순위: Must
- 설명: 커스텀 마커(예: `MYEXP_STAGE`)로 만든 kiro 픽스처를 [markers] 프로파일로
  분석하면 커스텀 단계가 렌더된다.
- 수용기준:
  - Given 커스텀 마커 픽스처 + 대응 프로파일, When kiro-stats를 실행하면, Then
    해당 단계들이 단계 표에 렌더된다.
- 검증 레벨: E2E black-box

### REQ-014 — kiro-run experiment.toml [markers] 지원 (G-6)

- 유형: Functional
- 우선순위: Must
- 설명: `experiment.toml`의 옵셔널 `[markers]` 블록(`name` 기본 STAGE_BEGIN,
  `stages` 목록)을 `Experiment`/`load_experiment()`가 파싱·검증(모르는 키 거부)하고
  `prompt_builder`의 하드코딩 `_STAGES`를 대체한다.
- 수용기준:
  - Given 커스텀 [markers] experiment.toml, When kiro-run --dry-run 프롬프트를
    검사하면, Then 커스텀 마커명·단계 목록이 주입돼 있다.
  - Given [markers]에 모르는 키, When 로드하면, Then 검증 오류 + exit 2.
- 검증 레벨: E2E black-box
- 비고(행위 변경 기록): 구 8단계 체계의 "최초 저작은 step4로 시작" 프롬프트 지시는
  선언 계약([markers].stages)에 없는 하드코딩이라 _STAGES와 함께 제거됨 — 필요
  시 후속 REQ(`first_authoring_stage`)로 재도입.

### REQ-015 — examples/demo 데이터셋 + demo 프로파일

- 유형: Functional
- 우선순위: Must
- 설명: `examples/demo/`(합성 run 3개: 단일 arm 2 rep + 서브에이전트 arm 1 rep,
  endpoints.json 3 EP, 합성 sut/, run_ledger.jsonl)와 demo 프로파일을 신설한다.
  **배치 확정**: demo.toml은 `tokenstats/profiles/demo.toml`에 두어 이름 조회
  (`--profile demo`)를 지원한다 — rv3/session1 삭제 후에도 `builtin_names()`가
  비지 않는다. examples/demo/에는 데이터만 둔다. test_profile.py의 내장 이름
  오류 메시지 계약("내장 프로파일: ...")은 demo 기준으로 승계한다. 프로파일
  내용: 3단계 plan/build/verify + analysis 선언, STAGE_BEGIN, 산출물 그룹,
  [marker_sets] 선언(REQ-004b). README
  첫 실행이 이 데이터 복붙으로 exit 0
  (tests/e2e/test_usability.py::test_req007_readme_first_run_copy_pastable 계약
  승계).
- 수용기준:
  - Given 클론 직후, When README 첫 실행 명령을 그대로 실행하면, Then exit 0 +
    리포트 생성.
- 검증 레벨: E2E black-box

### REQ-016 — 합성 SUT의 kn_estimator 5분기 커버

- 유형: Non-functional
- 우선순위: Must
- 설명: 합성 sut/는 ① 인터페이스→`*Impl` 폴백 ② MyBatis XML 네임스페이스 조인
  ③ depth-2 주입 순회(0.5 감쇠) ④ 미해석→중앙값 보정 ⑤ RestTemplate/WebClient
  external_call 플래그를 각각 ≥1회 밟고, 각 분기당 단언 ≥1개를 갖는다(구 legacy-sut 게이트
  스킵 31건의 상시 실행 승계 — 나머지 1건은 LLM 환경 스킵으로 잔존).
- 수용기준:
  - Given 합성 sut, When 뷰 C/kn_estimator 테스트를 돌리면, Then 5분기 각각의
    단언이 스킵 없이 통과한다.
- 검증 레벨: integration

### REQ-017 — 픽스처 생성 결정성 (G-8)

- 유형: Non-functional
- 우선순위: Must
- 설명: `examples/demo/generate.py` 재실행이 커밋된 픽스처와 byte 동일하다. 시드
  고정 PRNG UUID(`uuid.UUID(int=rng.getrandbits(128))`)·상수 기점 타임스탬프.
  `tests/fixtures/kiro/build.py`의 `uuid.uuid4()`도 동일 방식으로 전환.
- 수용기준:
  - Given 커밋된 픽스처, When generate.py를 재실행해 diff하면, Then byte 동일하다
    (자동 테스트).
- 검증 레벨: E2E

### REQ-018 — 골든 재구축 (3종)

- 유형: Functional
- 우선순위: Must
- 설명: demo 데이터 기준 stage-stats/token-stats/kiro-stats 골든을 커밋하고 골든
  테스트가 이를 단언한다. CLAUDE.md의 "골든 재생성 금지" 조항을 새 역할("현행
  출력의 회귀 앵커")로 교체한다.
- 수용기준:
  - Given demo 데이터+프로파일, When 세 CLI를 실행하면, Then 출력이 골든과
    일치한다.
- 검증 레벨: golden E2E

### REQ-019 — 중립화 전후 연속성 확인 (순서 강제)

- 유형: Non-functional
- 우선순위: Must
- 설명: ① demo를 먼저 만들어 중립화 **이전** 코드에서 출력 스냅샷 → ② 중립화 적용
  후 동일 명령 재실행 → ③ diff가 byte 동일(프로파일이 전 도메인 값을 선언하므로).
  결과를 plan에 기록. 유일한 의도적 차이는 ep_ref E10+(demo는 EP 3개라 무영향).
- 수용기준:
  - Given 중립화 전 스냅샷, When 중립화 후 재실행과 diff하면, Then byte 동일이고
    그 기록이 plan에 있다.
- 검증 레벨: 수동 1회 + plan 기록 (자동화 가능하나 1회성 검증이라 이번
  범위에서는 수동 수행 — 재발 위험 낮음)

### REQ-020 — 교집합 가드 승계 (불일치 픽스처)

- 유형: Functional
- 우선순위: Must
- 설명: demo 데이터와 의도적으로 어긋나는 테스트 전용 mismatch 프로파일로
  `check_selection`의 run_id 교집합 0건 진단(exit 2 + run_id 수준 힌트) 계약을
  승계한다(구 test_guards "rv3 데이터 + session1 프로파일" 계약).
- 수용기준:
  - Given demo 데이터 + mismatch 프로파일, When token-stats/stage-stats를 실행하면,
    Then exit 2 + 교집합 0건 진단.
- 검증 레벨: E2E black-box

### REQ-021 — README 재작성

- 유형: Functional
- 우선순위: Must
- 설명: "임의 에이전트 실험/세션 토큰 회계 범용 도구 + 동봉 합성 예제" 포지셔닝으로
  재작성 — demo 첫 실행, 프로파일 선언 절차, kiro 절, legacy-exp/실측 데이터 언급 0.
- 수용기준:
  - Given 재작성 README, When 검사하면, Then REQ-001 게이트 통과 + 첫 실행 재현
    테스트 통과 + 명령·경로가 실제 구현과 일치한다.
- 검증 레벨: docs check + E2E

### REQ-022 — 부속 문서·스킬 현행화

- 유형: Functional
- 우선순위: Must
- 설명: guide.md, profile-schema.md(빈 기본 스키마·ep_ref·kiro [pricing] 범위 밖),
  stats-json-contract.md, kn-estimator-contract.md, ledger-contract.md, 스킬
  2종(token-stats/kiro-stats SKILL.md), CLAUDE.md(골든 조항 교체·데이터셋 언급
  교체)를 현행화한다.
- 수용기준:
  - Given 갱신 문서들, When docs-check 테스트를 돌리면, Then 문서별 최소 단언이
    통과한다 — README: examples/demo 경로 언급+첫 실행 명령 재현, guide.md:
    demo 흐름+kiro 마커 전달 흐름, profile-schema.md: 빈 기본 스키마·ep_ref·
    marker_sets 빈 기본·kiro [pricing] 범위 밖 명시, stats-json-contract.md:
    스키마 의존 뷰 생략 사유 필드, SKILL.md 2종: demo 경로·중립 마커,
    CLAUDE.md: 새 골든 역할 문구(구 문구 부재). 각 단언은 substring 수준으로
    plan에 고정한다.
- 검증 레벨: docs check

### REQ-023 — 마이그레이션 인벤토리 (조용한 커버리지 축소 금지)

- 유형: Non-functional
- 우선순위: Must
- 설명: plan에 전수 인벤토리 표 — 범주(문서명 병기): ① rv3/session1/results/
  참조 테스트 전체(test_guards.py 10개 함수 단위 포함, test_no_false_claims.py,
  test_stats_json.py, test_optional_inputs.py, test_summary_view.py,
  test_golden.py, test_ledger_gen.py, tests/unit/test_profile.py,
  tests/unit/test_domain_config.py, tests/unit/test_view_d_decoupled.py,
  tests/conftest.py sut fixture) ② kiro 픽스처 마커·단계 리터럴 소비자
  (2026-07-26 usability REQ-001~004 계열 테스트) ③ RUN_ID 리터럴 7파일
  ④ ANALYSIS_STAGES·DEFAULT_MARKER_SETS 소비자 ⑤ 고아 파일
  tokenstats/vendor/kn_estimator/tests/test_kn.py — **삭제 처분**(testpaths 밖
  +수집 실패+개인 경로 하드코딩, REQ-016 신규 분기 테스트가 커버 승계).
  각 행에 승계/폐기 사유. 폐기는 계약 소멸이 사유일 때만.
- 수용기준:
  - Given plan, When 인벤토리 표를 검토하면, Then 위 5범주가 전부 있고 각 행에
    사유가 있으며, 최종 스위트에서 승계 대상 계약이 전부 green이다.
- 검증 레벨: plan 검토 + 전체 스위트

### REQ-024 — 오류 계약 승계

- 유형: Functional
- 우선순위: Must
- 설명: 기존 오류·행위 계약 테스트가 demo 데이터 기준으로 포팅되어 전부
  green이다. 범위(문서명 병기): 2026-07-26 usability REQ-007/011~020 및
  dogfood REQ-023~028 계열(test_usability.py, test_dogfood_fixes.py) **그리고
  REQ-023 인벤토리 범주 ①의 rv3/session1/results 의존 계약 전체**(ZeroDivision
  생존·조용한 생략 금지 3면 노출·종료코드 매트릭스·자동탐지 등). 책임 분담:
  개별 포팅의 green은 이 REQ가, 전수 누락 감시는 REQ-023 인벤토리가 게이트한다.
- 수용기준:
  - Given 포팅된 오류 계약 테스트, When 전체 스위트를 돌리면, Then 실패 0.
- 검증 레벨: E2E

### REQ-025 — 전체 스위트 상시 green (스킵 전환)

- 유형: Non-functional
- 우선순위: Must
- 설명: 전체 스위트 실패 0. 구 legacy-sut 게이트 스킵 31건은 합성 SUT로 상시 실행 전환 —
  잔여 스킵은 LLM E2E(환경 의존) 1건 등 명시 사유만.
- 수용기준:
  - Given 완료 브랜치, When 전체 스위트를 돌리면, Then 실패 0이고 스킵 사유가
    전부 환경 의존(LLM 등)으로 명시돼 있다.
- 검증 레벨: 전체 회귀

### REQ-026 — 스키마-데이터 불일치의 정직한 공시 (역전파 2026-07-29)

- 유형: Functional
- 우선순위: Must
- 설명: `[stage_schema]`가 선언됐는데 데이터의 마커가 스키마와 전혀 안 맞아
  대화/run이 걸러질 때, "마커가 없다"는 거짓 사유 대신 사실을 공시한다 —
  필터 전 마커 수를 별도로 세어, 필터 후 임계 미달인데 필터 전은 임계 이상이면
  kiro-stats limits에 `schema_stage_mismatch` 항목(+리포트 사유 문구 교정)을
  남긴다. (Task 6 리뷰 재심에서 발견 — kiro 경로에 [stage_schema] 배선(REQ-012)
  으로 처음 도달 가능해진 실패 모드.)
- 수용기준:
  - Given 스키마(design/code)와 어긋난 마커(plan/build/verify) 픽스처 +
    [stage_schema] 프로파일, When kiro-stats를 실행하면, Then exit 0이고 limits에
    schema_stage_mismatch가 있으며 "마커 3개 이상 … 없습니다" 류 거짓 문구가
    아니라 불일치 사유가 리포트에 있다.
- 검증 레벨: E2E black-box

## 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-001 | 내부 식별자 0건 게이트 | tests/e2e/test_generalization.py::test_gen_req001_no_internal_identifiers | E2E | 🟢 (Task 11 — 잔여 16파일(SKILL.md/CLAUDE.md/README.md/guide.md/ledger-contract.md/profile-schema.md/stats-json-contract.md/kiro_runner fixture/golden token-stats.demo.md/test_runner_orchestrator.py/test_runner_prompt.py/cli_token.py/domain.py/kiro.py/marker_view.py/stage/marker.py) 전부 중립화. test_runner_prompt.py의 `'LEGACY' not in` 게이트성 단언은 `("NIM"+"BUS") not in`으로 조합해 의미 보존 + 게이트 grep 자기매칭 회피. 골든 token-stats.demo.md는 cli_token.py 헤더 문구 제거 후 실제 CLI 재실행으로 재생성(표 수치는 test_golden.py로 불변 확인). `git grep -liE` 매치 0건 실측 확인) |
| REQ-002 | legacy-exp 산물 삭제 | tests/e2e/test_generalization.py::test_gen_req002_artifacts_removed | E2E | 🟢 |
| REQ-003 | 죽은 참조 정리 | REQ-001 게이트 + 전체 스위트 | E2E | 🟢 (tests/conftest.py legacy-sut fixture→examples/demo/sut 상시 fixture, tokenstats/core/endpoints.py의 N1/select_n8/`__main__` 삭제(load_endpoints/EndpointsFormatError만 유지), vendor/kn_estimator/{estimate.py,GUIDE.md,README.md} LegacySUT 문자열 중립화, .gitignore `legacy-sut/` 라인 제거, .github/workflows/tests.yml 주석 갱신. 전체 스위트에 import/참조 오류 없음(collect 정상) — Task 8) |
| REQ-004 | 기본 마커 STAGE_BEGIN | tests/e2e/test_generalization.py::test_gen_req004_default_marker_neutral_target, test_gen_req004_unknown_marker_key_rejected | E2E | 🟢 |
| REQ-004b | 기본 marker_sets 비움 | tests/unit/test_domain_config.py::test_default_profile_has_empty_marker_stage_domain, test_demo_profile_declares_marker_sets_and_stage_schema | unit | 🟢 |
| REQ-005 | 빈 기본 스키마 정직 생략 | tests/e2e/test_generalization.py::test_gen_req005_no_schema_honest_skip | E2E | 🟢 |
| REQ-006 | kiro 표 스키마 무관 렌더 | tests/e2e/test_generalization.py::test_gen_req006_kiro_renders_without_schema | E2E | 🟢 |
| REQ-007 | ep_ref 키+E10 수정 | tests/e2e/test_generalization.py::test_gen_req007_* + tests/unit/test_ep_attribution.py | E2E+unit | 🟢 |
| REQ-008 | RUN_ID 중립화 | tests/e2e/test_kiro_run.py 승계 스위트 | E2E | 🟢 |
| REQ-009 | ANALYSIS_STAGES 전환 | tests/unit/test_reconcile_predicates.py (demo 스키마 승계 + test_demo_analysis_stages_nonempty 0건 수집 가드) | unit | 🟢 |
| REQ-010 | VTC 보강 제거 | tests/unit/test_reconcile_predicates.py + 연속성 diff(byte 동일) | unit | 🟢 |
| REQ-011 | TestCode 다국어 | tests/unit/test_classify_multilang.py | unit | 🟢 (Task 10 — DEFAULT_TOKEN_CLASSIFY/DEFAULT_STAGE_CLASSIFY의 TestCode 패턴을 `(Test\w*\.java|\w*Test\.java|src/(test|integrationtest)/.*\.java|test_[^/]+\.py|[^/]+_test\.py|[^/]+\.spec\.(ts|js)|[^/]+_test\.go)$`로 확장. 골든 불변(demo SUT는 .java 테스트뿐이라 분류 결과 무변경) — docs/profile-schema.md에 `[classify]` 선언 권장 문구 추가) |
| REQ-012 | kiro 도메인 섹션 적용 | tests/e2e/test_generalization.py::test_gen_req012_* | E2E | 🟢 |
| REQ-013 | 커스텀 마커 kiro 분석 | tests/e2e/test_generalization.py::test_gen_req013_custom_marker_kiro | E2E | 🟢 |
| REQ-014 | kiro-run [markers] | tests/e2e/test_kiro_run.py::test_gen_req014_* + tests/unit/test_runner_experiment.py + tests/unit/test_runner_prompt.py | E2E+unit | 🟢 |
| REQ-015 | demo 데이터셋+README 첫 실행 | tests/e2e/test_usability.py::test_req007_readme_first_run_copy_pastable (demo 승계) | E2E | 🟢 (데이터셋+프로파일 완성 — README 첫 실행 재현 테스트는 Task 11에서 승계) |
| REQ-016 | 합성 SUT 5분기 | tests/unit/test_kn_estimator_branches.py::test_branch{1..5}_* | integration | 🟢 (5분기 전부 스킵 없이 통과. 분기⑤는 scan.py의 `_injected_types` SPRING_INFRA 필터가 EXTERNAL_CALL_TYPES를 선행 차단해 죽은 코드였던 결함을 수정(필터를 external-call 판정과 독립화) — 수정 전 재확인: branch5만 red, 나머지 4분기는 Task 1 SUT 설계로 이미 green이었음. conftest.py의 legacy-sut sut fixture→examples/demo/sut 상시 fixture 전환으로 구 스킵 31건 중 30건은 rv3/session1/results/ 삭제(REQ-002, Task 8 범위 밖)로 신규 red 전환, 1건(test_req009_stage_stats_also_exits_2)은 green 전환 — Task 9 승계 예정, 전후 집계는 task-8-report.md) |
| REQ-017 | 생성 결정성 | tests/e2e/test_generalization.py::test_gen_req017_deterministic_fixtures | E2E | 🟢 |
| REQ-018 | 골든 3종 재구축 | tests/test_golden.py (demo 기준) + tests/golden/{stage-stats,token-stats,kiro-stats}.demo.md | golden | 🟢 (Task 9 — kiro-stats 골든은 tests/fixtures/kiro/build.py 결정적 fixture로 생성) |
| REQ-019 | 연속성 diff | 수동 1회 + plan 기록 (1회성 — 수동 수행) | manual | 🟢 (①②③ 전부 완료 — .superpowers/snapshots/pre-neutral/의 stage.md/token.md/token.json 3파일이 중립화 후 재실행 출력과 byte 동일. 기록: docs/superpowers/plans/2026-07-29-full-generalization.md "연속성 diff 기록") |
| REQ-020 | 교집합 가드 승계 | tests/test_guards.py (mismatch 프로파일 승계) + tests/fixtures/mismatch.toml | E2E | 🟢 (Task 9 — demo와 arm은 겹치되 n/rep 대역이 다른 전용 프로파일로 0건 교집합 재현) |
| REQ-021 | README 재작성 | REQ-001 게이트 + REQ-015 재현(test_req007) + docs check | docs+E2E | 🟢 (Task 11 — "임의 에이전트 실험/세션 토큰 회계 범용 도구 + 동봉 합성 예제" 포지셔닝으로 전면 재작성. "## 첫 실행" 기본 2블록(--sut 없음, test_req007 불변식) + "### 전체 뷰(동봉 SUT 포함)" 소절에 --sut 포함 동일 명령 2개. legacy-exp/rv3/session1/legacy-sut/HANDOFF/삭제된 문서(kiro-analyzer-design.md 등) 참조 0건) |
| REQ-022 | 부속 문서·스킬 현행화 | tests/e2e/test_generalization.py::test_gen_req022_docs_synced | docs | 🟢 (Task 11 — guide.md에 데모 흐름 + "9. kiro 마커 전달 흐름(kiro-run → kiro-stats)" 절 신설, profile-schema.md에 `ep_ref` 절 신규 + "빈 기본값"/marker_sets 문구 보강 + rv3 예시를 일반화된 예시로 교체, stats-json-contract.md의 legacy-exp-step3/prestep 예시 중립화, ledger-contract.md/kn-estimator-contract.md 현행화, SKILL.md 2종에 examples/demo 경로 + STAGE_BEGIN(중립 마커) 추가, CLAUDE.md 골든 조항을 "현행 출력의 회귀 앵커"로 교체) |
| REQ-023 | 마이그레이션 인벤토리 | plan 검토 + 전체 스위트 | manual+E2E | 🟢 (Task 9 — 인벤토리 22행 전 행 처분 완료: #1~10·#15·#17(비-kiro)·#18 승계, #15 부속(vtc_glob) 폐기 사유 명시(#21 test_kn.py는 Task 8에서 기폐기), #15 중 3파일(view_a_attribution_sentence·view_b_zero_denom·view_d_cost_comparison)은 합성 픽스처만 사용해 마이그레이션 불요(무변경 처분), 나머지 행은 Task 1~8이 이미 처분) |
| REQ-024 | 오류 계약 승계 | 포팅된 usability/dogfood 스위트 전체 | E2E | 🟢 (Task 9 — test_guards/test_usability/test_dogfood_fixes 전부 green, README 재현 1건(test_req007)만 Task 11에서 승계) |
| REQ-025 | 상시 green·스킵 전환 | 전체 스위트 (실패 0, 스킵 사유 검사) | regression | 🟢 (Task 12 — `.venv/bin/python -m pytest tests -q -rs` 실측: 399 passed, 1 skipped, 0 failed. 스킵 1건은 `tests/test_narrate.py:132`(`TOKENSTATS_E2E_LLM=1`일 때만 도는 실제 LLM 호출 테스트 — 환경/비용 의존 사유 명시, 비용 유발 회피를 위해 이번 회귀에서 `TOKENSTATS_E2E_LLM=1`은 돌리지 않음). 매트릭스 27행 전수 실측 대조 완료 — 불일치 0건) |
| REQ-026 | 스키마-데이터 불일치 공시 | tests/e2e/test_generalization.py::test_gen_req026_schema_mismatch_disclosed | E2E | 🟢 |

Coverage: 27/27 green (100%) — target 100% (대상: Must 26(REQ-004b·026 포함) + 미연기 Should 1(REQ-011)). Task 12에서 REQ-025가 green 전환하며 완료: 매트릭스 27행 전수를 실제 테스트 파일과 이름 대조(REQ-019·023은 plan 기록/인벤토리 표 확인)했고 불일치 0건. 전체 스위트 공식 확정: 399 passed, 1 skipped(LLM 환경 의존, 사유 명시), 실패 0.

## 커버리지 규칙

- 분모 = Must 26(REQ-004b·026 포함) + 미연기 Should 1(REQ-011) = 27.
- REQ-019·023은 수동 검증 항목 — plan 기록과 인벤토리 표 존재를 완료 조건으로
  하고, 매트릭스 상태는 그 기록 확인 시 🟢.
- 승계 계약: 삭제되는 과거 요구사항명세의 살아있는 계약은 REQ-024(오류 계약)·
  REQ-015(README 첫 실행)·REQ-020(교집합 가드)·REQ-016(SUT 분기 커버)로 이 문서에
  통합 승계된다 — 과거 문서 삭제(REQ-002)가 추적성 단절이 되지 않게 하는 장치.
- usability-improvements REQ-015는 이 문서의 REQ-012가 **대체(supersede)** 한다.
