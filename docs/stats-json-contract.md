# stats.json 계약

`stage-stats --json FILE`과 `token-stats --json FILE`이 산출하는 기계 판독용 JSON의
스키마. `tokenstats-narrate`가 해설 산문을 생성할 때 이 파일**만** 읽는다 — 리포트 md를
다시 파싱하지 않는다. 환각 가드(`docs/kn-estimator-contract.md`가 아니라
`tokenstats/narrate/verify.py`)가 "산문에 인용된 수치가 실재하는가"를 판단하는 기준도
이 파일의 리프 수치 전부다.

이 문서는 두 도구를 각각 한 번씩 실제로 실행해 나온 JSON을 보고 작성했다(2026-07-16,
`stage-stats --profile rv3`, `token-stats --profile session1`). design spec
(`docs/superpowers/specs/2026-07-16-tokenstats-standalone-design.md` §4.2)의 초안
스키마와 다른 부분은 아래에 "spec과의 차이"로 명시한다 — **코드가 실제로 내는 필드가
정본**이다.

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
      // "rendered": false 로 나타난다 (예: sonnet 계열, rv3 프로파일)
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
          { "endpoint": "GET /items/sync", "w_m_tokens": 1187,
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
          { "stage": "legacy-exp-step3", "role": "분석+SQL+스콥",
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
          { "stage": "legacy-exp-prestep", "role": "테스트 환경 구성(1회)",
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
          { "stage": "legacy-exp-prestep",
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
    "ext_flag": { "GET /items/sync": false, "...": "..." },
    "rows": [
      { "endpoint": "GET /items/sync", "w_tokens": 7655, "w_ratio": 6.1535370,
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
`warnings[]`, `limits[{code, message}]`.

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
