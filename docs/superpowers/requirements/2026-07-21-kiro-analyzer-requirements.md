# Kiro 분석기 요구사항명세 (서브프로젝트 1)

> 출처(design spec): `docs/superpowers/specs/2026-07-21-kiro-analyzer-design.md`
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐
> (대상 매트릭스 전부 green). **전 과정 크레딧 소비 0 — fixture 기반.**
> **상태: 17/17 green (100%) 달성 — 매트릭스 §2 참조.**

## 0. 배경 요약

Kiro CLI(구 Amazon Q Developer CLI) SQLite 대화(`conversations_v2`) + `run_ledger.jsonl`을
읽어 단계/암/산출물 구조 + 비용을 분석하는 `kiro-stats` CLI를 만든다. 핵심 제약은 **실측
전제**: plan_credit 모드는 토큰을 저장하지 않으므로($1.4), 토큰·USD 분석이 성립하지 않고
**$·토큰 열을 렌더해서는 안 된다**(정직 게이트). bedrock_token 모드에서만 토큰 비용을 낸다.

실행 인터프리터 `python3.12`, 프로덕션 stdlib-only, 기존 token-stats core 프리미티브 재사용.

---

## 1. 요구사항 목록

### 그룹 A — 리더 & 과금모드 자동인지 (foundation)

#### REQ-001 — Kiro SQLite 대화를 캐논 시퀀스로 읽는다
- 유형: Functional
- 우선순위: Must
- 설명: `conversations_v2`의 `value.history[]`를 `core/transcript.load_sequence`와 동일한
  캐논 시퀀스(`{kind:"a", usage, model, blocks}` / `{kind:"r", text}`)로 변환한다.
  도구 번역: `execute_bash`→Bash, `fs_write`→Write, `use_subagent`→Task.
- 수용기준:
  - Given `fs_write`/`execute_bash` tool_use를 가진 대화,
    When `to_sequence(conv)`를 호출하면,
    Then Bash 블록은 `input.command`, Write 블록은 `input.file_path`+`input.content`를 갖고,
    `ToolUseResults`는 현재 assistant보다 먼저 `{kind:"r"}`로 방출된다.
  - **(use_subagent — 리뷰 I4)** Given `use_subagent` tool_use를 가진 대화,
    When `to_sequence(conv)`를 호출하면,
    Then 그 블록의 `name`이 `"Task"`로 번역된다(원 이름은 `kiro_tool`로 보존).
- 검증 레벨: unit + E2E black-box

#### REQ-002 — 토큰 스키마 이중성을 흡수한다
- 유형: Functional
- 우선순위: Must
- 설명: `request_metadata`의 토큰 필드가 `input_tokens` 또는 `uncached_input_tokens`로
  올 수 있고(버전차), `cache_write_input_tokens`가 Claude의 `cache_creation`에 대응한다.
- 수용기준:
  - Given `uncached_input_tokens=100, cache_write_input_tokens=200`인 rm,
    When 매핑하면, Then `input_tokens=100, cache_creation_input_tokens=200`.
  - Given `input_tokens=111, cache_write_input_tokens=44`인 rm,
    When 매핑하면, Then `input_tokens=111, cache_creation_input_tokens=44`.
- 검증 레벨: unit

#### REQ-003 — 토큰 전부 부재를 '미측정'으로 구분한다 (0이 아님)
- 유형: Functional
- 우선순위: Must
- 설명: 정직 게이트의 근간. `request_metadata`의 5개 토큰 필드가 **전부 None**이면
  `usage_or_none(rm)`이 `None`(미측정)을 반환한다 — 0으로 뭉개지 않는다.
- 수용기준:
  - Given 토큰 필드가 전부 null인 rm (plan_credit 실측 형태),
    When `usage_or_none(rm)`을 호출하면, Then `None`을 반환한다.
  - Given 일부라도 non-null인 rm,
    When 호출하면, Then usage dict를 반환한다.
- 검증 레벨: unit

#### REQ-004 — 과금모드를 자동 인지한다 (plan/bedrock/unknown)
- 유형: Functional
- 우선순위: Must
- 설명: `model_info.rate_unit=="Credit"` → plan_credit(확정, inferred=False);
  구체 Anthropic/Bedrock model_id → bedrock_token(inferred=True); 그 외 → unknown.
- 수용기준:
  - Given `rate_unit="Credit"`, When 판정하면, Then `plan_credit`, `inferred=False`.
  - Given `model_id="anthropic.claude-sonnet-4"`, `rate_unit≠Credit`,
    When 판정하면, Then `bedrock_token`, `inferred=True`.
  - **(리전 프로파일 — 리뷰 I7)** Given `model_id="us.anthropic.claude-sonnet-4-..."`,
    When 판정하면, Then `bedrock_token`(리전 서차지 대상 — REQ-007 limits와 연결).
  - Given `rate_unit="Foo"`, `model_id="mystery"`, When 판정하면, Then `unknown`.
- 검증 레벨: unit + E2E black-box

---

### 그룹 B — 비용 레이어 & 정직 게이트 (핵심)

#### REQ-005 — 모드별 비용 정책을 반환한다
- 유형: Functional
- 우선순위: Must
- 설명: `cost_policy(billing)`(이름 `cost_basis` 금지 — detect_billing이 이미 사용)이
  모드별 `{unit, granularity, render_usd, note}`를 반환한다.
- 수용기준:
  - Given plan_credit, When `cost_policy`를 호출하면,
    Then `unit="credit", granularity="per_run", render_usd=False`.
  - Given bedrock_token, When 호출하면,
    Then `unit="usd", granularity="per_turn", render_usd=True`, note에 리전 서차지 언급.
  - Given unknown, When 호출하면, Then `unit="none", render_usd=False` + 사유.
- 검증 레벨: unit

#### REQ-006 — plan_credit/unknown 모드는 $·토큰 열을 렌더하지 않는다 (음성 통제)
- 유형: Functional
- 우선순위: Must
- 설명: **세 벤더 만장일치 CRITICAL의 봉합.** plan 모드는 토큰이 없으므로 리포트·JSON에
  cost_usd/토큰 열이 나타나면 안 된다(0으로도). `msg_cost`는 bedrock 경로에서만 호출.
- 수용기준:
  - Given 토큰 전부 null인 plan_credit fixture,
    When `kiro-stats`를 실행하면,
    Then 리포트 md와 stats.json 어디에도 `$0.00`·`cost_usd` 키가 **나타나지 않는다**.
  - **(토큰 열도 — 리뷰 I1)** Given 동일 fixture,
    When 리포트·JSON을 검사하면,
    Then `input_tokens`/`output_tokens`/`cache_*` 같은 토큰 필드가 **0으로 렌더되지
    않는다** — 아예 나타나지 않거나 명시적으로 `null`(미측정)로만 나타난다.
    (근본 결함이 null→0 뭉갬이므로 $뿐 아니라 토큰 열의 거짓 0도 금지)
  - Given 동일 fixture,
    When marker 분석기가 단계를 렌더하면,
    Then 단계·산출물 **구조**는 나오되 단계별 비용 열은 없다.
  - **(혼합 과금 — 최종 리뷰 I1)** Given 한 원장에 plan_credit·bedrock_token 대화가
    **혼합**된 데이터셋(어느 순서든),
    When `kiro-stats`를 실행하면,
    Then 과금모드를 대화별로 판정해 2종 이상이면 `mode="mixed"`로 보고 **USD·토큰 렌더를
    강제로 끈다**(거짓 $0 누출·실비 조용한 누락 방지). `warnings[]`에 혼합 사실을,
    `limits[]`에 `mixed_billing_modes` 코드를 남긴다. 단일 모드 데이터셋은 기존 동작 유지.
- 검증 레벨: E2E black-box (음성 통제)
- 비고: `mixed`는 detect_billing이 반환하는 3모드(plan_credit/bedrock_token/unknown)와 별개로
  CLI가 조인 결과에서 **파생**하는 렌더링 억제 상태다. cost_policy의 기본 분기가 이를
  render_usd=False로 흡수한다.

#### REQ-007 — bedrock_token 모드는 토큰 USD를 per-turn으로 낸다
- 유형: Functional
- 우선순위: Should
- 설명: bedrock 모드(토큰 존재)에서 `msg_cost(usage, resolve_model(model_id))`로 per-turn
  USD를 계산해 단계별 분해한다. "리전 서차지 미반영, 근사" limits 표기.
- 수용기준:
  - Given 토큰이 채워지고 model_id가 구체 Claude인 bedrock fixture,
    When `kiro-stats`를 실행하면,
    Then 단계별 cost_usd가 msg_cost 값과 일치하고, limits에 "리전 서차지 미반영"이 있다.
- 검증 레벨: E2E black-box
- 비고: 로컬에 bedrock 실데이터가 없어 fixture로만 검증(설계 §1.5). `inferred=True` 표기.

---

### 그룹 C — 두 분석기

#### REQ-008 — 원장 분석기: arm·role·stage·EP·char·크레딧 집계
- 유형: Functional
- 우선순위: Must
- 설명: `core/ledger.load_ledger`(재사용)로 `run_ledger.jsonl`을 읽어 variant(arm)·role·
  stage·endpoints·context_*_chars·output_chars·credits(plan)로 집계한다. **산출물 유형
  분류(SQL/TestCode)는 원장에 없고 marker 전용**임을 리포트에 명시.
- 수용기준:
  - Given variant/role/stage/endpoints/char 필드를 가진 원장 fixture,
    When `kiro-stats`를 실행하면,
    Then arm별·role별·stage별·EP별·char 집계가 렌더되고, credits(plan)가 조인된다.
  - Given 동일 실행,
    When 산출물 유형을 찾으면,
    Then 원장 뷰엔 유형 분류가 없고 "유형은 marker 분석기 전용"이 명시된다.
- 검증 레벨: E2E black-box

#### REQ-009 — 마커 분석기: SQLite 트랜스크립트로 단계·산출물 구조
- 유형: Functional
- 우선순위: Must
- 설명: SQLite 트랜스크립트의 LEGACY 마커(execute_bash echo)로 단계를, `fs_write` 경로로
  산출물 유형(Classifier)을 귀속한다. `parse_sequence(seq, ep_keys)` 재사용.
- 수용기준:
  - Given 마커+fs_write가 있는 SQLite fixture,
    When `kiro-stats`를 실행하면,
    Then 단계(step3/step4 등)와 산출물 유형(SQL/TestCode)이 렌더된다.
  - Given 마커가 3개 미만인 대화,
    When 마커 분석기가 처리하면,
    Then 그 대화는 실험 run이 아니므로 제외된다(거짓 분석 방지).
- 검증 레벨: E2E black-box + unit

#### REQ-010 — conversation_id로 SQLite↔원장을 조인한다 (서브에이전트 포함)
- 유형: Functional
- 우선순위: Must
- 설명: 원장 줄의 `conversation_id`로 SQLite 대화와 매칭. **서브에이전트 조인은 이
  프로젝트의 주 타깃(subagent_* 암)이므로 role=subagent를 반드시 다룬다.** 카디널리티
  (별도 conversation_id vs 오케스트레이터 대화에 중첩)는 설계 §1.8 미해결 전제 — P0가
  확정하되, **확정 전에도 두 경우 모두 지원하는 코드로 진행**한다(§3 P0 폴백).
- 수용기준:
  - **(orchestrator)** Given role=orchestrator 원장 줄의 conversation_id가 SQLite에 실재,
    When 조인하면, Then 그 대화 구조 + 원장 크레딧이 한 arm/rep로 합쳐진다.
  - **(subagent — 별도 conv_id 케이스)** Given role=subagent 줄이 **자신의 고유
    conversation_id**를 갖는 원장 fixture,
    When 조인하면, Then 그 서브에이전트 대화가 해당 arm의 subagent 유닛으로 1:1 조인된다.
  - **(subagent — 중첩 케이스)** Given role=subagent 줄이 오케스트레이터의 conversation_id를
    **공유**하는 원장 fixture,
    When 조인하면, Then 오케스트레이터 대화의 `use_subagent`(Task) 블록으로 대응되고,
    서브에이전트 유닛이 오케스트레이터 대화 내에서 식별된다.
  - **(미확정 안전)** Given 어느 케이스든,
    When 조인 로직이 카디널리티를 판정하지 못하면,
    Then 조용히 버리지 않고 그 사실을 `warnings[]`에 남긴다(조용한 생략 금지).
- 검증 레벨: E2E black-box
- 비고: 두 subagent 케이스는 fixture로 모두 검증 가능(크레딧 0). P0가 실데이터로
  어느 쪽이 실제인지 확정하면 해당 케이스가 정본이 되고 다른 케이스는 방어로 유지.

---

### 그룹 D — CLI & 계약 & 정직한 실패

#### REQ-011 — kiro-stats CLI가 인자로 동작한다
- 유형: Functional
- 우선순위: Must
- 설명: `kiro-stats --db <sqlite> --ledger <jsonl> --out <md> [--json <f>] [--endpoints <f>]
  [--conversations <id,...>]`. 저장소 루트 가정 없이 임의 경로.
- 수용기준:
  - Given 임의 경로의 db·ledger,
    When `kiro-stats --db … --ledger … --out …`을 실행하면,
    Then 종료코드 0으로 리포트가 `--out`에 생성된다.
- 검증 레벨: E2E black-box

#### REQ-012 — --endpoints 부재 시 EP 교차보정 비활성을 명시한다
- 유형: Functional
- 우선순위: Should
- 설명: marker 분석기의 `parse_sequence`는 ep_keys가 필요하다. `--endpoints` 부재 시 빈
  ep_keys로 동작하되 그 사실(EP 교차보정 비활성)을 리포트에 **명시**(조용한 비활성 금지).
- 수용기준:
  - Given `--endpoints` 없이 실행,
    When stats.json의 `limits[]`를 보면,
    Then 정확한 코드 키 `"ep_cross_correction_disabled"` 항목이 존재한다(리뷰 I9 — 기계판독).
- 검증 레벨: E2E black-box

#### REQ-013 — stats.json이 계약을 따른다
- 유형: Functional
- 우선순위: Must
- 설명: `--json` 산출물이 `docs/stats-json-contract.md`를 확장한 봉투를 따른다:
  `schema_version, tool:"kiro-stats", dataset, billing, views.{ledger,marker}(rendered/
  skipped_reason), warnings[], limits[]`. **plan 뷰는 cost_usd 키를 두지 않는다**(REQ-006).
- 수용기준:
  - Given plan_credit fixture와 `--json <f>`,
    When 실행하면, Then `<f>`가 유효 JSON이고 `schema_version`을 가지며, views에
    `rendered` 필드가 있고, plan 뷰에 `cost_usd` 키가 없다.
  - **(봉투 필드 — 리뷰 I6)** Given 동일 실행,
    When JSON을 검사하면, Then `tool=="kiro-stats"`, `dataset`에 db·ledger 경로,
    `billing`에 모드, `views.{ledger,marker}`에 각 `rendered`(생략 시 `skipped_reason`),
    `warnings[]`·`limits[]`가 존재한다.
- 검증 레벨: E2E black-box

#### REQ-014 — 한계는 machine-readable limits[]로, 해석 산문 없이
- 유형: Non-functional
- 우선순위: Must
- 설명: 도구는 표·수치·`limits[]`만 낸다(기존 token-stats 철학). "plan 단계별 크레딧 분할
  불가", "bedrock 리전 서차지 미반영", "과금모드 unknown" 등은 산문이 아니라 limits 항목.
- 수용기준:
  - Given 어느 모드든 실행,
    When stats.json의 `limits[]`를 검사하면,
    Then 각 한계가 `{"code": "...", "message": "..."}` 형태의 기계판독 항목으로 존재한다.
  - **(산문 부재 — 기계판독, 리뷰 I8)** Given 리포트 md,
    When 표(`|`로 시작)·헤더(`#`)·리스트(`-`)·코드펜스가 아닌 **자유 서술 문단**
    (연속 2문장 이상의 산문 라인)을 찾으면, Then 그런 문단이 **없다**.
- 검증 레벨: E2E black-box

#### REQ-015 — 입력 부재·손상·조인 실패 시 정직하게 종료한다
- 유형: Functional
- 우선순위: Must
- 설명: 입력 부재·손상은 exit 2 + 진단. **부분 vs 전체 구분**(Task 9 리뷰로 재조정):
  - **입력 경로 부재/손상**(--db, --ledger, --endpoints의 부재·비-SQLite·손상 JSON) → exit 2.
  - **conversation_id 부분 불일치**(일부만 SQLite에 없음) → 조용히 버리지 않고 warnings에
    남기고 나머지로 계속(REQ-010 "미확정 안전"과 일관). exit 0.
  - **전체 불일치**(조인된 대화가 0건 = 분석할 것이 없음) → exit 2 + 진단.
- 수용기준:
  - Given 존재하지 않는 --ledger 경로, When 실행하면, Then exit 2 + 어느 입력이 왜
    실패했는지 stderr에 명시.
  - **(손상 입력)** Given 비-SQLite 파일을 --db로, 또는 손상 JSON을 --endpoints로,
    When 실행하면, Then exit 2 + 진단(raw 트레이스백 아님).
  - **(--endpoints 부재)** Given `--endpoints`에 존재하지 않는 경로,
    When 실행하면, Then exit 2 (지정된 입력이 없음 — 조용히 무시 금지).
  - **(부분 불일치)** Given 일부 conversation_id만 SQLite에 없는 원장,
    When 실행하면, Then exit 0 + 그 id들이 warnings에 나타나고 나머지는 분석된다.
  - **(전체 불일치)** Given 모든 conversation_id가 SQLite에 없는 원장,
    When 실행하면, Then exit 2 + "조인된 대화 0건" 진단.
- 검증 레벨: E2E black-box
- 비고: 초안은 "conversation_id 불일치 → exit 2"였으나, 부분 불일치를 하드 실패시키면
  유용한 부분 분석을 버린다. Task 9 리뷰가 이 모순(REQ-010 warning vs REQ-015 exit2)을
  잡아, 부분→warning / 전체·손상→exit2로 재조정.

#### REQ-016 — unknown 모드는 비용 계산을 생략하고 사유를 남긴다
- 유형: Functional
- 우선순위: Must
- 설명: 과금모드 unknown 대화는 비용 계산 생략 + limits에 "과금모드 판정 불가" 표기, exit 0.
- 수용기준:
  - Given unknown 모드 fixture,
    When 실행하면, Then exit 0, 비용 열 부재, limits에 판정 불가 사유.
- 검증 레벨: E2E black-box

---

### 그룹 E — 패키지 & 비기능

#### REQ-017 — 정식 패키지 콘솔 스크립트로 설치·실행된다
- 유형: Non-functional
- 우선순위: Must
- 설명: `kiro-stats` 콘솔 스크립트(pyproject `[project.scripts]`). 프로덕션 stdlib-only.
  기존 132+ 테스트를 깨지 않는다(parse_sequence 이음새는 골든 byte-identical 유지).
- 수용기준:
  - Given 설치된 패키지,
    When 저장소 밖에서 `kiro-stats --help`를 실행하면, Then exit 0으로 사용법 출력.
  - Given 전체 스위트,
    When 실행하면, Then 기존 골든 테스트가 여전히 green이다.
- 검증 레벨: E2E black-box

---

## 2. 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|---|---|---|---|---|
| REQ-001 | 캐논 시퀀스 리더 | `test_fs_write_becomes_canonical_write_block`, `test_execute_bash_becomes_canonical_bash_block`, `test_tooluseresults_emitted_before_assistant_as_r_kind`, `test_use_subagent_becomes_task_block` | unit | 🟢 green |
| REQ-002 | 토큰 스키마 이중성 | `test_usage_maps_old_schema_uncached`, `test_usage_maps_new_schema_input_tokens` | unit | 🟢 green |
| REQ-003 | 토큰 부재=미측정(≠0) | `test_usage_or_none_all_null_returns_none`, `test_usage_or_none_partial_returns_dict`, `test_usage_or_none_empty_returns_none`, `test_measured_zero_tokens_is_not_none` | unit | 🟢 green |
| REQ-004 | 과금모드 자동인지 | `test_detect_billing_plan_credit_not_inferred`, `test_detect_billing_bedrock_inferred`, `test_detect_billing_unknown`, `test_detect_billing_region_profile_is_bedrock` | unit | 🟢 green |
| REQ-005 | 모드별 비용 정책 | `test_plan_credit_policy_no_usd`, `test_bedrock_policy_renders_usd_per_turn`, `test_unknown_policy_skips_cost` | unit | 🟢 green |
| REQ-006 | plan/unknown $·토큰 열 금지 | `test_e2e_plan_no_usd_no_token_cols` (음성통제), `test_marker_view_plan_has_structure_but_no_usd_no_tokens` | E2E+unit | 🟢 green |
| REQ-007 | bedrock per-turn USD | `test_marker_view_bedrock_has_per_turn_usd`, `test_bedrock_policy_renders_usd_per_turn`, `test_bedrock_fixture_has_tokens` | unit | 🟢 green |
| REQ-008 | 원장 분석기 | `test_ledger_view_aggregates_by_arm_role_stage`, `test_ledger_view_has_no_artifact_type`, `test_credit_median_excludes_none_credits`, `test_build_ledger_writes_jsonl` | unit | 🟢 green |
| REQ-009 | 마커 분석기 | `test_marker_view_skips_conv_without_markers`, `test_parse_sequence_runs_on_kiro_and_finds_stages_and_artifacts`, `test_parse_sequence_returns_none_without_markers` | unit | 🟢 green |
| REQ-010 | conversation_id 조인 (서브에이전트 포함) | `test_join_orchestrator_matches_conversation`, `test_join_subagent_separate_conv`, `test_join_missing_conversation_id_warns_not_silent`, `test_subagent_convs_nested_embeds_use_subagent_block_in_orchestrator`, `test_subagent_convs_separate_returns_two_conversations_with_own_ids`, `test_e2e_nested_subagent_shared_conv_not_double_counted` (join+marker 실제 실행 — 중첩 shared-conv_id 이중 계수 회귀 가드) | unit+E2E | 🟢 green |
| REQ-011 | kiro-stats CLI | `test_e2e_cli_runs_arbitrary_paths` | E2E | 🟢 green |
| REQ-012 | --endpoints 부재 명시 | `test_e2e_no_endpoints_noted`, `test_e2e_missing_endpoints_exit2` | E2E | 🟢 green |
| REQ-013 | stats.json 계약 | `test_stats_json_envelope_and_plan_has_no_cost_usd` | unit | 🟢 green |
| REQ-014 | 산문 없이 limits[] | `test_report_md_has_no_free_prose`, `test_collect_limits_plan_and_unknown` | unit | 🟢 green |
| REQ-015 | 정직한 실패 (부분=warn/전체·손상=exit2) | `test_e2e_missing_ledger_exit2`, `test_e2e_corrupt_db_exit2`, `test_e2e_corrupt_endpoints_exit2`, `test_e2e_missing_endpoints_exit2`, `test_e2e_total_join_miss_exit2`, `test_join_missing_ledger_raises`, `test_join_missing_conversation_id_warns_not_silent` | E2E+unit | 🟢 green |
| REQ-016 | unknown 모드 생략 | `test_e2e_unknown_mode_skips_cost_exit0`, `test_unknown_fixture_billing_mode_is_unknown` | E2E+unit | 🟢 green |
| REQ-017 | 콘솔 스크립트 + 골든 무손상 | `test_e2e_console_script_help` + 기존 골든 스위트(전체 통과) | E2E | 🟢 green |

**Coverage: 17/17 green (100%) — target 100% 달성**

커버리지 대상(분모) = Must + 미연기 Should = **17건 전부**.
- Must (15): REQ-001~006, 008~011, 013~017
- Should 미연기 (2): REQ-007, 012
- Could/Won't: 없음. 현재 연기(🔵): 없음

> 마감 근거 (실제 스위트 `184 passed, 1 skipped`와 대조, Task 10):
> - 계획 단계의 잠정 테스트명은 구현에서 실제명으로 확정되어 위 표를 정정했다
>   (예: `test_e2e_cli_arbitrary_paths`→`test_e2e_cli_runs_arbitrary_paths`,
>   `test_usage_or_none_all_null`→`test_usage_or_none_all_null_returns_none`,
>   `test_e2e_exit2_bad_input_join`→ 손상 db/endpoints/전체불일치/누락원장 4테스트로 분화).
> - REQ-003: 기존 null→0 단언 테스트는 정직 게이트 도입 시 실제로 교체되어 저장소에
>   더 이상 존재하지 않는다(스위트에서 확인). null→None + 측정된 0은 None이 아님을
>   `test_measured_zero_tokens_is_not_none`이 함께 고정.
> - REQ-015: Task 9 리뷰로 부분/전체 불일치를 분리 재조정 — 부분은 warning(exit 0),
>   전체·손상 입력은 exit 2. 5개 E2E + 2개 unit이 양쪽을 고정.

---

## 3. 요구사항 ↔ 구현 단계 매핑

| 단계 | REQ-IDs |
|---|---|
| P0 fixture null 교정 + 서브에이전트 조인 카디널리티 확정 시도(§1.8) | REQ-003(fixture), REQ-010(조인 전제) |

> **P0 폴백 (리뷰 I5)**: §1.8 카디널리티 확정은 로컬 데이터·소스조사가 이미 실패했다.
> 확정은 **하드 게이트가 아니다** — 확정을 시도하되 실패하면 **두 경우(별도 conv_id /
> 중첩)를 모두 지원하는 조인 코드로 P1을 시작**한다(REQ-010의 세 subagent 수용기준이
> 이미 두 경우를 fixture로 커버). fixture null 교정(스파이크가 가짜 토큰으로 정직 게이트를
> 은폐하는 문제)은 **하드 선행** — 이게 안 되면 REQ-003/006이 공허해진다.
| P1 foundation(리더·과금·비용정책·usage_or_none) | REQ-001, 002, 003, 004, 005 |
| P2 정직 게이트 + 두 분석기 | REQ-006, 007, 008, 009 |
| P3 CLI·stats.json·조인·정직실패 | REQ-010, 011, 012, 013, 014, 015, 016 |
| P4 패키지·골든 무손상 | REQ-017 |

---

## 4. 범위 확장 규약

구현 중 새 요구가 드러나면 **멈추고**: 이 명세에 REQ-ID 추가 → design spec 갱신 →
E2E 추가(🟡) → plan task 확장 → 재개. 특히 **§1.8 서브에이전트 조인 카디널리티가 확정되면**
REQ-010 수용기준을 그 결과로 구체화한다. 명세에 없는 즉흥 phase/todo 금지.
