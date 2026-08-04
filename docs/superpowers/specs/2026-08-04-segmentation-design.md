# token-stats 세그먼테이션 3모드 + Kiro plan 근사 토큰 설계 (2026-08-04)

## 배경

완전 범용화(2026-07-29) 이후 token-stats의 단계 귀속은 두 경로뿐이다: 실행 시점에
심은 마커(측정), 그리고 뷰 A 한정의 `[marker_sets]` 규칙(휴리스틱). 두 가지 공백이
남아 있다:

1. **마커 없이 이미 끝난 세션은 단계 분석이 불가능하다.** 일회성 작업·마커를 심지
   못한 실험은 사후에 단계를 붙일 방법이 없다. 반복 실험에서도 rep마다 마커를 심는
   비용이 있다.
2. **Kiro plan_credit 모드는 토큰이 전부 null이라 규모조차 보이지 않는다.** 정직
   게이트가 거짓 $0을 막는 것은 옳지만, 2026-08-04 실기기 조사에서
   `request_metadata.context_usage_percentage`(컨텍스트 창 대비 %, 소수 ~4자리)와
   `response_size`(응답 크기)가 plan 모드에서도 저장됨을 확인했다 — 측정은 아니지만
   **근사 규모**를 정직한 라벨과 함께 보여줄 수 있는 재료다. (같은 계열 필드가
   `user_turn_metadata.requests[]`에도 있다. 크레딧 수치 자체는 로컬 미저장 —
   stderr footer를 kiro-run이 캡처하는 현행 방식이 유일 경로로 유지된다.)

사용자 결정(2026-08-04): 세그먼테이션을 **3모드**(markers/rules/llm)로 일반화하고
(CC·Kiro 공통, 프로파일 선언), kiro-stats에 **approx 근사 토큰 층**을 신설한다.
자동 모드는 "LLM에게 트랜스크립트 라벨링"(플랫폼 일치 러너 — CC는 claude, Kiro는
kiro-cli), 사용 패턴은 "반복 실험 위주 + 일회성 일부", Kiro는 plan_credit 메인.

## 목표와 수용 기준

- **정직 게이트 불변식 유지·확장**: 측정 안 된 값을 측정처럼 렌더하지 않는다.
  새 층은 `approx`(근사)·`llm`(추정) 라벨로 `measured`/`heuristic`과 절대 섞이지
  않으며, approx에 $ 환산은 없다. bedrock 실측 경로·plan USD 억제는 무변경.
- 세그먼테이션 모드는 **프로파일이 선언**한다(선언 우선 철학). `llm` 모드도 단계
  어휘를 LLM이 짓지 않고 `[stage_schema]` 선언을 받아 **경계만 귀속**한다 —
  rep 간 비교 가능성 보존.
- LLM 라벨링 산출물은 narrate식 기계 검증 가드를 통과해야만 소비된다(위반 exit 1).
- 마커 없는 반복 실험의 하이브리드 워크플로(1 rep llm → rules로 굳혀 결정적
  재적용)가 guide에 절차화된다.
- 전체 스위트 green + 골든 갱신(의도 변경분은 실제 CLI 재실행으로 재생성, 사유
  커밋).

## 공유 개념: 턴 번호와 캐논 구간

이 문서의 "턴 번호"는 **캐논 시퀀스의 1-기준 인덱스**다 — CC는
`core/transcript.load_sequence`, Kiro는 `core/kiro.to_sequence`가 만드는 시퀀스에서
`kind: "a"`(assistant)와 `kind: "r"`(도구 결과) 엔트리를 **모두 포함해** 센다.
소비자는 다섯이다: rules 모드의 `after_turn`, llm 라벨링 프롬프트의 턴 번호 표기,
가드의 턴 대조, boundaries 소비 시 재검증, 그리고 **뷰 A 구간 귀속**(플랫폼 공통
정본). 뷰 A(`views/a_stage.py`)는 현재 `include_tool_results=False`(a만)로
로드하므로 **`True`로 통일**하고 r 엔트리는 집계에서 제외한다 — 집계 행위는
불변(골든 잠금)이고 턴 번호 기준만 통일된다. 통일하지 않으면 `after_turn=N`이 뷰
A와 stage CLI에서 서로 다른 물리적 턴을 가리키는 조용한 버그가 된다.

**캐논 구간 구조**: 세 모드의 단계 귀속은 "run(대화)별 구간 목록"
`[{stage, start_turn, end_turn}]`(겹침 없음·start 단조 증가, 같은 stage 재등장
허용)으로 수렴한다. 현행 markers 경로(`parse_sequence`)는 턴별
`(stage, …)` 튜플 스트림을 내므로, **연속 동일 stage를 묶는 RLE 어댑터**가 이
스트림을 캐논 구간으로 변환한다 — 캐논 인덱스는 `parse_sequence`를 옵트인
파라미터로 확장해 튜플과 병행 반환받는다(기존 호출부 무파괴). 기존 렌더 경로(단계
표·뷰 A 집계)는 어댑터를 거치지 않고(골든 불변), 캐논 구간이 필요한 신규
소비자(approx 단계 집계, boundaries 소비·재검증)만 어댑터를 쓴다.

## 설계

### 1. Kiro plan 모드 근사 토큰 층 (`approx`)

**입력 근거(실기기 검증 2026-08-04):** plan_credit 대화의 `request_metadata`는
토큰 5필드가 전부 null이지만 `context_usage_percentage`(예: `1.3790001`)와
`response_size`(예: `47`)는 턴마다 있다. `model_info`에는
`context_window_tokens`(실기기 확인: plan 대화에서 1_000_000)도 있다.

- **창 크기 W**: 대화별 `model_info.context_window_tokens`를 **우선 사용**하고,
  부재 시 `KIRO_CONTEXT_WINDOW = 1_000_000`(상수, `tokenstats/core/kiro_cost.py`)
  으로 폴백한다. 어느 소스를 썼는지 assumptions에 공시한다. 창 크기의 모델별
  추정(model_id 기반)은 비목표 — `model_id`가 `auto`뿐이라 판정 근거가 없고,
  실측 필드가 이미 있으므로 필요도 없다.
- **환산(턴별 선-반올림 후 차분 — 결정성)**: `ctx_k = round(cup_k / 100 × W)`,
  `Δctx_i = ctx_i − ctx_{i−1}`, `ctx_0 = 0`(따라서 첫 턴의 Δ는 기준값 자체).
  **음수 Δ(컴팩션/축소)는 뭉개지 않는다** — 단계 합산은 양수 Δ만 합산하되,
  `n_context_shrink`(음수 Δ 건수)를 **단계 행별로** 공시하고 총계 행에도 합산한다.
- **`response_size`는 토큰으로 환산하지 않는다** — 단위 불명(문자/바이트)의 출력
  프록시이므로 `response_size_sum`으로 원값 합산만 하고 단위를 "size"로 표기한다.
  문자→토큰 계수는 지어낸 값이 되므로 배제(정직 게이트).
- **적용 범위**: `usage_or_none(rm)`이 None인 턴(=실측 토큰 부재)에만 approx를
  만든다. bedrock 실측 대화는 approx를 만들지 않는다(중복·혼동 방지). 두 층이 한
  리포트에 공존할 수 있다(대화별 혼재 시 각자 자기 층에만 기여 — S-17이 검증).
- **단계별 집계의 경계 소스**: approx의 "단계별" 행은 **현재 프로파일의
  `[segmentation]` 모드가 산출한 캐논 구간**을 소비한다 — `[segmentation]` 미선언
  시 기본 `markers`(= marker_view와 같은 마커 경계)다. 어느 구간에도 속하지 않는
  턴(경계 이전·마커 없는 대화)은 버리지 않고 **"미귀속" 행**으로 합산한다 — 마커
  없는 plan 대화도 총 규모는 보이게(배경 1·2의 결합 지점).
- **렌더(kiro-stats)**: 단계 표(marker_view)와 별도의 "근사 토큰(plan 모드)" 절을
  신설 — 단계별(+미귀속·총계) `approx_context_tokens` 증분 합·`response_size_sum`·
  턴 수·`n_context_shrink`. 머리말에 근사 근거·창 크기 소스·"$ 환산 불가(크레딧은
  stderr footer만)"를 명시. `context_usage_percentage`까지 없는 대화(구버전
  스키마)는 approx 절이 사유와 함께 생략된다(조용한 생략 금지 — 리포트·stderr·JSON
  3면).
- **stats.json**: 최상위 `approx` 블록(측정 필드와 키 공간 분리). 스케치:

  ```json
  "approx": {
    "attribution": "approx",
    "assumptions": {
      "basis": ["context_usage_percentage", "response_size"],
      "window_sources": {"model_info": 2, "fallback_constant": 0},
      "fallback_window": 1000000
    },
    "n_conversations": 2,
    "stages": {
      "plan": {"approx_context_tokens_delta": 12345, "response_size_sum": 4567,
               "n_turns": 9, "n_context_shrink": 0}
    },
    "unattributed": {"approx_context_tokens_delta": 900, "response_size_sum": 88,
                     "n_turns": 3, "n_context_shrink": 1},
    "total": {"approx_context_tokens_delta": 13245, "response_size_sum": 4655,
              "n_turns": 12, "n_context_shrink": 1}
  }
  ```

  기존 measured 키 아래에 approx 수치가 들어가는 일이 없어야 한다(게이트 테스트로
  잠금). `attribution` 값 어휘는 `measured`/`heuristic`/`approx`/`llm`으로 확장.
- `user_turn_metadata.requests[]`는 이번 범위에서 **참조하지 않는다** —
  `request_metadata`와 동일 계열이며 중복 합산 위험만 있다(비목표에 기록).

### 2. 세그먼테이션 3모드 (프로파일 선언, CC·Kiro 공통)

프로파일에 옵셔널 `[segmentation]` 섹션을 신설한다. 생략 시 `mode = "markers"`
(현행과 완전 동일 — 하위호환). 모르는 키·모순 선언(예: rules인데 `marker_set`
누락)은 exit 2(도메인 설정 관례). `boundaries` 상대경로는 `[paths]` 관례와
동일하게 **TOML 파일 위치 기준**으로 해석한다.

```toml
[segmentation]
mode = "markers"            # markers | rules | llm
marker_set = "myproj"       # rules 모드 필수: [marker_sets] 이름 참조
boundaries = "out/b.json"   # llm 모드 필수: tokenstats-segment 산출물 경로
```

| 모드 | 성격 | 귀속 근거 | attribution 라벨 |
|---|---|---|---|
| `markers` | 측정 | 실행 시 심은 마커 (현행) | `measured` |
| `rules` | 준측정 | 수동 선언 규칙의 결정적 적용 (사후 가능) | `heuristic` |
| `llm` | 추정 | LLM이 산출한 경계(기계 검증 통과분) | `llm` |

**적용 대상**: `[segmentation]`은 단계 귀속을 수행하는 CLI(stage-stats·kiro-stats)의
모드 선언이다. token-stats 뷰 A의 그룹별 선언 계약(`view_groups.A[].markers` →
`[marker_sets]` 참조, `attribution` 필드)은 그대로다. 다만 아래 어휘 확장을 위해
`MarkerRule.matches`의 시그니처는 턴 맥락(도구명·턴 번호)을 받도록 바뀌고 뷰 A
호출부(`views/a_stage.py`)도 그에 맞춰 갱신된다 — **기존 규칙 유형의 행위는
불변**(기존 골든이 잠근다)이고, 확장 어휘는 같은 `[marker_sets]`를 참조하는 뷰 A
그룹에서도 동작한다.

- **`markers`**: 현행 그대로(파싱·렌더 경로·골든 불변). kiro-run `[markers]`
  주입·token-stats-instrument 스킬 흐름 무변경. 캐논 구간이 필요한 신규 소비자용
  RLE 어댑터만 추가(공유 개념 절).
- **`rules`**: 뷰 A 한정이던 `[marker_sets]` 규칙 귀속을 stage-stats·kiro-stats의
  단계 귀속에도 쓸 수 있게 한다. 규칙 어휘를 두 부류로 확장한다:
  - **멤버십 술어**(턴 내용이 근거 — "이 턴은 stage X"): 기존 `cmd_contains`/
    `path_contains`/`path_suffix`/`path_regex` + 신규 `tool_names`(도구명 시그니처,
    kiro 캐논명 매핑 후 기준)·`cmd_regex`(명령 정규식).
  - **경계 술어**(턴 위치·이벤트가 근거 — "여기서 그 규칙의 stage 구간이 시작"):
    신규 `subagent_boundary = true`(서브에이전트 호출(Task) tool_use 턴에서 매칭)·
    `after_turn = N`(턴 N+1에서 1회 매칭). 경계 술어는 **경계 턴에서만** 매칭된다 —
    "이후 전부"가 아니라 구간을 여는 트리거다(이후 턴은 전방 귀속으로 이어진다).

  **평가 알고리즘(결정적)**:
  1. 각 턴에 대해 규칙을 **선언 순서**로 평가, 첫 매칭 규칙의 `stage`가 그 턴의
     라벨(한 턴에 멤버십·경계 술어가 동시에 맞아도 선언 순서가 유일한 우선순위).
     한 규칙 안에 여러 술어가 있으면 하나라도 맞으면 매칭(기존 의미 유지).
  2. 무매칭 턴은 직전 라벨로 전방 귀속(뷰 A의 기존 관례). 첫 라벨 이전 턴은
     미귀속.
  3. 턴별 라벨 스트림을 RLE로 묶어 캐논 구간을 만든다. 같은 stage의 재등장은
     별개 구간으로 허용된다.
- **`llm`**: 사후·일회성 전용. 아래 3의 `tokenstats-segment`가 만든 boundaries
  파일을 소비한다. 소비 시점에 가드를 재검증한다(파일 변조·트랜스크립트 교체·
  스키마 드리프트 대비): ① 대상 식별자·턴 수 대조 ② 모든 `stage`가 **현행**
  `[stage_schema]` id 집합에 속하는지 — 불일치 exit 1. boundaries는 **단일
  대상**(run 1개/대화 1개)을 가리킨다 — 분석 대상 집합에 대상 외 run이 섞여 있으면
  그 run들의 단계 귀속은 사유("boundaries 대상 아님")와 함께 생략된다(3면 노출,
  exit 0) — 하이브리드 워크플로(§4)에서 나머지 rep는 rules로 처리하는 것이
  정상 경로다.

리포트 머리말과 stats.json에 모드·라벨이 항상 병기된다.

### 3. LLM 라벨러 CLI: `tokenstats-segment`

새 CLI(콘솔 스크립트). 입력: CC 트랜스크립트(run 디렉터리/JSONL) 또는 Kiro 대화
(`--db`/`--conversation-id`), 그리고 `[stage_schema]`가 선언된 프로파일(필수 —
없으면 exit 2 "단계 어휘 미선언").

- **러너**: narrate의 `RUNNERS`를 **`tokenstats/core/runner.py`로 승격**해 공유한다
  (`narrate/cli_narrate.py`의 import도 그 경로로 이동). `kiro` 엔트리를 추가한다 —
  기존 `tokenstats/runner/kiro_runner.py`(실험 오케스트레이터 invoker — 이번 러너와
  **별개 모듈**, 혼동 주의)의 검증된 호출 패턴
  `["kiro-cli", "chat", <prompt>, "--no-interactive"]`를 프롬프트 1-인자 러너 형태로
  조정해 재사용한다(실기기 확인은 플래그 재검증 수준). 플랫폼 매칭이 기본값 —
  CC 입력이면 `claude`, Kiro 입력이면 `kiro`. `--runner`로 덮어쓸 수 있되 기본은
  대상 플랫폼과 일치시킨다(사용자 결정: claude 껀 claude, kiro 껀 kiro).
- **프롬프트 계약**: **턴 원문 전문을 턴 번호(공유 개념 절의 정본)와 함께 그대로
  포함**한다 — 손실 요약을 보내면 아래 가드 3(정확 부분 문자열)을 모델이 원리적으로
  통과할 수 없다. 선언된 단계 id·역할 목록을 주고, **선언된 id만으로**
  `{segments: [{stage, start_turn, end_turn, evidence_quote}]}` JSON을 요구한다.
  어휘 창작 금지.
- **기계 검증 가드(narrate verify 철학 — 보수적 실패, 위반 exit 1)**:
  1. `stage`가 선언된 `[stage_schema]` id 집합에 속한다.
  2. 턴 번호가 실재하고, 구간이 겹치지 않고 단조 증가한다.
  3. `evidence_quote`가 해당 구간 내 턴 원문의 **정확한 부분 문자열**이다(근사
     매칭 없음).
- **산출물** `boundaries.json`: 검증 통과한 구간 + 메타(대상 식별자, 턴 수, 러너,
  프로파일 이름, 생성 시각). 이 메타가 소비 시 재검증의 근거다.
- **라벨링 비용 분리**: 라벨링 실행 자체가 비용(특히 Kiro 크레딧)을 소모한다.
  stderr에 "라벨링 비용은 측정 대상 비용과 무관하며 합산되지 않는다"를 명시하고,
  boundaries.json 메타에 러너·시각을 남겨 분석 대상 셀렉션에서 라벨링 대화를
  식별·제외할 수 있게 한다. guide에 분리 절차(라벨링은 분석 대상 프로젝트 key
  밖에서 실행 권장)를 문서화.

### 4. 하이브리드 워크플로 문서화

guide.md에 절차화한다: 마커 없는 반복 실험은 ① rep 1개만 `tokenstats-segment`로
llm 라벨링 → ② 산출된 경계를 사람이 확인하고 `[marker_sets]` 규칙(확장 어휘)으로
굳힘 → ③ 나머지 rep에 `mode = "rules"`로 결정적 적용. rep 간 비교표에는
`heuristic` 라벨이 일관 적용된다(1 rep만 `llm` 라벨로 섞어 비교하지 않는다 —
비교 가능성 원칙). 규칙 TOML 자동 생성(`--emit-rules`)은 비목표(수동 굳힘이 검토
지점 그 자체다).

### 5. 문서·계약 갱신

- `docs/profile-schema.md`: `[segmentation]` 섹션(경로 해석 규칙 포함),
  `[marker_sets]` 확장 어휘(멤버십/경계 술어·평가 알고리즘), approx 층의
  kiro-stats 적용.
- `docs/stats-json-contract.md`: `approx` 블록(위 스케치), `attribution` 값 확장
  (`measured`/`heuristic`/`approx`/`llm`), segmentation 모드 필드.
- `docs/guide.md`: 하이브리드 워크플로, `tokenstats-segment` 사용법.
- `tokenstats/core/kiro.py` 모듈 docstring의 `request_metadata` 필드 인벤토리에
  `context_usage_percentage`/`response_size`(및 `model_info.context_window_tokens`)
  반영 — 코드 정본 주석과 실소비 필드의 어긋남 방지.
- `tokenstats/core/runner.py` 승격에 따른 narrate 문서·주석 갱신.
- README: 새 CLI 소개(1줄 수준). 스킬 SKILL.md 3종(`token-stats`/`kiro-stats`/
  `token-stats-instrument`)의 관련 절 갱신. CLAUDE.md 계약 문서 목록 갱신(필요시).
- `tokenstats/cli_narrate.py`의 PROMPT attribution 지침을 `approx`("근사치·$ 환산
  없음 명시")·`llm`("LLM 추정 경계임을 명시")까지 확장 — 정직 게이트의 narrate 층
  연장.
- 골든: kiro-stats 데모 골든에 approx 절이 추가되므로 재생성(실제 CLI 재실행,
  사유 커밋). demo Kiro 픽스처에 plan_credit 대화가 없다면
  `tests/fixtures/kiro/build.py`에 plan 대화(context_usage_percentage 포함)를
  추가한다(결정적 생성 관례 유지).

### 6. 비목표

- approx 토큰의 $ 환산·크레딧 환산(근거 없음 — 크레딧 단가 등 변수 다수).
- `response_size`의 토큰 환산(계수가 허구).
- 컨텍스트 창 크기의 model_id 기반 추정(실측 필드 우선 + 상수 폴백으로 충분).
- `user_turn_metadata.requests[]` 소비(중복 계열).
- LLM의 단계 어휘 창작·스키마 자동 생성.
- `--emit-rules`(경계→규칙 TOML 자동 변환).
- kiro-stats `[pricing]` 적용(기존 범위 밖 결정 유지).
- 대화형 라벨링·다회 평균(one-shot 전용 — 재현성은 hybrid 굳힘으로 확보).

## E2E / 수용 테스트 명세

기존 골든·계약은 demo 데이터 기준으로 유지·확장한다. 신규 계약:

| ID | 시나리오 | 기대 |
|---|---|---|
| S-1 | plan_credit 픽스처로 kiro-stats | approx 절 렌더(라벨·창 소스·가정 명시), $ 0건, exit 0 |
| S-2 | stats.json에서 approx 블록 | measured 키 공간과 분리, `attribution:"approx"`, assumptions(창 소스 포함) 존재 |
| S-3 | bedrock 픽스처로 kiro-stats | approx 절 없음 — 실측 경로 골든 불변 |
| S-4 | `context_usage_percentage` 부재(구버전) 픽스처 | approx 절 사유와 함께 생략, 3면 노출, exit 0 |
| S-5 | 음수 Δctx 포함 픽스처 | 단계 합산은 양수 Δ만, `n_context_shrink` 행별+총계 공시 |
| S-6 | `[segmentation]` 생략 프로파일 | 현행과 동일 출력(하위호환 — 기존 골든 불변) |
| S-7 | `mode="rules"` + 확장 어휘(tool_names/cmd_regex/subagent_boundary/after_turn 각 ≥1) | 평가 알고리즘(선언 순서 우선·경계 턴 1회 매칭·전방 귀속·RLE)대로 귀속, 라벨 `heuristic` |
| S-8 | `[segmentation]`/`[marker_sets]` 모순·모르는 키(예: rules인데 marker_set 누락) | exit 2 + 사유 |
| S-9 | tokenstats-segment 정상 경로(스텁 러너) | 가드 통과 boundaries.json 생성, 메타 포함 |
| S-10 | 가드 위반 4종(스키마 밖 stage / 부재·역행 턴 / start 단조이나 구간 겹침 / 지어낸 evidence_quote) | 각각 exit 1 + 위반 명시 |
| S-11 | `mode="llm"` 소비: 정상 / 턴 수 변조 / 스키마 드리프트(현행 스키마에서 stage 제거) / 대상 외 run 혼재 | 정상 시 라벨 `llm`; 변조·드리프트 exit 1; 대상 외 run은 사유와 함께 생략(exit 0) |
| S-12 | 플랫폼 매칭 기본 러너(CC 입력→claude, Kiro 입력→kiro) + `core/runner.py` 승격 후 narrate 동작 | 러너 선택 로직 확인(스텁), `--runner` 덮어쓰기, narrate 무회귀 |
| S-13 | 하이브리드: llm 경계→수동 rules 굳힘→다른 rep에 rules 적용(demo 픽스처) | 두 rep의 단계 귀속 일치(결정성) |
| S-14 | 라벨링 비용 분리 | stderr 분리 문구 + boundaries 메타에 러너·시각 |
| S-15 | 문서 게이트 — 기존 문서-동작 일치 단언 패턴(`tests/e2e/test_generalization.py` 계열)에 신 계약 단언 추가 | profile-schema/stats-json-contract/guide/README가 신 계약 반영 |
| S-16 | 세그먼테이션×approx 결합: `mode="rules"`(또는 llm) 프로파일 + **미선언(기본 markers+RLE)** 각각으로 plan_credit 대화 분석 | approx 단계 행이 해당 모드의 캐논 구간 기준으로 집계, 미귀속 행 동작 확인 |
| S-17 | bedrock + plan_credit **혼재** 데이터셋으로 kiro-stats | measured 층은 bedrock만, approx 층은 plan만 반영 — 상호 수치 혼입 0 |

실제 LLM 러너를 요구하는 검증은 narrate 관례를 따라 환경 게이트 스킵(스텁 러너로
로직은 상시 검증). E2E는 out-of-process CLI 실행 기준(현행 스위트 관례).

## 리스크와 완화

- **`context_usage_percentage` 의미의 가정 의존**(% 산출 기준 불명): approx 라벨 +
  assumptions 공시가 완화. 창 크기는 실측 필드 우선이라 상수 가정의 노출이 좁다.
- **업스트림 스키마 변동**(필드 개명·소실): S-4의 우아한 생략 경로가 안전망 —
  크래시·거짓 0 없이 사유와 함께 생략.
- **LLM 라벨 비결정성**: one-shot + hybrid 굳힘 워크플로가 완화. boundaries 파일이
  결정적 재현의 고정점.
- **라벨러 컨텍스트 한계**: 프롬프트가 턴 원문 전문을 요구하므로 긴 트랜스크립트는
  러너 컨텍스트를 넘칠 수 있다 — 초과 시 잘라 보내지 않고 정직하게 실패(사유
  명시)한다. 요약 전송은 가드 3과 원리적으로 충돌하므로 금지.
- **evidence 정확 부분 문자열 요구의 오탐(반려)**: 프롬프트에 "원문 그대로 짧게
  인용" 지시 + 인용 최대 길이 제한으로 완화. 오탐은 재실행으로 해소 가능하지만
  미탐은 가드 존재 이유를 무너뜨린다(보수적 실패 — narrate 관례).
- **`MarkerRule.matches` 시그니처 변경 파급**(뷰 A 호출부): 기존 규칙 유형의
  행위 불변을 기존 골든·뷰 A 테스트가 잠근다 — 시그니처만 바뀌고 판정이 바뀌면
  회귀로 검출된다.
- **골든 변경 파급**: 변경은 kiro-stats 골든(approx 절 추가)에 한정될 것으로
  예상. S-3·S-6이 "그 외 골든 불변"을 잠근다. 재생성은 실제 CLI 재실행으로.
- **kiro-cli 비대화형 호출 형태 불확실**: 구현 시 실기기 검증 후 러너 표에 확정
  기록(러너 실패는 narrate처럼 exit 구분으로 정직하게 실패).

## 리뷰 기록 (2026-08-04, 3-벤더)

Sonnet(본)·Gemini·Sonnet(Cursor 키체인 실패 폴백) 3자 리뷰. 판정: 전 항목 채택
1건 기각 — 기각: "requirements-spec 단계를 조건으로 명기하라"(폴백 I7)는 문서
결함이 아니라 이미 확립된 파이프라인 절차라 스펙 본문 대상 아님. 채택분 반영:
rules 평가 알고리즘 명시(3자 공통 최상위 지적), 뷰 A 시그니처 변경 명시, markers
RLE 어댑터, 턴 번호 정본 정의, `context_window_tokens` 우선 사용, approx×
세그먼테이션 결합 지점(S-16), boundaries 단일 대상·스키마 드리프트 재검증, 러너
승격 경로(`core/runner.py`), 프롬프트 원문 전문 요구, n_context_shrink 행별 공시,
approx JSON 스케치, boundaries 경로 해석 기준, kiro.py docstring 갱신, S-15 기존
패턴 명시.

**요구사항 리뷰 라운드 역전파(2026-08-04)**: 요구사항명세 3-벤더 리뷰에서 나온
설계 관련 판정을 이 문서에 반영 — 뷰 A `include_tool_results` 캐논 통일(턴 번호
5번째 소비자), Δctx 선-반올림 공식, S-17(혼재 데이터셋)·S-16 미선언 경로 추가,
S-10 4종 확대(구간 겹침), kiro 러너의 기존 `kiro_runner.py` 패턴 참조, narrate
PROMPT attribution 확장, RLE 어댑터의 인덱스 소스(parse_sequence 옵트인 확장).
