# token-stats 완전 범용화 설계 (2026-07-29)

## 배경

token-stats는 2026-07-17 범용화 ①·②로 코어 CLI 2종(token-stats/stage-stats)의 도메인
상수를 프로파일 TOML로 덮어쓸 수 있게 됐지만, 세 가지가 남아 있다:

1. **기본값·데이터가 legacy-exp다.** `domain.py` 기본 마커는 `LEGACY_STAGE_BEGIN`, 기본
   단계 체계는 legacy-exp 실험의 prestep/step0~5이고, 저장소에는 실측 legacy-exp 실험
   데이터(`results/` 616파일 — 사내 SUT 경로 등 내부 정보 포함)와 그것을 정답지로
   삼는 골든 2종이 동봉돼 있다.
2. **kiro 계열은 범용화 밖이다.** `kiro-stats --profile`은 `[paths]`만 해석하고
   `kiro/report.py`가 `DEFAULT_STAGE_SCHEMA`를 직접 참조하며, `kiro-run`의
   `prompt_builder`는 LEGACY 마커 프로토콜을 하드코딩한다.
3. **문서가 legacy-exp 레퍼런스로 읽힌다.** README가 rv3/세션1 기준이고, 문서 16파일에
   legacy-exp 참조 53건.

사용자 결정(2026-07-29): **완전 범용 도구**로 만든다 — 코드·문서에서 legacy-exp 흔적
0건, 실측 데이터는 삭제하고 합성 픽스처로 대체(어제 public 노출 건의 보안 관점
포함), kiro 계열도 범용화. 접근안 A("선언 우선, 빈 기본") 승인.

## 목표와 수용 기준

- 저장소 작업본에서 내부 식별자 그렙 **0건**: 대상 토큰은 `legacy-exp`,
  `legacy-sut`(대소문자 무시), `legacy-repo` — 보안 동기(내부 정보 노출)와
  일관되게 legacy-exp 한 단어로 좁히지 않는다. **제외 경계(명시)**: git 히스토리,
  그리고 이번 미션의 3개 문서(이 설계·요구사항명세·플랜 — 미션 서술상 언급
  불가피)와 그 그렙 게이트 테스트 자신. **과거 미션의 docs/superpowers 문서들은
  예외가 아니라 작업본에서 삭제한다**(사용자 결정 2026-07-29 — git 히스토리가
  기록을 보존). 삭제되는 과거 요구사항명세 중 여전히 유효한 계약(오류 계약
  REQ-023~028 등)은 이번 미션 요구사항명세의 "승계 계약" 절로 통합해 추적을
  잇는다.
- 전체 테스트 스위트 green + **합성 데이터 기준으로 재구축된 골든** 안전그물.
- README 첫 실행이 클론 직후 복붙으로 재현(기존 REQ-007 계약 유지 — 새 예제 데이터
  기준).
- kiro-stats가 프로파일 도메인 섹션([markers]/[stage_schema]/[classify])을 적용.
- 문서↔코드 일치 docs-check 테스트로 잠금.

## 설계

### 1. 삭제 (존재 이유 소멸 산물)

- `results/` 전체(실측 실험 데이터·리포트·인벤토리).
- 내장 프로파일 `tokenstats/profiles/rv3.toml`·`session1.toml`.
- 기존 골든 `tests/golden/stage-stats.rv3.md`·`token-stats.session1.md`.
- `HANDOFF.md`(legacy-exp 분리 미션 기록), `docs/reports/`의 legacy-exp 해설,
  `proof/`의 LEGACY 참조 스파이크 파일. **HANDOFF 삭제 시 죽는 교차참조도 함께
  정리한다**: `tests/conftest.py` sut fixture의 "HANDOFF §2 참조" 스킵 메시지
  (fixture 자체가 합성 SUT로 교체되며 소멸), `domain.py:9`의 "HANDOFF §4" 주석.
- **과거 미션 문서 삭제**: `docs/superpowers/{specs,plans,requirements}/`의
  2026-07-16~07-26 문서 전부(이번 미션 3개 문서만 잔존). 살아있는 REQ 매트릭스는
  이번 요구사항명세의 "승계 계약" 절로 통합.
- **고아 vendor 테스트 삭제**: `tokenstats/vendor/kn_estimator/tests/test_kn.py`
  — testpaths 밖·수집 실패 상태·개인 경로(legacy-repo) 하드코딩. REQ-016 신규
  분기 테스트가 커버를 승계한다.
- **legacy-sut 잔재 제거**: `tokenstats/core/endpoints.py`의 LegacySUT 인벤토리
  생성 유틸(레거시 실험 전용 — `load_endpoints`만 남기고 삭제),
  `tokenstats/vendor/kn_estimator/estimate.py`의 "단일 프로젝트(LegacySUT) 실측
  기반" 렌더 문자열 중립화, `vendor/kn_estimator/GUIDE.md` 정리,
  `tests/conftest.py`의 legacy-sut sut fixture(합성 SUT로 대체 — 관련 게이트 스킵 31건이
  상시 실행으로 전환되는 커버리지 순증(총 스킵 32건 중 1건은 LLM 환경 스킵으로 잔존)).
- 이 산물들을 참조하던 테스트(rv3/session1 의존 E2E·가드·골든 테스트)는 합성
  데이터셋 기준으로 **대체**한다(무단 삭제로 커버리지를 줄이지 않는다 — 각 테스트가
  지키던 계약을 새 데이터로 승계).
- 과거 기록은 git 히스토리에 남는다. **저장소가 private임을 전제**로 하며, 히스토리
  소거(filter-repo)는 이번 범위 밖 — README 등 어디에도 과거 데이터셋을 참조하는
  링크를 남기지 않는다.

### 2. 코어 중립화 ("선언 우선, 빈 기본")

- `domain.py`:
  - 기본 마커 이름 `STAGE_BEGIN`. 기본 정규식의 target 문법도 개방한다 —
    현행은 HTTP 메서드 접두 문자열|GLOBAL만 매칭(REST 결합)하므로 임의 비-개행
    토큰열|GLOBAL로 중립화(HTTP 형태도 자연 매칭 — 하위호환). [markers] 섹션은
    모르는 키를 거부한다(오타의 조용한 폴백 방지).
  - **기본 단계 체계 = 빈 스키마**. `[stage_schema]` 선언이 없으면 **스키마 의존**
    단계 귀속 뷰(stage-stats의 A′/대사, token-stats 뷰 A의 단계 표)는 "단계 체계
    미선언 — 프로파일 [stage_schema] 필요" 사유와 함께 생략(exit 0, 조용한 생략
    금지 3면 노출: 리포트·stderr·stats.json). **예외: kiro-stats 단계 표는 마커
    실측 기반이라 스키마 없이도 렌더된다** — 스키마는 행 정렬에만 쓰이며, 빈
    스키마면 등장순 정렬로 동작(기존 "체계 밖 단계는 등장순" 규칙의 자연 확장).
  - `legacy-exp-*` alias·`prestep/step0~5` 기본 정의·legacy-exp 산출물 경로 패턴
    (`artifacts/*`) 제거. **`DEFAULT_MARKER_SETS`(뷰 A 마커셋 — 규칙 id가
    legacy-exp-*, `.legacy-exp/specs/` 경로 매칭)도 빈 기본으로 전환**하고 demo
    프로파일이 [marker_sets]를 선언한다(소비 테스트 승계는 인벤토리 포함). 범용 분류 패턴(테스트코드/SQL/문서 등 언어 중립 패턴)과
    가격표 기본(Claude 모델 단가 — 실험 무관 일반 상수)은 유지.
  - 서브에이전트 EP 참조 규약 일반화: `_ep_attribution._DESC_RE`를
    `[markers] ep_ref` 프로파일 키로 노출. 기본값 `E(\d+)\b` — **주의: 현행은
    `E(\d)\b`(한 자리)라 E10+ 를 매칭하지 못하는 잠복 결함이며, `\d+` 전환은
    의도적 수정이다**(리스크 절에 행위 변경으로 기록, E2E G-7에 E10 회귀 케이스).
    프로파일 검증은 컴파일된 패턴의 캡처그룹이 **정확히 1개**(`re.compile(...).groups == 1`)
    가 아니면 `DomainConfigError`. 배관: `per_endpoint_costs(..., ep_ref=None)`
    시그니처 확장(None이면 기본 패턴 — 기존 호출부·테스트 무파괴), `cli_token.py`가
    `profile`에서 전달.
  - **`LEGACY_RUN_ID` 식별자 중립화**: 마커와 별개로 `prompt_builder.py`(프롬프트
    리터럴)·`cli_kiro_run.py`(dry-run invoker)·러너 linker가 공유하는 run 식별
    프로토콜 문자열이다. 중립 리터럴 `RUN_ID`로 일괄 개명(설정화는 YAGNI — 러너
    내부 프로토콜). 참조 테스트 7파일(test_runner_linker/orchestrator, test_kiro,
    kiro·kiro_runner 픽스처, test_kiro_run)의 승계를 마이그레이션 인벤토리에 포함.
  - **reconcile의 legacy-exp 전용 로직 처리**: ① `reconcile.py`의 모듈 상수
    `ANALYSIS_STAGES = set(DEFAULT_STAGE_SCHEMA.analysis_stages)`는 빈 기본
    스키마에서 빈 집합이 되어 `test_reconcile_predicates.py`의 parametrize가
    **0건 수집(조용한 소멸)** 된다 — 상수를 프로파일 경유(함수 인자)로 바꾸고
    테스트는 demo 스키마의 선언된 analysis 단계로 승계한다. ② step2b VTC 보강
    파싱(`void VTC_` 카운트 — legacy-exp 변조 테스트 도메인 전용)은 **제거**한다
    (일반 대사 로직만 유지 — 골든이 demo 기준으로 재구축되므로 안전).
  - **분류 기본값의 언어 편향 완화**: 기본 TestCode 패턴은 현재 `.java` 전용이다 —
    다국어 일반 관례(`Test*.java`/`*Test.java`/`test_*.py`/`*_test.py`/`*.spec.ts`/
    `*_test.go` 등)로 확장하고, profile-schema.md에 "완전한 분류는 [classify]
    선언 권장"을 명시(범용 주장과 기본값의 정합).
- 코드·독스트링·주석·테스트의 legacy-exp 언급 전부 제거/중립화. 원리 설명에 필요한
  역사적 맥락("legacy 도구와 byte-identical" 류)은 legacy-exp 명칭 없이 일반화해
  다시 쓴다.
- CLI `--help`·리포트 헤더 문구의 legacy-exp 언급 제거. token-stats 리포트 헤더의
  `tools/token_stats.py` 문구는 **골든이 재구축되므로 함께 제거**한다(legacy
  byte-parity 계약은 데이터 삭제와 함께 종료 — CLAUDE.md의 해당 노트도 삭제).

### 3. kiro 계열 범용화

- `kiro-stats`: `--profile`의 도메인 섹션 적용 확장 — `[markers]`(마커 정규식·이름),
  `[stage_schema]`(단계 체계·행 순서), `[classify]`(산출물 분류). **이는
  usability-improvements REQ-015("--profile은 [paths] 해석 용도만")의 명시적
  대체(supersede)다** — 요구사항명세에 대체 근거를 기록하고 해당 주석·테스트를
  갱신한다. 배관 범위(구체 시그니처): `marker_view.build(convs, billing, ep_keys,
  profile=None)` 및 `report.build(stats, profile=None)`에 profile 파라미터를
  관통시킨다(`parse_sequence`는 이미 profile 파라미터 지원 — 상위 두 곳만 변경).
  `[pricing]`은 kiro의 과금모드 자동 판정(bedrock 단가)이 별도 체계이므로 이번
  범위 밖 — 그 사실을 profile-schema.md에 명시.
- `kiro-run`: `experiment.toml`에 옵셔널 `[markers]` 블록 추가 — `name`(기본
  `STAGE_BEGIN`)과 `stages`(프롬프트에 주입할 단계 id 목록). `Experiment`
  데이터클래스와 `load_experiment()`가 이 블록을 파싱·검증하고(모르는 키 거부),
  `prompt_builder`의 하드코딩 `_STAGES` 상수를 이 선언으로 대체한다. 러너가 만든
  실험을 kiro-stats로 분석할 때 같은 마커·단계를 프로파일로 넘기는 흐름을 guide에
  문서화.
- kiro 픽스처 생성기(tests/fixtures/kiro/build.py)를 중립 마커·데모 단계 체계로
  전환.
- **스키마-데이터 불일치 공시(역전파)**: [stage_schema] 배선으로 처음 도달
  가능해진 조용한 드롭(스키마 밖 마커 필터 → 거짓 '마커 없음' 사유)을
  `schema_stage_mismatch` limits 공시로 교정한다(requirements REQ-026).

### 4. 합성 예제 데이터셋 + 골든 재구축

- `examples/demo/` 신설: Claude Code 세션 JSONL **형식**의 합성 트랜스크립트로 구성한
  run 3개(단일 arm 2 rep + 서브에이전트 arm 1 rep), `endpoints.json`(합성 3 EP,
  file/handler 포함한 가짜 Java 경로), 합성 `sut/`, `run_ledger.jsonl`,
  demo 프로파일(**`tokenstats/profiles/demo.toml`에 배치 — 이름 조회 `--profile demo` 지원,
  builtin_names() 비지 않음**; 데모 단계 체계 3단계: plan/build/verify + analysis
  선언, 마커 STAGE_BEGIN, 산출물 그룹, [marker_sets] 선언).
- **합성 SUT의 커버 계약**: 뷰 C/kn_estimator의 5개 분기를 각각 ≥1회 밟도록
  구성한다 — ① 인터페이스→`*Impl` 해석 폴백 ② MyBatis XML 네임스페이스 조인
  ③ depth-2 주입 타입 순회(0.5 감쇠) ④ 미해석 의존→프로젝트 중앙값 보정
  ⑤ RestTemplate/WebClient external_call 플래그. 각 분기당 단언 ≥1개 —
  legacy-sut 게이트 스킵 31건 삭제가 조용한 커버리지 손실이 아니라 상시 실행
  순증이 되도록(현재 그 테스트들은 사설 클론 없는 환경에서 전부 skip).
- **교집합 가드 승계용 불일치 픽스처**: `check_selection`의 run_id 교집합 0건
  진단(구 test_guards의 "rv3 데이터 + session1 프로파일" 계약)을 승계하기 위해,
  demo 데이터와 의도적으로 어긋나는 최소 테스트 전용 프로파일(mismatch)을
  픽스처에 포함한다.
- 픽스처는 커밋된 정적 파일 + 그것을 생성한 스크립트(`examples/demo/generate.py`)를
  함께 커밋 — 재생성 가능성과 검토 가능성을 모두 확보. **결정성의 구체 수단**:
  시드 고정 PRNG로 UUID를 생성(`uuid.UUID(int=rng.getrandbits(128))` — 
  `uuid.uuid4()`는 `os.urandom` 기반이라 시드 불가)하고 타임스탬프는 상수 기점
  증분. `tests/fixtures/kiro/build.py`의 `uuid.uuid4()` 사용도 같은 방식으로
  전환한다(G-8 결정성의 선행 작업).
- **골든 재구축**: `tests/golden/`에 demo 데이터 기준 stage-stats/token-stats 리포트
  골든 + (신규) kiro-stats 골든을 커밋. 골든의 역할 재정의: "legacy와의 행위 보존"
  앵커에서 "현행 출력의 회귀 앵커"로. **이는 CLAUDE.md의 "골든을 재생성하지
  않는다" 조항을 의도적으로 폐기·대체하는 결정이다** — CLAUDE.md 해당 절을 새
  역할 정의로 교체한다.
- README 첫 실행 = demo 데이터 복붙 명령
  (`tests/e2e/test_usability.py::test_req007_readme_first_run_copy_pastable` 계약
  승계 — REQ-ID 인용은 항상 출처 문서/테스트명 병기).

### 5. 문서 전면 현행화

- README 재작성: "임의 에이전트 실험/세션의 토큰 회계 범용 도구 + 동봉 합성 예제"
  포지셔닝. 첫 실행(demo), 프로파일로 자기 데이터셋 선언하는 절차, kiro 절 유지.
- `docs/guide.md`·`docs/profile-schema.md`(빈 기본 스키마·ep_ref·kiro 적용 범위)·
  `docs/stats-json-contract.md`·`docs/kn-estimator-contract.md`·`docs/ledger-contract.md`
  현행화. 스킬 2종(token-stats/kiro-stats SKILL.md)의 legacy-exp 언급 제거.
- `CLAUDE.md` 갱신: 골든 재정의, "기본값=legacy-exp 상수" 노트 삭제, 데이터셋 언급 교체.
- docs-check 테스트: `grep -ri legacy-exp` 0건 단언 테스트 + 주요 문서-동작 일치 단언.

### 6. 비목표

- git 히스토리 소거(filter-repo) — 별도 결정 사항.
- kiro-stats `[pricing]` 적용(과금모드 자동 판정과의 통합 설계 필요 — 후속).
- 새 기능 추가 없음 — 이 작업은 중립화·대체·문서화다.

## E2E / 수용 테스트 명세

기존 스위트의 rv3/session1 의존 테스트는 demo 데이터로 승계 재작성한다. 신규 계약:

| ID | 시나리오 | 기대 |
|---|---|---|
| G-1 | 작업본 `grep -riE 'legacy-exp\|legacy-sut\|legacy-repo'` (제외: 이번 미션 문서 3개·게이트 테스트 자신) | 0건 |
| G-2 | demo 데이터 + demo 프로파일로 stage-stats/token-stats/kiro-stats | exit 0, 골든과 일치 |
| G-3 | 프로파일 없이(또는 [stage_schema] 없는 프로파일로) 실행 | 단계 뷰 "단계 체계 미선언" 사유와 함께 생략, exit 0 |
| G-4 | README 첫 실행 복붙(기존 REQ-007 승계) | exit 0 |
| G-5 | 커스텀 [markers]/[stage_schema] 프로파일로 kiro-stats(커스텀 마커 픽스처) | 커스텀 단계가 리포트에 렌더 |
| G-6 | kiro-run experiment.toml 커스텀 마커 → dry-run 프롬프트에 반영 | 마커 문자열 주입 확인 |
| G-7 | `[markers] ep_ref` 커스텀 패턴으로 EP 귀속 + 기본 패턴의 E10+ 매칭(의도적 수정 회귀) | 커스텀 패턴·E10 둘 다 귀속 확인 |
| G-8 | examples/demo/generate.py 재실행 | 커밋된 픽스처와 byte 동일(결정성) |
| G-9 | 기존 오류·행위 계약 전체(2026-07-26 usability REQ-007/011~020 + dogfood REQ-023~028 + rv3/session1 의존 계약 — requirements REQ-023/024 참조) | demo 기준으로 승계 green |

## 리스크와 완화

- **골든 앵커 상실 — 연속성 확인의 실행 순서(명시)**: ① 먼저 `examples/demo/`를
  만들고 demo.toml(마커·스키마 **명시 선언**)로 **중립화 이전 현행 코드**에서
  출력 스냅샷을 뜬다(범용화 ①·②가 이미 코어에 있으므로 가능). ② 그다음 §2
  중립화를 적용하고 같은 명령을 재실행해 스냅샷과 diff — 프로파일이 모든 도메인
  값을 선언하므로 **byte 동일**이 기대값이다(다르면 중립화가 행위를 바꾼 것 —
  회귀). ③ 그 diff 결과를 plan에 기록한 뒤 골든으로 승격한다. 유일한 의도적
  행위 변경은 ep_ref `\d`→`\d+`(E10+ 수정)이며 demo는 EP 3개라 영향 없다.
- **테스트 대체 누락**: 마이그레이션 인벤토리를 plan에 표로 만들되, 범위는
  rv3/session1 참조 테스트만이 아니라 **① `tests/fixtures/kiro/build.py`의 마커·
  단계 리터럴 소비자(test_usability.py REQ-001~004 계열 — rv3/session1 무관이지만
  픽스처 전환으로 깨짐) ② `LEGACY_RUN_ID` 리터럴 참조 테스트 7파일 ③
  `ANALYSIS_STAGES` 소비 테스트**를 포함한 전수 목록으로 한다. 각 행에 승계/폐기
  사유 명시(조용한 커버리지 축소 금지).
- **빈 기본 스키마의 파급**: 단계 뷰 생략 경로가 늘어난다 — G-3이 3면 노출(리포트·
  stderr·JSON)을 잠근다.
