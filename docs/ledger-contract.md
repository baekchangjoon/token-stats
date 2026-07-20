# run 원장(run_ledger.jsonl) 입력 계약

`token-stats --ledger`가 읽는 파일의 스키마다 (REQ-036). **`tokenstats-ledger`가
Claude Code 트랜스크립트에서 자동 생성**하므로 보통은 이 문서를 읽을 필요가 없다 —
자체 로깅 시스템에서 원장을 직접 만들려는 경우의 계약이다.

## 형식

JSONL — **run × 역할 × 유닛당 1행**. 한 run은 최소 `run_total` 행 1개를 가지며,
보통 `orchestrator` 1행 + `subagent` N행 + `run_total` 1행으로 구성된다.

## token-stats가 실제로 읽는 필드 (필수)

| 필드 | 타입 | 뜻 | 읽는 곳 |
|---|---|---|---|
| `run_id` | str | run 식별자 — `runs/<run_id>/` 디렉터리 이름과 일치해야 함 | 뷰 A(그룹핑) |
| `variant` | str | arm 이름 — 프로파일 `cells[].arm`과 매칭 | 뷰 A, autodetect |
| `role` | str | `orchestrator` \| `subagent` \| `run_total` | 뷰 A(subagent만 집계), autodetect |
| `unit` | str | 유닛 이름 — subagent는 단계 유닛명(`#n` 접미 허용, 예: `legacy-exp-step3#2`), 프로파일 `stage_schema`의 `unit`과 매칭 | 뷰 A |
| `cost_usd` | float | 유닛 비용(USD) | 뷰 A |
| `output_tokens` | int | 출력 토큰 | 뷰 A |
| `cache_read_tokens` | int | 캐시 읽기 토큰 | 뷰 A |
| `cache_write_tokens` | int | 캐시 쓰기 토큰 | 뷰 A |
| `n` | int | 표본 크기 — 프로파일 `n`과 일치하는 행만 집계 | 뷰 A, autodetect |
| `rep` | int | 회차 | autodetect |

이 밖의 필드(`model_resolved`, `input_tokens`, `msg_count`, `ts_first`/`ts_last`,
`first_msg_cache_read`, `unknown_attribution_ratio`, `gate`, `wall_s` 등)는
token-stats가 읽지 않는다 — 있어도 무해하며, `tokenstats-ledger`는 진단 가치가
있는 것들을 함께 기록한다.

## `tokenstats-ledger`의 회계 규칙 (생성 측 정본)

`tokenstats/core/ledger_gen.py`. 원 실험 하네스(legacy-repo 계열
`harness/{ledger,parse_transcript}.py`)의 이식이며, 커밋된 세션1 원장과의 행 단위
parity + 재생성 원장의 골든 수치 재현을 테스트가 고정한다(`tests/test_ledger_gen.py`).

- **dedup**: assistant 항목은 content 블록별로 중복 기재되므로 `message.id` 기준
  usage 1회 집계.
- **유닛 분리**: `transcript/subagents/agent-*.jsonl` 파일별 1행. 유닛명은
  `meta.json`의 `agentType`을 ts_first 순으로 `#n` 넘버링. meta 없는 파일은
  `unknown-<파일명>` + `run_total.unknown_attribution_ratio`에 비율 기록.
- **비용**: 프로파일 가격표(`[pricing]`, 기본 = Anthropic 단가)로 계산.
  `run_total.cost_usd`만 예외 — run 디렉터리에 `result.json`(Claude Code 실측
  `total_cost_usd`)이 있으면 그것이 정본.
- **script 모드**: `transcript.jsonl`이 없고 `<run_id>_<stage>.json` 스테이지 결과만
  있으면(스테이지별 headless 호출 실험) 각 결과의 usage/`total_cost_usd`를 그대로
  옮긴다.
