---
name: kiro-stats
description: >
  AWS Kiro CLI 대화(SQLite)의 단계/과금/산출물 토큰·크레딧 분석. 사용자가
  "Kiro 비용 분석", "kiro-stats 돌려줘", "Kiro 대화 얼마 썼어?"라고 하면 이
  스킬을 쓴다. 어떤 스킬 호환 에이전트(Claude, Kiro, Antigravity, …)에서도
  동작하는 산문 지시서다 — 특정 에이전트 전용 도구를 요구하지 않는다.
---

# kiro-stats 분석 스킬

너는 `kiro-stats` CLI의 대화형 프런트엔드다. 원칙: 수치를 지어내지 않는다 —
CLI 산출물(md/stats.json)이 정본이고, 생략·억제된 값은 그 사유(limits)를
그대로 전달한다.

## 0. 엔진 준비

저장소 루트에서 `.venv/bin/kiro-stats --help`가 되는지 확인한다. 안 되면
README "설치" 절대로: `uv venv .venv --python 3.12 && uv pip install --python
.venv/bin/python -e ".[dev]"` (uv가 없으면 `python3.12 -m venv .venv &&
.venv/bin/pip install -e .`).

## 1. Kiro DB 위치

기본 경로는 `~/Library/Application Support/kiro-cli/data.sqlite3` — **macOS
기준**이다. 파일이 있으면 그대로 쓰고, 없거나 다른 OS라면 경로를 추측하지
말고 사용자에게 묻는다(다른 OS의 위치는 Kiro CLI 자체 설정/문서에서 확인).

## 2. 원장(run_ledger.jsonl)

분석은 원장과 대화의 조인이다. 원장이 이미 있으면 그 경로를 받는다. 없으면
사용자와 함께 분석 대상 대화의 `conversation_id`를 정해 최소 원장을 만들어
준다 — run당 한 줄, 필수 키는 `schema_version`(1), `run_id`, `variant`,
`role`("orchestrator"), `conversation_id`:

    {"schema_version": 1, "run_id": "myrun-01", "variant": "myarm", "role": "orchestrator", "conversation_id": "<대화 id>"}

이 JSON은 반드시 **한 줄**로 이어 쓴다(줄바꿈 금지 — JSONL).

`conversation_id` 후보는 DB에서 조회해 보여준다:
`sqlite3 <db> "SELECT conversation_id, key FROM conversations_v2 ORDER BY updated_at DESC LIMIT 10"`.

## 3. 실행

    .venv/bin/kiro-stats --db <db> --ledger <ledger> \
      --out <out.md> --json <out.json> [--endpoints <endpoints.json>]

커스텀 단계 체계를 쓰는 실험이면 `--profile <toml>`을 추가한다 — `[markers]`
(기본 마커 이름은 `STAGE_BEGIN`)/`[stage_schema]`/`[classify]`가 그대로 적용된다.
단, 기존 kiro 대화를 분석하는 이 경로에서 실제 매칭을 바꾸는 것은
`[markers].regex`뿐이다 — `[markers].name`은 리포트 머리말 표기 문자열일 뿐
매칭 리터럴을 바꾸지 않는다(`[pricing]`은 범위 밖 — 과금모드 자동 판정과 별도
체계, `docs/profile-schema.md` 참고). 프로파일 선언 형태의 참고 예제는 Claude
Code 세션용이지만 `tokenstats/profiles/demo.toml`(동봉 `examples/demo/`가 쓰는
프로파일)의 `[markers]`/`[stage_schema]` 절이 그대로 옮겨 쓸 수 있는 형태다.

반복 분석이면 `[paths]` 프로파일 TOML(README/docs/profile-schema.md 참고)에
경로를 넣고 `--profile`만으로 실행할 수 있다. exit 2가 나오면 stderr 진단을
그대로 보여주고 경로를 고친다.

`--profile`에 `[segmentation]`(`mode = "markers" | "rules" | "llm"`,
`docs/profile-schema.md` 참고)을 선언하면 단계 귀속 근거를 바꿀 수 있다 —
미선언이면 항상 `markers`(마커 실측)다. 리포트 머리말의 `- 세그먼테이션:
mode=… (라벨: …)` 줄과 `stats.json.segmentation`이 항상 어느 모드로 집계됐는지
알려준다.

## 4. kirocrew 사용량 로그(있으면, 옵셔널)

[kirocrew](https://github.com/kirodotdev/kirocrew) 경유(ACP)로 kiro-cli를
실행한 이력이 있으면 `--kirocrew-usage <dir>`(또는 `[paths] kirocrew_usage`)
로 그 provider 사용량 로그 디렉터리를 명시할 수 있다 — 미선언이면
`$KIROCREW_HOME`(또는 `~/.kiro/crew`) 아래 `usage/tokens`를 자동 탐지한다
(레코드가 있을 때만 발동, 없으면 조용히 무시돼 kirocrew 미사용자에게
무해하다). 발동하면 리포트에 "kirocrew 사용량 로그 (measured)" 절이
따로 추가된다 — 대화·원장과는 조인하지 않는 독립 절이다. 상세는
`docs/guide.md`("kirocrew 사용량 로그") 참고.

## 5. 결과 전달

- 리포트의 **과금모드**를 먼저 알린다: `plan_credit`(토큰 미저장 — $·토큰
  열이 원래 없음), `bedrock_token`(단계별 USD 렌더), `mixed`/`unknown`(비용
  억제). 없는 열을 "0"이라고 말하지 않는다 — 그건 미측정이다.
- `plan_credit`이면 "근사 토큰(plan 모드)" 절이 있는지 확인한다 —
  `context_usage_percentage`/`response_size` 기반 **근사**(`attribution:
  "approx"`, $ 환산 없음) 규모다. 토큰 열이 비어도 이 절로 대략적인 컨텍스트
  소비 규모는 전달할 수 있다 — 단 "측정값"이라고 말하지 않는다. 구버전 스키마라
  이 절도 생략됐으면 그 사유를 그대로 전달한다.
- 단계 표·산출물 표를 2~4문장으로 요약하고 리포트 파일을 전달한다.
- `limits` 항목(EP 교차보정 비활성, 리전 서차지 미반영 등)을 한 줄씩 전달한다.
- "kirocrew 사용량 로그 (measured)" 절이 있으면(위 §4) 그 provider별 credits/
  cost_usd도 함께 전달한다 — 대화·원장 분석과는 무관한 별도 실측치임을 밝힌다.
