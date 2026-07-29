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

- 저장소 작업본에서 `grep -ri legacy-exp` **0건** (git 히스토리는 범위 밖 — 히스토리
  소거는 별도 결정).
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
  `proof/`의 LEGACY 참조 스파이크 파일.
- 이 산물들을 참조하던 테스트(rv3/session1 의존 E2E·가드·골든 테스트)는 합성
  데이터셋 기준으로 **대체**한다(무단 삭제로 커버리지를 줄이지 않는다 — 각 테스트가
  지키던 계약을 새 데이터로 승계).
- 과거 기록은 git 히스토리에 남는다. **저장소가 private임을 전제**로 하며, 히스토리
  소거(filter-repo)는 이번 범위 밖 — README 등 어디에도 과거 데이터셋을 참조하는
  링크를 남기지 않는다.

### 2. 코어 중립화 ("선언 우선, 빈 기본")

- `domain.py`:
  - 기본 마커 이름 `STAGE_BEGIN`, 기본 마커 정규식도 그에 맞춰 중립화(형식은 기존과
    동일: `STAGE_BEGIN <stage> <target|GLOBAL>`).
  - **기본 단계 체계 = 빈 스키마**. `[stage_schema]` 선언이 없으면 **스키마 의존**
    단계 귀속 뷰(stage-stats의 A′/대사, token-stats 뷰 A의 단계 표)는 "단계 체계
    미선언 — 프로파일 [stage_schema] 필요" 사유와 함께 생략(exit 0, 조용한 생략
    금지 3면 노출: 리포트·stderr·stats.json). **예외: kiro-stats 단계 표는 마커
    실측 기반이라 스키마 없이도 렌더된다** — 스키마는 행 정렬에만 쓰이며, 빈
    스키마면 등장순 정렬로 동작(기존 "체계 밖 단계는 등장순" 규칙의 자연 확장).
  - `legacy-exp-*` alias·`prestep/step0~5` 기본 정의·legacy-exp 산출물 경로 패턴
    (`artifacts/*`) 제거. 범용 분류 패턴(테스트코드/SQL/문서 등 언어 중립 패턴)과
    가격표 기본(Claude 모델 단가 — 실험 무관 일반 상수)은 유지.
  - 서브에이전트 EP 참조 규약 일반화: `_ep_attribution._DESC_RE`(`E(\d)\b`)를
    `[markers] ep_ref = "E(\\d+)\\b"` 프로파일 키로 노출(기본값은 현행과 동일
    형식 — 규약 자체는 중립적이므로 기본 유지, 캡처그룹 1개 검증).
- 코드·독스트링·주석·테스트의 legacy-exp 언급 전부 제거/중립화. 원리 설명에 필요한
  역사적 맥락("legacy 도구와 byte-identical" 류)은 legacy-exp 명칭 없이 일반화해
  다시 쓴다.
- CLI `--help`·리포트 헤더 문구의 legacy-exp 언급 제거. token-stats 리포트 헤더의
  `tools/token_stats.py` 문구는 **골든이 재구축되므로 함께 제거**한다(legacy
  byte-parity 계약은 데이터 삭제와 함께 종료 — CLAUDE.md의 해당 노트도 삭제).

### 3. kiro 계열 범용화

- `kiro-stats`: `--profile`의 도메인 섹션 적용 확장 — `[markers]`(마커 정규식·이름),
  `[stage_schema]`(단계 체계·행 순서), `[classify]`(산출물 분류). `kiro/report.py`의
  `DEFAULT_STAGE_SCHEMA` 직접 참조를 프로파일 경유로 교체. `[pricing]`은 kiro의
  과금모드 자동 판정(bedrock 단가)이 별도 체계이므로 이번 범위 밖 — 그 사실을
  profile-schema.md에 명시.
- `kiro-run`: `experiment.toml`에 `[markers] name = "STAGE_BEGIN"`(옵셔널, 기본
  STAGE_BEGIN) 추가 — `prompt_builder`가 이를 사용. 러너가 만든 실험을 kiro-stats로
  분석할 때 같은 마커를 프로파일로 넘기는 흐름을 guide에 문서화.
- kiro 픽스처 생성기(tests/fixtures/kiro/build.py)를 중립 마커·데모 단계 체계로
  전환.

### 4. 합성 예제 데이터셋 + 골든 재구축

- `examples/demo/` 신설: Claude Code 세션 JSONL **형식**의 합성 트랜스크립트로 구성한
  run 3개(단일 arm 2 rep + 서브에이전트 arm 1 rep), `endpoints.json`(합성 3 EP,
  file/handler 포함한 가짜 Java 경로), 합성 `sut/`(뷰 C가 실제로 돌아가는 초소형
  가짜 Java 소스 — SUT 옵션 경로까지 예제로 커버), `run_ledger.jsonl`,
  `demo.toml` 프로파일(데모 단계 체계 3단계: plan/build/verify, 마커 STAGE_BEGIN,
  산출물 그룹 선언).
- 픽스처는 커밋된 정적 파일 + 그것을 생성한 스크립트(`examples/demo/generate.py`)를
  함께 커밋 — 재생성 가능성과 검토 가능성을 모두 확보. 생성은 결정적(난수 시드
  고정, 타임스탬프 고정).
- **골든 재구축**: `tests/golden/`에 demo 데이터 기준 stage-stats/token-stats 리포트
  골든 + (신규) kiro-stats 골든을 커밋. 골든의 역할 재정의: "legacy와의 행위 보존"
  앵커에서 "현행 출력의 회귀 앵커"로 — CLAUDE.md에 반영.
- README 첫 실행 = demo 데이터 복붙 명령(REQ-007 테스트 승계).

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
| G-1 | 저장소 작업본 `grep -ri legacy-exp`(테스트 자신 제외 규칙 포함) | 0건 |
| G-2 | demo 데이터 + demo 프로파일로 stage-stats/token-stats/kiro-stats | exit 0, 골든과 일치 |
| G-3 | 프로파일 없이(또는 [stage_schema] 없는 프로파일로) 실행 | 단계 뷰 "단계 체계 미선언" 사유와 함께 생략, exit 0 |
| G-4 | README 첫 실행 복붙(기존 REQ-007 승계) | exit 0 |
| G-5 | 커스텀 [markers]/[stage_schema] 프로파일로 kiro-stats(커스텀 마커 픽스처) | 커스텀 단계가 리포트에 렌더 |
| G-6 | kiro-run experiment.toml 커스텀 마커 → dry-run 프롬프트에 반영 | 마커 문자열 주입 확인 |
| G-7 | `[markers] ep_ref` 커스텀 패턴으로 EP 귀속 | 커스텀 패턴 매칭 확인 |
| G-8 | examples/demo/generate.py 재실행 | 커밋된 픽스처와 byte 동일(결정성) |
| G-9 | 기존 오류 계약 전체(REQ-011~028 테스트) | demo 기준으로 승계 green |

## 리스크와 완화

- **골든 앵커 상실**: 새 골든은 자기참조적(현행 구현의 출력)이다 — 재구축 직전
  마지막 커밋에서 demo 데이터로 낸 출력과 재구축 후 출력을 1회 수동 대조해 이전
  행위와의 연속성을 확인하고 그 결과를 plan에 기록한다(단계 체계·마커가 바뀌므로
  라벨 차이는 예상, 수치 산식 동일성 확인이 목적).
- **테스트 대체 누락**: rv3/session1 참조 테스트 전수 목록을 plan에 표로 만들고
  각각 승계/폐기 사유를 명시한다(조용한 커버리지 축소 금지).
- **빈 기본 스키마의 파급**: 단계 뷰 생략 경로가 늘어난다 — G-3이 3면 노출(리포트·
  stderr·JSON)을 잠근다.
