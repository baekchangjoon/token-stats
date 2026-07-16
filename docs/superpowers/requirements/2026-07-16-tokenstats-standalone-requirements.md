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

#### REQ-003 — stage-stats가 rv3 기준선을 재현한다
- 유형: Functional
- 우선순위: Must
- 설명: rv3 데이터(rep 41/42/43)로 실행한 출력이 시딩 커밋본 `results/stage-stats.md`와
  동등해야 한다. P1까지는 byte-identical, P3(정적 산문 제거) 이후에는 수치 동일.
- 수용기준:
  - Given rv3 데이터와 `--profile rv3 --reps 41 42 43`,
    When `stage-stats`를 실행하면,
    Then P1 시점 출력은 골든 `tests/golden/stage-stats.rv3.md`와 **byte-identical**이다.
  - Given 동일 조건,
    When P3 이후 실행하면,
    Then 출력의 **수치 토큰 순서열**(REQ-011 정의)이 골든의 그것과 완전히 일치한다.
- 검증 레벨: E2E black-box

#### REQ-004 — token-stats가 세션1 기준선을 재현한다
- 유형: Functional
- 우선순위: Must
- 설명: 세션1 데이터(`results/prior-e44fa24/`)로 실행한 출력이 시딩 커밋본
  `results/token-stats.md`와 동등해야 한다.
- 수용기준:
  - Given 세션1 데이터와 `--profile session1`,
    When `token-stats`를 실행하면,
    Then P1 시점 출력은 골든 `tests/golden/token-stats.session1.md`와 **byte-identical**이다.
  - Given 동일 조건,
    When P3 이후 실행하면,
    Then 출력의 수치 토큰 순서열이 골든의 그것과 완전히 일치한다.
- 검증 레벨: E2E black-box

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
  - Given `--profile rv3`,
    When `stage-stats`를 실행하면,
    Then `prebundled/opus` 대사 표의 step2b 증거값이 **144**이고 판정이
    "△ 프리번들 수행(정상)"이다.
  - Given 동일 조건,
    When 렌더된 `flat+template/opus` 셀을 보면,
    Then `template_like`는 적용(VTC 카운팅)되지만 `pack_based` 판정은 적용되지 않는다.
- 검증 레벨: E2E black-box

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
- 검증 레벨: E2E black-box

#### REQ-009 — 프로파일과 데이터가 어긋나면 정직하게 실패한다
- 유형: Functional
- 우선순위: Must
- 설명: 선택된 run이 0건이면 리포트를 만들지 않고 진단과 함께 종료한다.
- 수용기준:
  - Given rv3 데이터에 `--profile session1`을 강제,
    When `token-stats`를 실행하면,
    Then 종료코드 **2**이고, 리포트 파일이 생성되지 않으며, 진단에 원장의 실제 arm 집합과
    프로파일이 기대한 arm 집합, 그 교집합이 0건임이 포함된다.
- 검증 레벨: E2E black-box

---

### 그룹 D — 조용한 생략 금지 / 종료코드 규약

#### REQ-010 — 생략된 뷰는 사유와 함께 보고된다
- 유형: Functional
- 우선순위: Must
- 설명: 데이터 부족으로 뷰를 건너뛰면 반드시 사유를 리포트 본문과 stderr 양쪽에 남긴다.
  이 도구의 존재 이유가 "조용한 생략 탐지"이므로 도구 자신이 그 죄를 지어서는 안 된다.
- 수용기준:
  - Given rv3 데이터(per_endpoint arm 부재)와 `--profile rv3`,
    When `token-stats`를 실행하면,
    Then 종료코드 0이고, 뷰 C·D가 생략되며, 각 생략 사유가 리포트 본문과 stderr에
    모두 나타나고, `stats.json`에 `rendered: false` + `skipped_reason`이 기록된다.
- 검증 레벨: E2E black-box

#### REQ-011 — 종료코드 규약을 따른다
- 유형: Non-functional
- 우선순위: Must
- 설명: 0 = 요청한 뷰 전부 산출 또는 일부 생략(사유 명시); 2 = 선택 run 0건 또는 입력
  경로 부재·손상.
- 수용기준:
  - Given 존재하지 않는 `--runs` 경로,
    When 두 CLI를 각각 실행하면,
    Then 종료코드 **2**이고, 어느 경로가 왜 실패했는지가 stderr에 나타난다.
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
    Then 프로덕션 코드에 해당 패턴이 없다(§4.3 어댑터의 `sys.modules` 선주입은 예외로
    허용하며 그 사유가 주석에 있다).
- 검증 레벨: E2E black-box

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

#### REQ-016 — 도구가 stats.json을 산출한다
- 유형: Functional
- 우선순위: Must
- 설명: 표에 렌더된 모든 수치를 기계가 읽을 수 있는 JSON으로 낸다. `schema_version`,
  뷰별 `rendered`/`skipped_reason`, `attribution`(measured|heuristic)을 포함한다.
- 수용기준:
  - Given 세션1 데이터와 `--json <F>`,
    When `token-stats`를 실행하면,
    Then `<F>`가 유효한 JSON이고 `schema_version`을 가지며, 리포트 표의 모든 수치가
    JSON에서 발견되고, 각 뷰에 `rendered` 필드가 있다.
  - Given 뷰 A의 flat 계열 그룹(마커 휴리스틱 귀속),
    When JSON을 읽으면,
    Then 해당 그룹의 `attribution`이 `"heuristic"`이고, 서브에이전트 암은 `"measured"`다.
- 검증 레벨: E2E black-box

---

### 그룹 G — LLM 서술기 (옵셔널)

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
    Then 종료코드가 비0이고, 위반 토큰과 그 위치가 보고된다. (음성 통제)
  - Given 모든 수치가 `stats.json`에서 온 정상 산문,
    When 환각 가드를 적용하면,
    Then 종료코드 0으로 통과한다.
  - Given 산문의 날짜·`n=8`·`schema_version` 같은 비통계 수치,
    When 환각 가드를 적용하면,
    Then 화이트리스트로 면제되어 오탐이 발생하지 않는다.
- 검증 레벨: E2E black-box

#### REQ-019 — 러너 실패가 도구 산출물을 훼손하지 않는다
- 유형: Non-functional
- 우선순위: Should
- 설명: 3층 분리의 실질적 이득. 러너 부재/비0 종료/타임아웃/빈 출력 시 서술 단계만
  실패한다.
- 수용기준:
  - Given 존재하지 않는 러너 이름,
    When `tokenstats-narrate --runner <없는러너>`를 실행하면,
    Then 종료코드 비0 + 사유가 나오고, 이미 생성된 리포트 md와 `stats.json`은
    변경되지 않는다.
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

#### REQ-021 — 죽은 코드를 제거한다
- 유형: Non-functional
- 우선순위: Should
- 설명: `stage_stats.py:262-263`(`fields` 이중 대입), `:221-223`(본문이 `pass`뿐인 `for`
  루프를 감싼 `if` 블록 전체가 no-op).
- 수용기준:
  - Given 해당 코드 삭제 후,
    When `stage-stats --profile rv3 --reps 41 42 43`을 실행하면,
    Then 출력이 골든과 byte-identical이다(수치 무영향 확인).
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

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|---|---|---|---|---|
| REQ-001 | 데이터 경로 CLI 인자화 | `test_e2e_arbitrary_paths` (E2E-4) | E2E | 🔴 planned |
| REQ-002 | stage-stats는 원장 불요 | `test_e2e_stage_stats_without_ledger` | E2E | 🔴 planned |
| REQ-003 | stage-stats rv3 기준선 재현 | `test_e2e_golden_stage_stats_rv3` (E2E-1) | E2E | 🔴 planned |
| REQ-004 | token-stats 세션1 기준선 재현 | `test_e2e_golden_token_stats_session1` (E2E-2) | E2E | 🔴 planned |
| REQ-005 | token-stats가 rv3에서 안 죽음 | `test_e2e_token_stats_on_rv3` (E2E-3) | E2E | 🔴 planned |
| REQ-006 | 프로파일이 측정 매트릭스 고정 | `test_e2e_profile_freezes_cells` | E2E | 🔴 planned |
| REQ-007 | 두 술어 독립 (step2b=144) | `test_e2e_template_like_vs_pack_based` | E2E | 🔴 planned |
| REQ-008 | 프로파일 없이 보수 동작 | `test_e2e_autodetect_only` | E2E | 🔴 planned |
| REQ-009 | 프로파일 오적용 시 정직한 실패 | `test_e2e_profile_mismatch_exit2` (E2E-3b) | E2E | 🔴 planned |
| REQ-010 | 생략된 뷰는 사유 보고 | `test_e2e_skipped_views_have_reasons` | E2E | 🔴 planned |
| REQ-011 | 종료코드 규약 | `test_e2e_exit_codes` | E2E | 🔴 planned |
| REQ-012 | 정식 패키지 / sys.path 조작 없음 | `test_e2e_installed_console_scripts` | E2E | 🔴 planned |
| REQ-013 | kn_estimator 부재 시 뷰 C만 격하 | `test_e2e_without_kn_estimator` (E2E-5) | E2E | 🔴 planned |
| REQ-014 | 뷰 D는 뷰 C 없이 부분 동작 | `test_e2e_view_d_degrades_external_call_only` | E2E | 🔴 planned |
| REQ-015 | 데이터에 없는 결론 단언 금지 | `test_e2e_no_static_claims_on_rv3` | E2E | 🔴 planned |
| REQ-016 | stats.json 산출 | `test_e2e_stats_json_contract` | E2E | 🔴 planned |
| REQ-017 | 서술기가 해설 생성 | `test_e2e_narrate_generates` (E2E-6) | E2E | 🔴 planned |
| REQ-018 | 환각 가드 (음성 통제 포함) | `test_e2e_narrate_guard_rejects_fabricated` (E2E-7) | E2E | 🔴 planned |
| REQ-019 | 러너 실패가 산출물 훼손 안 함 | `test_e2e_runner_failure_isolated` | E2E | 🔴 planned |
| REQ-020 | vtc glob 중복집계 제거 | `test_vtc_double_count_fixture` | integration | 🔴 planned |
| REQ-021 | 죽은 코드 제거 | REQ-003 골든이 겸함 (`test_e2e_golden_stage_stats_rv3`) | E2E | 🔴 planned |
| REQ-022 | HANDOFF §4 게이트 일치 | 문서동기화 게이트 (PR 전 확인) | 문서 | 🔴 planned |
| REQ-023 | 계약 문서화 | 문서동기화 게이트 (PR 전 확인) | 문서 | 🔴 planned |
| REQ-024 | README 신규 사용자 실행 | 문서 usability 체크 (완료 시점) | 문서 | 🔴 planned |
| REQ-025 | 세션1 해설 보존 | 문서 리뷰 (P5) | 문서 | 🔴 planned |

**Coverage: 0/25 green (0%) — target 100%**

커버리지 대상(분모) = Must + 미연기 Should = **25건 전부**.
- Must: REQ-001~007, 009~016, 018, 020, 022, 023 (19건)
- Should (미연기): REQ-008, 017, 019, 021, 024, 025 (6건)
- Could/Won't: 없음
- 현재 연기(🔵) 항목: 없음

---

## 3. 요구사항 ↔ 설계 단계 매핑

| 단계 | REQ-IDs |
|---|---|
| P0 | REQ-003, REQ-004 (골든 하네스), REQ-022 |
| P1 | REQ-001, REQ-002, REQ-006, REQ-007, REQ-012, REQ-013, REQ-014, REQ-021 |
| P2 | REQ-005, REQ-008, REQ-009, REQ-010, REQ-011 |
| P3 | REQ-015, REQ-016 |
| P4 | REQ-017, REQ-018, REQ-019 |
| P5 | REQ-023, REQ-024, REQ-025 |
| P6 | REQ-020 |

> REQ-003/REQ-004는 P0에서 green이 된 뒤 **모든 후속 단계에서 계속 green이어야 한다**
> (설계 §6: 각 단계 종료 시 골든 스위트 전체 실행). P3에서 판정 기준만
> byte-identical → 수치 동일로 전환된다.

---

## 4. 범위 확장 규약

구현 중 새 요구가 드러나면 **멈추고**: 이 명세에 REQ-ID 추가 → design spec 갱신 →
E2E 추가(🟡) → plan task 확장 → 재개. 명세에 없는 즉흥 phase/todo는 만들지 않는다.
