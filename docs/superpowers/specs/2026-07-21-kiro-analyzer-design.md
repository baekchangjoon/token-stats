# Kiro CLI 단계/암 분석기 설계 (서브프로젝트 1)

- 작성일: 2026-07-21 (개정: 3-벤더 리뷰 반영)
- 대상: Kiro CLI(구 Amazon Q Developer CLI)의 대화 데이터로 Claude Code 실험과
  동등한 단계/암/산출물 구조 + 비용 분석
- 선행 스파이크: `tokenstats/core/kiro.py`, `tokenstats/stage/parse.py::parse_sequence`
  (커밋 `5a5733b`). **주의: 스파이크의 fixture·테스트는 plan_credit에 가짜 토큰을 채워
  이 문서 §3의 핵심 결함을 은폐한다 — 구현 시 §3·§6대로 교정 대상이다(리뷰 I1).**

## 0. 분해 맥락 (이 문서는 2개 중 첫 번째)

전체 목표는 5개 서브시스템이라 단일 spec에 크다. 2단 분해하고 이 문서는
**서브프로젝트 1(분석기, 크레딧 0)** 만 다룬다.

| 서브프로젝트 | 내용 | 크레딧 | 이 문서 |
|---|---|---|---|
| **1. 분석기 foundation + 두 분석기** | SQLite+원장 → 구조/비용 분석. fixture로 전량 테스트 | **0** | ✅ 대상 |
| 2. 실험 러너 + 프로토콜 | 3암 프롬프트 저작 + kiro-cli 구동 + stderr 크레딧 캡처 + conversation 조인 | 실비 | ❌ 별도 spec |

순서 이유: **분석 파이프라인을 fixture로 검증한 뒤에야 러너가 실비 크레딧을 쓴다.**
접점은 데이터 계약(§4): SQLite conversations + `run_ledger.jsonl` + `conversation_id` 조인.

## 1. 실측으로 확정된 전제 (설계의 토대)

로컬 Kiro DB + 실제 kiro-cli 구동 + 오픈소스(`aws/amazon-q-developer-cli`)로 검증.

1. **저장 위치·구조**: `~/Library/Application Support/kiro-cli/data.sqlite3`,
   `conversations_v2 (key=프로젝트경로, conversation_id, value=JSON)` 1행/대화.
   `value.history[] = {user, assistant, request_metadata}`, `value.model_info`.
2. **메시지 형태** (오픈소스 `message.rs` 검증):
   - `user.content` = `{Prompt:{prompt}}` | `{ToolUseResults:{tool_use_results:[...]}}`
   - `assistant` = `{Response:{message_id,content}}` | `{ToolUse:{message_id,content,tool_uses:[{name,args,...}]}}`
   - 도구: `execute_bash`(→Bash, 마커 echo), `fs_write`(→Write, 산출물), `use_subagent`(→Task).
3. **토큰 스키마 — 두 버전 관측** (리뷰 I6): `request_metadata`의 토큰 필드가 Kiro 버전에 따라
   `input_tokens` **또는** `uncached_input_tokens`로 온다(`_usage_from_metadata`가 폴백 처리).
   나머지: `output_tokens`, `cache_read_input_tokens`, `cache_write_input_tokens`(=Claude의
   `cache_creation`). 매핑은 그 폴백을 제외하면 Claude usage와 대응.
4. **⚠️ plan_credit 모드는 토큰을 저장하지 않는다** (실측 재확인: 실제 0.03 크레딧을 쓴
   진짜 턴 + 로컬 대화 전수에서 5개 토큰 필드가 모두 `null`). 크레딧(`▸ Credits: 0.02`)은
   **런타임 stderr에만** 뜨고 영속화 안 됨. **→ plan 모드엔 토큰이 없으므로 토큰·USD 분석
   자체가 성립하지 않는다. 이 사실이 §3의 근간이다.**
5. **bedrock_token 모드는 로컬에 데이터가 없다** — 토큰이 저장될 것으로 추정하나 **미검증**.
6. **과금모드 신호**: `model_info.rate_unit=="Credit"` → plan_credit(확정);
   구체 Anthropic/Bedrock `model_id`(`anthropic`/`claude`/`us.`/`eu.` 등) → bedrock_token(추론);
   그 외 → **unknown**(`detect_billing`이 실제로 반환 — 리뷰 I2/I4).
7. **기존 Kiro 실험 원장 스키마** — `legacy-repo-rv3/kiro-cost-diagnosis-prompt.md`
   (이 워크트리 밖 읽기전용 참조 — 발췌를 §4에 인용). 마커를 안 쓰고 에이전트가
   `diagnostics/run_ledger.jsonl`에 유닛별 JSON을 append하는 **원장 방식**. 암 = `flat_opus |
   subagent_per_endpoint | subagent_batched`. `credits_reported`/토큰 필드는 null(Layer B,
   사후 조인) — §1.4 실측과 일치. **원장이 `stage`·`endpoints`·`output_chars`까지 담아,
   마커 없이도 단계·EP·산출물규모 분석이 가능하다**(리뷰 C1/C2 — 아래 §4).

8. **[미해결 전제 — 구현 착수 전 해소] 서브에이전트 조인 카디널리티** (리뷰 만장일치 지적):
   `use_subagent` 호출이 (a) 별도 `conversations_v2` 행(고유 conversation_id)을 만드는지,
   (b) 오케스트레이터 대화의 `history[]`에 중첩 tool_use로 들어가는지 **미확정**. 로컬에
   멀티에이전트 run이 없고 오픈소스 코드검색도 비었다. `kiro.py`가 `use_subagent`를 일반
   tool_use로 매핑하는 정황은 (b)를 시사하나 확증 아님. **이것이 subagent_* 암(이 프로젝트의
   주 타깃)의 role=subagent 원장 줄을 SQLite에 조인할 수 있는지를 가른다.** §4는 두 경우
   모두에 견고하게 설계하고, 구현 첫 task가 실데이터(서브프로젝트 2의 최초 run 1건) 또는
   심화 소스조사로 이를 확정한다.

## 2. 아키텍처 (기존 core 프리미티브 재사용)

```
[Kiro SQLite conversations_v2] ─┐
                                ├→ core/kiro.py (리더 + 과금인지)   ← 스파이크 승격
[run_ledger.jsonl (+credits)] ──┘       │ 캐논 시퀀스 · 빌링모드 · conversation_id 조인
                                        ▼
   ledger 분석기 (주: 두 모드 공통)          marker 분석기 (보조: 트랜스크립트 세부)
   원장 → arm·role·stage·EP·char·크레딧      SQLite 트랜스크립트 → 단계·산출물유형
                                            토큰 USD는 **bedrock 모드에서만**
        └── 재사용: tokenstats.core.{pricing,stats,classify,ledger,elasticity},
                    tokenstats.stage.parse.parse_sequence  ← parse_sequence는 stage 패키지 (리뷰 I5/6)
```

**모듈 경계 정정** (리뷰 지적): 재사용 모듈은 `tokenstats.core.{pricing,stats,classify,ledger}`
와 `tokenstats.stage.parse.parse_sequence`다 — `parse_sequence`·`marker`는 core가 아니라
`stage` 패키지에 있다. `ledger` 로딩은 **기존 `core/ledger.py::load_ledger`를 재사용**하고
Kiro 전용 파싱을 새로 만들지 않는다(리뷰 C5). `elasticity`는 이번 범위에서 사용처가 없으면
쓰지 않는다(YAGNI).

**정직한 재사용 경계**: 두 분석기는 core 프리미티브를 재사용하되 **집계·렌더는 Kiro 전용
신규**다. 특히:
- 기존 stage_stats의 **snapshot 디렉터리 글롭 기반 대사**(조용한 생략 탐지)는 Kiro에
  snapshot 디렉터리가 없어 **이식하지 않는다**(reconcile.py 확인 — 산출물 증거를 run 디렉터리
  글롭으로 셈). Kiro 산출물은 트랜스크립트의 `fs_write`.
- 기존 원장은 `variant`·`role`을 **이미** 갖는다(공통); Kiro가 새로 더하는 필드는
  `conversation_id`·`credits`·`context_shared_chars`·`context_variable_chars` 정도다(리뷰 I5).

## 3. 과금모드별 비용 레이어 (핵심 — 리뷰 만장일치 CRITICAL 반영)

**세 벤더가 만장일치로 지적한 결함**: plan 모드는 토큰이 null인데(§1.4), `_usage_from_metadata`가
null→0으로 뭉개고 `parse_sequence`가 매 턴 `msg_cost`를 넣어 **단계별 $0.00을 '측정된 USD'처럼**
렌더한다. 스파이크 fixture·테스트가 가짜 토큰을 채워 이를 은폐한다. 이 저장소 철학(조용한
왜곡/생략 금지)이 정확히 금지하는 실패 모드다.

| 모드 | 토큰 | 비용 표현 | 입도 | $ 열 |
|---|---|---|---|---|
| **plan_credit** (실측: 토큰 없음) | 없음 | **크레딧** (per-run, 원장/러너) | per-run만 | **렌더 금지** |
| **bedrock_token** (미검증) | 있음(가정) | 토큰×단가 → `msg_cost` | per-turn → 단계 분해 | 렌더 |
| **unknown** (리뷰 I2/I4) | 불명 | **비용 계산 생략** | — | 금지 + 사유 명시 |

**정직 게이트 (구체 규칙)**:
1. **`usage_or_none(rm)`** 신설: `request_metadata`의 토큰 필드가 **전부 None이면 `None` 반환**
   (0이 아니라 "미측정"으로 구분). 기존 `_usage_from_metadata`의 null→0은 이 상위에서
   미측정 판정에 씀.
2. **marker 분석기는 billing이 plan_credit(또는 unknown)이면 per-turn $·토큰 열을 아예
   렌더하지 않는다** — 단계·산출물 구조 카운트 + per-run 크레딧(원장)만. `msg_cost`는
   **bedrock_token 경로에서만** 호출한다.
3. **`resolve_model('auto')`는 sonnet으로 폴백**하므로(리뷰 I1), 설령 토큰이 있어도 model이
   `auto`면 단가가 부정확 — bedrock 경로에서 model이 구체 Claude id일 때만 USD를 신뢰.
4. bedrock의 "실 USD"는 **cross-region inference(us./eu. 프로파일)에 ~10% 서차지**가 붙을
   수 있어(리뷰 I5) "실 USD(리전 서차지 미반영, 근사)"로 라벨.

`core/kiro_cost.py` (함수명 `cost_basis` 금지 — `detect_billing`이 이미 그 키를 반환, 리뷰 C7):
- `cost_policy(billing) -> {"unit": "credit"|"usd"|"none", "granularity": "per_run"|"per_turn"|None, "render_usd": bool, "note": str}`
- plan_credit → `{unit:credit, granularity:per_run, render_usd:False}`
- bedrock_token → `{unit:usd, granularity:per_turn, render_usd:True, note:"리전 서차지 미반영"}`
- unknown → `{unit:none, render_usd:False, note:"과금모드 판정 불가"}`
- **mixed (최종 리뷰 I1 — CLI 파생 상태)**: `detect_billing`이 반환하는 값이 아니라, CLI가
  조인된 대화들의 billing 모드가 2종 이상일 때 부여하는 렌더링 억제 상태. `cost_policy`의
  기본 분기가 `render_usd=False`로 흡수한다(거짓 $0 누출·실비 조용한 누락 방지). CLI는 동시에
  `warnings[]`에 혼합 사실을, `limits[]`에 `mixed_billing_modes`를 남긴다. 단일 모드는 무영향.

## 4. 데이터 계약 (`run_ledger.jsonl`) — 실제 스키마로 정렬 (리뷰 C1 CRITICAL)

서브프로젝트 2가 생산할 것을 서브프로젝트 1은 **fixture로 선공급**. `kiro-cost-diagnosis-prompt.md`
**실제 필드명**을 정본으로 하고, 조인·크레딧 필드만 확장한다:

```jsonc
{
  "schema_version": 1,                       // ← 신규(리뷰 I3): 서브프로젝트 2와 드리프트 방지
  "run_id": "flat_opus-01",
  "variant": "flat_opus | subagent_per_endpoint | subagent_batched",
  "role": "orchestrator | subagent",
  "stage": "env_analysis | test_gen | data_query | stub_gen | null",   // 원장이 단계 제공
  "agent_name": "string",
  "model_requested": "string", "model_resolved": "string | unknown",
  "endpoints": ["/path"], "endpoint_count": 0,                          // 원장이 EP 제공
  "ts_start_epoch": 0, "ts_end_epoch": 0,
  "context_shared_chars": 0, "context_variable_chars": 0, "output_chars": 0,
  "credits_reported": null,                  // 에이전트는 못 봄(Layer B) → 아래 credits로 조인
  "input_tokens": null, "output_tokens": null,
  "cache_read_tokens": null, "cache_write_tokens": null,
  "notes": "string",
  // ── 서브프로젝트 1이 더하는 확장 필드 (러너가 채움) ──
  "conversation_id": "56e736a9-...",         // SQLite↔원장 조인 키
  "credits": 0.42                            // plan_credit: 러너가 stderr에서 캡처.
                                             //   bedrock_token 런에서는 null/생략(리뷰 I3)
}
```

- **조인**: `conversation_id`가 SQLite `conversations_v2` 행과 매칭. 부재/불일치면 정직한 진단.
- **서브에이전트 조인**(§1.8 미해결): (a) 별도 conversation_id면 role=subagent 줄을 그 대화에
  1:1 조인. (b) 중첩이면 role=subagent 줄은 오케스트레이터 conversation_id를 공유하고
  트랜스크립트 내 `use_subagent`(Task) 블록으로 대응 — 구현 첫 task가 확정 후 조인 로직 확정.
- `credits`는 **plan_credit에서만** 의미. bedrock 런은 토큰으로 비용을 내므로 credits=null.

## 5. 산출물 (파일 구조 + 테스트)

```
tokenstats/
  core/kiro.py            # 리더+과금인지 (스파이크 승격, usage_or_none 추가)
  core/kiro_cost.py       # cost_policy(billing) — 모드별 비용 정책
  kiro/
    __init__.py
    ledger_join.py        # core.ledger.load_ledger 재사용 + conversation_id 조인·검증
    ledger_view.py        # 원장 분석기: arm·role·stage·EP·char·크레딧
    marker_view.py        # 마커 분석기: SQLite 트랜스크립트 단계·산출물(+bedrock 토큰 USD)
    report.py             # 두 분석 합성 (표 + machine-readable limits[], 산문 없음)
    stats_json.py         # kiro-stats용 stats.json (docs/stats-json-contract.md 준수)
  cli_kiro.py             # 콘솔 스크립트 kiro-stats
tests/
  fixtures/kiro/          # 스키마 충실 SQLite fixture 빌더 (proof/kiro_fixture.py 승격·교정)
                          #   plan_credit: 토큰 필드 전부 null (§1.4 충실)
                          #   bedrock_token: 토큰 채움 + 구체 model_id
                          #   unknown: rate_unit·model_id 모두 불명
  unit/                   # kiro_cost·ledger_join·marker_view·ledger_view·usage_or_none
  e2e/                    # E2E-1~7 대응
```

CLI:
```
kiro-stats --db <sqlite> --ledger <jsonl> --out <md>
           [--json <f>] [--endpoints <f>] [--conversations <id,...>]
```
`--endpoints`(리뷰 I2/C4): marker 분석기의 `parse_sequence(seq, ep_keys)`에 EP 키 공급.
부재 시 EP 교차보정 비활성 + 그 사실을 리포트에 명시(조용한 비활성 금지). 원장이 이미
`endpoints`를 담으므로 ledger 분석기는 그것을 씀.

**출력 규칙 (리뷰 Gemini2 — 산문 금지)**: 리포트는 **표·수치·machine-readable `limits[]`만**.
"plan 모드 단계별 크레딧 분할 불가", "bedrock 리전 서차지 미반영", "과금모드 unknown" 같은
한계는 **해석 산문이 아니라 `limits[]` 항목**(기계 판독)으로 낸다. 인과 해석은 이 도구가
내지 않는다(기존 token-stats 철학 계승).

### 5.1 stats.json 계약 (리뷰 Gemini1/C6)

`docs/stats-json-contract.md`를 확장. 최소 봉투: `schema_version`, `tool:"kiro-stats"`,
`dataset`(db·ledger 경로), `billing`(모드별 자동인지 결과), `views.{ledger, marker}`
(각 `rendered`/`skipped_reason`), `warnings[]`, `limits[]`(모드별 한계). plan 모드 뷰는
`cost_usd` 키를 아예 두지 않는다(존재하면 0으로 오독되므로).

## 6. E2E / 수용 테스트 (완료 정의) — null-token fixture로 정직 게이트 검증

최고 실현가능 E2E = `kiro-stats` CLI를 fixture에 실행해 리포트·JSON을 검사하는 블랙박스. 크레딧 0.

| ID | 시나리오 | 판정 |
|---|---|---|
| E2E-1 | **토큰 전부 null**인 plan_credit SQLite(마커+fs_write) + 원장 | exit 0, 단계·산출물 구조 렌더, **$·토큰 열 부재**, per-run 크레딧만 |
| E2E-2 | 원장(variant/role/stage/EP/char) fixture | ledger 분석기가 arm·role·**stage·EP**·char·크레딧 렌더. 산출물**유형**(SQL/TestCode)은 marker 전용임을 명시 |
| E2E-3 | bedrock_token fixture(토큰 채움, 구체 model_id) | 토큰 USD를 msg_cost로 per-turn 단계 분해. `inferred=True` + "리전 서차지 미반영" limits 표기 |
| E2E-4 | **음성 통제**: plan_credit(토큰 null)에서 리포트·JSON에 $0.00/cost_usd가 **나타나지 않음** | 나타나면 실패. 단계별 크레딧도 없음 |
| E2E-5 | 원장 부재 / conversation_id 불일치 | exit 2 + 정직한 진단(조용한 실패 금지) |
| E2E-6 | 빌링모드 자동인지 | plan(확정)/bedrock(추론)/**unknown** 정확 분류 |
| E2E-7 | **unknown** 모드 fixture | 비용 계산 생략 + 사유 limits 표기, exit 0 |

## 7. 범위 밖 (YAGNI / 서브프로젝트 2)

- kiro-cli 실제 구동·크레딧 캡처·conversation_id 기록 — **서브프로젝트 2**.
- 3암 실험 프롬프트 저작(마커+원장 지침) — 서브프로젝트 2.
- snapshot 기반 대사 — Kiro엔 snapshot 없음. 이식 안 함(§2).
- bedrock 모드 실데이터 검증 — 로컬에 없음. 설계·fixture만.
- 골든 md 회귀(리뷰 C10): Kiro 도구는 fixture E2E로 검증하되, 결정적 리포트면
  `tests/golden/kiro-stats.*.md`도 추가한다(기존 관례 계승). 구현 시 확정.

## 8. 위험

| 위험 | 완화 |
|---|---|
| plan 모드 토큰 null→0이 '측정된 $0'으로 렌더 (리뷰 만장일치 CRITICAL) | §3 정직 게이트 + E2E-4 음성 통제 + null-token fixture |
| 스파이크 fixture/테스트가 가짜 토큰으로 은폐 | 구현 첫 task가 fixture를 §1.4대로 null 교정 |
| 서브에이전트 조인 카디널리티 미확정 (§1.8) | 구현 첫 task가 실데이터/소스로 확정 후 §4 조인 확정 |
| bedrock 형태·단가를 지어냄 | fixture는 오픈소스 struct 기준, `inferred=True`, 리전 서차지 근사 라벨. 실데이터로 재검증 전 추정 표기 |
| 두 spec(서브1/2) 원장 스키마 드리프트 | §4에 `schema_version` + 서브프로젝트 2 spec이 이 계약을 준수 대상으로 인용 |
| 외부 저장소(legacy-repo-rv3) 참조 재검증 불가 | §4에 실제 필드 발췌 인용 — 이 문서 자족적으로 정본 보유 |
