# kirocrew 통합 설계 — 사용량 로그 어댑터 + ACP 라벨링 러너 (2026-08-05)

## 배경

2026-08-05 kirocrew(kirodotdev/kirocrew) 조사·PoC로 세 사실이 실측 확인됐다:

1. **kiro-cli의 ACP 스트림**(`kiro-cli acp`, JSON-RPC)은 `_kiro.dev/metadata`
   알림으로 턴마다 `meteringUsage[{value, unit:"credit"}]`(크레딧 실측)과
   `contextUsagePercentage`, `turnDurationMs`를 방출한다 — PoC-B에서 1턴
   0.0288 크레딧 수집 성공. "크레딧은 stderr footer가 유일"이라는 기존 전제가
   ACP 경로에서는 성립하지 않는다.
2. **kirocrew 토큰 원장**: kirocrew는 위 스트림을 턴 단위 JSONL 샤드
   (`<data_home>/usage/tokens/YYYY-MM-DD.jsonl`, data_home 기본
   `~/.kiro/crew`, env `KIROCREW_HOME` 덮어쓰기)로 영속화한다. 레코드:
   `_type:"tokens"`, `ts`, `slot`, `provider`(acp/claude_code/bedrock), `model`,
   `input`/`output`/`cache_create`/`cache_read`, `cost`, `credits`, `turns`,
   `duration_ms`, `surface`, `agent`, `context_used`/`context_window`,
   `ctx_blocks`, `phase`. PoC-A에서 실기록 확인(credits=0.0449,
   context_used=2807/200000).
3. **ACP 모드 세션은 `conversations_v2`(기존 kiro-stats 입력)에 저장되지
   않는다** — `~/.kiro/sessions/cli/*.jsonl`로 가며 usage 메타데이터가 없다.
   Kiro 사용이 ACP 경유로 이동할수록 kirocrew 원장이 유일한 사용량 소스가 된다.

사용자 결정(2026-08-05): PoC 제안 중 Q1(사용량 로그 어댑터)·Q3(tokenstats-segment
kiro 러너의 ACP 모드)을 구현한다. **폴백 정책: kirocrew(및 ACP)가 있는 것이
디폴트 — 없으면 현행 구현 그대로 동작한다.**

## 목표와 수용 기준

- kiro-stats가 kirocrew 토큰 원장을 **measured 층**으로 렌더한다(턴 단위
  크레딧·토큰·비용 — approx와 별개 라벨, 정직 게이트 유지).
- tokenstats-segment의 kiro 라벨링이 기본적으로 ACP 모드로 실행되어 **라벨링
  비용(크레딧)을 실측**해 boundaries 메타에 남긴다.
- kirocrew/ACP 부재 시 현행과 **byte 동일** 동작(기존 골든 불변) — 자동
  탐지의 조용한 실패는 기능 부재이지 데이터 억제가 아니다(§설계 3 근거).
- token-stats의 stdlib-only 관례 유지 — kirocrew **패키지 의존 없음**(원장은
  파일 포맷으로, ACP는 자체 최소 클라이언트로 소비).
- 전체 스위트 green + 골든 diff는 의도 변경분(신규 절)만.

## 설계

### 1. kirocrew 사용량 로그 어댑터 (kiro-stats)

**입력 해석.** 새 모듈 `tokenstats/kiro/crew_ledger.py`:

- `default_usage_dir() -> Path` — `$KIROCREW_HOME`(설정 시) 또는 `~/.kiro/crew`
  아래 `usage/tokens`.
- `load_records(dir: Path) -> tuple[list[dict], int, int]` —
  `(records, n_skipped_lines, n_skipped_shards)`. `YYYY-MM-DD.jsonl` 샤드
  전부를 파싱해 `_type == "tokens"`인 dict만 반환. 카운터 정의(리뷰 판정):
  `n_skipped_lines` = **파싱 불가 줄**(JSONDecodeError·비-dict)만;
  `_type != "tokens"`인 유효 레코드는 정상 무시(카운트 안 함 — kirocrew가
  다른 타입을 같은 샤드에 쓸 수 있는 여지);
  `n_skipped_shards` = **파일 단위 실패**(open/디코드 불가) 건수 — 줄 수를 알 수
  없는 실패를 줄 카운터에 뭉개지 않는다. 파일명이 날짜 형식이 아닌 `.jsonl`은
  무시(kirocrew 관례와 동일 — 카운트 없음).
- 필드 접근은 전부 `.get` + 수치 강제(int/float coerce, bool 배제) — 구버전
  샤드에 없는 키(`surface`/`context_used` 등)는 kirocrew 계약대로 기본값 취급.

**테스트 헤르메틱 격리(수용 기준의 전제 — 리뷰 critical 반영).** 자동 탐지가
실행 환경의 실제 `$HOME`/`$KIROCREW_HOME`을 보므로, **개발 머신·CI에 kirocrew가
실존하면**(이 저장소 개발 머신에 이미 `~/.kiro/crew`가 있다 — PoC 부산물) 기존
골든·E2E가 의도치 않게 kirocrew 절을 렌더해 깨진다. 따라서 tests/conftest.py에
**autouse 픽스처로 `KIROCREW_HOME`을 존재하지 않는 tmp 하위 경로로 고정**한다
(신규 K-테스트는 픽스처 경로로 명시 덮어쓰기). 이 격리는 "부재 시 byte 동일"
수용 기준의 전제이므로 플랜이 아니라 이 설계의 요구사항이다.

**집계·렌더(`crew_view.build(records) -> dict`).** kiro-stats 리포트에
"## kirocrew 사용량 로그 (measured)" 절 신설 — **명칭 판정(리뷰 반영)**: 기존
"원장(ledger)"은 이 저장소에서 `run_ledger.jsonl` 계약 용어이므로(기존 "원장
분석" 절과 혼동 위험) 신규 절은 "사용량 로그"로 부른다. stats.json 블록 키는
`kirocrew`. 절 위치: **근사 토큰(approx) 절 뒤, 한계(limits) 절 앞**. 부재
시(아래 표) 절도 JSON 키도 **아예 생성하지 않는다** — approx의
rendered:false 패턴과 다름을 명시(그쪽은 "plan 대화는 있는데 근거 필드가 없는"
억제 상황, 이쪽은 데이터 계층 자체의 부재).

- **일별 표**: `| 날짜 | provider | 턴 | credits | input | output | cache_read | cache_write | cost_usd |`
  — day×provider 버킷(kirocrew `_parse_token_history`의 집계 축과 동일 —
  차트가 아니라 표만). 수치가 0인 열도 그대로(제공자 상보 채움 — acp는
  credits만, claude_code/bedrock은 토큰+cost — 절 머리말에 이 사실 명시).
  **cost_usd의 정직 라벨(리뷰 반영)**: kirocrew의 `cost` 필드는 provider가
  보고한 값(TurnUsage.cost_usd)으로 백엔드 청구 실측이 보장되지 않는다 — 절
  머리말에 "cost_usd는 provider 보고값(청구 실측 아님)"을 명시하고 stats.json
  블록에 `"cost_basis": "provider_reported"`를 담는다(credits는 backend
  metering 실측 — 구분 유지).
- **합계 행** + `n_records`/`n_skipped_lines`/`n_skipped_shards`.
- **slot(세션)별 상위 표**: `| slot | 턴 | credits | peak_context_used | context_window |`
  — 상위 8개(credits 내림차순). slot은 그대로 표기(kirocrew 세션 키).
- 절 머리말에 라벨 명시: "kirocrew 사용량 로그 실측(measured) — 턴 단위 provider
  집계. approx 층과 독립".
- **stats.json**: 최상위 `kirocrew` 블록 —
  `{"attribution": "measured", "cost_basis": "provider_reported",
  "source_dir": str(해석된 절대경로 — [paths] 관례와 일치), "auto_detected": bool,
  "n_records": n, "n_skipped_lines": n, "n_skipped_shards": n,
  "daily": {...}, "slots": [...], "total": {...}}`.
  measured지만 기존 `views.*`(conversations 기반)와 데이터 기원이 다르므로
  최상위 분리(approx와 같은 배치 원칙). `dataset.ledger`(run_ledger)와 무관한
  별개 원천임을 stats-json-contract.md에 교차 참조로 명시.

**소스 선택(폴백 정책 — 사용자 결정).** kiro-stats에 `--kirocrew-usage <dir>`
옵션 + 프로파일 `[paths] kirocrew_usage` 키(기존 [paths] 관례 그대로 —
CLI 우선, TOML 기준 상대경로 해석). **배선 명시(리뷰 반영)**:
`cli_kiro.py`의 `apply_profile_paths(args, profile, [...])` 키 목록에
`"kirocrew_usage"`를 추가해야 [paths] 선언이 실제로 적용된다.

| 선언 | 상태 | 동작 |
|---|---|---|
| 명시(CLI 또는 [paths]) | 디렉터리 존재·유효 레코드 ≥1 | kirocrew 절 렌더 |
| 명시 | 디렉터리 존재·유효 레코드 0 | **빈 절 렌더**(n_records=0 + 스킵 카운터 공시, exit 0 — 경로는 유효하므로 exit 2 아님) |
| 명시 | 디렉터리 없음 | **exit 2 + 사유** (기존 경로 명시 실패 규약과 동일) |
| 미선언 | 기본 위치에 **유효 파싱 레코드 ≥1** | **자동 사용(디폴트)** — 절 렌더 + 머리말에 "자동 탐지: <경로>" 공시 |
| 미선언 | 기본 위치 부재 또는 유효 레코드 0 | 현행과 byte 동일(절·JSON 블록·limits 전부 무추가) |

자동 탐지 게이트는 **파일 존재가 아니라 유효 파싱 레코드 ≥1**이다(리뷰 반영 —
빈 샤드 파일 하나로 모든 사용자 리포트에 빈 절이 등장하는 소음 방지).

미선언+부재를 조용히 두는 근거와 **REQ-012 선례와의 구분(리뷰 반영)**: 기존
`--endpoints` 미제공은 항상 `ep_cross_correction_disabled`를 limits에 공시한다
(usability REQ-012). 그 선례는 **렌더되는 분석의 정확도를 바꾸는** 옵션이라
부재가 곧 기존 수치의 해석 조건이기 때문이다. 반면 kirocrew 사용량 로그는
**가산 데이터 계층**이라 부재해도 다른 수치의 의미가 변하지 않는다 — "측정했는데
숨김"이 아니라 "계층 자체 부재"이며, 모든 비-kirocrew 사용자의 리포트·골든에
상시 소음을 더하지 않는 쪽이 정직 게이트의 취지(선언된 측정 의도의 침묵 금지)에
부합한다.

**범위 한정.** 사용량 로그는 대화·run과 조인하지 않는다(slot↔conversation 매핑이
kirocrew에 없음) — 독립 절이다. 단계 귀속(segmentation)과의 결합도 비목표.

### 2. ACP 라벨링 러너 (tokenstats-segment)

**새 모듈 `tokenstats/core/acp_runner.py`** (stdlib-only — PoC-B 스크립트의
정리판):

- `run_kiro_acp(prompt: str, timeout: float = 300.0) -> tuple[str, dict]` —
  `kiro-cli acp` 스폰 → `initialize` → `session/new {cwd, mcpServers: []}` →
  `session/prompt` → 텍스트 청크 수집. 반환: `(응답 텍스트, usage 메타)` —
  usage 메타: `{"credits": float, "turn_duration_ms": int,
  "context_usage_pct": float|None, "source": "acp_metering"}`
  (`meteringUsage` unit=="credit" 합산, `turnDurationMs`·
  `contextUsagePercentage`는 마지막 관측값).
- **initialize 계약(실측 확정 — 리뷰 반영)**: `protocolVersion "2025-08-22"`
  (문자열). 공개 ACP 스펙은 정수(1)를 쓰지만 **kiro-cli 2.16.1 실기기에서
  문자열 버전으로 INIT-OK를 PoC 실측**했다(2026-08-05, kirocrew 0.1.2도 동일
  문자열 사용). 구현 시 실 kiro-cli 대상 핸드셰이크 왕복 원문을
  `tests/fixtures/acp/handshake.json`으로 캡처·커밋하고 스텁이 그 캡처 값을
  재생한다. 이 게이트가 잡는 것은 **코드가 스냅샷에서 회귀하는 것**이며 업스트림
  프로토콜 드리프트는 못 잡는다(CI에 실 kiro-cli 부재) — 픽스처에
  `captured_at`/`kiro_cli_version` 메타를 기록하고 재캡처는 수동 러너북(후속). `clientCapabilities`는 kirocrew와
  동일하게 `{"fs": {"readTextFile": false, "writeTextFile": false},
  "terminal": false}` — 도구 서빙을 광고하지 않는다.
- **클라이언트발 요청 처리(리뷰 반영)**: ACP는 양방향이므로 에이전트가
  `session/request_permission` 등 클라이언트발 요청을 보낼 수 있다(라벨링
  프롬프트는 도구 금지를 지시하지만 보장은 아님). 리더는 `id`가 있는 수신
  요청에 **즉시 JSON-RPC 오류(-32601 method not found)로 응답**해 데드락을
  막고, 전체 타임아웃이 최종 백스톱이다.
- `session/new`의 `cwd`는 **전용 임시 디렉터리**(tempfile.mkdtemp) — 대상
  트랜스크립트·사용자 작업 디렉터리와 무관하게 격리. 이 라벨링 세션은
  kiro-cli 직접 스폰이므로 **kirocrew 사용량 로그에는 기록되지 않는다**
  (그 로그는 kirocrew 프로세스가 자기 턴에 대해 쓴다 — REQ-023 분리 원칙과
  충돌 없음). `~/.kiro/sessions/`에 세션 파일이 남는 것은 kiro-cli 자체 동작.
- 리더 스레드 + 큐(논블로킹 — PoC v1의 블로킹 readline 함정 회피). prompt
  응답 수신 후에도 짧은 유예(기본 2초) 동안 pending 알림을 드레인한다 —
  meteringUsage가 응답 뒤에 도착하는 순서 race 대비(순서-비의존 계약). 프로세스
  정리는 finally에서 terminate→(유예)→kill.
- 실패 모드는 전부 `RunnerFailed`(core/runner.py의 것 재사용): 스폰 실패,
  핸드셰이크/세션/프롬프트 타임아웃, 비정상 종료, 빈 텍스트, **metadata
  미수신**(Task 4 self-review 발견 — `_kiro.dev/metadata` 알림이 턴 동안 한
  번도 오지 않으면 `credits=0.0`으로 조용히 성공 반환하지 않고 실패 처리한다.
  사유: 위 "턴마다 방출한다"는 §배경 1의 불변식이 깨진 상태는 프로토콜 이상
  징후이지 "크레딧 0"이 아니다 — fail-fast가 거짓 0보다 정직하다. 실패 사유에
  "metering"을 포함해 다른 실패와 구분 가능해야 하고, cli_segment는 이 사유를
  chat 폴백 stderr 공시에 실어 노출한다). `--agent`는 넘기지 않는다(PoC 확인:
  미지정이 가장 호환 — kirocrew 에이전트 설정 유무와 무관하게 동작).

**cli_segment 배선(폴백 정책).** **선택된 러너가 `kiro`이면**(플랫폼 기본이든
`--runner kiro` 명시든 — 리뷰 반영) 다음 경로:

1. **ACP 시도(디폴트)**: `run_kiro_acp(prompt)` — 성공 시 라벨링 텍스트로
   사용하고 usage 메타를 획득.
2. **실패 시 chat 폴백**: `RunnerFailed`를 잡아 stderr에 1줄 공시
   ("kiro ACP 불가(<사유 요약>) — kiro-cli chat 폴백, 라벨링 비용 실측 없음")
   후 현행 `run_runner("kiro", prompt)` 실행. 폴백의 실패는 현행대로 exit 3.
3. kiro 외 러너(claude 등)는 현행 경로 그대로.

**boundaries.json 메타 확장**: `labeling_cost` 키 추가 —
ACP 성공 시 `{"credits": ..., "turn_duration_ms": ..., "source": "acp_metering"}`,
**그 외 전부**(chat 폴백·kiro 외 러너)는 `{"source": "unavailable"}`(리뷰
반영 — 러너 종류와 무관하게 키는 항상 존재). 기존 키는 불변(가산 확장 —
Task 8의 소비 재검증은 기존 키만 보므로 무파괴). REQ-023의 비용 분리 stderr
문구는 유지하되, ACP 성공 시 실측 크레딧을 병기한다("… 합산되지 않습니다.
(실측: N credits)").

### 3. 문서·계약 갱신

- `docs/profile-schema.md`: `[paths] kirocrew_usage` 키(kiro-stats 소유 키
  목록 갱신).
- `docs/stats-json-contract.md`: 최상위 `kirocrew` 블록 스키마.
- `docs/guide.md`: kirocrew 사용량 로그 절(어디서 나오는 데이터인지 — kirocrew/ACP
  경유 실행 전제), tokenstats-segment의 ACP 기본·chat 폴백·labeling_cost.
- README: kirocrew 연동 1~2줄. 스킬 `kiro-stats`/`token-stats-instrument`
  SKILL.md 관련 절.
- 골든: kirocrew 미존재 환경 전제(기본 경로 자동 탐지가 CI·demo에서 미발동)
  이므로 기존 골든 불변이 기대값. kirocrew 절의 골든은 신규 픽스처 기반
  E2E 단언으로 대체(별도 골든 파일 추가는 선택 — 플랜에서 결정).

### 4. 비목표

- kirocrew 사용량 로그와 conversations/run_ledger의 조인·단계 귀속 결합(slot 매핑
  부재 — 후속).
- `GetUsageLimits` 계정 API 차분(PoC-C에서 소수점 크레딧 미반영 확인 — 보조
  수단으로도 이번 범위 제외).
- kirocrew `ctx_blocks`/`phase`/context 점유 percentile 뷰(후속).
- narrate 러너의 ACP 전환(라벨링 러너만).
- kirocrew 설치·설정 자동화, kirocrew 패키지 의존.
- ACP `usage_update`(실토큰) 수집(방출이 비보장 — PoC 실측, 후속).

## E2E / 수용 테스트 명세

| ID | 시나리오 | 기대 |
|---|---|---|
| K-1 | 합성 kirocrew 샤드 디렉터리 + `--kirocrew-usage` 명시로 kiro-stats | "kirocrew 사용량 로그 (measured)" 절 렌더(일별×provider 표·합계·slot 표), exit 0 |
| K-2 | stats.json | 최상위 `kirocrew` 블록: attribution=measured, daily/slots/total, n_skipped_lines |
| K-3 | 명시 경로 부재 | exit 2 + 사유 |
| K-3b | 명시 경로 존재·유효 레코드 0(빈 디렉터리/전부 깨진 줄) | 빈 절 렌더(n_records=0 + 카운터), exit 0 |
| K-4 | 미선언 + 기본 위치에 유효 레코드 존재(`KIROCREW_HOME` env로 픽스처 지정) | 자동 사용 + 머리말에 자동 탐지 공시 + JSON `auto_detected: true` |
| K-4b | 미선언 + 기본 위치에 빈 샤드만(유효 레코드 0) | 자동 탐지 미발동 — 현행과 동일 |
| K-5 | 미선언 + 기본 위치 부재(conftest 격리 확인 포함) | 현행과 byte 동일(기존 골든 불변, JSON에 kirocrew 키 없음) |
| K-6 | 깨진 줄·비날짜 파일·열리지 않는 샤드 혼입 | 줄/샤드 카운터 분리 공시(`n_skipped_lines`/`n_skipped_shards`), exit 0 |
| K-7 | `[paths] kirocrew_usage` 키(TOML 상대경로) | TOML 위치 기준 해석·적용 |
| K-8 | 스텁 ACP 서버(가짜 kiro-cli acp — JSON-RPC 왕복 + meteringUsage 방출)로 tokenstats-segment kiro 입력 | ACP 경로로 라벨링 성공, boundaries 메타에 labeling_cost{credits, source:"acp_metering"}, stderr에 실측 크레딧 병기 |
| K-9 | ACP 스폰 실패 스텁(acp 서브커맨드 없음) | chat 폴백으로 성공, stderr 폴백 공시, labeling_cost.source=="unavailable" |
| K-10 | ACP·chat 모두 실패 | exit 3(현행 러너 실패 규약) |
| K-11 | acp_runner 가드: 핸드셰이크 타임아웃·비정상 종료·빈 텍스트 | RunnerFailed 매핑(단위 테스트, 스텁) |
| K-12 | 문서 게이트 | profile-schema/stats-json-contract/guide/README/SKILL 신 계약 단언 |

**스텁 ACP 서버는 신규 테스트 인프라 컴포넌트다**(리뷰 반영 — 기존 1회성
stdout 스텁과 질적으로 다름): PATH의 가짜 `kiro-cli`로 배치되는 **상태형
파이썬 스크립트**로, ① `sys.argv[1]`로 서브커맨드 분기(`acp` → JSON-RPC
응답기, `chat` → 1회 stdout — K-9의 "acp 실패/chat 성공" 케이스는 acp 분기가
즉시 비0 종료하는 변형 스텁) ② acp 분기는 stdin에서 줄 단위 JSON-RPC를 읽어
`initialize`/`session/new`/`session/prompt`에 id 매칭 응답을 내고,
prompt 응답 직전에(그리고 순서-비의존 검증용 변형은 응답 **후에**) `session/update`(agent_message_chunk)와
`_kiro.dev/metadata`(meteringUsage+turnDurationMs — 캡처 픽스처 값 재생)
알림을 방출 ③ 응답 후 stdin EOF까지 대기 후 종료. 변형 스텁 2종: (a) 클라이언트발 요청 주입 — prompt 처리 중 id 있는 요청 1건을 송신해 -32601 응답 수신을 검증(REQ-013b), (b) 후행 메타데이터 — 알림을 응답 뒤에 방출해 유예 드레인을 검증(REQ-012). 픽스처 빌더는
`tests/fixtures/kirocrew/build.py`(합성 샤드 생성 — 기존 픽스처 모듈 관례).

## 리스크와 완화

- **kirocrew 샤드 스키마 변동**(업스트림 활발): 어댑터는 `.get` + 강제 변환
  일변도, 미지 키 무시 — 깨진 레코드는 n_skipped_lines로 공시. 스키마 정본은
  이 문서 §배경 2에 스냅샷으로 기록(2026-08-05, kirocrew 0.1.2).
- **ACP 프로토콜 변동**: protocolVersion 고정 문자열 — initialize 실패는 곧
  chat 폴백이므로 파손 모드가 안전(현행 동작 회귀).
- **자동 탐지의 의외성**(사용자 모르게 kirocrew 절 등장): 머리말에 "자동
  탐지: <경로>" 공시로 완화 — 원치 않으면 `--kirocrew-usage`를 빈 값이 아닌
  존재하지 않는… ⇒ 억제 스위치가 필요하면 `--no-kirocrew` 플래그를 플랜에서
  추가 검토(Could).
- **라벨링 크레딧의 이중 계상 오해**: labeling_cost는 boundaries 메타 전용 —
  kiro-stats/stats.json 집계에 절대 합산되지 않는다(기존 REQ-023 분리 원칙의
  연장, 문구 계약 유지).
- **CI에 kiro-cli 부재**: ACP 경로 테스트는 전부 스텁 — 실 kiro-cli 의존
  테스트 없음(현행 관례).
- **protocolVersion 문자열 vs 공개 스펙 정수**: kiro-cli 구현은 문자열
  "2025-08-22"를 수용(실기기 PoC 확정, kirocrew도 동일 값). 공개 ACP 스펙(정수)
  과의 괴리는 kiro-cli 업스트림 변동 리스크 — initialize 실패는 chat 폴백이라
  파손 모드는 안전하고, 캡처 픽스처가 값 드리프트를 가시화한다.

## 리뷰 기록 (2026-08-05, 3-벤더)

Sonnet(본)·Gemini·Sonnet(Cursor 인증 실패 폴백). 판정: 전 항목 채택, 기각 0.
반영: 테스트 헤르메틱 격리(autouse KIROCREW_HOME 고정 — 폴백 critical), 자동
탐지 게이트를 유효 레코드 ≥1로 확정, 빈 디렉터리 셀 2종 추가(K-3b/K-4b),
REQ-012 선례 구분 근거, "원장"→"사용량 로그" 명칭(용어 충돌), cost_usd
provider_reported 라벨, apply_profile_paths 키 목록 명시, labeling_cost 전
러너 존재(unavailable), --runner kiro도 ACP, initialize 계약 실측
확정+캡처 픽스처, 클라이언트발 요청 -32601 거부, cwd 임시 디렉터리·사용량
로그 오염 없음 근거, 스킵 카운터 줄/샤드 분리, 스텁 ACP 서버 계약 구체화,
source_dir 절대경로.

## 증분 1 — kirocrew-polish (2026-08-05)

머지된 본편(REQ-001~019) 위의 소규모 증분이다. 동기 2건: ① 자동 탐지가
옵트아웃 없이 리포트를 바꾸는 정책의 균형추(`--no-kirocrew` — 본편 리스크
절에서 Could로 미룬 항목의 확정), ② 최종 리뷰 트리아지에서 식별된 이중 과금
회계 공백(ACP가 턴을 과금한 **후** 실패하면 chat 폴백이 두 번째 과금 턴을
돌리는데 `labeling_cost`는 `{"source":"unavailable"}`뿐이라 ACP 시도 사실이
소실된다). 부수 정리(문서 1줄·러너북 주기·내부 rename·기형 응답 가드)를
같은 증분에 동승시킨다.

### 5. `--no-kirocrew` 자동 탐지 억제 (kiro-stats)

- `kiro-stats --no-kirocrew` → kirocrew 사용량 로그 **자동 탐지를 억제**한다.
  결과는 "부재"와 동일: 리포트·stats.json 양쪽에서 kirocrew 관련 내용이 전부
  빠진다(기존 골든과 byte 동일 경로).
- **명시 소스와의 상호작용 — 두 사례를 구분한다**:
  - CLI `--kirocrew-usage`와 동시 지정: **exit 2 모순 처리**. 같은 명령줄에서
    "이 디렉터리를 써라"와 "쓰지 마라"를 동시에 선언한 것은 설정 오류다(exit
    규약: 설정 2). stderr 사유 1줄.
  - 프로파일 `[paths] kirocrew_usage`만 선언된 경우: **CLI가 이긴다** —
    억제가 적용되고 프로파일 키는 무시된다. 기존 확립 우선순위("CLI 인자가
    프로파일보다 우선")의 일관 적용이며, 공유 프로파일을 쓰되 이번 실행만
    끄고 싶은 사용자의 실사용 경로다.
- 미지정 시 현행 동작 그대로(자동 탐지 디폴트 불변).
- **구현 순서 제약(리뷰 반영)**: 모순검사(exit 2)는 `apply_profile_paths`
  (프로파일 병합) **이전**, 인자 파싱 직후에 수행해야 한다 — 병합 후에는
  `args.kirocrew_usage`가 CLI 명시 유래인지 프로파일 유래인지 구분할 수 없어
  K-15(CLI 승)가 잘못 exit 2로 떨어진다.
- **적용 범위(리뷰 반영)**: 이 플래그는 **kiro-stats의 사용량 로그 자동
  탐지만** 억제한다 — `tokenstats-segment`의 ACP-우선 라벨링(실제 크레딧을
  소비하는 쪽)에는 영향을 주지 않는다. 그쪽 옵트아웃(예: `--no-acp`)은 후속
  후보로 requirements 명시 배제에 기록한다. guide/도움말에 이 범위를 명시한다.

### 6. 이중 과금 회계 (`labeling_cost.acp_attempted`)

- `boundaries.json`의 `labeling_cost`에 `"acp_attempted": true/false` 필드를
  **항상** 추가한다:
  - ACP 성공: `{credits, turn_duration_ms, context_usage_pct,
    source:"acp_metering", acp_attempted: true}`.
  - kiro 러너 chat 폴백: `{"source":"unavailable", "acp_attempted": true}` —
    ACP 턴이 이미 과금됐을 수 있음을 기계 판독 가능하게 보존한다.
  - kiro 외 러너: `{"source":"unavailable", "acp_attempted": false}`.
- stderr 폴백 문구를 조정한다: "kiro ACP 불가(<사유>) — kiro-cli chat 폴백,
  라벨링 비용 실측 불가(ACP 턴이 이미 과금됐을 수 있음)". 본편 REQ-015의
  문구("라벨링 비용 실측 없음")를 **개정**하는 것이며, 기존 문구 단언
  테스트는 새 문구로 갱신한다.
- 합산 금지 원칙 불변 — labeling_cost는 boundaries 메타 전용. stats.json
  음성 통제(본편 REQ-010의 정직 게이트 관례)에 `"acp_attempted"` 문자열
  부재 단언을 추가한다(리뷰 반영).
- **exit 3 경로(리뷰 반영)**: ACP·chat 모두 실패하면 boundaries.json 자체가
  생성되지 않으므로 labeling_cost/acp_attempted는 적용 대상 외다.

### 7. 동승 정리 (요구사항 비대상 — plan 태스크로만 추적)

- guide §11에 ACP 경로 최악 대기 1줄(ACP 300초 + chat 폴백 300초 ≈ 600초).
- guide §11 재캡처 러너북에 주기 명시(분기 1회 수동 재캡처 권고) — 캘린더
  등록 대신 문서 명시(가벼운 쪽 선택).
- `tokenstats/kiro/crew_ledger.py::load_records(dir)` 파라미터명 `usage_dir`
  rename(내장 `dir` 셰이딩 제거) + `tests/fixtures/kirocrew/build.py::
  write_shards` 동일 — 외부 관측 행위 불변(키워드 호출부 부재 확인 전제).
- `acp_runner._wait_response`: 대상 id 프레임에 `result`/`error` 둘 다 없는
  기형 응답 → 대기 지속 대신 **즉시 RunnerFailed**(파손 모드는 어차피 chat
  폴백이라 안전). **분류 정정(리뷰 반영)**: 이 변경은 "외부 관측 행위
  불변"이 아니라 **지연시간 개선**이다 — 현재는 전체 타임아웃(300초)까지
  대기 후에야 실패하지만 변경 후 즉시 실패한다. 최종 결과(RunnerFailed →
  chat 폴백)와 기존 REQ-013 실패 계약 범위는 불변인 narrow edge라 별도
  REQ는 만들지 않되, 단위 테스트가 **즉시 실패**(타임아웃 대기 없음)를
  단언한다.

### 증분 1 E2E / 수용 테스트 명세

| ID | 시나리오 | 기대 |
|---|---|---|
| K-13 | `--no-kirocrew` + 기본 위치에 유효 레코드(KIROCREW_HOME 픽스처) | 자동 탐지 미발동 — 리포트·JSON에 kirocrew 없음, exit 0 |
| K-14 | `--no-kirocrew --kirocrew-usage <dir>` 동시 지정 | exit 2 + 모순 사유 |
| K-15 | `--no-kirocrew` + 프로파일 `[paths] kirocrew_usage` | 억제 적용(CLI 승) — kirocrew 없음, exit 0 |
| K-16 | ACP 실패 → chat 폴백 성공 | labeling_cost == {"source":"unavailable","acp_attempted":true} + 새 stderr 문구 |
| K-17 | claude 러너(비-kiro) | labeling_cost == {"source":"unavailable","acp_attempted":false} |
| K-18 | ACP 성공 | labeling_cost.acp_attempted == true(기존 키 불변) |
| K-19 | 문서 게이트 | guide §11에 --no-kirocrew·acp_attempted·최악 대기·재캡처 주기 문자열 존재 **+ 구 stderr 문구("라벨링 비용 실측 없음") 부재 + profile-schema.md의 --no-kirocrew 상호작용 문구 존재**(리뷰 반영 — 기존 test_kc_req019 확장으로 잠근다) |

### 증분 1 리뷰 기록 (2026-08-05, 3-벤더)

Sonnet(본)·Gemini 3.5 Flash(High)·Sonnet(Cursor 인증 실패 폴백 — 상습).
판정: Gemini 5건 전부 기각(전부 "스펙에 있는데 코드 미구현" 유형 — 증분 1은
구현 전 스펙이므로 결함이 아니라 Task 7/8의 작업 목록 그 자체; 단 구현 대상
파일·라인 실측 대조는 유효). Sonnet 본 6건 채택: REQ-014 키 집합 단언 회귀
명시(critical), K-19 태스크 연결, 커버리지 분모 19→21, 모순검사의
apply_profile_paths 이전 수행 명시, _wait_response 가드 "지연시간 개선"
재분류, REQ-016 개정 표식. Sonnet 폴백 6건 채택: --no-kirocrew 적용 범위
비대칭 명시(+segment ACP 옵트아웃 후속 후보), guide 구 stderr 인용 전체
교체+부재 단언, profile-schema 문구 게이트, 가드 재분류(중복), exit 3 경로
명시, REQ-010 음성 통제에 acp_attempted 확장. 기각 0(Sonnet 계열).
