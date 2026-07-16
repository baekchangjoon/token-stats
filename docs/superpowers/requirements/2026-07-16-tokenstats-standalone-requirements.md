# token-stats 독립화 요구사항명세

> 출처(design spec): `docs/superpowers/specs/2026-07-16-tokenstats-standalone-design.md`
> 미션 출처: `HANDOFF.md` (§3 알려진 결함, §4 행위 보존 게이트, §5 작업 규약)
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐
> (대상 매트릭스 전부 green)

## 0. 배경 요약

`stage_stats` / `token_stats` 2종을 원 실험 저장소(`legacy-repo-rv3`) 결합 없이 독립
도구로 분리·개선한다. 핵심 제약은 **행위 보존**이다 — 두 도구의 커밋본 출력이 실측으로
byte-identical 재현됨을 확인했고(설계 §2), 그것이 회귀 정답지가 된다.

실행 인터프리터는 `python3.12`로 고정한다 (HANDOFF §5).

---

## 1. 요구사항 목록

### 그룹 A — 데이터 루트 독립화 (HANDOFF §3-1)

#### REQ-001 — 데이터 경로를 CLI 인자로 받는다
- 유형: Functional
- 우선순위: Must
- 설명: 두 도구는 저장소 루트(`Path(__file__).parent.parent`)나 `results/` 고정 경로를
  가정하지 않는다. 원장·runs·endpoints·SUT·출력 경로를 CLI 인자로 받는다.
- 수용기준:
  - Given 저장소 바깥의 임의 디렉터리에 놓인 runs/endpoints/SUT,
    When `stage-stats --runs <D> --endpoints <F> --sut <D> --out <F>`를 실행하면,
    Then 종료코드 0으로 리포트가 `--out` 경로에 생성된다.
  - Given 동일 조건,
    When `token-stats --ledger <F> --runs <D> --endpoints <F> --sut <D> --out <F>`를
    실행하면, Then 종료코드 0으로 리포트가 생성된다.
- 검증 레벨: E2E black-box
- 원자성 비고: 이 REQ는 두 도구를 하나로 묶는다(REQ-003/004는 도구별로 분리). **의도된
  예외**다 — 경로 인자화는 두 도구가 **같은 계약을 공유**하는 단일 행위인 반면, 골든
  재현은 도구마다 데이터셋·골든 파일·판정이 달라 별개 행위이기 때문이다.

#### REQ-026 — 프로파일을 파일 경로로도 지정할 수 있다
- 유형: Functional
- 우선순위: Should
- 설명: `--profile NAME|FILE` — 내장 프로파일 이름(`rv3`, `session1`)뿐 아니라 임의
  TOML 파일 경로를 받는다. 새 데이터셋 지원 비용을 "코드 수정"에서 "TOML 1개"로
  내리는 것이 독립화의 실질이므로(design spec §9), 사용자가 자기 TOML을 넣을 수
  있어야 한다.
- 수용기준:
  - Given 저장소 밖에 놓인 사용자 작성 프로파일 TOML,
    When `stage-stats --profile <그 파일 경로>`를 실행하면,
    Then 종료코드 0이고 그 프로파일의 셀 선언대로 렌더된다.
  - Given 존재하지 않는 프로파일 이름,
    When `--profile <오타>`를 실행하면,
    Then 종료코드 2 + 사용 가능한 내장 프로파일 목록이 안내된다.
- 검증 레벨: E2E black-box

#### REQ-027 — --reps가 프로파일 기본 rep을 덮어쓴다 (**stage-stats 전용**)
- 유형: Functional
- 우선순위: Should
- 설명: 프로파일이 `default_reps`를 주고 `--reps`가 그것을 덮어쓴다.
- 수용기준:
  - Given `default_reps = [41, 42, 43]`인 `--profile rv3`,
    When `stage-stats --reps 41`만 지정해 실행하면,
    Then rep 41만 집계되고(리포트가 "1회차 단일 측정" 취지로 표기), 42·43은 포함되지
    않는다.
- 검증 레벨: E2E black-box

> **2026-07-16 개정 — token-stats에서는 철회** (Task 7 구현 중 드러남, 사용자 결정).
>
> 초안은 "두 CLI 공통 규약"으로 요구했다. 근거는 3벤더 리뷰의 일관성 지적(G-I5:
> "stage-stats엔 `--reps`가 있는데 token-stats엔 없어 비대칭")이었다. 그러나 구현에서
> **두 도구가 run을 고르는 방식 자체가 다르다**는 것이 드러났다:
>
> | 도구 | run 선택 방식 | `--reps`의 의미 |
> |---|---|---|
> | `stage-stats` | 셀 × rep **조합**으로 run_id를 생성(`{arm}-n{n}-r{rep}`) | rep이 선택의 축 → 덮어쓸 대상이 있다 |
> | `token-stats` | `view_groups`에 run_id를 **명시 나열** | rep이 축이 아님 → 덮어쓸 대상이 없다 |
>
> 게다가 뷰 D의 `stub_manifest_runs = ["batched-n8-r3", "flat-n8-r1"]`은 rep 3과 1을
> 섞어 쓴다 — rep으로 필터링하면 그 뷰가 깨진다.
>
> 대칭성 자체는 목표가 아니다. 무의미한 플래그를 붙이면 "지정해도 아무 일도 안 일어나는"
> 거짓 인터페이스가 된다. REQ-027을 stage-stats 전용으로 좁힌다.

#### REQ-002 — stage-stats는 원장을 요구하지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: `stage_stats`는 현재 `run_ledger.jsonl`을 전혀 읽지 않는다(실측: 참조 0건).
  CLI에 `--ledger`를 두지 않으며, 셀 존재 여부는 `runs/` 디렉터리 존재로 판정한다.
- 수용기준:
  - Given 원장 파일이 존재하지 않는 데이터 루트,
    When `stage-stats --runs <D> --endpoints <F> --sut <D> --out <F> --profile rv3
    --reps 41 42 43`을 실행하면,
    Then 종료코드 0으로 골든과 동등한 리포트가 생성된다.
- 검증 레벨: E2E black-box

---

### 그룹 B — 행위 보존 게이트 (HANDOFF §4)

#### 용어 — "표 수치 순서열" (REQ-003/004의 P3 판정 기준)

리포트에서 다음을 추출한 **순서 있는 목록**:
1. `|`로 시작하는 줄(마크다운 표 행)과 코드펜스 내 `α(실측) = …` 줄만 대상으로 한다.
2. 그 안의 수치 토큰(`$X.XX`, `N%`, `N.NK`, `N.NM`, `α=X.XX`, `r=X.XX`, 정수)을 순서대로.

**산문 줄의 숫자는 제외한다.** P3이 제거하는 정적 산문에는 숫자가 들어 있어("83%"),
전체 텍스트 기준으로 비교하면 의도된 변경이 회귀로 오탐된다. 표 행에는 도구가 계산한
값만 살기 때문에 이 한정이 게이트의 의도("계산 결과가 안 바뀌었다")를 정확히 포착한다.

**골든 파일은 P3에서도 교체하지 않는다** — 산문 있는 P0 골든과 산문 없는 P3 출력을 위
방식으로 비교해 일치하는 것이 "수치는 그대로, 산문만 빠졌다"의 가장 강한 증명이다.

#### REQ-003 — stage-stats가 rv3 기준선을 재현한다
- 유형: Functional
- 우선순위: Must
- 설명: rv3 데이터(rep 41/42/43)로 실행한 출력이 시딩 커밋본 `results/stage-stats.md`와
  동등해야 한다. P1까지는 byte-identical, P3(정적 산문 제거) 이후에는 표 수치 순서열 동일.
- 수용기준:
  - **(P0)** Given rv3 데이터,
    When **`python3.12 tools/stage_stats.py 41 42 43`**(현행 진입점)을 실행하면,
    Then 출력이 골든 `tests/golden/stage-stats.rv3.md`와 **byte-identical**이다.
  - **(P1~P2)** Given rv3 데이터,
    When `stage-stats --profile rv3 --reps 41 42 43`(신규 CLI)을 실행하면,
    Then 출력이 **같은 골든**과 여전히 **byte-identical**이다.
  - **(P3 이후)** Given 동일 조건,
    When 실행하면,
    Then 출력의 **표 수치 순서열**(위 용어 정의)이 골든의 그것과 완전히 일치한다.
- 검증 레벨: E2E black-box
- 비고: P0 AC는 CLI가 없는 시점에도 성립하도록 현행 진입점을 쓴다. 골든 파일과 비교
  로직은 세 AC가 공유한다.

#### REQ-004 — token-stats가 세션1 기준선을 재현한다
- 유형: Functional
- 우선순위: Must
- 설명: 세션1 데이터(`results/prior-e44fa24/`)로 실행한 출력이 시딩 커밋본
  `results/token-stats.md`와 동등해야 한다.
- 수용기준:
  - **(P0)** Given 세션1 데이터를 `results/` 자리에 놓은 루트,
    When **`python3.12 tools/token_stats.py`**(현행 진입점)을 실행하면,
    Then 출력이 골든 `tests/golden/token-stats.session1.md`와 **byte-identical**이다.
  - **(P1~P2)** Given 세션1 데이터,
    When `token-stats --profile session1 --ledger … --runs …`을 실행하면,
    Then 출력이 **같은 골든**과 여전히 **byte-identical**이다.
  - **(P3 이후)** Given 동일 조건,
    When 실행하면,
    Then 출력의 표 수치 순서열이 골든의 그것과 완전히 일치한다.
- 검증 레벨: E2E black-box
- 비고: 이 골든은 **kn_estimator↔`core.endpoints` 어댑터의 양성 경로**도 함께 검증한다
  (세션1 데이터는 뷰 C가 실제로 렌더되므로 `build_slices`가 성공 호출된다). REQ-013은
  부재 경로만 다루므로, 어댑터 검증은 **REQ-004(존재 경로) + REQ-013(부재 경로)** 쌍으로
  완성된다 (리뷰 I6 반영).

#### REQ-005 — token-stats가 rv3 데이터에서 죽지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: HANDOFF §3-2가 지목한 개선 대상 1호. 현재 `token_stats.py:316`
  `rt/(rt+gen_total)`에서 `ZeroDivisionError`로 크래시한다.
- 수용기준:
  - Given rv3 데이터와 `--profile rv3`,
    When `token-stats`를 실행하면,
    Then 종료코드 0이고, `ZeroDivisionError`/`ValueError` 스택트레이스가 발생하지 않으며,
    뷰 A는 렌더되고 뷰 C·D는 생략되며 각 생략에 사유가 명시된다.
- 검증 레벨: E2E black-box

---

### 그룹 C — 원장 형식 이중성 대응 (HANDOFF §3-3)

#### REQ-006 — 프로파일이 측정 매트릭스를 고정한다
- 유형: Functional
- 우선순위: Must
- 설명: 셀 집합·표시 라벨·열 순서·rep 대역은 프로파일(TOML)이 정본이다. 자동탐지는 셀의
  실재 여부만 채우고 셀 목록을 늘리거나 줄이지 않는다. 근거: CELLS의 5개 sonnet 셀은
  데이터에 없지만 골든은 그 열을 렌더하므로, 자동탐지로는 원리적으로 재현 불가.
- 수용기준:
  - Given `--profile rv3`(10개 셀 선언, 그중 5개 sonnet 셀은 데이터에 부재),
    When `stage-stats`를 실행하면,
    Then 리포트에 10개 열이 프로파일 선언 순서대로 렌더되고, 부재 셀은 빈 값이며
    미측정 WARNING이 보고된다.
- 검증 레벨: E2E black-box

#### REQ-007 — 프로파일이 두 술어를 독립 필드로 갖는다
- 유형: Functional
- 우선순위: Must
- 설명: `template_like`(넓음, 8/10 셀 — VTC-in-spec 카운팅 제어)와 `pack_based`(좁음,
  6/10 셀 — 마커부재=정상 판정 제어)는 서로 다른 술어다. 하나에서 파생시키면 골든의
  `prebundled/opus` step2b 증거값 144가 무너진다.
- 수용기준:
  - **(E2E)** Given `--profile rv3`,
    When `stage-stats`를 실행하면,
    Then `prebundled/opus` 대사 표의 step2b 증거값이 **144**이고 판정이
    "△ 프리번들 수행(정상)"이다.
  - **(unit)** Given `rv3.toml`을 병합한 셀 설정,
    When 10개 셀의 `(template_like, pack_based)` 쌍을 읽으면,
    Then 정확히 다음과 같다 — `flat`/`flat_sonnet`=(False, False),
    `flat_template`/`flat_template_sonnet`=(**True, False**),
    `prebundled*`/`graph_rag*`/`ctx_clear*`=(True, True).
  - **(unit — 사용처 고정)** Given `template_like=True, pack_based=False`인 셀과,
    마커 0 + 증거 존재인 분석 단계,
    When 대사(reconcile) 판정을 구하면,
    Then `"△ 증거만 — 마커 누락"`이다 (`"△ 프리번들 수행(정상)"`이 **아니다**).
    즉 판정은 **`pack_based`가 게이트**하며 `template_like`가 아니다.
- 검증 레벨: E2E black-box **+ unit** (아래 사유로 E2E 단독으로는 불충분)

> **골든의 탐지력이 비대칭이다 — 유닛 테스트가 반드시 필요하다** (리뷰 I1 지적, 실측 확인).
>
> `pack_based`는 코드상 `if not mk and ev and pack_based and st in analysis_stages`,
> 즉 **마커가 0인 단계에서만** 판정에 영향을 준다. 실측:
>
> | 셀 | rep41의 단계별 마커 | mk==0 단계 |
> |---|---|---|
> | `prebundled` | `[1, 0, 0, 0, 0, 0, 8, 8]` | 5개 → pack_based 분기 발동 |
> | `flat_template` | `[1, 1, 8, 8, 8, 7, 8, 8]` | **0개** → 분기 자체가 안 탐 |
>
> 귀결: `pack_based`를 **넓게** 잘못 구현해(flat_template 포함) 놓아도
> `flat_template` 셀의 출력은 **byte-identical로 동일**하다 — 골든이 못 잡는다.
> (반대로 **좁게** 잘못 구현하면 prebundled의 판정이 바뀌어 골든이 잡는다.)
>
> 따라서 두 술어의 독립성은 **프로파일 병합 결과를 코드에서 직접 단언하는 유닛
> 테스트**로 지킨다. 설계 §3.3이 "P1 게이트의 급소"라 부른 지점을 골든에만 맡기면
> 무방비다.
>
> **2026-07-16 Task 6에서 실측으로 확인된 추가 구멍** (세 번째 AC를 신설한 근거):
> 프로파일 필드만 고정해서는 부족하다. `reconcile`에서 `cell.pack_based`를
> `cell.template_like`로 바꿔치기해도 **36개 테스트 전부 green**이었다 — 필드는
> 맞게 선언돼 있지만 그 필드를 **어떻게 쓰는지**는 아무것도 안 지켰기 때문이다.
> 뮤테이션 방향별 탐지력:
>
> | 뮤테이션 | 골든 | 유닛(필드) | 유닛(사용처, 신설) |
> |---|---|---|---|
> | line 221 `template_like` → `pack_based` | ❌ 잡음 | — | — |
> | line 235 `pack_based` → `template_like` | ✅ 통과(=못 잡음) | ✅ 통과(=못 잡음) | ❌ 잡음 |
>
> 세 번째 AC(사용처 고정)가 이 칸을 메운다.

#### REQ-008 — 프로파일 없이도 동작하되 보류 사실을 밝힌다
- 유형: Functional
- 우선순위: Should
- 설명: `--profile` 미지정 시 순수 자동탐지로 동작한다. 의미론이 필요한 판정(pack_based
  예외, 미측정 셀 WARNING, 열 순서·라벨)은 보류하고 **그 사실을 출력에 명시**한다.
  이 경로는 골든 게이트 대상이 아니다.
- 수용기준:
  - Given rv3 데이터, `--profile` 미지정,
    When `stage-stats`를 실행하면,
    Then 종료코드 0이고, 존재하는 셀만 렌더되며, 보류된 판정 목록이 출력에 명시된다.
  - Given rv3 데이터, `--profile` 미지정,
    When **`token-stats`**를 실행하면,
    Then 종료코드 0이고, 원장의 `role`/`unit`에서 추론 가능한 뷰만 렌더되며, 추론 실패로
    생략된 뷰는 사유와 함께 보고된다(REQ-010).
- 검증 레벨: E2E black-box

#### REQ-009 — 프로파일과 데이터가 어긋나면 정직하게 실패한다
- 유형: Functional
- 우선순위: Must
- 설명: 선택된 run이 0건이면 리포트를 만들지 않고 진단과 함께 종료한다. 진단은
  **run_id 수준**으로 낸다 — rv3와 세션1의 **arm 집합은 겹치므로**(교집합
  `{flat, flat_template}` 2건, 실측 확인) "arm 교집합 0"은 거짓 진단이다. 0인 것은
  run_id 수준이다(기대 `flat-n8-r1..r3` vs 실재 `flat-n8-r41..r43`).
- 수용기준:
  - Given rv3 데이터에 `--profile session1`을 강제,
    When `token-stats`를 실행하면,
    Then 종료코드 **2**이고, 리포트 파일이 생성되지 않으며, 진단에 (a) 프로파일이 기대한
    run_id 목록, (b) `runs/`에 실재하는 run_id 표본, (c) 그 **교집합이 0건**임,
    (d) rep 대역 불일치 힌트가 포함된다.
  - Given 동일 조건,
    When 진단 문구를 검사하면,
    Then "arm 교집합이 0"이라는 취지의 **거짓 문구가 없다**.
  - Given rv3 데이터에 `--profile session1`을 강제,
    When **`stage-stats`**를 실행하면,
    Then 종료코드 **2** + 동등한 run_id 수준 진단이 나온다 (종료코드 규약은 두 CLI
    공통이다 — design spec §5).
- 검증 레벨: E2E black-box

---

### 그룹 D — 조용한 생략 금지 / 종료코드 규약

#### REQ-010 — 생략된 뷰는 사유와 함께 보고된다
- 유형: Functional
- 우선순위: Must
- 설명: 데이터 부족으로 뷰를 건너뛰면 반드시 사유를 리포트 본문과 stderr 양쪽에 남긴다.
  이 도구의 존재 이유가 "조용한 생략 탐지"이므로 도구 자신이 그 죄를 지어서는 안 된다.
- 수용기준:
  - **(P2)** Given rv3 데이터(per_endpoint arm 부재)와 `--profile rv3`,
    When `token-stats`를 실행하면,
    Then 종료코드 0이고, 뷰 C·D가 생략되며, 각 생략 사유가 **리포트 본문과 stderr에
    모두** 나타난다.
- 검증 레벨: E2E black-box
- 비고: `stats.json`의 `rendered: false` + `skipped_reason` 기록은 **REQ-016(P3)**이
  단언한다. P2 시점엔 `stats.json` 자체가 없으므로 여기서 요구하지 않는다 (리뷰 C2 —
  의존 역전 지적 반영).

#### REQ-011 — 종료코드 규약을 따른다
- 유형: Non-functional
- 우선순위: Must
- 설명: 종료코드 전체 규약을 하나의 매트릭스로 고정한다.

  | 상황 | 종료코드 | 단언 위치 |
  |---|---|---|
  | 요청한 뷰 전부 산출 | 0 | REQ-003, REQ-004 |
  | 일부 뷰 생략 (사유 명시) | 0 | REQ-005, REQ-010 |
  | 선택된 run 0건 | 2 | REQ-009 |
  | 입력 경로 부재·손상 | 2 | 이 REQ |

- 수용기준:
  - Given 존재하지 않는 `--runs` 경로,
    When 두 CLI를 각각 실행하면,
    Then 종료코드 **2**이고, 어느 경로가 왜 실패했는지가 stderr에 나타난다.
  - Given 위 매트릭스의 4개 상황,
    When 각각을 실행하면,
    Then 실제 종료코드가 매트릭스와 일치한다. (`test_e2e_exit_code_matrix`가 4행 전부를
    교차 검증 — 개별 REQ에 흩어진 단언을 한 곳에서 묶어 규약 완전성을 보장)
- 검증 레벨: E2E black-box

---

### 그룹 E — 패키지화 / 의존 분리 (HANDOFF §3-4)

#### REQ-012 — sys.path 조작 없이 정식 패키지로 설치·실행된다
- 유형: Non-functional
- 우선순위: Must
- 설명: `pyproject.toml`(`requires-python = ">=3.12"`)과 콘솔 스크립트
  (`stage-stats` / `token-stats` / `tokenstats-narrate`)를 제공한다. `sys.path.insert`로
  `harness`·`kn_estimator`를 끌어오지 않는다.
- 수용기준:
  - Given 깨끗한 가상환경에 패키지를 설치한 상태,
    When 저장소 밖 디렉터리에서 `stage-stats --help`를 실행하면,
    Then 종료코드 0으로 사용법이 출력된다.
  - Given 설치된 패키지 소스,
    When `tokenstats/` 이하에서 `sys.path.insert`를 grep하면,
    Then 프로덕션 코드에 **0건**이다.
  - Given 동일 소스,
    When `sys.modules`를 grep하면,
    Then 허용되는 유일한 사용처는 **kn_estimator 어댑터의
    `sys.modules.setdefault("endpoints", …)`** 한 곳이며, 그 사유가 주석에 있다
    (vendored `scan.py`가 `import endpoints`를 요구하므로 — design spec §4.3).
- 검증 레벨: E2E black-box
- 의도적 생략: `requires-python`의 **강제력**(3.12 미만에서 pip이 거부하는지)은 검증하지
  않는다. `requires-python` 선언 자체는 위 AC의 `pyproject.toml`에 포함되며, 설치 도구의
  동작을 우리가 테스트할 실익이 낮다고 판단했다 (리뷰 I9 — 명시적 생략, 묵시 아님).

#### REQ-028 — 3층 합성 산출물이 깨지지 않는다
- 유형: Non-functional
- 우선순위: Could
- 설명: 도구 리포트 + 서술기 해설을 `cat`으로 이어붙인 최종 리포트가 일관된 문서인지
  최소 스모크로 확인한다. 전용 합성 도구는 만들지 않는다(YAGNI, design spec §3.1).
- 수용기준:
  - Given `report.md`와 `report.commentary.md`,
    When `cat report.md report.commentary.md > report.full.md`를 실행하면,
    Then 결과가 두 부분의 내용을 모두 포함하고, UTF-8로 유효하며, 최상위 `#` 헤더가
    중복되지 않는다.
- 검증 레벨: E2E black-box
- 비고: REQ-017(서술기)이 연기되면 이 REQ도 함께 연기된다.

#### REQ-013 — kn_estimator 부재 시 뷰 C만 격하된다
- 유형: Functional
- 우선순위: Must
- 설명: kn_estimator는 optional 의존이다. 부재 시 뷰 C를 생략하되 나머지는 정상 동작해야
  한다. 현재는 `import scan`이 `view_per_endpoint()` 본문에 있어 `main()` 전체가 죽는다.
- 수용기준:
  - Given kn_estimator 패키지 부재 **및 `harness/` 디렉터리 삭제** 상태,
    When `token-stats --profile session1`을 실행하면,
    Then 종료코드 0이고, `ImportError` 크래시가 없으며, 뷰 C는 사유와 함께 생략되고,
    뷰 A·B는 정상 렌더된다.
- 검증 레벨: E2E black-box

#### REQ-014 — 뷰 D는 뷰 C 없이도 부분 동작한다
- 유형: Functional
- 우선순위: Must
- 설명: 뷰 D의 `external_call` 항목만 kn_estimator에 의존한다. 그 항목만 생략하고,
  `per_ep` 기반 스텁-유무 비교는 정상 렌더한다. `ext_flag`를 빈 값으로 두어
  "0건/8"을 찍으면 **조용한 왜곡**이므로 금지한다.
- 수용기준:
  - Given kn_estimator 부재 상태와 세션1 데이터,
    When `token-stats`를 실행하면,
    Then 뷰 D에서 `external_call` 플래그 줄이 사유와 함께 생략되고, 스텁-유무 비교 줄은
    정상 렌더되며, "정적 스캔 external_call 플래그: 0건" 류의 문구가 나타나지 **않는다**.
- 검증 레벨: E2E black-box

---

### 그룹 F — 정적 산문 제거 / stats.json 계약

#### REQ-015 — 도구는 데이터에 없는 결론을 단언하지 않는다
- 유형: Functional
- 우선순위: Must
- 설명: 현재 `token_stats.view_stage()`는 "batched는 step3+step4가 83%"를 정적 문자열로
  출력한다. rv3 원장에 `batched`가 없는데도 그대로 나온다(재현 확인). 정적 해석 산문을
  도구에서 제거한다.
- 수용기준:
  - Given rv3 데이터(batched·per_endpoint arm 부재)와 `--profile rv3`,
    When `token-stats`를 실행하면,
    Then 리포트에 `batched` 또는 `per_endpoint`에 대한 수치 주장이 나타나지 않는다.
  - Given 세션1 데이터,
    When P3 이후 `token-stats`를 실행하면,
    Then 리포트의 수치 토큰 순서열은 골든과 동일하다(REQ-004).
- 검증 레벨: E2E black-box

#### REQ-016 — 두 도구가 stats.json을 산출한다
- 유형: Functional
- 우선순위: Must
- 설명: 표에 렌더된 모든 수치를 기계가 읽을 수 있는 JSON으로 낸다. `schema_version`,
  뷰별 `rendered`/`skipped_reason`, `attribution`(measured|heuristic)을 포함한다.
  **두 CLI 모두** `--json`을 지원한다 (design spec §4.1 — 비대칭이면 서술기가 stage
  리포트를 다룰 수 없다). 스키마는 design spec §4.2가 정본.
- 수용기준:
  - Given 세션1 데이터와 `--json <F>`,
    When `token-stats`를 실행하면,
    Then `<F>`가 유효한 JSON이고 `schema_version`을 가지며, 리포트 표의 모든 수치가
    JSON에서 발견되고, 각 뷰에 `rendered` 필드가 있다.
  - Given rv3 데이터와 `--json <F>`,
    When **`stage-stats`**를 실행하면,
    Then `<F>`가 유효한 JSON이고 `schema_version`을 가지며, A′/B′/C′ 표의 모든 수치가
    JSON에서 발견된다.
  - Given 뷰 C·D가 생략된 실행,
    When JSON을 읽으면,
    Then 해당 뷰에 `rendered: false`와 비어있지 않은 `skipped_reason`이 있다
    (REQ-010의 P3 대응분).
  - Given 뷰 A의 flat 계열 그룹(마커 휴리스틱 귀속),
    When JSON을 읽으면,
    Then 해당 그룹의 `attribution`이 `"heuristic"`이고, 서브에이전트 암은 `"measured"`다.
- 검증 레벨: E2E black-box

---

### 그룹 G — LLM 서술기 (옵셔널)

> **`tokenstats-narrate` 종료코드 규약** (REQ-011은 두 통계 CLI 전용이므로 별도 정의):
>
> | 상황 | 코드 |
> |---|---|
> | 해설 생성 + 가드 통과 | 0 |
> | 환각 가드 위반 (거짓 수치 탐지) | **1** |
> | 러너 실행 실패 — 부재·비0 종료·타임아웃·빈 출력 | **3** |
> | 입력 `stats.json` 부재·손상·`schema_version` 불일치 | **2** |
>
> 가드 위반(1)과 러너 실패(3)를 구분하는 이유: 전자는 프롬프트·모델 문제, 후자는 환경
> 문제라 대응이 완전히 다르다.

#### REQ-017 — 서술기가 stats.json에서 해설을 생성한다
- 유형: Functional
- 우선순위: Should
- 설명: `tokenstats-narrate`가 `stats.json`을 읽어 해설 md를 생성한다. 러너는
  `--runner claude|agy|cursor-agent|gemini` (기본 `claude -p`). md를 재파싱하지 않는다.
- 수용기준:
  - Given 유효한 `stats.json`과 사용 가능한 러너,
    When `tokenstats-narrate --json <F> --out <F>`를 실행하면,
    Then 종료코드 0으로 해설 md가 생성된다.
- 검증 레벨: E2E black-box

#### REQ-018 — 환각 가드가 거짓 수치를 잡는다
- 유형: Functional
- 우선순위: Must
- 설명: 서술기가 인용한 수치가 전부 `stats.json` 허용 집합 ∪ 화이트리스트에 속하는지
  검증한다. 미탐(거짓 숫자 통과)은 이 설계의 존재 이유를 무너뜨리므로 보수적으로
  실패한다. (REQ-017이 Should여도 이 가드는 Must — 서술기를 만든다면 가드 없이는
  안 된다. REQ-017을 연기하면 REQ-018도 함께 연기된다.)
- 수용기준:
  - Given `stats.json`에 존재하지 않는 수치("step4가 99.9%")를 삽입한 조작 산문,
    When 환각 가드를 적용하면,
    Then 종료코드 **1**이고, 위반 토큰과 그 위치가 보고된다. (음성 통제 — E2E-7)
  - Given 모든 수치가 `stats.json`에서 온 정상 산문,
    When 환각 가드를 적용하면,
    Then 종료코드 0으로 통과한다. (양성 경로 — E2E-6의 일부)
  - Given 산문이 `n=8`·`schema_version`을 인용 (이들은 `stats.json`의 실제 리프 필드),
    When 환각 가드를 적용하면,
    Then **허용 집합 매칭(1단계)**으로 통과한다 — 화이트리스트 경로가 아니다.
  - Given 산문이 문서 작성 날짜(`2026-07-16`)를 인용 (`stats.json`에 없는 수치),
    When 환각 가드를 적용하면,
    Then **화이트리스트(4단계)**로 면제되어 오탐이 발생하지 않는다.
  - Given `stats.json`에 `5.4321`로 있는 값을 산문이 `$5.43`으로 인용,
    When 환각 가드를 적용하면,
    Then **표시 정밀도 기준**으로 일치 판정되어 통과한다(반올림 오탐 없음).
- 검증 레벨: E2E black-box

#### REQ-019 — 러너 실패가 도구 산출물을 훼손하지 않는다
- 유형: Non-functional
- 우선순위: Should
- 설명: 3층 분리의 실질적 이득. 러너 부재/비0 종료/타임아웃/빈 출력 시 서술 단계만
  실패한다.
- 수용기준:
  - Given 존재하지 않는 러너 이름,
    When `tokenstats-narrate --runner <없는러너>`를 실행하면,
    Then 종료코드 **3** + 사유가 나오고, 이미 생성된 리포트 md와 `stats.json`은
    **바이트 단위로 변경되지 않는다**.
- 검증 레벨: E2E black-box

---

### 그룹 H — 알려진 버그 수정

#### REQ-020 — vtc glob 중복집계를 제거한다
- 유형: Functional
- 우선순위: Must
- 설명: `stage_stats.py:212`의 `artifacts/vtc-red/*` + `artifacts/vtc*/*`는 후자가 전자를
  포함해 중복 계상한다. 세션1 `batched-n8-r3`에서 8건이 **실제로 이중집계 중**이다
  (rv3엔 `vtc-red/`가 0건이라 골든 수치는 안전).
- 수용기준:
  - Given `snapshot/artifacts/vtc-red/`에 N개, `snapshot/artifacts/vtc-other/`에 M개를
    가진 합성 fixture run,
    When step2b 산출물 증거를 집계하면,
    Then 결과가 N+M이다(수정 전에는 2N+M).
  - Given rv3 데이터,
    When 수정 후 `stage-stats --profile rv3 --reps 41 42 43`을 실행하면,
    Then 출력이 골든과 여전히 동등하다(rv3에 `vtc-red/`가 없으므로 무변화).
- 검증 레벨: integration (합성 fixture — 골든으로는 원리적으로 검증 불가)

#### REQ-021 — 죽은 코드를 제거한다 (삭제 범위 엄격 한정)
- 유형: Non-functional
- 우선순위: Should
- 설명: 삭제 대상은 **정확히 두 곳뿐**이다:
  - `stage_stats.py:262` — 즉시 덮어써지는 `fields` 첫 대입
  - `stage_stats.py:222-223` — `for f in (...).glob(...): pass` (본문이 `pass`뿐)
- **삭제 금지 (중요)**: `:221`의 `if is_template_like(arm):` 와 `:224-229`의 VTC-in-spec
  카운팅은 **살아있는 로직**이다. `:224-229`가 골든의 `prebundled/opus` step2b = 144를
  만든다(REQ-007). `if` 블록 전체를 no-op으로 오인해 지우면 REQ-003·REQ-007이 함께
  깨진다.
- 수용기준:
  - Given `:262`와 `:222-223`만 삭제한 상태,
    When `stage-stats`로 rv3 골든을 재현하면,
    Then 출력이 골든과 byte-identical이다(수치 무영향 확인).
  - Given 삭제 후 소스,
    When `:221`(`if is_template_like`)과 `:224-229`(VTC 가산)를 찾으면,
    Then 두 곳 모두 **존재한다**. (REQ-007이 이 로직의 산출값 144를 별도로 단언한다)
- 검증 레벨: E2E black-box

---

### 그룹 I — 문서

#### REQ-022 — HANDOFF §4가 실제 게이트와 일치한다
- 유형: Non-functional
- 우선순위: Must
- 설명: HANDOFF §4는 stage_stats에 "수치 동일(포맷 개선 허용)"을 요구하지만 본 설계는
  P0/P1에서 byte-identical로 강화했다. 문서 둘이 다른 게이트를 말하면 후속 세션이
  어느 쪽을 적용할지 갈린다.
- 수용기준:
  - Given P0 완료 시점,
    When `HANDOFF.md` §4를 읽으면,
    Then 단계별 게이트(P1 byte-identical → P3 수치 동일)가 설계와 모순 없이 기술돼 있다.
- 검증 레벨: 문서 리뷰 (문서동기화 게이트)

#### REQ-023 — 계약이 문서화된다
- 유형: Non-functional
- 우선순위: Must
- 설명: `stats.json` 스키마, 프로파일 TOML 스키마, kn_estimator 인터페이스 계약
  (`build_slices`)을 문서화한다.
- 수용기준:
  - Given 저장소,
    When `docs/`를 보면,
    Then `stats-json-contract.md`가 존재하고 산출물의 실제 필드와 일치하며,
    kn_estimator 계약과 프로파일 스키마가 문서화돼 있다.
- 검증 레벨: 문서 리뷰

#### REQ-024 — README로 신규 사용자가 처음부터 끝까지 실행할 수 있다
- 유형: Non-functional
- 우선순위: Should
- 설명: 전제조건 → 설치 → 실행 → 첫 결과가 끊김 없이 이어진다. `legacy-sut/`가 저장소에
  없다는 사실(gitignore, 핀 전용 클론)을 포함한다.
- 수용기준:
  - Given 프로젝트 컨텍스트가 없는 신규 사용자,
    When README를 따라 순서대로 실행하면,
    Then 막히는 단계 없이 두 도구의 리포트를 얻는다.
- 검증 레벨: 문서 usability 체크 (완료 시점, dev-workflow 규약)

#### REQ-025 — 세션1 해설이 리포트 문서로 보존된다
- 유형: Non-functional
- 우선순위: Should
- 설명: 도구에서 제거되는 정적 산문에는 사람이 트랜스크립트를 읽고 내린 인과 해석이
  들어 있다(설계 §7: 문장 자체는 보존, 이관만). 유실하지 않는다.
- 수용기준:
  - Given P3에서 정적 산문이 도구에서 제거된 후,
    When `docs/reports/`를 보면,
    Then 세션1 해설이 문장 그대로 보존된 리포트 문서가 존재하고, 그것이 세션1 데이터에
    대한 해석임이 명시돼 있다.
- 검증 레벨: 문서 리뷰

---

## 2. 추적 매트릭스

> 2026-07-16 Task 15 갱신 — 아래 "수용 테스트" 열은 **실제로 실행해 통과를 확인한
> 테스트명**으로 교체했다(계획 당시 가명과 다른 경우가 많다 — 실제 결과가 정답).
> 전체 실행: `.venv/bin/python -m pytest tests -q` → **127 passed**(REQ-017의 실 LLM
> 왕복 테스트는 `TOKENSTATS_E2E_LLM=1`일 때만 수집·통과 확인, 그 외 126 passed + 1
> skipped).

| REQ-ID | 요구사항 | 수용 테스트 (실측) | Level | Status |
|---|---|---|---|---|
| REQ-001 | 데이터 경로 CLI 인자화 | `test_golden.py::test_req001_stage_stats_runs_outside_repo` | E2E | 🟢 green |
| REQ-002 | stage-stats는 원장 불요 | `test_golden.py::test_req002_stage_stats_needs_no_ledger` | E2E | 🟢 green |
| REQ-003 | stage-stats rv3 기준선 재현 | `test_golden.py::test_req003_stage_stats_table_numbers_match_golden` | E2E | 🟢 green |
| REQ-004 | token-stats 세션1 기준선 재현 | `test_golden.py::test_req004_token_stats_table_numbers_match_golden` | E2E | 🟢 green |
| REQ-005 | token-stats가 rv3에서 안 죽음 | `test_guards.py::test_req005_token_stats_survives_rv3` | E2E | 🟢 green |
| REQ-006 | 프로파일이 측정 매트릭스 고정 | `test_profile.py::test_req006_rv3_declares_ten_cells_in_order`(unit, 선언 순서) + `test_golden.py::test_req003_…`(E2E, 10열 수치 위치 검증) + `test_stage_stats_views.py::test_declared_cell_absent_from_data_is_marked_not_dropped`(unit, 부재 셀 마킹) | unit+E2E | 🟢 green |
| REQ-007 | 두 술어 독립 (step2b=144) | `test_profile.py::test_req007_two_predicates_are_independent[…]`(10-parametrize) + `test_profile.py::test_req007_predicates_are_not_derivable_from_each_other` + `test_reconcile_predicates.py::test_pack_based_true_with_zero_marker_and_evidence_is_prebundled_ok[…]`(사용처 고정, step2b=144 판정) | unit | 🟢 green |
| REQ-008 | 프로파일 없이 보수 동작 | `test_guards.py::test_req008_autodetect_without_profile` + `test_req008_autodetect_without_profile_token_stats` | E2E | 🟢 green |
| REQ-009 | 프로파일 오적용 시 정직한 실패 (양 CLI) | `test_guards.py::test_req009_profile_mismatch_exits_2_with_runid_diagnostic` + `test_req009_stage_stats_also_exits_2` | E2E | 🟢 green |
| REQ-010 | 생략된 뷰는 사유 보고 (본문+stderr) | `test_guards.py::test_req010_skip_reasons_in_body_and_stderr` | E2E | 🟢 green |
| REQ-011 | 종료코드 규약 (4행 매트릭스) | 경로 부재·손상(exit 2): `test_guards.py::test_req011_exit_code_matrix_missing_path` + `_corrupt_endpoints_json` + `_corrupt_ledger_jsonl` + `_runs_not_a_directory`. 나머지 3행은 다른 REQ의 테스트가 겸함 — 전부 산출(exit 0)=REQ-003/004, 뷰 생략(exit 0)=REQ-005/010, run 0건(exit 2)=REQ-009 | E2E | 🟢 green |
| REQ-012 | 정식 패키지 / sys.path 조작 없음 | **테스트 없음 — 자동화 커버리지 갭 (아래 §2.1)** | E2E | 🟡 gap |
| REQ-013 | kn_estimator 부재 시 뷰 C만 격하 | `test_optional_dep.py::test_req013_view_c_skipped_without_kn_estimator` + `test_req013_load_build_slices_returns_same_arity_both_paths` | E2E | 🟢 green |
| REQ-014 | 뷰 D는 뷰 C 없이 부분 동작 | `test_view_d_decoupled.py::test_view_d_renders_without_kn_estimator` + `test_view_d_ext_flag_line_present_when_available` (레벨: 계획은 E2E였으나 실측은 `d_external.render()` 직접 호출하는 integration 레벨 — CLI 전체 경로 테스트는 없음) | integration | 🟢 green |
| REQ-015 | 데이터에 없는 결론 단언 금지 | `test_no_false_claims.py::test_req015_no_claims_about_absent_arms` + `test_req015_no_static_view_a_commentary` + `test_req015_view_c_keeps_computed_elasticity` + `test_req015_run_count_claim_is_computed_not_hardcoded` + `test_req015_stage_report_names_a_file_that_exists` | E2E | 🟢 green |
| REQ-016 | stats.json 산출 (**양 CLI**) | `test_stats_json.py::test_req016_token_stats_emits_stats_json` + `test_req016_stage_stats_emits_stats_json` + `test_req016_skipped_view_records_reason` + `test_req016_attribution_marks_heuristic_vs_measured` | E2E | 🟢 green |
| REQ-017 | 서술기가 해설 생성 + 가드 통과 | `test_narrate.py::test_req017_success_path_writes_narration`(가짜 러너) + `test_req017_narrate_generates_and_passes_guard_real_llm`(실 `claude -p` 왕복, `TOKENSTATS_E2E_LLM=1` 필요 — 2026-07-16 실행 확인, 2 passed) | E2E | 🟢 green |
| REQ-018 | 환각 가드가 거짓 수치 반려 | `test_narrate.py::test_req018_guard_rejects_fabricated_via_cli` + `test_req018_no_verify_flag_bypasses_guard` (CLI 레벨, 음성 통제) + 공유 구현 유닛 스위트 `test_verify.py`(12개, 허용집합·화이트리스트·표시정밀도 전부) | E2E+unit | 🟢 green |
| REQ-019 | 러너 실패가 산출물 훼손 안 함 | `test_narrate.py::test_req019_runner_failure_does_not_touch_artifacts` + `test_req019_runner_missing_from_path_exits_3` | E2E | 🟢 green |
| REQ-020 | vtc glob 중복집계 제거 | `test_vtc_glob.py::test_req020_vtc_dirs_counted_once`(합성 fixture, N+M 확인) + `test_req020_session1_batched_r3_is_the_live_case`(실 데이터 회귀) | integration | 🟢 green |
| REQ-021 | 죽은 코드 제거 (삭제 범위 엄격 한정) | `test_golden.py::test_req003_…`(삭제 후 골든 무영향, byte-level 무변화를 표 수치 순서열로 확인) — 삭제 범위는 `tokenstats/stage/reconcile.py` 코드 리뷰로 직접 확인: `is_template_like`/VTC-in-spec 가산 로직(REQ-007이 쓰는 코드) 생존, no-op `for f in …glob…: pass`·이중대입 `fields =` 부재 | E2E | 🟢 green |
| REQ-022 | HANDOFF §4 게이트 일치 | 문서 리뷰 — `HANDOFF.md` §4가 P1 byte-identical → P3 표 수치 순서열 단계 게이트를 명시(58~69행), 설계와 모순 없음. 자동 테스트 없음(원래도 "문서 리뷰"급) | 문서 | 🟢 green |
| REQ-023 | 계약 문서화 | 문서 존재 확인 — `docs/stats-json-contract.md`, `docs/profile-schema.md`, `docs/kn-estimator-contract.md` 모두 실재 | 문서 | 🟢 green |
| REQ-024 | README 신규 사용자 실행 | 문서 존재·구조 확인 — `README.md`(133행)에 전제조건→설치→첫 실행→새 데이터셋→종료코드→테스트 섹션이 끊김 없이 이어짐. **주의**: 신규 사용자 역할로 실제 단계별 실행까지는 이번 라운드에서 재현하지 않음(내용 검토만) | 문서 | 🟢 green |
| REQ-025 | 세션1 해설 보존 | 문서 존재 확인 — `docs/reports/2026-07-16-session1-token-stats-해설.md`(65행)가 세션1 해석임을 명시하고 원 산문을 보존 | 문서 | 🟢 green |
| REQ-026 | 프로파일 파일 경로 지정 | `test_profile.py::test_req026_profile_from_file_path` + `test_req026_unknown_name_lists_builtins` | unit | 🟢 green |
| REQ-027 | --reps 오버라이드 (**stage-stats 전용**) | `test_golden.py::test_req027_reps_override` | E2E | 🟢 green |
| REQ-028 | 3층 합성 산출물 스모크 | (연기 유지 — 아래 사유) | E2E | 🔵 deferred |

**Coverage: 26/27 green (96%) — REQ-012 1건 gap, target 100%**

커버리지 대상(분모) = Must + 미연기 Should = **27건**(변동 없음).
- Must (19): REQ-001~007, 009~016, 018, 020, 022, 023
- Should 미연기 (8): REQ-008, 017, 019, 021, 024, 025, 026, 027
- **Could — 연기(🔵, 분모 제외) (1): REQ-028** — REQ-017이 green이 됐으므로 재검토 대상이나,
  3층 합성은 여전히 `cat` 한 줄이라 전용 스모크의 한계효용이 낮다는 원 판단을 유지한다.
  연기를 철회하지 않는다.
- Won't: 없음

> **REQ-018의 의존성**: REQ-017이 green이 되어 REQ-018도 예정대로 분모에 포함된 채 green.

### 2.1 REQ-012 커버리지 갭 (Must, 미충족)

REQ-012의 3개 AC 중 자동 테스트가 있는 것이 **하나도 없다**:
1. **설치된 콘솔 스크립트로 저장소 밖에서 실행 → exit 0.** 수동 확인: `.venv/bin/stage-stats
   --help`가 실제로 exit 0으로 사용법을 출력함을 이번 세션에서 직접 실행해 확인했다
   (`.venv`가 editable install돼 있어 `stage-stats`/`token-stats`/`tokenstats-narrate`
   바이너리가 존재). 그러나 **모든 E2E 테스트는 `conftest.py::run()`을 통해
   `python -m tokenstats.cli_*`로만 도구를 기동한다** — 설치된 콘솔 스크립트 경로를 타는
   테스트는 `tests/` 전체에 0건이다(`grep -rn 'run(\["' tests/*.py | grep -v '"-m"'`
   결과 0건).
2. **프로덕션 코드에 `sys.path.insert` 0건.** 수동 grep으로 확인(`tokenstats/vendor/`
   제외 시 코드 내 실사용 0건, 주석 언급 1건뿐) — 이 grep을 실행하는 테스트는 없다.
3. **`sys.modules` 사용처가 kn_estimator 어댑터 한 곳뿐.** 수동 grep으로 확인
   (`tokenstats/views/c_endpoint.py`의 `sys.modules.setdefault` 한 곳) — 이 grep을
   실행하는 테스트도 없다.

세 AC 모두 **구조적으로는 충족돼 보이나(수동 확인)**, "테스트로 검증된 것만 green"
원칙에 따라 이 REQ는 green으로 표시하지 않는다. 후속 작업: `test_e2e_installed_console_scripts`
류의 테스트를 추가해 (a) 설치된 바이너리 실행, (b) 두 grep 불변조건을 코드로 고정해야
분모 27건이 실제 100%가 된다.

---

## 3. 요구사항 ↔ 설계 단계 매핑

| 단계 | REQ-IDs |
|---|---|
| P0 | REQ-003·REQ-004 (골든 하네스 — **현행 진입점** AC만), REQ-022 |
| P1 | REQ-001, REQ-002, REQ-006, REQ-007, REQ-012, REQ-013, REQ-014, REQ-021, REQ-026, REQ-027(stage-stats) + REQ-003·REQ-004의 **CLI AC** |
| P2 | REQ-005, REQ-008, REQ-009, REQ-010, REQ-011 |
| P3 | REQ-015, REQ-016 + REQ-003·REQ-004의 **표 수치 순서열 AC**로 판정 전환 |
| P4 | REQ-017, REQ-018, REQ-019 |
| P5 | REQ-023, REQ-024, REQ-025 |
| P6 | REQ-020 |
| (연기) | REQ-028 🔵 |

> REQ-003/REQ-004는 P0에서 green이 된 뒤 **모든 후속 단계에서 계속 green이어야 한다**
> (설계 §6: 각 단계 종료 시 골든 스위트 전체 실행). P3에서 판정 기준만
> byte-identical → 수치 동일로 전환된다.

---

## 4. 범위 확장 규약

구현 중 새 요구가 드러나면 **멈추고**: 이 명세에 REQ-ID 추가 → design spec 갱신 →
E2E 추가(🟡) → plan task 확장 → 재개. 명세에 없는 즉흥 phase/todo는 만들지 않는다.
