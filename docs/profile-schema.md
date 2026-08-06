# 프로파일 TOML 스키마

프로파일은 "이 데이터셋에서 어떤 셀을 측정하려 했는가"를 선언하는 파일이다. 코드는
`tokenstats/core/profile.py`(`load_profile`)가 이 TOML을 읽어 `Profile`/`Cell`
객체로 만든다. 새 데이터셋을 추가할 때 **코드를 고치지 않고** TOML 파일 하나만
추가하면 되는 이유가 이 계약이다.

내장 프로파일은 `tokenstats/profiles/*.toml`에 있다(동봉 예제 `demo`). `--profile`에
내장 이름을 주면 그 파일을, 그렇지 않으면 임의 경로를 TOML 파일로 읽는다.

## 왜 프로파일이 자동탐지를 대체하는가

프로파일이 선언하는 것은 **데이터에서 유도할 수 없는 사실**이다. 예를 들어 어느
실험 프로파일이 `baseline_opus`, `variant_a_sonnet`, `variant_b_sonnet` 세 셀을
측정 대상으로 선언했는데 그중 `variant_b_sonnet`은 실험 데이터에 실제로 존재하지
않는다고 하자 — 측정하려고 설계했지만 실행하지 않은 것이다. 이 "측정하려 했으나
미측정"이라는 사실 자체가 실험 설계자만 아는 정보이고, 데이터의 부재로부터는
유도되지 않는다. 자동탐지(`--profile` 생략)는 실재하는 arm만 셀로 보므로
`variant_b_sonnet`은 아예 나타나지 않고, 결과적으로 "왜 그 열이 없지?"에 답하지
못한다. `--profile`이 있으면 이 셀이 빈 열 + `WARNING`으로 렌더된다.

## 최상위 필드

```toml
schema_version = 1
name = "demo"
default_reps = [1, 2]
n = 3
run_id_template = "{arm}-n{n}-r{rep}"
```

| 필드 | 타입 | 뜻 |
|---|---|---|
| `schema_version` | int | 프로파일 스키마 버전. 현재 `1`. `load_profile`은 이 값을 검사하지 않는다 — 있으면 읽히지만 강제되지 않는다 |
| `name` | str | 프로파일 이름(옵셔널 — 없으면 TOML 파일명 stem). `stats.json`의 `dataset.name`/`dataset.profile`에 그대로 들어간다 |
| `default_reps` | int 배열 | `--reps`(`stage-stats`) 미지정 시 쓰는 rep 목록. `token-stats`엔 `--reps` 인자가 없어(REQ-027 범위 밖) 이 값이 항상 그대로 쓰인다 |
| `n` | int | run_id 템플릿의 `{n}` — 실험의 표본 크기(엔드포인트 수 등) |
| `run_id_template` | str | run 디렉터리 이름 패턴. `{arm}`/`{n}`/`{rep}`를 채워 `Profile.run_id(cell, rep)`가 실제 run_id를 만든다 |

## `[[cells]]` — 측정 매트릭스

```toml
[[cells]]
label = "prebundled/opus"
arm = "prebundled"
model = "opus"
topology = "pack_based"
template_like = true
pack_based = true
```

| 필드 | 타입 | 뜻 |
|---|---|---|
| `label` | str | 리포트 표의 열 제목(사람이 읽는 표시 이름) |
| `arm` | str | run 디렉터리 이름에 실제로 쓰이는 arm 식별자(`run_id_template`의 `{arm}`에 채워짐) |
| `model` | str | 표시·문서용(`opus`/`sonnet` 등). 셀 선택 로직에는 쓰이지 않는다 |
| `topology` | str | `direct` \| `pack_based` \| `template` \| `subagent` \| `script_driven`. 아래 "topology 값" 참고 |
| `template_like` | bool | 넓은 술어. **아래 별도 절 참고** |
| `pack_based` | bool | 좁은 술어. **아래 별도 절 참고** |

### topology 값이 켜는 동작

| topology | 효과 |
|---|---|
| `direct` | 표준 판정(마커만 있고 증거가 없으면 "생략 의심") |
| `subagent` | 스테이지가 원장에서 별도 유닛(트랜스크립트 파일)으로 분리됨 — 원장 실측 그대로 집계 (`token-stats` 뷰 A가 `cell.topology == "subagent"`로 이 셀을 골라 원장을 집계한다) |
| `script_driven` | 오케스트레이터 없이 스테이지별로 독립 호출됨 |
| `template` | 템플릿 기반 계열(spec을 실제로 생성하지만 마커는 정상적으로 남기는 arm) — 아래 두 술어 절 참고 |
| `pack_based` | 사전 번들링 계열(하네스가 분석 단계를 대신 수행해 애초에 마커를 안 남기는 arm) — 아래 두 술어 절 참고 |

`template`과 `pack_based`는 표시·구분 용도이며, 실제 판정 로직은 `template_like`/
`pack_based`(불리언 필드, 아래)가 켠다 — 이름이 겹치는 것에 주의한다.

### `template_like`와 `pack_based`가 왜 서로 다른 독립 필드인가

이 프로젝트에서 가장 잘못 합치기 쉬운 지점이다. 겉보기엔 "template류 arm인가"라는
하나의 질문처럼 보이지만, 실제로는 서로 다른 두 개의 필드다 — 다만 현재 실제로
판정에 쓰이는 것은 하나뿐이다:

| 필드 | 현재 상태 |
|---|---|
| `template_like` (넓음) | **선언 전용** — 현재 어떤 판정에도 쓰이지 않는다. spec JSON 안의 `VTC_`(변조 케이스) 항목을 step2b 증거 카운트에 가산하던 옛 legacy 동작은 REQ-010으로 계약이 소멸했다(대상 함수 `count_step2b_artifacts`는 이미 프로덕션 미사용 죽은 코드였다 — 삭제됨). 존치 여부는 후속 REQ 대상. |
| `pack_based` (좁음) | **판정에 쓰인다** — "마커가 없어도 증거가 있으면 정상"으로 판정한다(프리번들 arm은 애초에 프롬프트 단계 마커를 안 남기고 산출물만 내므로). `reconcile()`이 실제로 읽는 유일한 술어. |

두 술어가 **갈리는 지점**이 템플릿 기반(`template`) 계열이다:

| arm 예시 | `template_like` | `pack_based` |
|---|---|---|
| 일반 direct 계열 | `false` | `false` |
| 템플릿 기반(`template`) 계열 | **`true`** | **`false`** ← 갈리는 지점 |
| 사전 번들링(`pack_based`) 계열 | `true` | `true` |

템플릿 기반 계열은 설계상 VTC-in-spec 카운팅(위 표의 `template_like` 동작)을 받고
"마커 없음=정상"(`pack_based` 동작)은 적용받지 않는 것으로 구분돼 있었다 —
오케스트레이터가 마커를 정상적으로 남기는 arm이므로 마커가 없으면 진짜로 생략
의심이 맞기 때문이다. 다만 위에서 밝혔듯 `template_like` 쪽의 실제 카운팅 동작은
현재 코드에 없다(REQ-010으로 계약 소멸) — 지금 유효한 것은 `pack_based=false`가
"이 계열은 마커 없음=정상 판정을 받지 않는다"를 계속 강제한다는 사실뿐이다.

**두 필드를 하나로 합치면(예: `topology == "template"`이면 `pack_based`까지 파생시
키면) `pack_based=false`인 이유가 사라진다** — 템플릿 기반 계열이
`pack_based=false`인 이유를 모르고 두 술어를 하나로 뭉치면(예: "template 계열이면
다 pack_based") 그 계열에도 "마커 없음=정상" 판정이 잘못 켜져 대사(reconciliation)
결과가 조용히 달라진다(골든 회귀). 두 필드를 프로파일에 독립적으로 유지하는 것
자체가 이 회귀를 막는 장치이며, `template_like`를 지금 당장 지우지 않고 남겨두는
것도 이 이력(VTC-in-spec 카운팅이 있었다는 사실)과 향후 재도입 여지를 보존하기
위해서다.

## `[view_groups]` — 뷰별 명시적 run 선택

`cells`가 "무엇을 측정했는가"의 매트릭스라면, `view_groups`는 "`token-stats`의
각 뷰가 어떤 run들을 어떻게 묶어 보여줄지"의 선언이다. `cells`만으로는 뷰 A의
단일 세션 계열(마커 휴리스틱 귀속이 필요한 arm) 같은 것을 구성할 수 없다.

```toml
[view_groups]
[[view_groups.A]]
label = "solo"
run_ids = ["solo-n3-r1", "solo-n3-r2"]
model = "sonnet"
attribution = "heuristic"
markers = "demo"
```

| 뷰 | 형태 | 필드 |
|---|---|---|
| `view_groups.A` | 배열(`[[view_groups.A]]`) | `label`, `run_ids`(이 그룹에 포함할 run_id 목록), `model`, `attribution`(`"measured"` \| `"heuristic"`), `markers`(`[marker_sets.<이름>]`에 선언한 이름 — 어느 마커셋을 쓸지) |
| `view_groups.B` | 배열 | `label`, `run_ids`, `model` — 산출물 유형별 뷰의 run 묶음 |
| `view_groups.C` | 단일 테이블 | `run_ids` — 엔드포인트 귀속이 가능한(per_endpoint 토폴로지) run 목록 |
| `view_groups.D` | 단일 테이블 | `stub_manifest_runs` — 스텁 엔드포인트 존재 여부를 판정할 때 참조할 산출물 manifest가 있는 run |

`view_groups.A`의 `markers` 필드는 프로파일이 `[marker_sets.<이름>]`으로 직접
선언한 마커셋 이름을 참조한다(`profile.marker_sets`, `tokenstats/views/a_stage.py`) —
그 이름이 정의돼 있지 않으면 이 그룹은 사유("마커셋 '...' 이 정의되지 않았습니다")와
함께 생략된다. `attribution`은 `stats.json`(`docs/stats-json-contract.md`
참고)에도 그대로 실려, 서술기가 "실측"과 "추정"을 뒤섞어 서술하지 않게 한다.

**`view_groups`가 없으면**: 그 뷰는 조용히 생략되지 않고, 리포트 본문과 표준에러
양쪽에 생략 사유가 남는다(§5 "조용한 생략 금지").

## 새 데이터셋 추가 절차

1. `[[cells]]`로 그 데이터셋에서 측정한(또는 측정하려 했던) arm×model 조합을 전부
   선언한다. 실제로 없는 조합도 "측정 의도"로 선언해두면 빈 열 + WARNING으로
   정직하게 렌더된다.
2. `token-stats`의 뷰 A/B/C/D 중 쓰고 싶은 뷰가 있으면 그 뷰의 `[view_groups.X]`를
   채운다. 채우지 않은 뷰는 자동으로 생략된다(크래시하지 않는다).
3. `template_like`/`pack_based`는 그 arm의 실험 설계를 알고 있는 사람이 직접
   판단해서 채운다 — 위 절의 표를 참고해 두 값을 각각 독립적으로 결정한다.
4. `--profile /path/to/new.toml`로 실행해본다. `stage-stats`/`token-stats` 모두
   내장 이름이 아니면 임의 경로를 그대로 TOML로 읽는다.

---

## `[paths]` — 경로 기본값 (usability, 2026-07-26)

CLI 경로 인자의 기본값. **CLI 인자가 항상 우선**하고, 상대경로는 TOML 파일
위치 기준으로 해석하며 `~`를 확장한다. 각 CLI는 자기가 아는 키만 쓴다 —
token-stats: `ledger`/`runs`/`endpoints`/`sut`/`out`/`json`, stage-stats:
`runs`/`endpoints`/`sut`/`out`/`json`, kiro-stats: `db`/`ledger`/`endpoints`/
`out`/`json`/`kirocrew_usage`(kirocrew REQ-008 — 아래 참고)/`acp_sessions`
(kcal REQ-012 — 아래 참고). 값은 문자열이어야 하며 아니면 로드가 exit
2로 실패한다.

`kirocrew_usage`는 kiro-stats만 쓰는 키로, `--kirocrew-usage` CLI 인자와 같은
값을 받는다(CLI가 우선) — kirocrew(https://github.com/kirodotdev/kirocrew)가
`<data_home>/usage/tokens/YYYY-MM-DD.jsonl`에 남기는 turn 단위 provider
사용량 로그 디렉터리를 가리킨다. 상대경로는 다른 `[paths]` 키와 동일하게
이 TOML 파일 위치 기준으로 해석된다. 생략하면 kiro-stats가
`$KIROCREW_HOME`(또는 `~/.kiro/crew`) 아래 `usage/tokens`를 자동 탐지한다 —
자동 탐지·폴백 계약 상세는 `docs/guide.md`의 "kirocrew 사용량 로그" 절과
`docs/stats-json-contract.md`의 `kirocrew` 블록 절 참고.

CLI `--no-kirocrew`(kirocrew REQ-020)를 지정하면 이 `[paths] kirocrew_usage`
값은 병합 단계에서부터 무시된다 — CLI가 자동 탐지·명시 지정 둘 다를 억제하고
승리한다(기존 "CLI 인자가 프로파일보다 우선" 원칙의 연장).

`acp_sessions`(kcal REQ-012)도 kiro-stats만 쓰는 키로, `--acp-sessions` CLI
인자와 같은 값을 받는다(CLI가 우선) — kirocrew가 구동하는 `kiro-cli acp`
서브프로세스가 남기는 ACP 세션 파일 디렉터리(`~/.kiro/sessions/cli` 류)를
가리킨다. `kirocrew_usage`와 마찬가지로 상대경로는 이 TOML 파일 위치
기준으로 해석되고, `--no-kirocrew`를 지정하면 `kirocrew_usage`와 동일하게
병합에서 제외된다(침묵 억제 — CLI가 이긴다). 이 키 하나만으로는 기능이
활성화되지 않는다 — kirocrew 사용량 로그 소스(명시 또는 자동 탐지)와
`--slot`이 함께 있어야 한다. 상세 계약은
`docs/kiro-calibration-methodology.md`/`docs/kiro-calibration-tutorial.md`와
`docs/stats-json-contract.md`의 `kiro_calibration` 블록 절을 본다.

```toml
[paths]
ledger = "examples/demo/run_ledger.jsonl"
runs   = "examples/demo/runs"
out    = "out/token-stats.md"
```

로컬 경로가 담기므로 이 섹션이 있는 프로파일은 `*.local.toml` 이름으로 두고
커밋하지 않는 것을 권장한다. `name`은 이제 옵셔널이다 — 없으면 파일명
stem 을 쓴다. 동봉 예제(`demo`) 프로파일에는 `[paths]`를 넣지 않는다 — 경로는
항상 CLI 인자로 넘긴다(README "첫 실행" 참고).

`out`/`json`은 세 CLI가 공유하는 키다 — 한 프로파일로 여러 CLI를 돌리면
뒤에 실행한 CLI의 리포트가 앞 산출물을 덮어쓴다. CLI별로 프로파일을
나누거나 실행 시 `--out`/`--json`으로 덮어써라.

## 도메인 설정 섹션 (완전 범용화)

여기까지의 필드가 "이 **데이터셋**에서 무엇을 측정했는가"라면, 아래 다섯 섹션은
"이 데이터셋이 어떤 **실험 도메인**의 산물인가"를 선언한다 — 가격표, 산출물 분류,
마커 프로토콜, 단계 체계, 뷰 A 구간 귀속 규칙. **전부 옵셔널이지만 기본값의 성격이
둘로 갈린다**: 가격표(`[pricing]`)와 분류표(`[classify]`)는 생략하면 어느 도메인에나
통하는 **범용 기본값**(Anthropic opus/sonnet/haiku 단가, Java/Python/TS/Go 흔한
테스트 파일 관례 등)이 쓰인다. 반면 마커 이름·단계 체계·marker_sets(`[markers]`/
`[stage_schema]`/`[marker_sets]`)는 생략하면 **빈 기본값**이다 — 특정 실험의 마커
문자열·단계 이름을 다른 데이터셋에 강요하지 않는다는 뜻이며, 그 값에 의존하는 뷰는
"미선언" 사유와 함께 정직하게 생략된다(§5 "조용한 생략 금지"). 기본값의 정본은
`tokenstats/core/domain.py`.

섹션 선언이 계약을 어기면(모델 없는 fallback, 그룹 부족한 마커 정규식, 중복 단계
id 등) 두 CLI 모두 **exit 2 + 사유**로 정직하게 실패한다.

**kiro-stats(`--profile`)는 `[markers]`/`[stage_schema]`/`[classify]`를 적용하지만
`[pricing]`은 명시적으로 범위 밖이다(generalization REQ-012)** — kiro의 bedrock USD는
과금모드 자동 판정(`kiro_cost.cost_policy`) 하의 도메인 기본 단가로 계산된다. 이는
stage-stats/token-stats가 `[pricing]`으로 모델별 단가표를 완전히 바꿀 수 있는 것과는
별도 체계다(과금모드 판정 자체가 자동이므로 임의 단가표를 얹으면 판정과 단가가
불일치할 수 있다) — `--profile`에 `[pricing]`을 선언해도 kiro-stats 실행에는 영향이
없다.

### `[pricing]` — 모델 가격표 (①)

```toml
[pricing]
fallback = "sonnet"        # 미매칭 모델 문자열의 폴백 키 — models에 반드시 존재해야 함
cache_write_mult = 2.0     # cache_creation 토큰의 입력가 배율
cache_read_mult = 0.1      # cache_read 토큰의 입력가 배율
[pricing.models]
opus = [5, 25]             # [input $/M, output $/M]. 키는 모델 문자열의 부분 문자열 매칭
sonnet = [3, 15]
```

`models`는 기본표와 **병합되지 않고 통째로 대체**된다 — 일부 모델만 적으면 나머지
기본 모델은 사라지고, 그 모델의 메시지는 `fallback` 단가로 계산된다.

### `[markers]` — 단계 마커 프로토콜 (①)

```toml
[markers]
regex = 'MYPROJ_PHASE\s+(\w+)\s+(\S+)'  # (단계, 대상) 2개 캡처 그룹 필수
name = "MYPROJ_PHASE"                    # 리포트 머리말 표기용
```

**주의: 이 절은 profile TOML(`kiro-stats --profile`/`stage-stats --profile` 등)의
`[markers]`다.** `kiro-run`의 `experiment.toml`에도 이름이 같은 `[markers]` 블록이
있지만 키 집합이 완전히 다르다(`name`/`stages`만 — README "Kiro 실험 실행" 절 참고).
서로 다른 스키마이므로 한쪽 키를 다른 쪽에 옮겨 쓰면 모르는 키로 거부된다.

`[markers]`는 `regex`/`name` 외에 세 번째 키 `ep_ref`를 받는다 — 서브에이전트 meta
description에서 엔드포인트(EP) 인덱스를 뽑는 정규식이다. 기본값은 `E(\d+)\b`(1개
캡처 그룹 필수 — 그룹이 0개거나 2개 이상이면 exit 2):

```toml
[markers]
ep_ref = 'EP-(\d+)'   # 예: "EP-10" 같은 자체 표기를 쓰는 경우
```

기본 패턴은 `E10` 같은 두 자리 이상 인덱스도 온전히 캡처한다(과거 `E(\d)` 한 자리
캡처는 `E10`을 `E1`로 오귀속했다 — 지금은 고쳐져 있다). `[markers]`는 모르는 키를
거부하므로(`ep_re` 같은 오타가 조용히 기본값으로 폴백하지 않는다) `name`/`regex`/
`ep_ref` 세 키만 허용된다.

### `[classify]` — 산출물 분류표 (①)

두 도구의 분류표는 catch-all이 달라 **의도적으로 분리**돼 있다(`core/classify.py`).
한쪽만 덮어쓰면 다른 쪽은 기본표를 유지한다.

기본 `TestCode` 패턴은 Java/Python/TypeScript/JavaScript/Go의 흔한 테스트 파일명
관례(`FooTest.java`/`TestFoo.java`, `test_foo.py`/`foo_test.py`, `foo.spec.ts`/
`foo.spec.js`, `foo_test.go`)를 포괄하지만, 그 외 언어·관례(예: `*_spec.rb`)를 쓰는
프로젝트라면 `[classify]` 선언을 권장한다.

```toml
[classify.token_stats]     # 뷰 B의 분류표
fallback = "기타"
rules = [                  # 위에서부터 첫 매칭이 이긴다
  {kind = "Terraform", pattern = '\.tf$'},
  {kind = "Doc", pattern = '\.mdx?$', ignore_case = true},
]
[classify.stage_stats]     # stage-stats(B′)의 분류표 — 같은 형태
```

### `[stage_schema]` — 단계 체계 (②)

```toml
[stage_schema]
analysis_stages = ["designing"]   # pack_based '프리번들 수행(정상)' 판정 대상 단계
[stage_schema.alias]
design2 = "designing"             # 모델이 창작한 하위 라벨의 정규화
[[stage_schema.stages]]           # 선언 순서 = 표의 행 순서
id = "designing"                  # 마커·대사·리포트의 단계 이름
unit = "designing"                # 원장 유닛 이름 (뷰 A 서브에이전트 행). 생략 시 id
role = "설계"                     # stage-stats(A′/대사/B′) 역할 라벨
view_role = "설계"                # token-stats 뷰 A 역할 라벨. 생략 시 role
evidence_globs = ["artifacts/design/*"]  # snapshot/ 기준 산출물 증거 (합집합 카운트)
skills = ["run-design"]           # 이 단계로 집계할 스킬 실행 명령 부분 문자열
```

### `[marker_sets]` — 뷰 A 단일 세션 구간 귀속 규칙 (②)

내장 기본값은 **빈 딕셔너리**다(generalization REQ-004b — 특정 실험의 도구 호출
규칙을 다른 데이터셋에 강요하지 않는다). 프로파일이 선언한 `[marker_sets.<이름>]`
셋이 그 빈 기본값에 **추가**된다(같은 이름은 덮어씀). `view_groups.A[].markers`가
여기 이름을 참조한다 — 정의되지 않은 이름을 참조하면 그 그룹은 사유와 함께
생략된다.

```toml
[marker_sets.myproj]
order = ["designing", "building"]   # 구간 표시 순서 힌트
rules = [
  # 나열된 조건 중 하나라도 맞으면 그 구간 — cmd_contains/path_contains/path_suffix/path_regex
  {stage = "designing", cmd_contains = ["run-design"]},
  {stage = "building", path_suffix = [".java"], path_regex = 'src/(main|test)/'},
]
```

**규칙 술어 어휘(segmentation REQ-012/013)** — 한 규칙 안에 여러 술어를 쓰면
하나라도 맞을 때 매칭이다(OR). 두 부류로 나뉜다:

| 술어 | 부류 | 근거 | 매칭 조건 |
|---|---|---|---|
| `cmd_contains` | 멤버십 | 턴 내용 | 명령 문자열이 목록의 어느 부분 문자열을 포함 |
| `path_contains` | 멤버십 | 턴 내용 | write 대상 경로가 목록의 어느 부분 문자열을 포함 |
| `path_suffix` | 멤버십 | 턴 내용 | write 대상 경로가 목록의 어느 접미사로 끝남 |
| `path_regex` | 멤버십 | 턴 내용 | write 대상 경로가 정규식과 매치 |
| `tool_names` | 멤버십 | 턴 내용 | 도구 호출명이 목록에 있음(Kiro는 캐논 도구명으로 매핑한 뒤 비교) |
| `cmd_regex` | 멤버십 | 턴 내용 | 명령 문자열이 정규식과 매치 |
| `subagent_boundary` | 경계 | 턴 위치·이벤트 | 서브에이전트 호출(Task) tool_use 턴에서 **그 턴만** 매칭 |
| `after_turn` | 경계 | 턴 위치·이벤트 | 턴 번호 `N+1`에서 **1회만** 매칭 |

경계 술어는 "그 이후 전부"가 아니라 **구간을 여는 트리거**다 — `after_turn = 4`는
턴 5가 열릴 때 1회 매칭되고 이후 턴은 재매칭 없이 전방 귀속으로 이어진다.
`subagent_boundary = true`도 Task 호출 턴 자체에서만 매칭된다. 여기서 "턴 번호"는
캐논 시퀀스(`load_sequence`/`to_sequence`)의 1-기준 인덱스이며, assistant(`kind:
"a"`) 턴뿐 아니라 도구 결과(`kind: "r"`) 턴도 포함해 센다 — `after_turn`이 뷰 A와
`stage-stats`/`kiro-stats`에서 항상 같은 물리적 턴을 가리키는 기준이다.

**평가 알고리즘(결정적, `mode = "rules"`가 이 규칙을 소비할 때 — 아래
`[segmentation]` 참고)**:

1. 턴마다 규칙을 **선언 순서**(TOML의 `rules` 배열 순서 — `order`는 표시 순서
   힌트일 뿐 평가 순서에 영향을 주지 않는다)로 평가해 **첫 매칭 규칙**의 `stage`가
   그 턴의 라벨이다. 한 턴에 멤버십 술어와 경계 술어가 동시에 맞아도 선언 순서가
   유일한 우선순위다. 이 선언 순서 우선(rule-major) 규칙은 `token-stats` 뷰 A의
   `[marker_sets]` 구간 귀속에도 동일하게 적용된다(2026-08-04 이전에는 한 턴 안에서
   도구 호출 블록 순서가 우선이었다 — REQ-014 통일로 변경).
2. 무매칭 턴은 **직전 라벨로 전방 귀속**된다(뷰 A의 기존 관례와 동일). 첫 라벨이
   나오기 전 턴은 미귀속(`None`)이다.
3. 턴별 라벨 스트림을 **RLE**(연속 동일 stage를 한 구간으로 묶음)로 캐논 구간
   `{stage, start_turn, end_turn}`으로 변환한다 — 같은 stage가 스트림 뒤쪽에서
   다시 나타나면 별개 구간으로 허용된다(합쳐지지 않는다).

### `[segmentation]` — 단계 귀속 모드 선언 (③)

`stage-stats`/`kiro-stats`가 단계를 어떤 근거로 귀속할지 선언한다(`token-stats`
뷰 A의 `view_groups.A[].markers`/`attribution` 선언과는 별개 — 위 §참고). 생략하면
`mode = "markers"`(현행과 완전 동일 — 하위호환, 이 절 자체가 없어도 항상
동작한다).

```toml
[segmentation]
mode = "markers"            # markers | rules | llm
marker_set = "myproj"       # rules 모드 필수 — [marker_sets.<이름>] 참조
boundaries = "out/b.json"   # llm 모드 필수 — tokenstats-segment 산출물 경로
```

| 필드 | 타입 | 뜻 |
|---|---|---|
| `mode` | str | `markers`(현행 실측 마커) \| `rules`(위 `[marker_sets]` 확장 어휘의 결정적 적용) \| `llm`(`tokenstats-segment`가 만든 boundaries.json 소비) |
| `marker_set` | str | `mode = "rules"`일 때 필수 — `[marker_sets.<이름>]`으로 선언한 셋 이름 |
| `boundaries` | str | `mode = "llm"`일 때 필수 — `tokenstats-segment` 산출물(`boundaries.json`) 경로 |

**`acp_marker_set`(kcal REQ-006) — kiro 하이브리드 캘리브레이션의 턴
분류.** 위 `mode`/`marker_set`/`boundaries`와 **완전히 독립**된 필드다 —
`mode`가 무엇이든 상관없이, `--acp-sessions`(kiro-stats)가 켜져 있으면 이
필드가 가리키는 `[marker_sets.<이름>]`을 항상 참조한다.

```toml
[segmentation]
acp_marker_set = "myproj"   # kiro 하이브리드 캘리브레이션 전용 — [marker_sets.<이름>] 참조
```

미선언이면 ACP 턴 분류는 기본 마커 정규식(`STAGE_BEGIN <단계> <대상>`)
단계에서 끝나고 rules 폴백 단계를 건너뛴다 — 마커 없는 턴은
`unclassified`로 표기된다.

`[marker_sets.<이름>]`의 규칙은 `tokenstats-segment` 세그먼테이션(위 `mode
= "rules"`가 쓰는 `marker_set`)과 같은 어휘(`cmd_contains`/`path_*`/
`tool_names`/`after_turn` 등)를 쓰지만, **`after_turn`의 의미가 다르다**:
tokenstats-segment 쪽은 캐논 시퀀스(assistant+도구결과 턴)의 1기준
인덱스를 가리키는 반면, ACP 캘리브레이션 쪽의 `after_turn`은 **ACP
세션의 Prompt 턴 1기준 인덱스**를 가리킨다 — ACP 세션에는 캐논 시퀀스
개념이 없기 때문이다. 같은 프로파일 안에서 `marker_set`(대화
세그먼테이션용)과 `acp_marker_set`(ACP 캘리브레이션용)에 서로 다른
`[marker_sets.<이름>]`을 지정할 수 있다. `subagent_boundary` 술어는 ACP
쪽에서 지원하지 않는다(ACP 세션엔 CC의 Task 호출 개념이 없다) — 선언돼
있으면 exit 2로 정직하게 실패한다. 상세는
`docs/kiro-calibration-methodology.md` 참고.

| `mode` | 성격 | 귀속 근거 | 리포트/JSON에 병기되는 라벨(attribution) |
|---|---|---|---|
| `markers` | 측정 | 실행 시점에 심은 마커(현행) | `measured` |
| `rules` | 준측정 | `[marker_sets]` 규칙의 결정적 적용(사후 가능) | `heuristic` |
| `llm` | 추정 | `tokenstats-segment`가 만든 경계(기계 검증 통과분) | `llm` |

**검증(exit 2 + 사유)**: 모르는 키, `mode = "rules"`인데 `marker_set` 누락(또는
`[marker_sets]`에 그 이름이 없음), `mode = "llm"`인데 `boundaries` 누락, `mode`가
세 값 밖(예: `"auto"`)이면 프로파일 로드가 exit 2로 실패한다.

**`boundaries` 경로 해석**: `[paths]`와 같은 관례 — 상대경로는 **이 TOML 파일의
위치 기준**으로 해석한다(현재 작업 디렉터리 기준이 아니다).

**`mode = "llm"` 소비 시 재검증**: `tokenstats-segment`로 만든 boundaries.json은
파일 변조·트랜스크립트 교체·`[stage_schema]` 드리프트에 대비해 소비 시점에
다시 검증된다 — 대상 식별자·턴 수가 실제 데이터와 일치하는지, boundaries의 모든
`stage`가 **현재** 프로파일의 `[stage_schema]` id 집합에 속하는지. 불일치하면
exit 1이다(정직한 실패 — 잘못된 경계로 조용히 집계하지 않는다). boundaries는
run 1개/대화 1개(단일 대상)만 가리키므로, 분석 대상 집합에 그 대상이 아닌 run이
섞여 있으면 그 run들은 "boundaries 대상 아님" 사유와 함께 생략된다(exit 0 —
`tokenstats-segment` CLI 사용법과 `boundaries.json` 산출물 상세는
`docs/guide.md`의 하이브리드 워크플로 절 참고).

**kiro-stats의 근사 토큰(approx) 층에서의 적용**: `kiro-stats`가 plan 모드
대화에서 만드는 "근사 토큰" 절(`docs/stats-json-contract.md`의 `approx` 블록)의
단계별 행은 **이 `[segmentation]`이 산출한 캐논 구간**을 소비한다 — 미선언이면
기본 `markers`(마커 경계를 RLE로 변환한 구간)다. 어느 구간에도 속하지 않는 턴은
버려지지 않고 `unattributed` 행으로 합산된다.
