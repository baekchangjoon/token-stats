# kirocrew 통합 요구사항명세 — 사용량 로그 어댑터 + ACP 라벨링 러너

> 출처(design spec): docs/superpowers/specs/2026-08-05-kirocrew-integration-design.md
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐
> (대상 매트릭스 전부 green). 신규 기능 — 기존 계약은 기존 스위트가 잠근다
> (REQ-007·011이 "부재 시 byte 동일·골든 불변"을 명시 잠금).
>
> **REQ-ID 네임스페이스**: 이 문서의 REQ-NNN은 **kirocrew 미션 네임스페이스**다.
> 코드·테스트 인용 시 `kirocrew REQ-NNN`(주석·docstring) /
> **`test_kc_reqNNN_*`**(테스트명) 접두 관례(기존 `test_gen_*`/`test_seg_*` 선례).

## 요구사항 목록

### REQ-001 — 샤드 파싱 계약 (`crew_ledger.load_records`)
- 유형: Functional
- 우선순위: Must
- 설명: `load_records(dir) -> (records, n_skipped_lines, n_skipped_shards)`.
  `YYYY-MM-DD.jsonl` 파일만 대상(비날짜 `.jsonl` 무시·무카운트). records =
  `_type == "tokens"`인 dict만; `n_skipped_lines` = 파싱 불가 줄(JSONDecodeError·
  비-dict)만(유효한 비-tokens 레코드는 무카운트 정상 무시); `n_skipped_shards` =
  파일 단위 실패(open/디코드 불가). load_records는 **무가공 파싱 계층** — 수치
  coerce(int/float 시도, bool→0, 변환 실패→0 — kirocrew 자체 계약과 동일한
  0-강등)는 **집계 계층(crew_view, REQ-010에서 검증)**이 수행한다(플랜 리뷰
  판정으로 책임 확정). 존재하지 않는 디렉터리 입력은 `([], 0, 0)` 방어 반환.
- 수용기준:
  - Given 정상 레코드·비-tokens 레코드·깨진 줄·비날짜 파일·열리지 않는 샤드가
    섞인 픽스처, When load_records, Then records에 tokens만, 카운터가 각각
    깨진 줄 수/실패 샤드 수와 일치하고 비-tokens 레코드는 어느 카운터에도 없다.
    (열리지 않는 샤드 유도 기법: **깨진 심링크**를 샤드 파일명으로 사용 —
    root/컨테이너 환경에서도 open 실패가 보장된다. chmod 0o000는 root에서 무력.)
  - Given 같은 혼입 픽스처를 명시 경로로, When **kiro-stats 서브프로세스 실행**
    (E2E), Then exit 0 + 두 카운터가 리포트·stats.json까지 전파된다.
- 검증 레벨: integration + E2E (K-6)

### REQ-002 — 기본 위치 해석
- 유형: Functional
- 우선순위: Must
- 설명: `default_usage_dir()` = `$KIROCREW_HOME`(설정 시) 없으면 `~/.kiro/crew`,
  그 아래 `usage/tokens`.
- 수용기준:
  - Given `KIROCREW_HOME` env 설정, When 호출, Then `<env>/usage/tokens`.
  - Given env 미설정(REQ-011의 autouse 격리를 `monkeypatch.delenv("KIROCREW_HOME",
    raising=False)`로 개별 오버라이드), When 호출, Then
    `~/.kiro/crew/usage/tokens`.
- 검증 레벨: integration

### REQ-003 — 명시 경로 + 유효 레코드 렌더
- 유형: Functional
- 우선순위: Must
- 설명: `--kirocrew-usage <dir>`(또는 [paths]) 명시 + 유효 레코드 ≥1이면
  kiro-stats 리포트에 "kirocrew 사용량 로그 (measured)" 절 렌더, exit 0.
  **절 제목 정본은 이 문자열이다** — design spec 일부 예문의 "원장" 잔존
  표기는 오기(스펙 정정 병행). **경계**: 이 REQ는 게이팅(절 존재·exit 0)만
  전담하고, 절 내용·수치 계약은 REQ-009가 전담한다(단언 중복 금지).
- 수용기준:
  - Given 합성 샤드 픽스처 + 명시 경로, When kiro-stats, Then 절 존재 + exit 0.
- 검증 레벨: E2E black-box (K-1)

### REQ-004 — 명시 경로·유효 레코드 0 → 빈 절
- 유형: Functional
- 우선순위: Must
- 설명: 명시 경로가 존재하지만 유효 레코드 0(빈 디렉터리·전부 깨진 줄)이면
  빈 절 렌더(n_records=0 + 스킵 카운터 공시), exit 0 — 경로 유효이므로 exit 2
  아님.
- 수용기준:
  - Given 빈 디렉터리 명시, When kiro-stats, Then n_records=0 절 렌더, exit 0.
- 검증 레벨: E2E black-box (K-3b)

### REQ-005 — 명시 경로 부재 → exit 2
- 유형: Functional
- 우선순위: Must
- 설명: 명시된 경로가 디렉터리가 아니면(부재 또는 파일) exit 2 + 사유
  (기존 경로 명시 실패 규약 — `is_dir()` 검사, 플랜 리뷰 반영).
- 수용기준:
  - Given 존재하지 않는 경로 명시, When kiro-stats, Then exit 2 + 사유.
  - Given 파일 경로 명시(디렉터리 아님), When kiro-stats, Then exit 2 + 사유
    (NotADirectoryError 크래시 아님).
- 검증 레벨: E2E black-box (K-3)

### REQ-006 — 미선언 자동 탐지 (디폴트 정책)
- 유형: Functional
- 우선순위: Must
- 설명: 미선언 시 기본 위치에 **유효 파싱 레코드 ≥1**이면 자동 사용(파일 존재만
  으로는 미발동). 절 머리말에 "자동 탐지: <경로>" 공시, stats.json
  `auto_detected: true`.
- 수용기준:
  - Given `KIROCREW_HOME`이 유효 샤드 픽스처를 가리킴 + 미선언, When kiro-stats,
    Then 절 렌더 + 자동 탐지 공시 + auto_detected true.
  - Given 기본 위치에 빈 샤드만(유효 레코드 0), When kiro-stats, Then 미발동 —
    현행과 동일.
  - Given 명시 경로 A + `KIROCREW_HOME`이 다른 유효 디렉터리 B를 가리킴, When
    kiro-stats, Then A가 사용된다(명시가 env 파생 기본을 항상 이긴다,
    auto_detected false).
- 검증 레벨: E2E black-box (K-4/K-4b)

### REQ-007 — 미선언·부재 시 byte 동일 (하위호환)
- 유형: Functional
- 우선순위: Must
- 설명: 미선언 + 기본 위치 부재(또는 유효 레코드 0)면 리포트·stats.json·stderr
  전부 현행과 byte 동일 — kirocrew 절·JSON 키·limits 무추가. 기존 골든 불변.
- 수용기준:
  - Given 격리된 환경(KIROCREW_HOME → 부재 경로), When 기존 demo로 kiro-stats,
    Then 기존 골든과 byte 동일 + JSON에 `kirocrew` 키 없음.
- 검증 레벨: E2E black-box (K-5 + 기존 골든)

### REQ-008 — `[paths] kirocrew_usage` 키
- 유형: Functional
- 우선순위: Must
- 설명: 프로파일 `[paths]`에 `kirocrew_usage` 키 추가 — TOML 위치 기준
  상대경로 해석, CLI 인자 우선(기존 관례). 배선 2곳 필수: ① `cli_kiro.py::_parse`에
  `ap.add_argument("--kirocrew-usage", type=Path, default=None, ...)` 등록
  ② `apply_profile_paths` 키 목록에 `"kirocrew_usage"` 추가.
- 수용기준:
  - Given [paths]에 상대경로 선언, When kiro-stats(CLI 인자 없이), Then TOML
    기준으로 해석된 경로가 사용된다.
  - Given CLI 인자와 [paths] 동시, When 실행, Then CLI가 이긴다.
- 검증 레벨: E2E black-box (K-7)

### REQ-009 — 렌더 계약 (표·라벨·위치)
- 유형: Functional
- 우선순위: Must
- 설명: 절 구성 — 머리말(measured 라벨, "cost_usd는 provider 보고값(청구 실측
  아님)", 제공자 상보 채움 설명, 자동 탐지 시 경로 공시), 일별×provider 표
  (`날짜|provider|턴|credits|input|output|cache_read|cache_write|cost_usd`),
  합계 행 + `n_records`/`n_skipped_lines`/`n_skipped_shards`, slot 상위 8
  표(credits 내림차순, **동률 시 slot id 오름차순** — 결정성). 절 위치: 근사
  토큰 절 뒤·한계 절 앞. 기존 "원장 분석"(run_ledger)과 무관함을 머리말 1줄로
  구분. 표의 `cache_write` 컬럼은 레코드의 `cache_create` 필드를 표시한다
  (기존 cache_write 표기 관례와 통일 — 의도적 표시 매핑).
- 수용기준:
  - Given 다일자·다provider·다slot 픽스처, When kiro-stats, Then 위 구성
    요소가 전부 존재하고 수치가 픽스처 손계산과 일치하며 절 위치가 규정대로다.
    (테스트는 구성 요소별 **개별 assert + 실패 메시지 라벨**로 작성 — 부분
    회귀의 원인 구분 가능하게.)
- 검증 레벨: E2E black-box (K-1)

### REQ-010 — stats.json `kirocrew` 블록
- 유형: Functional
- 우선순위: Must
- 설명: 최상위 `kirocrew` 블록 — `attribution:"measured"`,
  `cost_basis:"provider_reported"`, `source_dir`(해석된 절대경로 str),
  `auto_detected: bool`, `n_records`/`n_skipped_lines`/`n_skipped_shards`,
  그리고 중첩 스키마(리뷰 반영 — 명시 확정):
  - `daily`: `{ "<YYYY-MM-DD>": { "<provider>": {"turns": int, "credits": float,
    "input": int, "output": int, "cache_read": int, "cache_create": int,
    "cost_usd": float} } }`
  - `slots`: 배열(상위 8, credits 내림차순·동률 시 slot id 오름차순) —
    `[{"slot": str, "turns": int, "credits": float, "peak_context_used": int,
    "context_window": int}]`
  - `total`: daily 버킷과 같은 필드의 전체 합
  부재 시(REQ-007) 키 자체 없음. 기존 `views.*`·`dataset.ledger`와 키 공간 분리.
  **워크드 예시(수치 정본)**: provider acp 2턴(credits 0.03+0.04,
  context_used 100/250)·claude_code 1턴(input 10, output 5, cost 0.01)이
  같은 날짜·slot s1/s2(s2가 acp 2턴)로 있으면 —
  total = {turns: 3, credits: 0.07, input: 10, output: 5, cache_read: 0,
  cache_create: 0, cost_usd: 0.01}, slots[0] = s2(credits 0.07,
  peak_context_used 250). 픽스처는 이 예시를 그대로 구현해 손계산 대조한다.
- 수용기준:
  - Given 워크드 예시 픽스처, When `--json`, Then 위 스키마·수치와 정확 일치.
  - Given 부재 상황, When `--json`, Then `kirocrew` 키 없음.
  - **음성 통제**: Given 렌더 상황, When stats.json 직렬화 문자열 검사, Then
    `"labeling_cost"`/`"acp_metering"` 문자열 부재(boundaries 메타 전용 — 현재
    구조상 유입 경로가 없어 항진에 가깝지만 향후 파이프라인 통합 회귀 신호로
    존치, 플랜 리뷰 판정).
  - Given 수치 필드가 bool/문자열/None인 tokens 레코드, When 집계, Then
    coerce 계약(bool→0, "7"→7, 변환 불가→0)대로 집계되고 크래시하지 않는다
    (REQ-001에서 이관된 coerce 책임의 검증 지점).
- 검증 레벨: E2E black-box (K-2)

### REQ-011 — 테스트 헤르메틱 격리
- 유형: Non-functional
- 우선순위: Must
- 설명: tests/conftest.py의 **autouse 픽스처**가 `KIROCREW_HOME`을 존재하지
  않는 tmp 하위 경로로 고정 — 개발 머신·CI의 실존 `~/.kiro/crew`가 어떤
  테스트에도 영향을 못 준다. **구현 계약(리뷰 반영)**: 함수 스코프
  `monkeypatch.setenv` 기반(테스트별 자동 복원 — raw os.environ 변이 금지).
  신규 K-테스트는 자기 `monkeypatch.setenv`/`delenv`로 개별 덮어쓰기(REQ-002
  의 delenv 케이스 포함).
- 수용기준:
  - Given autouse 픽스처, When 임의 테스트 실행 중 default_usage_dir 호출,
    Then 실제 홈이 아닌 격리 경로를 반환한다(존재하지 않음).
  - Given 앞선 테스트가 KIROCREW_HOME을 덮어썼음, When 다음 테스트 실행,
    Then 다시 격리 경로다(테스트 간 누수 없음 — 자동 복원 확인).
- 검증 레벨: integration (conftest 단언 테스트)

### REQ-012 — `run_kiro_acp` 정상 경로
- 유형: Functional
- 우선순위: Must
- 설명: `tokenstats/core/acp_runner.py::run_kiro_acp(prompt, timeout=300,
  grace=2.0)` (grace = 응답 후 알림 드레인 유예 — 큐가 비고 credits 확보 시
  조기 반환, 테스트는 짧게 주입) —
  `kiro-cli acp` 스폰 → initialize(protocolVersion "2025-08-22",
  clientCapabilities {fs:{readTextFile:false,writeTextFile:false},
  terminal:false}) → session/new({cwd: 전용 임시 디렉터리, mcpServers: []}) →
  session/prompt → `(텍스트, usage 메타)` 반환. usage 메타 =
  `{credits(meteringUsage unit=="credit" 합산), turn_duration_ms,
  context_usage_pct, source:"acp_metering"}`. **순서-비의존 계약(리뷰 반영)**:
  메타데이터 알림이 prompt 응답 **이후**에 도착할 수 있으므로, 리더는 응답
  수신 후에도 짧은 유예(기본 2초) 동안 pending 알림을 드레인해 크레딧 손실을
  막는다(PoC에서도 응답 후 드레인으로 수집 — 실기기 순서 보장 없음).
- 수용기준:
  - Given 스텁 ACP 서버(캡처 픽스처 값 재생), When run_kiro_acp, Then 텍스트와
    usage 메타(credits 합산·duration)가 스텁 방출값과 일치한다.
  - Given 메타데이터를 prompt 응답 **후에** 방출하는 스텁 변형, When
    run_kiro_acp, Then credits가 여전히 수집된다(유예 드레인).
- 검증 레벨: integration (스텁)

### REQ-013 — `run_kiro_acp` 실패·가드 계약
- 유형: Functional
- 우선순위: Must
- 설명: 실패 모드 전부 `RunnerFailed`: 실행 파일 부재, 스폰 실패, 핸드셰이크·
  세션·프롬프트 타임아웃, 프로세스 비정상 종료, 빈 응답 텍스트, **metadata
  미수신**(`_kiro.dev/metadata` 알림이 턴 동안 한 번도 오지 않음 — meteringUsage
  프레임 0건. Task 4 self-review에서 발견된 신규 계약: 측정 실패를 `credits=0.0`
  조용한 성공으로 반환하면 "0원 확정"으로 둔갑하므로 fail-fast한다. 실패 사유
  문구에 "metering"을 포함해 다른 실패 사유와 구분 가능해야 한다 — Task 5가 이
  사유를 chat 폴백 stderr 공시에 실어 노출한다). **stdout의 비-JSON 줄(로그
  혼입)은 실패가 아니라 무시-계속**(리더가 크래시하지 않는다 — ok 스텁이 이
  케이스를 상시 방출해 검증). 클라이언트발 JSON-RPC 요청(id 있는 수신
  메시지)에는 즉시 -32601 오류 응답(데드락 방지). 정리는 모든 경로에서
  프로세스 terminate→kill + **임시 cwd rmtree**(자원 누수 방지), 리더 스레드
  daemon+join.
- 수용기준:
  - Given 각 실패 모드 스텁(즉시 종료/무응답/빈 텍스트), When run_kiro_acp,
    Then RunnerFailed + 사유. (테스트명 `test_kc_req013a_*`)
  - Given **metadata 미수신 스텁 변형**(`no_metadata` — 텍스트는 정상 방출,
    `_kiro.dev/metadata` 0건), When run_kiro_acp, Then RunnerFailed + 사유에
    "metering" 포함(credits=0으로 조용히 성공 반환하지 않음).
    (테스트명 `test_kc_req013a_no_metadata_raises`)
  - Given **클라이언트발 요청 주입 스텁 변형**(prompt 처리 중 id 있는 요청
    1건 송신 — 스텁 사양의 명시 변형), When 실행, Then -32601 응답이 스텁에
    도달하고 턴이 정상 완료된다. (테스트명 `test_kc_req013b_*`)
- 검증 레벨: integration (스텁, K-11)

### REQ-014 — kiro 러너의 ACP 디폴트
- 유형: Functional
- 우선순위: Must
- 설명: tokenstats-segment에서 선택된 러너가 `kiro`이면(플랫폼 기본이든
  `--runner kiro` 명시든) ACP 경로를 먼저 시도한다.
- 수용기준:
  - Given kiro 입력 + ACP 스텁 성공, When 실행(러너 미지정/`--runner kiro`
    각각), Then 두 경우 모두 ACP 경로 사용(스텁 호출 마커 확인).
- 검증 레벨: E2E black-box (K-8)

### REQ-015 — chat 폴백
- 유형: Functional
- 우선순위: Must
- **개정(증분 1)**: 공시 문구는 REQ-021이 "라벨링 비용 실측 불가(ACP 턴이
  이미 과금됐을 수 있음)"로 개정한다 — 폴백 동작 자체(아래)는 불변.
- 설명: ACP 실패(RunnerFailed) 시 stderr 1줄 공시("kiro ACP 불가(<사유>) —
  kiro-cli chat 폴백, 라벨링 비용 실측 없음") 후 현행
  `run_runner("kiro", prompt)` 실행. 폴백까지 실패하면 현행 규약대로 exit 3.
- 수용기준:
  - Given acp 서브커맨드는 실패·chat은 성공하는 스텁, When 실행, Then 라벨링
    성공 + stderr 폴백 공시.
  - Given 둘 다 실패, When 실행, Then exit 3.
- 검증 레벨: E2E black-box (K-9/K-10)

### REQ-016 — `labeling_cost` 메타
- 유형: Functional
- 우선순위: Must
- **개정(증분 1)**: labeling_cost 형태는 REQ-021이 `acp_attempted` bool
  필드를 추가해 개정한다 — 아래 원문 형태는 증분 1 이전 기준.
- 설명: boundaries.json 메타에 `labeling_cost` 키 **항상 존재** — ACP 성공:
  `{credits, turn_duration_ms, context_usage_pct, source:"acp_metering"}`
  (run_kiro_acp usage 메타의 pass-through — REQ-012와 정합, 리뷰 반영); 그 외
  전부(chat 폴백·kiro 외 러너): `{source:"unavailable"}`. 기존 키(target/
  profile/runner/generated_at/segments)는 불변 — mode=llm 소비(segmentation
  REQ-016) 무파괴.
- 수용기준:
  - Given ACP 성공/폴백/claude 러너 각각, When boundaries.json 검사, Then
    labeling_cost가 규정 형태로 존재하고, 기존 소비 경로 테스트가 green 유지.
- 검증 레벨: E2E black-box (K-8/K-9)

### REQ-017 — 비용 분리 문구 유지 + 실측 병기
- 유형: Functional
- 우선순위: Must
- 설명: 기존 REQ-023(segmentation) stderr 문구("주의: 이 라벨링 실행의
  비용(토큰/크레딧)은 측정 대상 비용과 무관하며 합산되지 않습니다.")는 **현행
  위치(러너 호출 전) 그대로 유지**한다. ACP 성공 시 크레딧이 확정된 **이후
  별도의 두 번째 stderr 줄**로 병기한다("라벨링 실측 비용: N credits — 측정
  대상 비용과 무관"). 같은 줄 이어붙이기가 아님(리뷰 반영 — 기존 출력 시점
  재구조화 불요, 기존 문구 단언 테스트 무파괴).
- 수용기준:
  - Given ACP 성공, When stderr 검사, Then 기존 문구 + 별도 실측 줄 존재.
  - Given 폴백, When stderr 검사, Then 기존 문구 그대로(실측 줄 없음) — 기존
    테스트 green 유지.
- 검증 레벨: E2E black-box (K-8)

### REQ-018 — 핸드셰이크 캡처 픽스처
- 유형: Non-functional
- 우선순위: Must
- 설명: 실 kiro-cli 대상 initialize 왕복 원문(요청·응답)과 대표
  `_kiro.dev/metadata` 프레임을 `tests/fixtures/acp/handshake.json`으로
  캡처·커밋한다. **이 게이트가 잡는 것은 코드가 스냅샷에서 회귀하는 것이지,
  업스트림 kiro-cli 프로토콜 드리프트가 아니다**(CI에 실 kiro-cli 부재 —
  리뷰 반영으로 주장 완화). 드리프트 대비: 픽스처 파일에
  `captured_at`(YYYY-MM-DD)·`kiro_cli_version` 필드를 기록하고, 캡처 절차
  (실기기 명령)를 픽스처 주석/README로 남긴다 — 재캡처는 정기 CI가 아니라
  수동 러너북(후속 항목). 스텁 ACP 서버는 캡처 값을 재생한다.
- 수용기준:
  - Given 캡처 픽스처, When 스텁·acp_runner 테스트, Then initialize
    파라미터(protocolVersion 등)가 픽스처 값과 일치하고, 픽스처에
    `captured_at`/`kiro_cli_version` 메타가 존재함을 단언한다.
- 검증 레벨: integration

### REQ-019 — 문서·계약 동기화
- 유형: Non-functional
- 우선순위: Must
- 설명: profile-schema.md([paths] kirocrew_usage — kiro-stats 소유 키 목록),
  stats-json-contract.md(kirocrew 블록 + dataset.ledger와의 교차 참조),
  guide.md(사용량 로그 절·ACP 러너·labeling_cost·폴백), README(연동 1~2줄),
  SKILL.md(kiro-stats/token-stats-instrument 관련 절) 갱신 + 문서-동작 일치
  단언 테스트.
- 수용기준:
  - Given 구현 완료, When 문서 게이트 테스트, Then 각 문서에 신 계약 핵심
    문자열 존재.
- 검증 레벨: E2E (K-12)

### REQ-020 — `--no-kirocrew` 자동 탐지 억제 (증분 1)
- 유형: Functional
- 우선순위: Must
- 설명: `kiro-stats --no-kirocrew`는 kirocrew 사용량 로그 **자동 탐지를
  억제**한다 — 결과는 소스 부재와 동일(리포트·stats.json에 kirocrew 관련
  내용 전무). CLI `--kirocrew-usage`와 동시 지정은 **exit 2 모순 처리**
  (같은 명령줄의 자기모순 — exit 규약: 설정 2). 프로파일
  `[paths] kirocrew_usage`만 선언된 경우는 **CLI 승**(억제 적용, 프로파일 키
  무시 — 기존 "CLI 인자 우선" 원칙의 일관 적용). 미지정 시 현행 그대로.
- 수용기준:
  - Given 기본 위치에 유효 레코드(KIROCREW_HOME 픽스처) + `--no-kirocrew`,
    When 실행, Then exit 0 + 리포트·JSON에 kirocrew 없음 (K-13).
  - Given `--no-kirocrew --kirocrew-usage <dir>` 동시 지정, When 실행, Then
    exit 2 + stderr 모순 사유 (K-14).
  - Given 프로파일 `[paths] kirocrew_usage` + `--no-kirocrew`, When 실행,
    Then 억제 적용 — kirocrew 없음, exit 0 (K-15).
- 검증 레벨: E2E black-box (K-13~15)

### REQ-021 — 이중 과금 회계: `labeling_cost.acp_attempted` (증분 1)
- 유형: Functional
- 우선순위: Must
- 설명: `boundaries.json`의 `labeling_cost`에 `"acp_attempted"` bool 필드를
  **항상** 포함한다 — ACP 성공: true(+기존 키 불변), kiro 러너 chat 폴백:
  `{"source":"unavailable","acp_attempted":true}`(ACP 턴이 이미 과금됐을 수
  있음을 보존), kiro 외 러너: `{"source":"unavailable","acp_attempted":false}`.
  stderr 폴백 문구는 "kiro ACP 불가(<사유>) — kiro-cli chat 폴백, 라벨링
  비용 실측 불가(ACP 턴이 이미 과금됐을 수 있음)"로 **REQ-015 문구를
  개정**한다(기존 문구 단언 테스트는 새 문구로 갱신). 합산 금지 원칙
  불변(labeling_cost는 boundaries 메타 전용) — stats.json 음성 통제(REQ-010
  관례)에 `"acp_attempted"` 부재 단언을 추가한다. ACP·chat 모두 실패하는
  exit 3 경로는 boundaries.json 자체가 생성되지 않으므로 적용 대상 외다.
- 수용기준:
  - Given ACP 실패·chat 성공 스텁, When 실행, Then labeling_cost ==
    `{"source":"unavailable","acp_attempted":true}` + 새 stderr 문구 (K-16).
  - Given claude 러너, When 실행, Then acp_attempted == false (K-17).
  - Given ACP 성공 스텁, When 실행, Then acp_attempted == true + 기존 키
    (credits 등) 불변 (K-18).
- 검증 레벨: E2E black-box (K-16~18)

## 공통 전제 (K-계열 E2E)

kiro-stats는 기존 계약상 `--db`/`--ledger`/`--out`이 필수다 — 모든 K-계열
수용 테스트는 최소 유효 픽스처(기존 `tests/fixtures/kiro/build.py` 관례)로 이
선행 요건을 충족한 상태에서 kirocrew 동작을 검증한다.

## 명시 배제

- ~~`--no-kirocrew` 자동 탐지 억제 플래그(design 리스크 절의 Could): 이번
  범위 제외 — 필요 시 후속 REQ로 추가한다.~~ → **증분 1(kirocrew-polish,
  2026-08-05)에서 REQ-020으로 편입**.
- 증분 1의 동승 정리 중 guide 최악 대기 1줄·재캡처 주기 명시(문서 전용)와
  `load_records`/`write_shards` 파라미터명 rename(키워드 호출부 부재 실측
  확인 — 외부 관측 행위 불변)은 REQ를 만들지 않는다 — plan 태스크로만
  추적한다(비례성 규칙). `_wait_response` 기형 응답 가드는 **지연시간
  개선**(300초 타임아웃 대기 → 즉시 실패; 최종 결과와 REQ-013 실패 계약
  범위는 불변인 narrow edge)으로, 별도 REQ 없이 즉시 실패를 단언하는 단위
  테스트로만 잠근다(리뷰 반영 — "외부 관측 행위 불변" 분류는 정정).
- `tokenstats-segment`의 ACP-우선 라벨링 옵트아웃(예: `--no-acp`): 이번 범위
  제외 — `--no-kirocrew`는 kiro-stats의 사용량 로그 자동 탐지만 억제하며,
  실제 크레딧을 소비하는 라벨링 쪽 옵트아웃은 필요 시 후속 REQ로 추가한다
  (리뷰 반영 — 적용 범위 비대칭의 명시).

## 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-001 | 샤드 파싱 계약 | tests/unit/test_crew_ledger.py::test_kc_req001_* + tests/e2e/test_kiro_stats.py::test_kc_req001_e2e_* | integration+E2E | 🟢 green |
| REQ-002 | 기본 위치 해석 | tests/unit/test_crew_ledger.py::test_kc_req002_* | integration | 🟢 green |
| REQ-003 | 명시+유효 렌더 | tests/e2e/test_kiro_stats.py::test_kc_req003_* | E2E | 🟢 green |
| REQ-004 | 빈 절 렌더 | tests/e2e/test_kiro_stats.py::test_kc_req004_* | E2E | 🟢 green |
| REQ-005 | 명시 부재 exit 2 | tests/e2e/test_kiro_stats.py::test_kc_req005_* | E2E | 🟢 green |
| REQ-006 | 자동 탐지 | tests/e2e/test_kiro_stats.py::test_kc_req006_* | E2E | 🟢 green |
| REQ-007 | 부재 시 byte 동일 | tests/e2e/test_kiro_stats.py::test_kc_req007_* + 기존 골든 | E2E | 🟢 green |
| REQ-008 | [paths] 키 | tests/e2e/test_kiro_stats.py::test_kc_req008_* | E2E | 🟢 green |
| REQ-009 | 렌더 계약 | tests/unit/test_crew_view.py::test_kc_req009_* + tests/e2e/test_kiro_stats.py::test_kc_req009_* | unit+E2E | 🟢 green |
| REQ-010 | stats.json 블록 | tests/unit/test_crew_view.py::test_kc_req010_* + tests/e2e/test_kiro_stats.py::test_kc_req009_req010_e2e_worked_example | unit+E2E | 🟢 green |
| REQ-011 | 헤르메틱 격리 | tests/unit/test_crew_ledger.py::test_kc_req011_* | integration | 🟢 green |
| REQ-012 | run_kiro_acp 정상 | tests/unit/test_acp_runner.py::test_kc_req012_* | integration | 🟢 green |
| REQ-013 | run_kiro_acp 가드 | tests/unit/test_acp_runner.py::test_kc_req013a_*·test_kc_req013b_* | integration | 🟢 green |
| REQ-014 | kiro ACP 디폴트 | tests/e2e/test_segment_cli.py::test_kc_req014_* | E2E | 🟢 green |
| REQ-015 | chat 폴백 | tests/e2e/test_segment_cli.py::test_kc_req015_* | E2E | 🟢 green |
| REQ-016 | labeling_cost | tests/e2e/test_segment_cli.py::test_kc_req016_* | E2E | 🟢 green |
| REQ-017 | 문구 유지+병기 | tests/e2e/test_segment_cli.py::test_kc_req017_* | E2E | 🟢 green |
| REQ-018 | 캡처 픽스처 | tests/unit/test_acp_runner.py::test_kc_req018_* | integration | 🟢 green |
| REQ-019 | 문서 동기화 | tests/e2e/test_kiro_stats.py::test_kc_req019_docs_mention_new_contracts | E2E | 🟢 green |
| REQ-020 | --no-kirocrew 억제 | tests/e2e/test_kiro_stats.py::test_kc_req020_* | E2E | 🟢 green |
| REQ-021 | acp_attempted 회계 | tests/e2e/test_segment_cli.py::test_kc_req021_* | E2E | 🟢 green |

Coverage: 21/21 green — 증분 1(kirocrew-polish)에서 REQ-020·021 추가로 분모
21(전부 Must). 본편 19/19는 2026-08-05 PR #2로 마감됐고, 증분 2건(REQ-020·021)
모두 🟢로 마감돼 매트릭스 100% 완료. (design spec 비목표 6항은 REQ 미생성.)
Task 1: REQ-002·011 🟢.
Task 2: REQ-009·010은 unit green 상태였다가 이번 Task 3에서 E2E까지 통과해
🟢로 전환. Task 3: REQ-001(E2E 절반 마감)·003~008(전량 신규 E2E)이 🟢로
전환 — 11/19(REQ-001~002·003~011 중 REQ-011 헤르메틱 격리 포함 총 11개).
Task 4: REQ-012·013·018(ACP 러너 + 실기기 캡처 픽스처 + 스텁 서버)이 🟢로
전환 — 14/19. Task 5: REQ-014~017(cli_segment 배선 — kiro ACP 디폴트·chat
폴백·labeling_cost·비용 문구 병기)이 🟢로 전환 — 18/19. Task 6: REQ-019
(profile-schema.md/stats-json-contract.md/guide.md/README.md/SKILL.md 2종
갱신 + 문서 게이트 테스트)이 🟢로 전환 — 19/19. Task 7: REQ-020
(`--no-kirocrew` 자동 탐지 억제)이 🟢로 전환 — 20/21. Task 8:
REQ-021(`labeling_cost.acp_attempted` 이중 과금 회계 — ACP 성공/chat 폴백/
kiro 외 러너 3상태 + K-19 문서 게이트 확장 + REQ-010 음성 통제 확장 +
동승 정리)이 🟢로 전환 — 21/21, 매트릭스 100% 마감.

## 커버리지 규칙

- 분모 = Must 21개 전부(본편 19 + 증분 1의 REQ-020·021). 테스트 파일 배치는 plan에서 조정 가능하되
  `test_kc_reqNNN_*` 대응 유지. 상태 갱신은 구현 에이전트가 🔴→🟡→🟢.
