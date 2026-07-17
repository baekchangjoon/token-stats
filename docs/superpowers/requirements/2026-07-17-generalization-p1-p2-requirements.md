# token-stats 범용화 ①·② 요구사항명세 (2026-07-17)

> 미션 출처: 2026-07-17 검증 리포트(§5 범용화 관찰, §4 경미 발견 3건) — 사용자 승인.
> 원 명세(`2026-07-16-tokenstats-standalone-requirements.md`)의 REQ-001~028에 이어
> REQ-029부터 번호를 잇는다. 완료 정의는 동일: 대상 요구사항 전부 ≥1개의 통과
> 수용 테스트 + **기존 골든 스위트 무손상**.

## 0. 배경

독립화(2026-07-16)로 "데이터셋 축"(경로·셀·rep·뷰 그룹)은 프로파일로 외부화됐지만,
"도메인 축"(가격표·분류표·마커·단계 체계)은 소스 상수로 남아 있었다. 이번 미션은
그 상수들을 프로파일 TOML의 옵셔널 섹션으로 선언화한다. **핵심 제약은 행위 보존** —
섹션을 생략한 프로파일(기존 rv3/session1 포함)은 **표 수치·판정이 동일**해야 한다
(골든 게이트 기준). REQ-034가 의도적으로 바꾸는 표기(미선언 뷰 B/스텁의 생략 표기,
머리말 산문)는 예외이며 골든의 표 수치 순서열에는 영향이 없다.

기본값의 정본: `tokenstats/core/domain.py`. 스키마 문서: `docs/profile-schema.md`
"도메인 설정 섹션".

## 1. 요구사항

### REQ-029 — 가격표를 프로파일로 덮어쓸 수 있다 (①)
- 유형: Functional / 우선순위: Must
- `[pricing]`(models, fallback, cache 배율). fallback이 models에 없으면 exit 2.
- 수용 테스트: `test_domain_config.py::test_pricing_override_changes_cost_math`,
  `::test_pricing_fallback_must_exist_in_models`

### REQ-030 — 산출물 분류표를 프로파일로 덮어쓸 수 있다 (①)
- 유형: Functional / 우선순위: Must
- `[classify.token_stats]` / `[classify.stage_stats]` — 두 표는 독립(한쪽만 덮어쓰면
  다른 쪽은 기본표). 잘못된 정규식은 exit 2.
- 수용 테스트: `test_domain_config.py::test_classify_override_reroutes_kinds`,
  `::test_classify_bad_regex_is_honest_failure`

### REQ-031 — 마커 정규식을 프로파일로 덮어쓸 수 있다 (①)
- 유형: Functional / 우선순위: Must
- `[markers]` regex는 (단계, 대상) 2개 캡처 그룹 계약. 미달이면 exit 2. `name`은
  리포트 머리말 표기.
- 수용 테스트: `test_domain_config.py::test_marker_regex_override`,
  `::test_marker_regex_needs_two_groups`

### REQ-032 — 단계 체계를 프로파일로 선언할 수 있다 (②)
- 유형: Functional / 우선순위: Must
- `[stage_schema]` — 단계 id·unit·role/view_role·evidence_globs·skills·alias·
  analysis_stages. 중복 id는 exit 2. 증거 카운트는 글롭 합집합(REQ-020 부류의
  이중집계를 일반화 시점에 원천 차단).
- 수용 테스트: `test_domain_config.py::test_stage_schema_override`,
  `::test_stage_schema_duplicate_id_is_honest_failure`,
  `::test_custom_marker_and_schema_drive_parse_and_reconcile` (커스텀 마커+체계로
  parse_run·reconcile 통합 구동, alias 정규화 포함)

### REQ-033 — 뷰 A 마커셋을 프로파일로 선언할 수 있다 (②)
- 유형: Functional / 우선순위: Must
- `[marker_sets.<name>]` — 선언적 규칙(cmd_contains/path_contains/path_suffix/
  path_regex). 내장 셋(flat/template)에 추가. `view_groups.A[].markers`가 미정의
  이름을 참조하면 그 그룹만 사유와 함께 생략(크래시 금지).
- 수용 테스트: `test_domain_config.py::test_marker_set_rule_requires_stage`,
  `test_generalization_fixes.py::test_unknown_marker_set_is_skipped_with_reason`

### REQ-034 — 검증 리포트의 경미 발견을 수리한다 (①에 동봉)
- 유형: Functional / 우선순위: Must
- (a) 뷰 D 검정력 문장의 표본 수는 계산값(`len(keys)`) — "8" 상수 금지.
  (b) `stub_manifest_runs` 미선언 시 "0건" 대신 생략+사유(`stub_skipped_reason`,
  `stub_endpoints: null`). 선언된 0건은 측정값이므로 유지.
  (c) `view_groups.B` 미선언 시 빈 섹션 rendered:true 대신 skip 공통 모양.
  (d) stage-stats 머리말의 측정 대상·마커 이름은 프로파일 유도값.
- 수용 테스트: `test_generalization_fixes.py` 전체(유닛 5 + E2E 1 + 머리말 1)

### REQ-035 — 행위 보존: 섹션 생략 시 기본값 동등 (게이트)
- 유형: Non-functional / 우선순위: Must
- 도메인 섹션이 없는 프로파일(내장 rv3/session1 포함)은 legacy 상수와 동일 객체/
  동일 수치로 동작한다. 기존 골든 스위트(REQ-003/004)는 계속 green이어야 한다.
- 수용 테스트: `test_domain_config.py::test_default_profile_uses_legacy_domain_constants`,
  `::test_builtin_profiles_keep_legacy_domain`,
  `::test_default_stage_schema_matches_legacy_constants`,
  `::test_default_marker_rules_match_legacy_lambdas` + 기존 `test_golden.py` 전체

## 2. 의도적 비범위 (③급 — 이번 미션에서 하지 않음)

- 트랜스크립트 형식 어댑터(Claude Code JSONL 외) — `core/transcript.py`는 그대로.
- SUT 언어 일반화(뷰 C의 Java `build_slices`) — 뷰 C/D의 optional 격하(REQ-013/014)가
  대체 경로.
- reconcile의 VTC-in-spec 내용 스캔 — legacy-exp 전용 훅으로 문서화(profile-schema.md).

## 3. 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Status |
|---|---|---|---|
| REQ-029 | 가격표 외부화 | test_domain_config 2건 | 🟢 green |
| REQ-030 | 분류표 외부화 | test_domain_config 2건 | 🟢 green |
| REQ-031 | 마커 정규식 외부화 | test_domain_config 2건 | 🟢 green |
| REQ-032 | 단계 체계 선언화 | test_domain_config 3건 | 🟢 green |
| REQ-033 | 마커셋 선언화 | test_domain_config 1건 + fixes 1건 | 🟢 green |
| REQ-034 | 경미 발견 수리 (a)~(d) | test_generalization_fixes 7건 | 🟢 green |
| REQ-035 | 기본값 동등(행위 보존) | test_domain_config 4건 + test_golden 전체 | 🟢 green |

2026-07-17 실측: `.venv/bin/python -m pytest tests -q` → **153 passed, 1 skipped**
(skip = REQ-017 실 LLM 왕복, `TOKENSTATS_E2E_LLM=1` 필요 — 종전과 동일).
