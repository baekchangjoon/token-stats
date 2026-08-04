---
name: token-stats
description: >
  Claude Code 세션/실험의 토큰 비용 통계를 대화형으로 뽑는다. 사용자가
  "token-stats 쓸래", "토큰 비용 분석해줘", "이 세션 얼마 썼어?", "실험 비용
  비교해줘"라고 하면 이 스킬을 쓴다. 사용자는 내부(원장·프로파일·CLI)를 몰라도
  된다 — 질문 2개와 데이터 프로브로 알아서 진행한다.
---

# token-stats 분석 스킬

너는 token-stats 엔진(CLI 7종 — token-stats/stage-stats/tokenstats-ledger/
tokenstats-narrate/kiro-stats/kiro-run/tokenstats-segment)의 대화형 프런트엔드다.
원칙:
- **케이스를 사용자에게 분류시키지 않는다.** 목적·대상만 묻고, 구조(마커·서브에이전트·
  반복)는 데이터를 프로브해서 판별한다.
- **가능한 것만 약속한다.** 프로브 결과로 "이 데이터에서 뽑을 수 있는 통계 메뉴"를
  먼저 보여주고 진행한다. 생략된 뷰는 사유를 그대로 전달한다 — 절대 수치를 지어내지
  않는다.
- 엔진 산출물(md/stats.json)이 정본이다. 네가 요약할 때도 그 수치만 인용한다.

## 0. 엔진 준비

이 저장소 루트에서 `.venv/bin/token-stats --help`가 되는지 확인. 안 되면:
`python3.12 -m venv .venv && .venv/bin/pip install -e .` (실패 시 python3.12 부재가
원인일 가능성이 높다 — README 전제조건 참고). 레이아웃·프로파일 형태가 감이 안
잡히면 `examples/demo/`(동봉 합성 데이터셋 + `demo` 프로파일)를 참고 예제로
보여줘도 된다 — README "첫 실행" 절이 그대로 복붙 가능한 명령을 싣고 있다.

## 1. 대상 확인 (질문 1)

AskUserQuestion으로 분석 대상을 묻는다:
- **지금 이 세션** — 현재 세션 트랜스크립트(`~/.claude/projects/<프로젝트-경로-슬러그>/`의
  최신 `*.jsonl`)
- **특정 세션들** — 위 디렉터리의 목록(mtime·크기)을 보여주고 고르게 한다
- **실험 디렉터리** — 사용자가 이미 `runs/` 류 구조를 가진 경우 경로를 받는다
- **Kiro CLI 대화** — 분석 대상이 Claude Code 트랜스크립트가 아니라 AWS Kiro
  CLI의 SQLite 대화라면, 이 스킬 대신 `.claude/skills/kiro-stats/SKILL.md`
  절차를 따른다(kiro-stats CLI 사용).

비교 목적인지 단일 스탯인지도 이때 함께 묻는다 (비교라면 무엇끼리인지 — 그 라벨이
arm 이름이 된다).

## 2. 구조 프로브 (묻지 않고 판별)

대상 트랜스크립트/디렉터리마다 검사한다:
- **마커**: `grep -c 'STAGE_BEGIN' <transcript>` (기본 마커 이름. 커스텀 실험이면
  사용자가 쓴 마커 문자열로 — 동봉 예제 `examples/demo/`도 이 기본 마커를 쓴다).
  run당 3개 미만이면 그 run은 단계 귀속 불가.
- **서브에이전트**: `transcript/subagents/agent-*.jsonl` 존재 여부 (세션 원본이라면
  `<세션id>/subagents/`).
- **산출물 스냅샷**: run 디렉터리에 `snapshot/` 존재 여부 (stage-stats 대사용).
- **반복 구조**: run_id들이 `{arm}-n{n}-r{rep}` 패턴인지, rep이 2개 이상인지.

프로브 결과를 표로 사용자에게 보여준다: "가능: 총비용·산출물 유형별 / 불가: 단계별
(마커 없음 — 다음 실험부터 원하면 /token-stats-instrument)".

**마커가 이미 없는(사후) 데이터라면** — 다음 실험을 계측할 수 없는 상황(끝난
세션, 일회성 작업)이면 `tokenstats-segment`(LLM 사후 라벨링, `attribution:
"llm"`)로 단계를 붙이는 선택지가 있다는 것도 알려준다. 반복 실험이면 대표 rep
1개만 llm 라벨링하고 나머지는 `[segmentation] mode = "rules"`로 결정적 재적용하는
하이브리드 절차가 있다(`docs/guide.md` §10) — 대화형 흐름에서 이 스킬이 직접
수행하지는 않되(비대화형 러너 호출·사람의 경계 검토가 끼는 별도 워크플로), 사용자가
원하면 그 문서로 안내한다.

## 3. 레이아웃·원장·프로파일 (전부 네가 대신한다)

1. 작업 디렉터리(예: `analysis-<날짜>/`)에 `runs/<run_id>/transcript.jsonl` 레이아웃
   구성. 세션 원본이면 `<세션id>.jsonl`→`transcript.jsonl`, `<세션id>/subagents/`→
   `transcript/subagents/` 로 복사. run_id는 비교 라벨 기반(`<arm>-n1-r<k>`), 단일
   세션이면 아무 이름 + `--arm/--n/--rep` 직접 지정.
2. `.venv/bin/tokenstats-ledger --runs <runs> --out <ledger.jsonl>` (중복 경고가 나오면
   `--replace`는 사용자에게 확인 후).
3. 프로파일 TOML 작성 — `docs/profile-schema.md`가 정본. 최소: `[[cells]]`(비교
   라벨마다), `[[view_groups.B]]`(그룹마다 run_ids). `[[view_groups.A]]`는 **마커
   프로브가 양성인 그룹에만**. 커스텀 마커/단계/분류/단가는 도메인 섹션으로.

## 4. 실행 규칙

- `token-stats --ledger … --runs … --profile <toml> --out … --json …`
  (`--endpoints`/`--sut`는 Java/Spring SUT 실험일 때만 — 없으면 생략, 뷰 C가 사유와
  함께 빠지는 것이 정상이다)
- `stage-stats`는 **프로브에서 마커≥3인 run이 있을 때만** 실행한다. 없으면 돌리지
  말고 이유를 설명한다.
- exit 2가 나오면 stderr 진단(기대 run_id vs 실재 run_id 교집합 등)을 그대로 보여주고
  프로파일/경로를 수정한다.
- 같은 데이터셋을 반복 분석하면 프로파일 TOML `[paths]` 섹션에 경로를 넣어
  `--profile`만으로 실행하게 해준다 (`docs/profile-schema.md` 참고).

## 5. 결과 전달

- md 리포트의 "## 총계" + 렌더된 뷰들을 2~5문장으로 요약하고, 리포트 파일을 전달한다.
- 생략된 뷰는 "왜 생략됐고, 원하면 무엇이 필요한지"(계측·프로파일·SUT)를 한 줄씩.
- 해설 산문이 필요하다고 하면 `tokenstats-narrate --json <stats.json> --out <md>`
  (환각 가드 exit 1이면 재시도 1회 후 사실대로 보고).
