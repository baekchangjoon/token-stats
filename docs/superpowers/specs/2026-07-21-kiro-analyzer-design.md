# Kiro CLI 단계/암 분석기 설계 (서브프로젝트 1)

- 작성일: 2026-07-21
- 대상: Kiro CLI(구 Amazon Q Developer CLI)의 대화 데이터로 Claude Code 실험과
  동등한 단계/암/산출물 토큰·비용 분석
- 선행 스파이크: `tokenstats/core/kiro.py`, `tokenstats/stage/parse.py::parse_sequence`
  (SQLite→캐논 시퀀스 리더 + 과금모드 자동인지 — 커밋 `5a5733b`)

## 0. 분해 맥락 (이 문서는 2개 중 첫 번째)

전체 목표("Kiro에서 완전한 단계/암 분석 + 러너로 실험 구동")는 5개 서브시스템이라
단일 spec에 크다. 2단 분해하고 이 문서는 **서브프로젝트 1(분석기, 크레딧 0)** 만 다룬다.

| 서브프로젝트 | 내용 | 크레딧 | 이 문서 |
|---|---|---|---|
| **1. 분석기 foundation + 두 분석기** | SQLite+원장 → 단계/암/산출물/비용 분석. fixture로 전량 테스트 | **0** | ✅ 대상 |
| 2. 실험 러너 + 프로토콜 | 3암 프롬프트 저작 + kiro-cli 구동 + stderr 크레딧 캡처 + conversation 조인 | 실비 | ❌ 별도 spec |

순서 이유: **분석 파이프라인을 fixture로 검증한 뒤에야 러너가 실비 크레딧을 쓴다.**
둘은 데이터 계약(SQLite conversations + `run_ledger.jsonl` + `conversation_id` 조인)에서 만난다.

## 1. 실측으로 확정된 전제 (설계의 토대)

이 세션에서 실제 로컬 Kiro DB + 실제 kiro-cli 구동 + 오픈소스(`aws/amazon-q-developer-cli`)로
검증한 사실. 설계 전체가 여기 근거한다.

1. **저장 위치·구조**: `~/Library/Application Support/kiro-cli/data.sqlite3`,
   테이블 `conversations_v2` — `(key=프로젝트경로, conversation_id, value=JSON)` 1행/대화.
   `value.history[] = {user, assistant, request_metadata}`, `value.model_info`.
2. **메시지 형태** (오픈소스 `message.rs` 검증):
   - `user.content` = `{Prompt:{prompt}}` | `{ToolUseResults:{tool_use_results:[...]}}`
   - `assistant` = `{Response:{message_id,content}}` | `{ToolUse:{message_id,content,tool_uses:[{name,args,...}]}}`
   - 도구: `execute_bash`(=Bash, 마커 echo), `fs_write`(=Write/Edit, 산출물), `use_subagent`(=서브에이전트).
3. **토큰 스키마**: `request_metadata`에 `MetadataUsage`(input_tokens|uncached_input_tokens,
   output_tokens, cache_read_input_tokens, cache_write_input_tokens) — Claude usage와 1:1.
4. **⚠️ plan_credit 모드는 토큰을 저장하지 않는다** (실측: 실제 0.03 크레딧을 쓴 진짜 턴에도
   토큰 필드가 전부 `null`). 크레딧(`▸ Credits: 0.02`)은 **런타임 stderr에만** 뜨고 영속화 안 됨.
5. **bedrock_token 모드는 로컬에 데이터가 없다** — 토큰이 저장될 것으로 추정하나 미검증.
6. **과금모드 신호**: `model_info.rate_unit=="Credit"` → plan_credit(확정);
   구체 Anthropic/Bedrock `model_id` → bedrock_token(추론).
7. **기존 Kiro 실험 프로토콜**(`legacy-repo-rv3/kiro-*.md`)은 마커를 안 쓰고
   에이전트가 `diagnostics/run_ledger.jsonl`에 유닛별 JSON을 append하는 **원장 방식**이다.
   암 = `flat_opus | subagent_per_endpoint | subagent_batched` (3종). 이미 "credits/tokens는
   에이전트가 볼 수 없으니 null, 사후 조인" 이라 명시 — 위 4·5 실측과 일치.

## 2. 아키텍처 (3층, 기존 core 재사용)

```
[Kiro SQLite conversations_v2] ──┐
                                 ├─→ core/kiro.py (리더 + 과금인지)   ← 스파이크 승격
[run_ledger.jsonl + credits] ────┘        │ 캐논 시퀀스 · 빌링모드 · conversation_id 조인
                                          ▼
        ┌─────────────────────────────────┴──────────────────────────┐
   marker 분석기 (stage 계열)                    ledger 분석기 (token 계열)
   SQLite 트랜스크립트 마커→단계·산출물          run_ledger→arm·role·산출물유형
   + per-run 크레딧(러너 공급)                   + 조인된 크레딧
        └──────── 공유 core: pricing · stats · classify · marker · parse_sequence · elasticity
```

**정직한 재사용 경계**: 두 분석기는 core 프리미티브를 재사용하지만 **집계·렌더는 Kiro 데이터
형태에 맞춘 신규 코드**다 — 기존 stage_stats/token_stats CLI를 그대로 겨누지 않는다. 이유:

- 기존 stage_stats는 `CELLS`·rep·endpoints·**snapshot 디렉터리 글롭**(대사=조용한 생략 탐지)에
  결합. Kiro엔 snapshot 디렉터리가 없다(산출물은 트랜스크립트의 `fs_write`). 따라서
  **snapshot 기반 대사는 이식하지 않는다** — fs_write 산출물 기반 귀속만.
- 기존 token_stats 원장 스키마(per_endpoint/script_driven)와 Kiro 원장 스키마
  (variant/role/char_shared/char_variable)가 다르다 → Kiro 전용 집계.

## 3. 과금모드별 비용 레이어 (핵심 — 실측 반영)

| | plan_credit (실측: 토큰 없음) | bedrock_token (미검증, 설계만) |
|---|---|---|
| 비용 단위 | **크레딧** (원장/stderr) | 토큰×단가 → `pricing.msg_cost` 실 USD |
| 입도 | **per-run(=per-conversation)만** | per-turn → 단계별 분해 가능 |
| 토큰 | 없음 (SQLite null) | `request_metadata`에 존재(가정) |

**정직 규칙 (조용한 생략/거짓 금지 — 기존 도구 철학 계승)**:
- plan 모드에서 **단계별 크레딧을 지어내지 않는다.** 단계·산출물은 구조로 보여주되,
  크레딧은 per-run 총액으로만 귀속하고 "이 모드에선 단계별 크레딧 분할 불가"를 리포트에 명시.
- bedrock 판별은 `inferred=True`로 라벨(로컬 미검증).
- token-USD를 plan 모드에서 실비용으로 오표기하지 않는다(크레딧이 실비).

`core/kiro_cost.py`:
- `cost_basis(billing) -> {"unit": "credit"|"usd", "granularity": "per_run"|"per_turn", ...}`
- plan_credit: 크레딧은 원장에서, 토큰 비용 계산 안 함.
- bedrock_token: `msg_cost(usage, resolve_model(model_id))` = 실 USD, per-turn.

## 4. 데이터 계약 (`run_ledger.jsonl`)

서브프로젝트 2(러너)가 생산할 것을 서브프로젝트 1은 **fixture로 선공급**한다. 한 줄:

```jsonc
{
  "run_id": "flat_opus-01",                 // 기존 kiro-cost-diagnosis 스키마
  "variant": "flat_opus | subagent_per_endpoint | subagent_batched",
  "role": "orchestrator | subagent",
  "conversation_id": "56e736a9-...",        // ← 신규: SQLite↔원장 조인 키
  "credits": 0.42,                          // ← 신규: 러너가 stderr에서 캡처 (plan 모드)
  "char_shared": 12000, "char_variable": 3400,
  "ts_start_epoch": 1780000000, "ts_end_epoch": 1780000042,
  "model_resolved": "auto | anthropic.claude-...",
  "notes": ""
}
```

**conversation_id가 조인 키.** 원장이 없거나 conversation_id가 SQLite에 없으면 정직한 진단.

## 5. 산출물 (파일 구조)

```
tokenstats/
  core/kiro.py            # 리더+과금인지 (스파이크 승격 + 테스트 보강)
  core/kiro_cost.py       # 빌링모드 비용 레이어
  kiro/
    __init__.py
    ledger.py             # run_ledger.jsonl 로드·검증·조인
    ledger_view.py        # 원장 분석기 (arm·role·산출물유형)
    marker_view.py        # 마커 분석기 (SQLite 트랜스크립트 단계·산출물)
    report.py             # 두 분석 합성 + 빌링모드 라벨
  cli_kiro.py             # 콘솔 스크립트 kiro-stats
```

CLI:
```
kiro-stats --db <sqlite> --ledger <jsonl> --out <md> [--json <f>]
           [--conversations <id,id,...>]   # 특정 대화만 (기본: 원장의 전부)
```
자동 빌링인지 후 두 분석을 산출. 리포트: arm별 크레딧(중앙값)/토큰, role별, 산출물유형별,
단계 구조, 그리고 **모드별 비용 해석·한계** 명시.

## 6. E2E / 수용 테스트 (완료 정의)

최고 실현가능 E2E = **`kiro-stats` CLI를 fixture에 실행해 리포트를 검사하는 out-of-process
블랙박스**. 크레딧 0.

| ID | 시나리오 | 판정 |
|---|---|---|
| E2E-1 | 마커+fs_write가 있는 plan_credit SQLite fixture + 원장으로 `kiro-stats` | exit 0, 마커 분석기가 단계/산출물 렌더, 크레딧은 per-run으로 귀속 + 한계 명시 |
| E2E-2 | 원장(variant/role/char) fixture로 `kiro-stats` | 원장 분석기가 arm별·role별·산출물유형별 렌더 |
| E2E-3 | bedrock_token fixture(토큰 채움) | 토큰 비용을 msg_cost 실 USD로, per-turn 단계 분해. `inferred=True` 라벨 |
| E2E-4 | plan_credit fixture에서 단계별 크레딧을 요구 | **지어내지 않음** — per-run만, "단계별 크레딧 분할 불가" 명시 |
| E2E-5 | 원장에 없는 conversation_id / 원장 부재 | 정직한 진단 + 비0 종료(조용한 실패 금지) |
| E2E-6 | 빌링모드 자동인지 | plan(rate_unit=Credit, 확정) / bedrock(model_id, 추론) 정확 분류 |

## 7. 범위 밖 (YAGNI / 서브프로젝트 2)

- kiro-cli 실제 구동·크레딧 캡처·conversation_id 기록 — **서브프로젝트 2**.
- 3암 실험 프롬프트 저작(마커+원장 지침) — 서브프로젝트 2.
- snapshot 기반 대사(조용한 생략 탐지) — Kiro엔 snapshot 없음. 이식 안 함(§2).
- bedrock 모드 실데이터 검증 — 로컬에 없음. 설계·fixture만.

## 8. 위험

| 위험 | 완화 |
|---|---|
| plan 모드 토큰 부재를 잊고 토큰 분석을 강요 | §3 정직 규칙 + E2E-4가 per-run 한계를 고정 |
| bedrock 형태를 지어냄 | fixture는 오픈소스 struct 기준. `inferred=True` 라벨. 실데이터로 재검증 전까지 추정 표기 |
| 두 분석기 렌더가 기존 도구와 갈라져 유지보수 부담 | core 프리미티브만 공유, Kiro 집계/렌더는 독립 — 의도된 분리(§2) |
| 서브프로젝트 2 데이터가 계약과 어긋남 | §4 계약을 fixture로 못박고, 러너 spec이 이 계약을 준수 대상으로 인용 |
