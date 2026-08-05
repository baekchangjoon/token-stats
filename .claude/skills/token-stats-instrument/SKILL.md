---
name: token-stats-instrument
description: >
  앞으로 돌릴 실험/작업을 token-stats로 분석할 수 있게 미리 계측한다. 사용자가
  "다음 실험 비용 잴 준비", "단계별로 측정하고 싶어", "계측 세팅해줘"라고 하면
  이 스킬을 쓴다. 마커 기반(`attribution: "measured"`) 단계별 분석은 실행
  시점에 마커를 심어야만 가능하다 — 사후에는 이 정확도로 붙일 수 없으므로
  실험 전에 이 스킬을 먼저 태운다(이미 끝난 세션은 `tokenstats-segment`의
  LLM 사후 라벨링이 근사 대안이다 — 정확도·비용이 다르다).
---

# token-stats 계측 스킬

목표: 실험이 끝나는 즉시 `/token-stats` 분석 스킬이 **무질문으로** 돌 수 있는 상태를
실험 전에 만들어두는 것.

## 1. 실험 설계 질문 (AskUserQuestion)

- **무엇을 비교하나?** — 전략(arm) 이름들. 비교 없이 측정만이면 arm 1개.
- **몇 번 반복하나?** — rep 수 (통계적 비교면 3회 이상 권장), 표본 크기 n.
- **단계별로 보고 싶나?** — 예면 단계 목록(이름·순서·각 단계 산출물이 떨어지는 경로)을
  받는다. 아니오면 마커 계측을 생략한다(총비용·산출물 유형별은 계측 없이도 나온다).

## 2. 산출물 3종 생성

작업 디렉터리(사용자 지정, 기본 `experiment-<이름>/`)에:

1. **마커 지시문** (`instrument-prompt.md`) — 단계별 분석을 원할 때만. 실험 프롬프트에
   덧붙일 블록:
   ```
   각 단계를 시작할 때마다 다음을 Bash로 실행하라 (다른 출력과 섞지 말 것):
   echo "<마커이름> <단계id> GLOBAL"
   ```
   마커이름은 실험 고유하게(예: `MYEXP_STAGE_BEGIN`). 단계id는 1번에서 받은 목록.
   run당 마커 3개 미만이면 무효 처리된다는 것을 지시문에 명시한다.

2. **수집 절차** (`collect.sh`) — run 하나가 끝날 때마다:
   ```bash
   # 사용법: ./collect.sh <arm> <rep> <세션jsonl경로>
   RID="$1-n<N>-r$2"; D="runs/$RID"
   mkdir -p "$D/transcript"
   cp "$3" "$D/transcript.jsonl"
   [ -d "$(dirname "$3")/$(basename "$3" .jsonl)/subagents" ] && \
     cp -r "$(dirname "$3")/$(basename "$3" .jsonl)/subagents" "$D/transcript/"
   # 산출물 스냅샷(대사용) — 실험이 산출물을 내는 디렉터리를 여기에 복사
   # cp -r <산출물경로> "$D/snapshot/artifacts/..."
   ```
   headless(`claude -p --output-format json`)라면 결과 JSON도 `$D/result.json`으로
   저장하게 안내한다(실측 비용이 원장의 정본이 된다).

3. **프로파일 TOML** (`profile.toml`) — 미리 완성해둔다: `[[cells]]`(arm×모델),
   `default_reps`, `[[view_groups.B]]`(arm별 run_ids), 단계별이면 `[markers]` +
   `[stage_schema]`(단계 id·역할·evidence_globs) + `[[view_groups.A]]`.
   스키마 정본은 `docs/profile-schema.md`.

## 3. 마무리 안내

사용자에게 알려준다: "실험을 돌리고 run마다 `collect.sh`를 실행하세요. 끝나면
`/token-stats`를 호출하면 됩니다 — 프로파일이 이미 있으므로 원장 생성부터 리포트까지
질문 없이 진행됩니다." 단계별 계측을 생략한 경우, 나중에 단계별이 필요해지면 이
스킬을 다시 태워야 한다는 것(마커 기반 `measured` 정확도는 사후 재현 불가)도
명시한다 — 이미 끝난 rep을 지금 당장 대략이라도 보고 싶다면 대안으로
`tokenstats-segment`(LLM 사후 라벨링, `attribution: "llm"`) → `[marker_sets]`
규칙으로 굳혀 나머지 rep에 결정적 적용하는 하이브리드 절차(`docs/guide.md` §10)를
안내할 수 있다는 것도 함께 언급한다. 대상 실험이 Kiro라면 `tokenstats-segment`의
라벨링 자체가 kiro-cli ACP 경로로 먼저 시도되어(실패 시 chat 폴백) 그 라벨링
실행의 실측 비용(credits)이 `boundaries.json`의 `labeling_cost`에 남는다는
것도 함께 안내한다 — 측정 대상 실험 비용과는 무관하며 합산되지 않는다
(`docs/guide.md` §11).

Kiro 실험을 [kirocrew](https://github.com/kirodotdev/kirocrew) 경유(ACP)로
돌렸다면 계측을 따로 준비하지 않아도 kiro-stats가 그 provider 사용량 로그를
자동 탐지해 별도 절로 보여준다는 것도 참고로 언급할 수 있다 — 이 스킬의
계측(마커·프로파일)과는 독립적인 경로다(`.claude/skills/kiro-stats/SKILL.md`
§4, `docs/guide.md` §11).
