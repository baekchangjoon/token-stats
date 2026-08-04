# 세그먼테이션 3모드 + Kiro plan 근사 토큰 요구사항명세

> 출처(design spec): docs/superpowers/specs/2026-08-04-segmentation-design.md
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐
> (대상 매트릭스 전부 green). 신규 기능이므로 승계 계약 절은 없다 — 기존 계약은
> 기존 스위트가 그대로 잠근다(REQ-011·015가 "기존 골든 불변"으로 명시 잠금).
>
> **REQ-ID 네임스페이스**: 이 문서의 REQ-NNN은 **segmentation 미션 네임스페이스**다.
> 저장소에는 과거 미션들의 REQ-001~040이 코드 주석·테스트명에 산재하므로, 코드·
> 테스트에서 이 문서의 REQ를 인용할 때는 반드시 **`segmentation REQ-NNN`**(주석·
> docstring) / **`test_seg_reqNNN_*`**(테스트명) 접두 관례를 쓴다 — 기존
> `test_gen_reqNNN_*`(generalization 미션) 선례를 따른다.

## 요구사항 목록

### REQ-001 — 턴 번호 정본 (플랫폼 공통)
- 유형: Functional
- 우선순위: Must
- 설명: "턴 번호"는 캐논 시퀀스(`load_sequence`/`to_sequence` 출력)의 **1-기준
  인덱스**이며 `kind:"a"`·`kind:"r"` 엔트리를 모두 포함해 센다. 소비자는 다섯:
  `after_turn` 규칙, 라벨링 프롬프트의 턴 표기, 가드의 턴 대조, boundaries 소비
  재검증, 그리고 **뷰 A 구간 귀속**(`views/a_stage.py`). 뷰 A는 현재
  `include_tool_results=False`(a만)로 로드하므로 **`True`로 통일**하고 r 엔트리는
  집계에서 제외한다 — 기존 집계 행위는 불변(골든 잠금), 턴 번호 기준만 캐논으로
  통일된다(뷰 A의 `after_turn=N`이 stage CLI 경로와 같은 물리적 턴을 가리켜야 함).
- 수용기준:
  - Given CC와 Kiro 각각의 캐논 시퀀스, When 같은 위치의 엔트리를 `after_turn`·가드·
    boundaries가 참조, Then 다섯 소비자가 동일한 번호로 같은 엔트리를 가리킨다.
  - Given 턴 인덱스를 고정한 픽스처와 `after_turn=N` 규칙, When 뷰 A와 stage CLI
    경로에서 각각 평가, Then 두 경로가 같은 물리적 턴에서 구간을 연다.
  - Given 뷰 A의 로드 방식 통일 후, When 기존 demo 데이터로 token-stats, Then 기존
    골든과 동일(집계 행위 불변).
- 검증 레벨: integration (E2E S-7/S-10/S-11이 간접 잠금)

### REQ-002 — 캐논 구간 구조와 RLE 어댑터
- 유형: Functional
- 우선순위: Must
- 설명: 단계 귀속 결과는 run별 `[{stage, start_turn, end_turn}]`(겹침 없음·start
  단조 증가·같은 stage 재등장 허용)으로 수렴한다. markers 모드의 턴별 튜플 스트림은
  RLE 어댑터로 이 구조로 변환된다. 기존 렌더 경로는 어댑터를 거치지 않는다(골든 불변).
  어댑터의 캐논 인덱스는 `parse_sequence`를 **옵트인 파라미터로 확장**해 튜플과 함께
  병행 반환받는다(기존 호출부 무파괴 — REQ-001 정의를 만족하는 유일한 소스).
- 수용기준:
  - Given 턴별 stage 라벨 스트림, When RLE 어댑터 적용, Then 연속 동일 stage가 한
    구간으로 묶이고 겹침 없이 단조 증가한다.
  - Given markers 모드 demo 데이터, When 기존 CLI 실행, Then 기존 골든과 동일(무회귀).
- 검증 레벨: integration + E2E(S-6)

### REQ-003 — approx 창 크기 소스 우선순위
- 유형: Functional
- 우선순위: Must
- 설명: 창 크기 W는 대화별 `model_info.context_window_tokens` 우선, 부재 시
  `KIRO_CONTEXT_WINDOW = 1_000_000` 폴백. 어느 소스를 썼는지 assumptions에 공시.
- 수용기준:
  - Given `context_window_tokens`가 있는 plan 대화, When kiro-stats, Then 그 값이
    W로 쓰이고 `assumptions.window_sources.model_info` 카운트에 반영된다.
  - Given 그 필드가 없는 plan 대화, When kiro-stats, Then 폴백 상수가 쓰이고
    `fallback_constant` 카운트에 반영된다.
- 검증 레벨: E2E black-box (S-1/S-2)

### REQ-004 — approx 환산·턴 간 증분·음수 Δ 처리
- 유형: Functional
- 우선순위: Must
- 설명: **턴별 선-반올림 후 차분**(결정성): `ctx_k = round(cup_k / 100 × W)`
  (`cup` = `context_usage_percentage`), `Δctx_i = ctx_i − ctx_{i−1}`, `ctx_0 = 0`
  (따라서 첫 턴의 Δ는 기준값 자체). 단계 합산은 **양수 Δ만**, 음수 Δ 건수는
  `n_context_shrink`로 단계 행별 공시 + 총계 합산.
- 수용기준:
  - Given 양수 Δ만 있는 plan 대화 픽스처(값 고정), When kiro-stats, Then 각 단계
    합산이 위 공식의 손계산 값과 정확히 일치한다(첫 턴 기준값 포함).
  - Given 음수 Δ가 낀 plan 대화 픽스처, When kiro-stats, Then 합산에서 음수 Δ가
    빠지고 해당 단계 행과 total에 `n_context_shrink ≥ 1`이 공시된다.
- 검증 레벨: E2E black-box (S-5)

### REQ-005 — response_size 원값 프록시 (토큰 환산 금지)
- 유형: Functional
- 우선순위: Must
- 설명: `response_size`는 `response_size_sum`으로 원값 합산만 하고 단위 "size"로
  표기한다. 문자→토큰 환산 계수를 적용하지 않는다.
- 수용기준:
  - Given plan 대화 픽스처, When kiro-stats, Then 리포트·JSON에 `response_size_sum`이
    원값 합으로 나오고 토큰으로 환산된 파생치가 없다.
- 검증 레벨: E2E black-box (S-1/S-2)

### REQ-006 — approx 적용 범위 (실측 부재 턴 한정)
- 유형: Functional
- 우선순위: Must
- 설명: approx는 `usage_or_none(rm)`이 None인 턴에만 만든다. bedrock 실측 대화에는
  approx를 만들지 않으며 실측 경로 출력은 불변이다.
- 수용기준:
  - Given bedrock 픽스처, When kiro-stats, Then approx 절·블록이 없고 기존 골든과
    동일하다.
  - Given bedrock 대화 + plan_credit 대화가 **혼재**한 데이터셋, When kiro-stats,
    Then 혼재 시 기존 mixed 정직 게이트(USD 억제)는 유지되고, 구조 수치
    (n_runs·artifact_types)는 가산 보존되며, approx 층은 plan-only 실행과 완전
    일치한다(상호 혼입 0).
    > 정정 사유(Task 5 구현 중 발견, fix round 1 리뷰 확인): 원문 "measured 층은
    > bedrock-only 실행과 동일"은 marker_view가 대화 전체를 stage명으로 병합
    > 집계하고 mixed billing이 cost_usd/out_tokens 렌더 자체를 억제(기존 게이트,
    > 이 REQ와 무관)하는 것과 상호작용해 문자 그대로는 실측 불가능했다 — 위
    > 문구가 실제로 검증 가능한 형태다.
- 검증 레벨: E2E black-box (S-3/S-17)

### REQ-007 — approx 단계 집계의 경계 소스와 미귀속 행
- 유형: Functional
- 우선순위: Must
- 설명: approx의 단계별 행은 현재 프로파일 `[segmentation]` 모드의 캐논 구간을
  소비한다(미선언 시 markers). 어느 구간에도 안 속하는 턴은 "미귀속" 행으로 합산한다.
- 수용기준:
  - Given `mode="rules"`(또는 llm) 프로파일 + plan 대화, When kiro-stats, Then approx
    단계 행이 그 모드의 구간 기준으로 집계된다.
  - Given 마커·규칙에 안 걸리는 턴, When kiro-stats, Then 그 턴의 approx가 버려지지
    않고 `unattributed` 행에 합산된다.
  - Given `[segmentation]` **미선언** 프로파일 + 마커가 있는 plan 대화, When
    kiro-stats, Then approx 단계 행이 RLE 어댑터로 변환된 마커 구간 기준으로 정확히
    집계된다(기본 경로).
- 검증 레벨: E2E black-box (S-16)

### REQ-008 — approx 렌더와 조용한 생략 금지
- 유형: Functional
- 우선순위: Must
- 설명: plan 모드 리포트에 "근사 토큰" 절을 신설(라벨·창 소스·"$ 환산 불가" 명시,
  $ 표기 0건). `context_usage_percentage`까지 없는 대화는 approx 절을 사유와 함께
  생략한다(리포트·stderr·JSON 3면).
- 수용기준:
  - Given plan 픽스처, When kiro-stats, Then approx 절이 라벨·가정과 함께 렌더되고
    절 안에 `$` 표기가 없다.
  - Given `context_usage_percentage` 부재(구버전 스키마) 픽스처, When kiro-stats,
    Then exit 0 + 3면에 생략 사유.
- 검증 레벨: E2E black-box (S-1/S-4)

### REQ-009 — stats.json approx 블록 분리·attribution 어휘 확장
- 유형: Functional
- 우선순위: Must
- 설명: `approx`는 최상위 블록으로 measured 키 공간과 분리되며
  `attribution:"approx"`·assumptions를 갖는다. attribution 어휘는
  `measured`/`heuristic`/`approx`/`llm`. measured 키 아래에 approx 수치가 들어가면
  계약 위반이다.
- 수용기준:
  - Given plan 픽스처, When `--json`, Then 최상위 `approx` 블록이 스케치 형태로
    존재하고 measured 필드 아래에 approx 파생 키가 없다.
- 검증 레벨: E2E black-box (S-2)

### REQ-010 — `[segmentation]` 선언 검증
- 유형: Functional
- 우선순위: Must
- 설명: `[segmentation]`은 모르는 키·모순 선언(rules인데 `marker_set` 누락, llm인데
  `boundaries` 누락 등)에 exit 2 + 사유로 실패한다. `boundaries` 상대경로는 TOML
  파일 위치 기준으로 해석한다.
- 수용기준:
  - Given 모순 프로파일 각 케이스, When CLI 실행, Then exit 2 + 원인 명시.
  - Given TOML 위치 기준 상대 boundaries 경로, When llm 모드 실행, Then 그 기준으로
    해석된 파일을 읽는다.
- 검증 레벨: E2E black-box (S-8)

### REQ-011 — `[segmentation]` 생략 하위호환
- 유형: Functional
- 우선순위: Must
- 설명: `[segmentation]` 미선언 프로파일은 현행과 완전 동일하게 동작한다(mode=markers
  기본값).
- 수용기준:
  - Given 기존 demo 프로파일(섹션 없음), When stage-stats/token-stats/kiro-stats,
    Then REQ-028이 추가한 세그먼테이션 머리말 줄을 제외하고 기존 골든과 동일(수치
    diff 0).
    > 정정 사유(fix round 2 리뷰 확인, REQ-028 후행 추가로 인한 역전파): 원문
    > "기존 골든과 byte 동일"은 REQ-028(모드·라벨을 리포트 머리말·stats.json에
    > 항상 병기)이 이 REQ 이후 추가되면서 자기모순이 됐다 — `[segmentation]`
    > 미선언이어도 "세그먼테이션: mode=markers (라벨: measured)" 머리말 줄이
    > 새로 실리므로 byte 동일은 문자 그대로 불가능하다. 위 문구가 실제로
    > 검증 가능한 형태다(수치·구조는 불변, 머리말 줄만 추가).
- 검증 레벨: E2E black-box (S-6)

### REQ-012 — 멤버십 술어 확장 (`tool_names`/`cmd_regex`)
- 유형: Functional
- 우선순위: Must
- 설명: `[marker_sets]` 규칙에 `tool_names`(kiro 캐논명 매핑 후 도구명)·`cmd_regex`
  (명령 정규식) 멤버십 술어를 추가한다. 한 규칙 안 여러 술어는 OR(기존 의미 유지).
- 수용기준:
  - Given `tool_names`/`cmd_regex` 규칙 프로파일, When rules 모드 실행, Then 해당
    턴이 그 stage로 귀속된다.
- 검증 레벨: E2E black-box (S-7)

### REQ-013 — 경계 술어 (`subagent_boundary`/`after_turn`)
- 유형: Functional
- 우선순위: Must
- 설명: `subagent_boundary = true`는 서브에이전트 호출(Task) tool_use 턴에서,
  `after_turn = N`은 턴 N+1에서 **1회만** 매칭되는 경계 술어다 — 구간을 여는
  트리거이며 "이후 전부" 매칭이 아니다.
- 수용기준:
  - Given 경계 술어 규칙, When rules 모드 실행, Then 경계 턴에서 새 구간이 열리고
    이후 턴은 전방 귀속으로 이어진다(경계 술어의 재매칭 없음).
- 검증 레벨: E2E black-box (S-7)

### REQ-014 — rules 평가 알고리즘 (결정적)
- 유형: Functional
- 우선순위: Must
- 설명: 턴마다 규칙을 선언 순서로 평가해 첫 매칭 규칙의 stage를 라벨로 부여(멤버십·
  경계 동시 매칭 시에도 선언 순서가 유일한 우선순위). 무매칭 턴은 직전 라벨 전방
  귀속, 첫 라벨 이전은 미귀속. 라벨 스트림을 RLE로 캐논 구간화(같은 stage 재등장
  허용). stage-stats·kiro-stats에서 라벨 `heuristic`으로 렌더.
- 수용기준:
  - Given 확장 어휘 4종이 얽힌 픽스처, When rules 모드 실행, Then 위 알고리즘이
    예측하는 구간과 정확히 일치하고 리포트에 `heuristic` 라벨이 병기된다.
- 검증 레벨: E2E black-box (S-7)

### REQ-015 — `MarkerRule` 확장의 기존 행위 보존 (뷰 A)
- 유형: Functional
- 우선순위: Must
- 설명: `MarkerRule.matches` 시그니처가 턴 맥락(도구명·턴 번호)을 받도록 확장되고
  뷰 A 호출부가 갱신되지만, 기존 규칙 유형(cmd_contains 등)의 판정 행위는 불변이다.
  확장 어휘는 뷰 A 그룹에서도 동작한다.
- 수용기준:
  - Given 기존 demo 프로파일·데이터, When token-stats 뷰 A, Then 기존 골든과 동일.
  - Given 확장 어휘를 쓰는 `[marker_sets]`와 뷰 A 그룹, When token-stats, Then 뷰 A
    구간 귀속에 확장 어휘가 반영된다.
  - Given `after_turn=N` 규칙(턴 인덱스 고정 픽스처), When 뷰 A와 stage CLI에서
    각각 평가, Then 같은 물리적 턴을 가리킨다(REQ-001 교차 검증).
- 검증 레벨: E2E black-box (S-6/S-7 계열)

### REQ-016 — llm 모드 소비 재검증과 대상 외 run 처리
- 유형: Functional
- 우선순위: Must
- 설명: `mode="llm"` 소비 시 ① 대상 식별자·턴 수 대조 ② 모든 stage가 **현행**
  `[stage_schema]`에 속하는지 재검증하고 불일치 exit 1. boundaries는 단일 대상이며,
  분석 집합의 대상 외 run은 사유와 함께 생략(3면 노출, exit 0). 정상 소비 시 라벨
  `llm` 병기.
- 수용기준:
  - Given 정상 boundaries, When llm 모드 실행, Then 단계 표 + `llm` 라벨.
  - Given 턴 수 변조 / 스키마 드리프트 boundaries, When 실행, Then exit 1 + 원인.
  - Given 대상 외 run 혼재, When 실행, Then 그 run만 사유와 함께 생략되고 exit 0.
- 검증 레벨: E2E black-box (S-11)

### REQ-017 — `tokenstats-segment` CLI 신설
- 유형: Functional
- 우선순위: Must
- 설명: 새 콘솔 스크립트. 입력: CC 트랜스크립트(run 디렉터리/JSONL) 또는 Kiro 대화
  (`--db`/`--conversation-id`). `[stage_schema]` 선언 프로파일 필수 — 없으면 exit 2
  "단계 어휘 미선언".
- 수용기준:
  - Given 두 입력 형태 각각 + 유효 프로파일, When 실행(스텁 러너), Then exit 0 +
    boundaries.json 산출.
  - Given `[stage_schema]` 없는 프로파일, When 실행, Then exit 2 + 사유.
- 검증 레벨: E2E black-box (S-9)

### REQ-018 — 라벨링 기계 검증 가드
- 유형: Functional
- 우선순위: Must
- 설명: 가드 3종 — ① stage가 선언된 `[stage_schema]` id 집합에 속함 ② 턴 번호
  실재·구간 비중첩·단조 증가 ③ `evidence_quote`가 해당 구간 내 턴 원문의 정확한
  부분 문자열. 위반 시 exit 1 + 위반 내용 명시(보수적 실패).
- 수용기준:
  - Given 각 위반을 내는 스텁 러너 출력 4종(스키마 밖 stage / 부재·역행 턴 /
    **start는 단조 증가하나 구간이 겹침**(예: [1,10]과 [5,15]) / 지어낸
    evidence_quote), When tokenstats-segment, Then 각각 exit 1 + 어느 가드가 왜
    위반됐는지 출력.
- 검증 레벨: E2E black-box (S-10)

### REQ-019 — boundaries.json 산출물 계약
- 유형: Functional
- 우선순위: Must
- 설명: 검증 통과 구간 + 메타(대상 식별자, 턴 수, 러너, 프로파일 이름, 생성 시각)를
  담는다. 이 메타가 소비 시 재검증(REQ-016)의 근거다.
- 수용기준:
  - Given 정상 라벨링, When boundaries.json 검사, Then 구간 배열과 메타 5필드가
    존재한다.
- 검증 레벨: E2E black-box (S-9)

### REQ-020 — 러너 공유 모듈 승격 (+ kiro 러너)
- 유형: Functional
- 우선순위: Must
- 설명: narrate의 `RUNNERS`를 `tokenstats/core/runner.py`로 승격하고 narrate가 그
  경로를 import한다. `kiro` 엔트리를 추가한다 — 기존
  `tokenstats/runner/kiro_runner.py`의 검증된 호출 패턴
  (`["kiro-cli", "chat", <prompt>, "--no-interactive"]`)을 프롬프트 1-인자 러너
  형태로 조정해 재사용한다(완전 미지수 아님 — 실기기 확인은 플래그 재검증 수준).
  **주의**: `tokenstats/core/runner.py`(LLM 프롬프트 러너)와 기존
  `tokenstats/runner/`(kiro-run 실험 오케스트레이터 invoker)는 별개 모듈이다 —
  혼동 금지. narrate 기존 동작 무회귀.
- 수용기준:
  - Given 승격 후, When narrate 기존 테스트 실행, Then 전부 green.
  - Given 러너 표, When `kiro` 엔트리 조회, Then 비대화형 명령 배열을 반환한다.
- 검증 레벨: integration + E2E(S-12)

### REQ-021 — 플랫폼 매칭 기본 러너
- 유형: Functional
- 우선순위: Must
- 설명: CC 입력이면 `claude`, Kiro 입력이면 `kiro`가 기본 러너다. `--runner`로
  덮어쓸 수 있다.
- 수용기준:
  - Given CC/Kiro 입력 각각(러너 스텁), When 러너 미지정 실행, Then 플랫폼 일치
    러너가 선택된다. `--runner` 지정 시 그 러너가 쓰인다.
- 검증 레벨: E2E black-box (S-12)

### REQ-022 — 라벨링 프롬프트 계약 (원문 전문·선언 어휘 한정)
- 유형: Functional
- 우선순위: Must
- 설명: 프롬프트는 턴 원문 **전문**을 턴 번호와 함께 포함하고(손실 요약 금지 —
  가드 ③과 정합), 선언된 단계 id만으로 JSON을 요구한다. 러너 컨텍스트 초과가
  의심되는 실패는 잘라 보내지 않고 정직하게 실패한다(사유 명시).
- 수용기준:
  - Given 스텁 러너로 프롬프트 캡처, When 실행, Then 모든 턴 원문·턴 번호·선언 id
    목록이 프롬프트에 있고 요약·생략이 없다.
- 검증 레벨: integration (스텁 러너 캡처)

### REQ-023 — 라벨링 비용 분리 표기
- 유형: Functional
- 우선순위: Must
- 설명: stderr에 "라벨링 비용은 측정 대상 비용과 무관하며 합산되지 않는다"를
  명시하고, boundaries 메타(러너·시각)로 라벨링 실행을 분석 셀렉션에서 식별·제외
  가능하게 한다.
- 수용기준:
  - Given 라벨링 실행, When stderr·boundaries 검사, Then 분리 문구와 러너·시각
    메타가 존재한다.
- 검증 레벨: E2E black-box (S-14)

### REQ-024 — 하이브리드 워크플로 결정성
- 유형: Functional
- 우선순위: Must
- 설명: llm 라벨링(1 rep) → 경계를 `[marker_sets]` 규칙으로 굳힘 → 나머지 rep에
  `mode="rules"` 적용 시, 같은 데이터에 대한 귀속이 결정적으로 일치한다.
- 수용기준:
  - Given demo 픽스처 2 rep + llm 경계에서 수동 유도한 rules 프로파일, When 두 rep을
    rules 모드로 분석, Then 두 rep의 단계 귀속이 알고리즘 예측과 일치(재실행에도
    동일).
- 검증 레벨: E2E black-box (S-13)

### REQ-025 — 문서·계약 동기화
- 유형: Non-functional
- 우선순위: Must
- 설명: profile-schema.md(`[segmentation]`·확장 어휘·알고리즘), stats-json-contract.md
  (approx 블록·attribution 확장), guide.md(하이브리드 워크플로·tokenstats-segment),
  README(새 CLI), `tokenstats/core/kiro.py` docstring 필드 인벤토리
  (`context_usage_percentage`/`response_size`/`context_window_tokens`), **스킬
  SKILL.md 3종**(token-stats/kiro-stats/token-stats-instrument의 관련 절), **narrate
  모듈의 RUNNERS 경로 주석·문서**(`core/runner.py` 승격 반영)가 신 계약을 반영하고
  문서-동작 일치 단언 테스트(기존 `tests/e2e/test_generalization.py` 패턴)로 잠긴다.
- 수용기준:
  - Given 구현 완료 상태, When 문서 단언 테스트 실행, Then 각 문서(스킬 SKILL.md
    포함)에 신 계약 핵심 문자열이 존재한다.
- 검증 레벨: E2E(문서 게이트, S-15)

### REQ-026 — plan_credit 픽스처와 kiro-stats 골든 재생성
- 유형: Functional
- 우선순위: Must
- 설명: `tests/fixtures/kiro/build.py`에는 **`plan_conv()`가 이미 존재**하며 25개+
  테스트가 공유한다. 이 함수를 **그 자리에서 확장**해 `request_metadata`에
  `context_usage_percentage`/`response_size`를 **가산 필드**로 추가한다(기존
  소비자는 특정 키만 읽으므로 가산은 안전 — 단, 전체 스위트 green이 확인 조건).
  kiro-stats demo 골든을 실제 CLI 재실행으로 재생성한다(사유 커밋). 그 외 골든은
  불변이다.
- 수용기준:
  - Given 확장된 `plan_conv()`, When 전체 스위트 실행, Then 기존 공유 테스트 전부
    green(가산 필드의 부작용 0).
  - Given 재생성된 골든, When 전체 골든 테스트, Then green이며 stage-stats·kiro-stats
    골든은 머리말 줄만 변경, token-stats 골든은 diff 0.
    > 정정 사유(fix round 2 리뷰 확인, REQ-028 후행 추가로 인한 역전파): 원문
    > "kiro-stats 외 골든은 diff 0"은 REQ-028이 stage-stats 리포트 머리말에도
    > 세그먼테이션 모드·라벨 줄을 병기하게 되면서 자기모순이 됐다 —
    > `[segmentation]` 미선언 stage-stats 골든에도 "세그먼테이션: mode=markers
    > (라벨: measured)" 줄이 새로 실린다(token-stats는 이 머리말을 렌더하지
    > 않아 영향이 없다). 위 문구가 실제로 검증 가능한 형태다(stage-stats·
    > kiro-stats는 머리말 줄만 변경, token-stats만 완전 diff 0).
- 검증 레벨: E2E black-box (골든 게이트)

### REQ-027 — narrate 프롬프트의 attribution 어휘 확장
- 유형: Functional
- 우선순위: Must
- 설명: `tokenstats/cli_narrate.py`의 PROMPT는 현재 `measured`/`heuristic` 두 값만
  서술 지침으로 하드코딩한다. `approx`("근사치이며 $ 환산 없음을 명시")·`llm`("LLM
  추정 경계임을 명시") 서술 규칙을 추가한다 — 정직 게이트 목표(측정처럼 서술 금지)의
  narrate 층 연장.
- 수용기준:
  - Given 갱신된 PROMPT, When 내용 검사, Then approx·llm 각각에 대한 서술 규칙
    문자열이 존재한다.
- 검증 레벨: integration (프롬프트 내용 단언)

### REQ-028 — 세그먼테이션 모드·라벨 항상 병기
- 유형: Functional
- 우선순위: Must
- 설명: design spec "리포트 머리말과 stats.json에 모드·라벨이 항상 병기된다"의
  런타임 잠금(플랜 리뷰 M-I7 — 기존 REQ가 이 동작을 커버하지 않았다). stats.json
  최상위 `segmentation: {mode, attribution}` 필드가 `[segmentation]` 미선언
  시에도 `{mode: "markers", attribution: "measured"}`로 항상 존재하고, 리포트
  머리말에 `세그먼테이션: mode=…` 줄이 렌더된다(stage-stats·kiro-stats).
- 수용기준:
  - Given `[segmentation]` 미선언 demo 프로파일, When 실행, Then stats.json에
    `segmentation == {"mode": "markers", "attribution": "measured"}` + 리포트
    머리말 줄 존재.
  - Given `mode="rules"` 프로파일, When 실행, Then `{"mode": "rules",
    "attribution": "heuristic"}`.
- 검증 레벨: E2E black-box

## 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-001 | 턴 번호 정본 | tests/unit/test_segment_turns.py::test_seg_req001_* + tests/e2e/test_segmentation.py::test_seg_req015_after_turn_boundary_on_r_turn_same_across_paths | integration | 🟢 done |
| REQ-002 | 캐논 구간·RLE 어댑터 | tests/unit/test_segment_canon.py::test_seg_req002_* + tests/test_golden.py(무회귀) | integration | 🟢 done |
| REQ-003 | approx 창 크기 소스 | tests/e2e/test_kiro_stats.py::test_seg_req003_* | E2E | 🟢 done |
| REQ-004 | approx 증분·음수 Δ | tests/e2e/test_kiro_stats.py::test_seg_req004_* | E2E | 🟢 done |
| REQ-005 | response_size 원값 | tests/e2e/test_kiro_stats.py::test_seg_req005_* | E2E | 🟢 done |
| REQ-006 | approx 적용 범위·혼재 | tests/e2e/test_kiro_stats.py::test_seg_req006_* | E2E | 🟢 done |
| REQ-007 | approx 경계 소스·미귀속 | tests/e2e/test_kiro_stats.py::test_seg_req007_stage_rows_follow_markers_and_unattributed + tests/e2e/test_kiro_stats.py::test_seg_req007_approx_stage_rows_follow_llm_boundaries(mode=llm 배선, fix round 2) + tests/e2e/test_kiro_stats.py::test_seg_req007_approx_stage_rows_follow_rules(mode=rules, fix round 2) | E2E | 🟢 done |
| REQ-008 | approx 렌더·생략 3면 | tests/e2e/test_kiro_stats.py::test_seg_req008_* | E2E | 🟢 done |
| REQ-009 | stats.json approx 분리 | tests/e2e/test_kiro_stats.py::test_seg_req009_* | E2E | 🟢 done |
| REQ-010 | [segmentation] 검증 | tests/e2e/test_segmentation.py::test_seg_req010_* | E2E | 🟢 done |
| REQ-011 | 생략 하위호환 | tests/e2e/test_segmentation.py::test_seg_req011_* + 기존 골든 | E2E | 🟢 done |
| REQ-012 | 멤버십 술어 확장 | tests/e2e/test_segmentation.py::test_seg_req012_* | E2E | 🟢 done |
| REQ-013 | 경계 술어 | tests/e2e/test_segmentation.py::test_seg_req013_* | E2E | 🟢 done |
| REQ-014 | rules 평가 알고리즘 | tests/e2e/test_segmentation.py::test_seg_req014_* + test_seg_req028_segmentation_field_always_present(heuristic 라벨) | E2E | 🟢 done |
| REQ-015 | MarkerRule 행위 보존 | tests/e2e/test_segmentation.py::test_seg_req015_* + 기존 골든 | E2E | 🟢 done |
| REQ-016 | llm 소비 재검증 | tests/e2e/test_segmentation.py::test_seg_req016_* + tests/unit/test_kiro_marker_view.py::test_marker_view_req016_* + tests/unit/test_kiro_report.py::test_seg_req016_report_renders_llm_label_when_segmentation_llm | E2E | 🟢 done |
| REQ-017 | tokenstats-segment CLI | tests/e2e/test_segment_cli.py::test_seg_req017_* | E2E | 🟢 done |
| REQ-018 | 라벨링 가드 | tests/e2e/test_segment_cli.py::test_seg_req018_* | E2E | 🟢 done |
| REQ-019 | boundaries 계약 | tests/e2e/test_segment_cli.py::test_seg_req017_req019_cc_input_produces_boundaries | E2E | 🟢 done |
| REQ-020 | 러너 승격·kiro 러너 | tests/e2e/test_segment_cli.py::test_seg_req020_* + 기존 narrate 스위트 | E2E | 🟢 done |
| REQ-021 | 플랫폼 매칭 러너 | tests/e2e/test_segment_cli.py::test_seg_req021_* | E2E | 🟢 done |
| REQ-022 | 프롬프트 계약 | tests/unit/test_segment_prompt.py::test_seg_req022_* | integration | 🟢 done |
| REQ-023 | 라벨링 비용 분리 | tests/e2e/test_segment_cli.py::test_seg_req023_* | E2E | 🟢 done |
| REQ-024 | 하이브리드 결정성 | tests/e2e/test_segmentation.py::test_seg_req024_* | E2E | 🟢 done |
| REQ-025 | 문서·계약 동기화 | tests/e2e/test_segmentation.py::test_seg_req025_docs_* | E2E | 🟢 done |
| REQ-026 | plan_conv 확장·골든 재생성 | tests/test_golden.py + 전체 스위트 green | E2E | 🟢 done |
| REQ-027 | narrate PROMPT 확장 | tests/test_narrate.py::test_seg_req027_* | integration | 🟢 done |
| REQ-028 | 모드·라벨 항상 병기 | tests/e2e/test_segmentation.py::test_seg_req028_* + tests/unit/test_kiro_report.py::test_seg_req028_* | E2E | 🟢 done |

Coverage: 28/28 green (100%) — 대상 Must 28개 전부 green(Should/Could/Won't
없음, design spec의 비목표 8항은 REQ로 만들지 않았다). Task 10이 앞선 태스크가
🟡 partial로 남긴 세 REQ의 잔여 격차를 마감했다:

- **REQ-014**(rules 평가 알고리즘): Task 4가 배선한 `label_turns`/
  `parse_sequence_rules`/CLI 소비 분기에 더해, 이 태스크가 stats.json 최상위
  `segmentation.attribution` + 리포트 머리말 `- 세그먼테이션: mode=rules
  (라벨: heuristic)` 줄을 stage-stats·kiro-stats 양쪽에 배선했다
  (`test_seg_req028_segmentation_field_always_present`가 두 CLI × 두 모드
  4개 시나리오로 잠근다) — 수용기준 원문 "리포트에 `heuristic` 라벨이
  병기된다"가 이제 green이다.
- **REQ-016**(llm 소비 재검증): Task 8이 배선한 boundaries 재검증·대상 외 run
  생략에 더해, 이 태스크가 `llm` 라벨 병기를 마감했다 — stage-stats는
  `test_seg_req016_valid_boundaries_consumed_with_llm_label`에 라벨 단언을
  추가(E2E, 실 boundaries.json 소비 경로), kiro-stats는
  `test_seg_req016_report_renders_llm_label_when_segmentation_llm`(unit,
  cli_kiro.py가 `profile.segmentation.mode == "llm"`일 때 계산하는 것과
  동일한 segmentation dict로 stats_json.build/report.build를 직접 검증 —
  라벨 렌더 로직 자체가 모드에 무관한 공통 경로이므로 전용 SQLite E2E 없이도
  판별력이 있다).
- **REQ-026**(plan_conv 확장·골든 재생성): Task 5가 완료한 `plan_conv()` 가산
  확장에 더해, 이 태스크가 실제 CLI 재실행으로 골든 3종을 재생성했다 — diff는
  `stage-stats.demo.md`/`kiro-stats.demo.md`에 세그먼테이션 머리말 한 줄
  추가뿐(`token-stats.demo.md`는 diff 0 — 그 CLI는 이 태스크의 변경 대상이
  아니다), 전체 스위트 470 passed로 그 외 골든 불변을 확인했다.

## 커버리지 규칙

- 분모 = Must 28개 전부(이번 명세는 Should/Could 없음 — spec 단계에서 비목표로
  분리 완료).
- 테스트 파일 배치는 plan 단계에서 조정될 수 있으나, REQ-ID ↔ 테스트명 대응
  (`test_seg_reqNNN_*` — segmentation 네임스페이스 접두)은 유지한다. 매트릭스 상태
  갱신 주체·시점은 스킬 규칙(구현 에이전트가 🔴→🟡→🟢)을 따른다.
