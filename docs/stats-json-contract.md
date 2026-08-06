# stats.json 계약

`stage-stats --json FILE`과 `token-stats --json FILE`이 산출하는 기계 판독용 JSON의
스키마. `tokenstats-narrate`가 해설 산문을 생성할 때 이 파일**만** 읽는다 — 리포트 md를
다시 파싱하지 않는다. 환각 가드(`docs/kn-estimator-contract.md`가 아니라
`tokenstats/narrate/verify.py`)가 "산문에 인용된 수치가 실재하는가"를 판단하는 기준도
이 파일의 리프 수치 전부다.

이 문서는 두 도구를 각각 한 번씩 실제로 실행해 나온 JSON을 보고 작성했다(동봉
합성 데이터셋 기준, `stage-stats --profile demo`, `token-stats --profile demo`).
설계 초안 스키마와 다른 부분은 아래에 "spec과의 차이"로 명시한다 — **코드가
실제로 내는 필드가 정본**이다.

## 공통 봉투(envelope)

두 도구 모두 최상위 구조는 같다:

```jsonc
{
  "schema_version": 1,
  "tool": "stage-stats",          // 또는 "token-stats"
  "dataset": { ... },              // 도구마다 필드가 다름 (아래)
  "selection": {
    "arms": ["flat", "flat_template", ...],   // 프로파일 cells의 arm 목록
    "reps": [41, 42, 43],
    "n": 8
  },
  "views": { ... },                 // 도구마다 뷰 이름·구조가 다름 (아래)
  "warnings": ["..."],              // 문자열 배열. 비어 있을 수 있다
  "limits": ["..."]                 // "## 한계" 절과 같은 문장을 문자열 배열로
}
```

`dataset`:

| 도구 | 필드 |
|---|---|
| `stage-stats` | `name`(프로파일 이름), `runs`, `endpoints`, `sut`, `profile` |
| `token-stats` | `name`, `ledger`, `runs`, `profile` — `endpoints`/`sut` 경로는 안 담긴다(뷰 렌더에는 쓰이지만 dataset 메타에는 없음) |

`warnings`:

| 도구 | 내용 |
|---|---|
| `stage-stats` | `"<셀 라벨> rep<N> 구분자 파싱 실패/미실행"` 형태 — 프로파일이 선언했으나 `--runs`에 없는 (셀, rep) 조합 |
| `token-stats` | 리포트 본문에서 `"생략"`이 들어간 줄을 그대로 복사한 것 — 뷰가 생략됐을 때만 채워진다 |

**spec과의 차이**: §4.2 초안은 `dataset.name`/`ledger`/`runs`/`profile` 네 필드만
보여줬는데, 실제로는 도구별로 필드 집합이 다르다(위 표). 또 초안은 `warnings`를
자유 형식 문자열로만 보여줬는데, 실제 `stage-stats`는 `(label, rep)` 튜플을 문자열로
포맷한 특정 패턴을 쓴다.

**`segmentation` 필드(segmentation REQ-028, `stage-stats`/`kiro-stats`만 — `token-stats`
에는 없다)**: 위 공통 봉투에 `"segmentation": {"mode": "markers", "attribution":
"measured"}` 형태의 최상위 필드가 하나 더 있다. `--profile`이 `[segmentation]`을
선언하지 않아도 이 필드는 **항상** 존재한다(기본값이 `mode: "markers"`). `mode`는
`docs/profile-schema.md`의 `[segmentation]` 절과 같은 값(`markers`/`rules`/`llm`),
`attribution`은 그 모드가 붙는 라벨(`measured`/`heuristic`/`llm`) — 아래
"attribution 어휘"와 같은 값 집합이다. 같은 값이 리포트 md 머리말에도
`- 세그먼테이션: mode=… (라벨: …)` 한 줄로 병기된다.

## `stage-stats`의 `views`

키는 `A_prime`(A′), `reconciliation`(대사), `B_prime`(B′), `C_prime`(C′) 네 개다.
**spec의 `A`/`B`/`C`/`D`는 `token-stats` 전용 명명이고, `stage-stats`는 쓰지 않는다** —
이 차이는 design spec §4.2가 명시하지 않은 부분이다(초안은 token-stats 예시만 보여줌).

```jsonc
"views": {
  "A_prime": {
    "rendered": true,
    "cells": [
      {
        "label": "flat/opus",
        "arm": "flat",
        "rendered": true,
        "stages": [
          { "stage": "prestep", "role": "환경/스키마 파악",
            "cost_usd": 0.2046075, "share": 0.0132388624 },
          // ... step1 ~ step5, "초기(마커 이전)" 까지 발견된 단계만
        ],
        "total_usd": 15.4550665
      }
      // 프로파일에 선언됐지만 이 --reps 대역에 데이터가 없는 셀은
      // "rendered": false 로 나타난다 (예: 측정 의도만 있고 미실행인 셀)
    ]
  },
  "reconciliation": {
    "rendered": true,
    "cells": [
      {
        "label": "flat/opus", "rendered": true, "rep": 41,
        "rows": [
          { "stage": "prestep", "marker": 1, "skill_exec": 0,
            "artifact_evidence": 0, "verdict": "⚠️ 마커만 — 작업 생략 의심" },
          { "stage": "step0", "marker": 0, "skill_exec": 0,
            "artifact_evidence": 0, "verdict": "—" }
          // marker=구분자 회수 횟수, skill_exec=스킬 실행 카운트,
          // artifact_evidence=산출물 증거 카운트. verdict는 이 3개를
          // 대사(reconcile)한 사람이 읽는 판정 문자열
        ]
      }
    ]
  },
  "B_prime": {
    "rendered": true,
    "cells": [
      {
        "label": "flat/opus", "rendered": true,
        "kinds": [
          { "kind": "TestCode", "content_tokens": 17542.75, "share": 0.2058446 },
          { "kind": "SQL", "content_tokens": 3229.5, "share": 0.0378945 }
          // 산출물 종류별. kind 값은 stage_stats 전용 분류표(§ART_PATTERNS,
          // token-stats와 공유하지 않음 — 아래 참고)
        ],
        "reasoning": [
          { "stage": "prestep", "role": "환경/스키마 파악",
            "output_tokens": 994, "share": 0.0116634838 }
          // 단계별 output 중 '저작이 아닌 추론'으로 분류된 몫
        ]
      }
    ]
  },
  "C_prime": {
    "rendered": true,
    "cells": [
      {
        "label": "flat/opus", "rendered": true,
        "elasticity": { "alpha": 0.46715123, "r": 0.57142574, "n": 8 },
        "rows": [
          { "endpoint": "GET /items", "w_m_tokens": 1187,
            "w_m_ratio": 5.6794258, "cost_usd": 3.7065315, "cost_ratio": 8.1097737 }
          // w_m = 메서드 단위 정적 슬라이스(SUT 코드 크기 근사).
          // tokenstats/stage/sizes.py::method_sizes로 계산된 값
          // ((handler_len + svc_len) // 4 휴리스틱).
          // kn_estimator와 무관하고 build_slices와는 다른 경로에서 나온다.
        ]
      }
    ]
  }
}
```

## `token-stats`의 `views`

**`summary`** (REQ-040, 2026-07-17): 원장 run_total 기준 총계 —
`{ "rendered": true, "total_runs": N, "total_usd": X, "variants": [{"variant", "runs",
"total_usd", "median_usd", "median_output_tokens"}] }`. run_total 행이 없으면 공통
skip 모양. md에서는 불릿으로만 렌더된다(표로 내면 골든의 표 수치 순서열이 변형되므로).


키는 `A`(단계별) / `B`(산출물 유형별) / `C`(엔드포인트별·코드크기 대비) /
`D`(외부연동 유무별) 네 개 — 이것이 design spec 예시와 일치하는 부분이다.

```jsonc
"views": {
  "A": {
    "rendered": true,
    "groups": [
      {
        "label": "batched (스테이지당 1스폰)", "arm": "batched",
        "topology": "subagent", "attribution": "measured",
        "stages": [
          { "stage": "step3", "role": "분석+SQL+스콥",
            "cost_usd": 9.0222505, "share": 0.5055912,
            "output_tokens": 21187.5, "cache_read_tokens": 23087302.5,
            "cache_write_tokens": 296262.5 }
        ],
        "total_usd": 17.844952
      },
      {
        "label": "flat × opus", "arm": null,
        "topology": "flat", "attribution": "heuristic",
        "stages": [
          { "stage": "prestep", "role": "테스트 환경 구성(1회)",
            "cost_usd": 1.567255, "share": 0.1299364, "output_tokens": 9174 }
          // heuristic 그룹의 stage 항목엔 cache_read_tokens/cache_write_tokens가
          // 없다 — 단일 세션 트랜스크립트를 도구 호출 마커로 사후 구간 귀속한
          // 값이라, 원장의 유닛별 실측치(measured)와 담는 필드 수가 다르다
        ],
        "total_usd": 12.05
      },
      {
        "label": "script_driven (스크립트 원본 실행)", "arm": "script_driven",
        "topology": "script_driven", "attribution": "measured",
        "stages": [
          { "stage": "prestep",
            "cost_usd": 1.1992932, "output_tokens": 17440,
            "cache_read_tokens": 1837534 }
          // script_driven 토폴로지의 stage 항목엔 role과 share가 없다.
          // 역시 cache_write_tokens도 없다. 필드 부재는 topology에 따라
          // 결정된다 (attribution이 아니라).
        ],
        "total_usd": 7.5
      }
    ]
  },
  "B": {
    "rendered": true,
    "groups": [
      {
        "label": "flat × opus (직접 저작)", "model": "opus",
        "kinds": [
          { "kind": "TestCode", "write_calls": 11, "content_tokens": 12571.0,
            "share": 0.1740271, "cost_usd": 0.314275, "ref_output_tokens": 29656 }
        ],
        "reasoning": { "output_tokens": 57037, "share": 0.7895938, "cost_usd": 1.425925 },
        "total_content_tokens": 15198.875,
        "summary_skipped_reason": null
      }
    ]
    // 프로파일에 view_groups.B가 없으면 (2026-07-17 범용화 ① 수리 c):
    // { "rendered": false, "skipped_reason": "..." } — 예전엔 빈 groups로
    // rendered: true가 나왔다(빈 뷰가 측정처럼 읽히는 문제).
  },
  "C": {
    "rendered": true,
    "ext_flag": { "GET /items": false, "...": "..." },
    "rows": [
      { "endpoint": "GET /items", "w_tokens": 7655, "w_ratio": 6.1535370,
        "cost_usd": 8.4783282, "cost_ratio": 1.6402063,
        "cost_per_1k_w": 1.1075543, "output_tokens": 18022.0 }
    ],
    "elasticity": { "alpha": 0.0282213, "r": 0.0939765, "n": 8,
                    "w_span": 24.3014469, "c_span": 2.4540518 }
    // kn_estimator 미설치, 또는 EP 귀속 표본 0건이면:
    // { "rendered": false, "skipped_reason": "...", "ext_flag": null }
    // elasticity는 표본이 4개 미만이면 null (log-log 회귀가 불안정하므로 생략)
  },
  "D": {
    "rendered": true,
    "ext_flag": { "true_count": 0, "total": 8 },     // C가 생략되면 null
    "stub_endpoints": [],      // view_groups.D.stub_manifest_runs 미선언이면 null
                               // (스캔 대상 0건의 '0건'은 측정이 아니므로 — 수리 b)
    "stub_skipped_reason": null, // stub_endpoints가 null인 사유. 선언돼 있으면 null
    "cost_comparison": null,   // 스텁 有/無 두 그룹이 모두 비어있지 않을 때만 채워짐:
                               // { "with_stub_median_usd": ..., "without_stub_median_usd": ..., "ratio": ... }
                               // stub_manifest_runs 미선언이면 항상 null (비교가 정의되지 않음)
    "low_power_note": true     // cost_comparison이 null인 이유가 "표본 부족"일 때 true
  }
}
```

**뷰가 생략됐을 때의 공통 모양**: `{"rendered": false, "skipped_reason": "<사유 문자열>"}`.
`token-stats`의 뷰 C가 이 모양을 그대로 쓰고, `stage-stats`의 개별 셀(`cells[i]`)도
`"rendered": false`로 같은 패턴을 따른다. **"생략을 데이터에 명시적으로 남긴다"**는
design spec의 의도(§4.2)는 코드에 그대로 구현돼 있다.

**`stage-stats` C_prime의 `elasticity`**: 각 셀에 `elasticity` 객체가 포함되며,
구조는 `{ "alpha": <계수>, "r": <R값>, "n": <표본수> }` — `w_span`/`c_span` 키는 없다.
이는 `token-stats` 뷰 C의 elasticity(`{ "alpha", "r", "n", "w_span", "c_span" }`)와 다르다.

**spec과의 차이 정리**:

1. `attribution`은 spec 예시대로 `"measured"` / `"heuristic"` 두 값을 쓴다(일치).
2. `topology` 필드는 heuristic 그룹에서 `"flat"`이라는 **문자열 상수**가 그대로 들어간다
   — 실제로 어떤 마커 세트(`flat` 또는 `template`)를 썼는지와 무관하게 코드가
   `topology: "flat"`을 고정으로 채운다(`tokenstats/views/a_stage.py`의
   `_flat_stage_section`). 어느 마커를 썼는지는 대신 리포트 본문 소제목(`### {label} —
   단일 세션의 구간 휴리스틱 귀속`)에서만 구분된다. 이 필드로 마커 종류를 구분하려
   하면 안 된다.
3. `views.C.elasticity`가 `null`이 될 수 있다는 것은 spec 예시에 없던 사실이다(표본
   4개 미만).
4. `stage-stats`와 `token-stats`가 `B`(산출물 유형별) 뷰에서 쓰는 분류 규칙(`kind` 값
   집합)은 **공유하지 않는다** — `stage-stats`의 catch-all은 `환경/기타 파일` 하나뿐이고
   `token-stats`는 `환경(docker 등)`/`계측(diagnostics)`/`기타` 세 갈래로 나뉜다. 이는
   design spec §3.4가 의도한 대로다(억지로 통합하면 조용한 수치 변경이 생기므로 분류
   기계만 공유하고 규칙표는 각자 둔다).

## 프로세스 종료코드와의 관계

이 JSON은 exit 0(전체 또는 부분 산출)일 때만 쓰인다. exit 2(선택 run 0건, 입력 경로
문제)면 `--json` 경로에 파일이 아예 생기지 않는다 — 리포트 md도 마찬가지다.

## kiro-stats stats.json (tool="kiro-stats")

`kiro-stats --json`의 산출물. 최상위: `schema_version`(1), `tool`,
`dataset{db, ledger}`, `billing{mode, model_id(null 가능), rate_unit(null 가능),
rate_multiplier(null 가능), inferred, cost_basis}`, `views{ledger, marker}`,
`warnings[]`, `limits[{code, message}]`, `segmentation{mode, attribution}`(항상
존재 — 위 "`segmentation` 필드" 참고), 그리고 plan 대화가 있을 때만
`approx{...}`(아래).

- `views.ledger.by_arm.<arm>`: `credit_median`(null 가능), `roles{}`,
  `stages{}`, `endpoints[]`, `shared_chars`, `variable_chars`, `output_chars`.
- `views.marker`: `n_runs`, `stages{<stage>: {}}` — **bedrock_token 모드에서만**
  각 단계에 `cost_usd`/`out_tokens`가 채워진다(plan_credit 은 빈 객체 — 토큰
  미저장을 0으로 뭉개지 않는 정직 게이트). `artifact_types{<kind>: {count,
  chars}}`. `schema_mismatch`(bool, generalization REQ-026): `n_runs`가 0인
  이유가 "마커 자체가 없어서"가 아니라 "`--profile`의 `[stage_schema]`가 선언한
  단계 id와 데이터 마커가 안 맞아서 걸러져서"이면 true — 이 경우 `limits`에
  `schema_stage_mismatch`가 함께 남는다.
- MD 리포트의 단계 표는 이 `views.marker.stages`의 렌더다(bedrock 모드에서만
  수치 열). `stages`가 비고 `schema_mismatch`가 true면 생략 사유 문구도 그
  사실(스키마-데이터 불일치)로 바뀐다 — "마커 3개 이상 ... 없습니다"는 진짜로
  마커가 없을 때만 쓴다.

### `approx` — 근사 토큰 블록 (segmentation REQ-003~009)

Kiro plan_credit 대화(토큰 5필드가 전부 null)는 `request_metadata.
context_usage_percentage`/`response_size`로 **근사 규모**를 낸다. 이 수치는
측정(measured)이 아니므로 `views.marker`(실측 키 공간)와 완전히 분리된 최상위
블록에만 담는다. bedrock 실측 대화만 있으면(근사할 대상이 없으면) 이 키
자체가 stats.json에 생기지 않는다 — 근거 없는 빈 블록을 만들지 않는다.

```jsonc
"approx": {
  "rendered": true,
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
    // 발견된 단계만. 행 스키마는 unattributed/total과 동일 4키
  },
  "unattributed": {"approx_context_tokens_delta": 900, "response_size_sum": 88,
                   "n_turns": 3, "n_context_shrink": 1},
  // 근거(context_usage_percentage)가 있는 대화가 하나도 없으면 "unattributed"
  // 키 자체가 생략된다(값이 0인 빈 객체를 채우지 않는다)
  "total": {"approx_context_tokens_delta": 13245, "response_size_sum": 4655,
            "n_turns": 12, "n_context_shrink": 1}
}
```

`context_usage_percentage`까지 없는 구버전 스키마 대화만 있으면(근사할 근거
자체가 없으면) `rendered: false`가 되고 `stages`/`total` 없이 `reason` 문자열만
남는다(리포트·stderr·JSON 3면에 같은 사유가 노출된다 — "조용한 생략 금지").

- **`assumptions.window_sources`**: 컨텍스트 창 크기 W를 대화별
  `model_info.context_window_tokens`(있으면 우선)로 계산한 건수와, 그 필드가
  없어 `fallback_window`(`KIRO_CONTEXT_WINDOW = 1_000_000`) 상수로 계산한
  건수. 둘을 더하면 `n_conversations`와 같다.
- **`stages`의 각 행**: `approx_context_tokens_delta`(턴별 `round(cup/100×W)`를
  선반올림 후 차분해 **양수만** 합산한 값 — 컨텍스트 축소/컴팩션으로 생기는
  음수 Δ는 이 합에서 빠지고 `n_context_shrink`에 건수로만 남는다),
  `response_size_sum`(원값 합 — **토큰으로 환산하지 않는다**, 단위 불명이므로
  정직 게이트가 파생 필드를 만들지 않는다), `n_turns`, `n_context_shrink`.
- **단계 경계 소스**: `stages`의 행 구분은 그 실행에 쓰인 `[segmentation]`
  모드가 산출한 캐논 구간을 그대로 쓴다(`docs/profile-schema.md`의
  `[segmentation]` 절 참고 — 미선언이면 markers 기본). 어느 구간에도 속하지
  않는 턴은 버려지지 않고 `unattributed` 행에 합산된다.
- **`$` 환산은 절대 없다** — 크레딧 단가를 알 수 없어 지어낸 값이 되므로
  근사 토큰을 달러로 바꾸지 않는다(정직 게이트).

### `kirocrew` — kirocrew 사용량 로그 블록 (kirocrew REQ-010)

`--kirocrew-usage`(또는 `[paths] kirocrew_usage` — `docs/profile-schema.md`
참고) 명시, 또는 미선언 시 기본 위치(`$KIROCREW_HOME/usage/tokens` 또는
`~/.kiro/crew/usage/tokens`)에 유효 레코드가 ≥1개 있으면 최상위 `kirocrew`
블록이 실린다. **`dataset.ledger`·`views.*`와는 조인하지 않는 독립 블록이다**
— `dataset.ledger`가 가리키는 run_ledger.jsonl은 `conversation_id`로
`views.ledger`/`views.marker`를 만드는 입력이고, `kirocrew` 블록은 kirocrew가
남기는 turn 단위 provider 사용량 로그를 그 원장·대화와 전혀 별개로 집계한
것이라 둘 사이에 교차 참조가 없다(같은 stats.json 안에 나란히 있을 뿐,
같은 turn·conversation을 가리킨다는 보장이 없다). 미선언(또는 소스
부재/유효 레코드 0)이면 `kirocrew` 키 자체가 없다 — 하위호환 byte 동일
(kirocrew REQ-007).

```jsonc
"kirocrew": {
  "attribution": "measured",
  "cost_basis": "provider_reported",
  "source_dir": "/abs/path/usage/tokens",   // 실제로 읽은 디렉터리(항상 절대경로)
  "auto_detected": false,                    // 명시(CLI/[paths])면 false, 자동 탐지면 true
  "n_records": 3, "n_skipped_lines": 0, "n_skipped_shards": 0,
  "daily": {
    "2026-08-01": {
      "acp": {"turns": 2, "credits": 0.07, "input": 0, "output": 0,
              "cache_read": 0, "cache_create": 0, "cost_usd": 0.0},
      "claude_code": {"turns": 1, "credits": 0.0, "input": 10, "output": 5,
                      "cache_read": 0, "cache_create": 0, "cost_usd": 0.01}
    }
  },
  "slots": [
    // credits 내림차순(동률은 slot id 오름차순) 상위 8개 — 전체 slot
    // 합계가 아니다. 전체 합은 total을 본다.
    {"slot": "s2", "turns": 2, "credits": 0.07,
     "peak_context_used": 250, "context_window": 200000}
  ],
  "total": {"turns": 3, "credits": 0.07, "input": 10, "output": 5,
            "cache_read": 0, "cache_create": 0, "cost_usd": 0.01}
}
```

- `daily.<날짜>.<provider>`/`total`의 버킷 필드는 항상 `{turns, credits, input,
  output, cache_read, cache_create, cost_usd}` 7키다. 리포트 md는
  `cache_create`를 `cache_write` 열 제목으로 표시한다(기존 cache_write 표기
  관례와 통일한 의도적 표시 매핑 — JSON 필드명 자체는 `cache_create` 그대로).
- `cost_usd`는 provider 자체 보고값이지 청구 실측이 아니다(credits가 backend
  metering 실측치). provider별 상보 채움이 정상이다 — `acp`는 credits만,
  `claude_code`/`bedrock`은 토큰+cost_usd만 채워진다.
- `slots`는 `slot_agg`를 credits 내림차순으로 정렬한 뒤 상위 8개만 자른
  부분집합이다(REQ-010 워크드 예시가 손계산 정본).

**음성 명시**: `labeling_cost`/`acp_metering` 키는 이 `kirocrew` 블록에도
kiro-stats stats.json 전체 어디에도 존재하지 않는다 — 이 두 키는
`tokenstats-segment`가 만드는 **`boundaries.json`(별도 산출물)의 라벨링 비용
메타 전용**이다(kirocrew REQ-016, `docs/guide.md`의 "kirocrew 사용량 로그"
절 참고). `kirocrew` stats.json 블록은 사용량 로그 집계이고 `boundaries.json`의
`labeling_cost`는 `tokenstats-segment` 라벨링 실행 1회의 ACP 실측 비용이다 —
서로 다른 산출물이며 절대 섞이지 않는다.

### `kiro_calibration` — kiro 하이브리드 캘리브레이션 블록 (kcal REQ-009)

`--acp-sessions`(+`--slot`, 선택 `--calibration-total`)로 kiro 하이브리드
캘리브레이션이 활성화됐을 때만 최상위 `kiro_calibration` 키가 실린다 —
미지정 시 이 키 자체가 없다(하위호환 byte 동일, kcal REQ-011). 원리·데이터
흐름은 `docs/kiro-calibration-methodology.md`, 명령 예시는
`docs/kiro-calibration-tutorial.md`를 본다.

```jsonc
"kiro_calibration": {
  "attribution": "measured",       // "measured" | "heuristic" — 위 attribution 어휘 표와 같은 값
  "estimate_basis": "calibrated",  // 이 블록에 추정값이 있으면 항상 이 문자열 — 아래 estimate_basis 어휘 참고
  "session_id": "sess1",
  "slot": "s1",
  "n_turns": 3,
  "n_skipped_lines": 0,            // 세션 jsonl의 깨진 줄 스킵 카운터
  "n_unknown_kind": 0,             // 세션 jsonl의 미지 kind 스킵 카운터
  "n_skipped_meta": 0,             // 자동 매칭 후보 중 .json 메타 파손·필드 누락 스킵 카운터
  "calibration_total": 1.9924,     // --calibration-total 미지정이면 null
  "stages": [
    // 등장순, unclassified 제외. calibration_total이 없거나 전체 credits==0이면
    // 각 원소에 "estimate" 키 자체가 없다(설계 §4 진리표).
    {"stage": "design", "n_turns": 1, "credits": 0.3111, "share": 0.2,
     "estimate": 0.3985}
  ],
  "unclassified": {"stage": "unclassified", "n_turns": 0, "credits": 0.0,
                    "share": 0.0},
  "total": {"n_turns": 3, "credits": 2.3924, "estimate": 1.9924}
  // total.estimate은 calibration_total 입력값 그대로다(구간별 estimate의
  // 반올림 합과 오차로 다를 수 있음 — 잔차 재배분 없음, 리포트 각주로도 명시).
}
```

- **`attribution`**은 위 "attribution 값 어휘" 표의 `measured`/`heuristic`
  두 값만 쓴다(하드코딩이 아니라 분류 경로에서 유도 — rules 이벤트가
  집계에 하나라도 기여하면 `heuristic`, 마커 이벤트+unclassified만이면
  `measured`). `approx`/`llm`은 이 블록에 등장하지 않는다.
- **`estimate_basis`는 attribution과 별개의 새 어휘**다 — `calibrated`
  하나뿐이며, "이 블록의 `estimate` 필드들은 실측이 아니라 캘리브레이션
  계산값"이라는 뜻만 표시한다. 아래 별도 표 참고.
- `stages[]`/`unclassified`/`total` 각 원소의 `share`는 전체 credits 대비
  비율(0~1 float, 반올림 없음 — md 리포트에서만 정수 %로 반올림해 표시).
- 이 블록은 kirocrew 원장·ACP 세션 파일 조인 결과이며, `views.*`/
  `kirocrew` 블록과는 별도 집계다(서로 교차 참조하지 않는다 — 위 `kirocrew`
  블록의 "독립 블록" 원칙과 동일).

### estimate_basis 값 어휘

`attribution` 어휘(아래)와는 분리된 별도 어휘다 — "무엇이 실측인가"와
"무엇이 계산 추정인가"를 같은 문자열 공간에 섞지 않기 위해서다.

| 값 | 뜻 | 등장 위치 |
|---|---|---|
| `calibrated` | kirocrew 실측 비율 × kiro-cli 직접 실행 총액으로 계산한 추정값 — 실측 아님 | `kiro_calibration.estimate_basis` |

### attribution 값 어휘 (4종)

`segmentation`/`approx`/`views.*`가 공통으로 쓰는 어휘다. 셋이 같은 문자열을
쓰므로 `tokenstats-narrate`가 서술 규칙을 값 하나로 분기할 수 있다. 위
`kirocrew` 블록의 `attribution`도 이 표의 값 집합(항상 `"measured"` —
kirocrew 원장의 턴 단위 실측이므로)을 그대로 쓴다.

| 값 | 뜻 | 등장 위치 |
|---|---|---|
| `measured` | 실행 시점에 심은 마커·원장 실측 | `segmentation.attribution`(mode="markers"), 뷰 A `attribution`, `kirocrew.attribution` |
| `heuristic` | 수동 선언 규칙(`[marker_sets]`)의 결정적 사후 적용 | `segmentation.attribution`(mode="rules"), 뷰 A `attribution` |
| `approx` | `context_usage_percentage`/`response_size` 기반 근사(측정 아님, $ 환산 없음) | `approx.attribution` |
| `llm` | LLM이 산출하고 기계 가드를 통과한 경계(`tokenstats-segment`) | `segmentation.attribution`(mode="llm") |
