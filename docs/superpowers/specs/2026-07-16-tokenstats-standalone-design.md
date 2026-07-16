# token-stats 독립화 설계 (design spec)

- 작성일: 2026-07-16
- 대상: `tools/stage_stats.py`, `tools/token_stats.py`
- 미션 출처: `HANDOFF.md` — legacy-repo 저장소 결합(하드코딩 루트·데이터 레이아웃 가정) 제거
- 완료 정의 출처: `HANDOFF.md` §4 (행위 보존 게이트)

## 1. 문제

두 도구는 `legacy-repo-rv3`에서 그대로 복사돼 왔고, 그 저장소의 루트·데이터
레이아웃·실험 arm 이름을 소스에 박아둔 상태다. 그 결과:

1. **데이터 루트 하드코딩** — 두 도구 모두 `ROOT = Path(__file__)...parent.parent` +
   `results/` 고정.
2. **원장 형식 이중성** — 세션1 원장과 rv3 원장은 arm 집합이 **서로 겹치지 않는다**:
   - 세션1: `batched, cache_aligned, flat, flat_haiku, flat_sonnet, flat_template,`
     `flat_template_haiku, flat_template_sonnet, per_endpoint, script_driven, slim, tiering`
   - rv3: `ctx_clear, flat, flat_template, graph_rag, prebundled`
   `token_stats`는 세션1 arm 이름(`batched-n8-r1`, `per_endpoint-n8-r*` 등)을 함수 본문에
   직접 적어두어, 다른 데이터셋에서는 선택 run이 0건이 된다.
3. **빈 셀/빈 선택 가드 부재** — 위 2의 직접 귀결로 `token_stats.py:316`
   `rt/(rt+gen_total)`에서 `ZeroDivisionError`. `:388` `min(r[1] for r in rows_c)`도
   빈 리스트에서 `ValueError`.
4. **`sys.path` 조작 import** — `harness/endpoints.py`, `tools/kn_estimator`를
   `sys.path.insert`로 끌어온다. 정식 패키지가 아니다.
5. **정적 해석 산문 (HANDOFF 결함목록에 없는 별개 문제, 이번 세션에서 발견·재현)** —
   `token_stats.view_stage()`의 "뷰 A 종합 해설"은 계산값이 아니라 소스에 타이핑된
   문자열이다:

   ```python
   # tools/token_stats.py:222-226
   out += ["### 뷰 A 종합 해설", "",
           "- **어느 토폴로지든 저작 단계가 지배한다**: batched는 step3+step4가 83%,"
           " flat은 step4(준비 read 포함)가 ~71%, per_endpoint도 step3+step4가 55%."  # ← 상수
   ```

   rv3 원장에는 `batched`도 `per_endpoint`도 **존재하지 않는데**, 실측으로 확인한 바
   그 데이터를 물려도 위 문장이 그대로 출력된다(2026-07-16 재현). 즉 도구가 **데이터와
   무관하게 거짓 결론을 단언**한다. 경로만 파라미터화하면 이 결함은 오히려 더 위험해진다
   — 도구가 임의 데이터셋에서 돌기 시작하면서 거짓 리포트를 양산하기 때문이다.

### 1.1 발견된 부수 결함

| 위치 | 내용 | 수치 영향 |
|---|---|---|
| `stage_stats.py:262-263` | `fields`를 두 번 대입 — 첫 줄은 즉시 덮어써지는 죽은 코드 | 없음 |
| `stage_stats.py:221-223` | 본문이 `pass`뿐인 `for` 루프 | 없음 |
| `stage_stats.py:212` | `artifacts/vtc-red/*` + `artifacts/vtc*/*` — 후자가 전자를 포함해 중복집계 | **잠복** (현 데이터에 `vtc-red/`가 없어 현재 수치엔 영향 없음. 실측 확인) |
| `token_stats.py:316` | `rt/(rt+gen_total)` div/0 | 크래시 |
| `token_stats.py:388` | 빈 `rows_c`에서 `min()` ValueError | 크래시 |

## 2. 검증된 기준선 (이 설계의 토대)

리팩토링 착수 전 실측한 사실. **두 기준선 모두 현재 byte-identical로 재현된다** —
따라서 커밋본 md를 골든파일(정답지)로 쓰는 회귀 테스트가 성립한다.

| 도구 | 입력 | 결과 |
|---|---|---|
| `stage_stats` | rv3 데이터, rep 41 42 43 | 커밋본 `results/stage-stats.md`와 **byte-identical ✅** |
| `token_stats` | 세션1 데이터 (`results/prior-e44fa24/`) | 커밋본 `results/token-stats.md`와 **byte-identical ✅** |
| `token_stats` | rv3 데이터 (현 하드코딩 경로) | `ZeroDivisionError` ❌ (개선 대상) |

> `HANDOFF.md` §2는 token_stats의 byte-identity를 *원본 legacy-repo 저장소* 기준으로만
> 기록했다. 이 설계는 §4가 요구하는 **`results/prior-e44fa24/` 사본만으로도** 동일하게
> 재현됨을 추가로 확인했다(2026-07-16). 즉 게이트는 이 저장소 안에서 자족적으로 닫힌다.

이 사실이 왜 중요한가: 두 도구에는 테스트가 전무하다. 출력이 결정적이므로 커밋본 md가
그대로 회귀 정답지가 된다 — 리팩토링이 무언가를 깨뜨리면 `diff`가 즉시 드러낸다.

## 3. 설계 결정

### 3.1 3층 분리 — 결정적 도구 / LLM 서술기 / 리포트

정적 산문 문제(§1-5)의 해법으로 **산문 생성을 도구에서 완전히 들어낸다.**

| 층 | 책임 | 결정성 | 골든 게이트 |
|---|---|---|---|
| 1. 도구 | 수치·표·`stats.json` 산출 | 결정적 | **대상** |
| 2. LLM 서술기 | 1의 JSON을 읽어 해설 산문 생성 (옵셔널·별도 실행) | 비결정적 | **대상 아님** |
| 3. 리포트 | 1 + 2 합성 | — | — |

근거: 해설에는 두 종류가 섞여 있다. **수치 주장**("step3+step4가 83%")은 계산으로
유도 가능하지만, **인과 해석**("고정 스폰 오버헤드가 단계 수×EP 수만큼 곱해진 결과")은
사람이 트랜스크립트를 읽고 내린 판단이라 어떤 문자열 템플릿으로도 재생성되지 않는다.
LLM 서술기는 표를 읽고 두 종류를 모두 쓸 수 있으면서, 결정적 도구를 오염시키지 않는다.

**환각 가드 (필수).** 서술기가 숫자를 지어내면 §1-5의 병("박제된 거짓 숫자")이 형태만
바꿔 재발한다. 따라서 서술기 산출물은 **인용한 모든 수치가 `stats.json`에 실재하는지
기계적으로 검증**하고, 미검증 수치가 있으면 실패로 처리한다.

### 3.2 2단 게이트 — 리팩토링과 의도된 변경을 분리

`§4` 게이트는 byte-identity가 가장 강한 증거인데, 산문을 손대는 순간 그 증거를 잃는다.
그래서 순서를 나눈다.

| 단계 | 무엇을 하나 | 게이트 |
|---|---|---|
| **P1 리팩토링** | 패키지화·경로 파라미터화·자동탐지. 산문은 **손대지 않음** | 양 도구 **byte-identical** (diff 완전히 빔) |
| **P3 산문 제거** | 정적 산문 삭제 + JSON 산출 | **표·수치 동일** (산문 diff는 명시적 리뷰) |

한 번에 하면 diff 수백 줄 안에 회귀(`$12.34 → $11.02`)가 섞여도 "산문 바꿔서 그렇겠지"로
넘어가 정답지가 오염된다. P1에서 diff가 한 글자라도 뜨면 그건 100% 회귀이므로 즉시 잡힌다.

### 3.3 하이브리드 설정 — 자동탐지 + 프로파일

| 정보 | 출처 | 이유 |
|---|---|---|
| 어떤 variant·rep·role·model이 존재하는가 | **원장에서 자동탐지** | 기계적 사실이라 100% 유도 가능 |
| arm의 토폴로지 의미 (pack-based인가, 서브에이전트를 쓰는가), 표시 라벨 | **프로파일 선언** | 이름에서 유도 불가 — 실험 설계자만 아는 사실 |

현재 `is_template_like(arm)`이나 "prebundled는 프리번들 수행이므로 마커 부재가 정상"
같은 지식이 코드에 박혀 있다. 이것이 프로파일로 나간다. 프로파일이 없으면 자동탐지만으로
보수적으로 동작한다(의미론이 필요한 판정은 보류하고 그 사실을 출력에 명시).

### 3.4 `ART_PATTERNS`는 공유하지 않는다

두 도구의 분류 규칙은 **실제로 다르다** — `stage_stats`의 catch-all은 `환경/기타 파일`,
`token_stats`는 `환경(docker 등)`·`계측(diagnostics)`·`기타`로 분기한다. 억지로 통합하면
조용한 수치 변경이 발생한다. `Classifier(rules)`로 **기계만 공유**하고 규칙표는 각자 둔다.

## 4. 목표 구조

```
tokenstats/
  core/      pricing.py      PRICING, msg_cost(usage, model), resolve_model()
             transcript.py   message.id 병합 시퀀스 로딩 (assistant / tool_result)
             ledger.py       원장 로드·필터
             endpoints.py    endpoints.json + Java 메소드 파서(_methods, harness/에서 이관)
             elasticity.py   log-log 회귀 → (alpha, r, n)
             stats.py        med()
             dataset.py      Dataset(ledger/runs/endpoints/sut) + 자동탐지 + 프로파일 병합
             classify.py     Classifier(rules) — 규칙표는 주입
  stage/     marker.py parse.py reconcile.py sizes.py render.py
  views/     a_stage.py b_artifacts.py c_endpoint.py d_external.py
  profiles/  rv3.toml  session1.toml
  narrate/   runner.py   --runner claude|agy|cursor-agent|gemini (기본 claude -p)
             verify.py   산문 인용 수치 ⊂ stats.json 검증
  vendor/    kn_estimator/   optional — 없으면 뷰 C 생략(정직한 사유 출력)
tests/
  golden/    stage-stats.rv3.md         ← 커밋본 고정
             token-stats.session1.md    ← 커밋본 고정
  unit/      마커 파싱·분류·탄성·자동탐지·빈입력 가드
pyproject.toml   콘솔 스크립트: stage-stats / token-stats / tokenstats-narrate
```

### 4.1 CLI 계약

```
stage-stats  --runs DIR --endpoints FILE --sut DIR --out FILE [--json FILE]
             [--reps 41 42 43] [--profile NAME|FILE]
token-stats  --ledger FILE --runs DIR --endpoints FILE --sut DIR --out FILE
             [--json FILE] [--profile NAME|FILE]
tokenstats-narrate --json FILE --out FILE [--runner claude|agy|cursor-agent|gemini]
```

`--sut`가 필요한 이유의 실물 근거: `legacy-sut/`는 gitignore라 저장소에 없다(핀 전용 클론).
경로가 박혀 있으면 워크트리·CI·타 머신에서 도구가 즉시 깨진다.

### 4.2 `stats.json` 계약 (도구 ↔ 서술기)

버전 필드를 갖는 스키마. 표에 렌더된 모든 수치를 기계가 읽을 수 있는 형태로 담는다.
서술기는 md를 재파싱하지 않고 이 JSON만 읽는다. 스키마는 `docs/stats-json-contract.md`에
문서화하고 스키마 변경 시 버전을 올린다.

### 4.3 kn_estimator 인터페이스 계약

뷰 C의 `scan.build_slices(root, eps) -> [{endpoint, w_tokens, external_call, ...}]`
한 함수에만 의존한다. optional import로 감싸고 이 계약을 `docs/`에 명시한다. 이웃 세션
(`../kn-estimator`)에서 독립화가 병행 중이므로 vendored 사본 기준으로 작업한다.

## 5. E2E / 수용 테스트 (완료 정의)

이 프로젝트의 최고 실현가능 E2E는 **CLI를 실제로 실행해 산출물을 검사하는 out-of-process
블랙박스 테스트**다 (서버·컨테이너 없음 → 이것이 진짜 end-to-end).

| ID | 시나리오 | 판정 |
|---|---|---|
| E2E-1 | `stage-stats`를 rv3 데이터·rep 41 42 43으로 실행 | 골든 `stage-stats.rv3.md`와 **byte-identical** (P1) / **수치 동일** (P3 이후) |
| E2E-2 | `token-stats`를 세션1 데이터로 실행 | 골든 `token-stats.session1.md`와 **byte-identical** (P1) / **수치 동일** (P3 이후) |
| E2E-3 | `token-stats`를 **rv3 데이터**로 실행 | 스택트레이스 크래시 없음. 아래 종료코드 규약을 따른다 |
| E2E-4 | 두 CLI를 `--sut`/`--runs` 등 임의 경로로 실행 | 저장소 루트 가정 없이 동작 |
| E2E-5 | kn_estimator 없이 `token-stats` 실행 | 뷰 C만 생략, 사유 명시, 나머지 정상 |
| E2E-6 | `tokenstats-narrate` 실행 후 환각 가드 | 산문의 인용 수치가 전부 `stats.json`에 실재. 위반 시 실패 |

**"수치 동일"의 정의**: 리포트에서 수치 토큰(`$X.XX`, `N%`, `N.NK`, `α=X.XX`, `r=X.XX`,
정수 카운트)을 추출한 순서 있는 목록이 골든의 그것과 완전히 일치.

**종료코드 규약** (E2E-3의 판정 기준):

| 상황 | 종료코드 | 출력 |
|---|---|---|
| 요청한 뷰가 전부 산출됨 | 0 | 리포트 |
| 일부 뷰가 데이터 부족으로 생략 (예: rv3엔 `per_endpoint` arm이 없어 뷰 C/D 불가) | 0 | 리포트 + 생략된 뷰와 **그 사유**를 리포트 본문·stderr 양쪽에 명시 |
| 선택된 run이 0건 — 산출할 것이 없음 | 2 | 리포트 미생성. 무엇을 찾았고 무엇을 기대했는지 진단 (예: "원장의 arm=[ctx_clear, flat, ...], 프로파일이 기대한 arm=[batched, ...] — 교집합 0") |
| 입력 경로 부재·손상 | 2 | 어느 경로가 왜 실패했는지 |

핵심: **조용한 생략 금지.** 데이터가 없어 뷰를 건너뛰었으면 반드시 말한다 — 이 도구의
존재 이유 자체가 "조용한 생략 탐지"이므로 도구가 그 죄를 지어서는 안 된다.

## 6. 단계 계획

| 단계 | 내용 | 종료 게이트 |
|---|---|---|
| P0 | 골든 회귀 하네스 신설 (커밋본 → `tests/golden/`) | E2E-1, E2E-2 byte-identical로 green |
| P1 | 패키지화 + 경로 파라미터화 + 자동탐지/프로파일 + 죽은코드·잠복버그 정리 | E2E-1, E2E-2 **여전히 byte-identical** |
| P2 | 빈 셀/빈 선택 가드 | E2E-3 green (rv3에서 안 죽음) |
| P3 | `stats.json` 산출 + 정적 산문 제거 | E2E-1/2가 **수치 동일**로 전환, 산문 diff 리뷰 |
| P4 | `tokenstats-narrate` (러너 교체가능 + 환각 가드) | E2E-6 green |
| P5 | 문서 — README, JSON 계약, kn_estimator 계약, 세션1 해설 리포트 이관 | 문서동기화 게이트 |

P0가 P1보다 먼저인 것이 핵심이다: 안전그물을 먼저 친다.

## 7. 범위 밖 (YAGNI)

- kn_estimator 자체의 독립화 — 이웃 세션 담당. vendored 사본 기준으로 작업.
- 원 실험 저장소 수정 — 읽기 전용 참조.
- 새 통계 뷰 추가 — 분리·개선이지 기능 확장이 아니다.
- 세션1 해설의 **내용** 재작성 — P5에서 리포트 문서로 이관만 하고 문장은 보존.

## 8. 위험

| 위험 | 완화 |
|---|---|
| 리팩토링 중 조용한 수치 변경 | P1 byte-identical 게이트 — diff가 뜨면 즉시 회귀 |
| LLM 서술기 환각 | §3.1 환각 가드 (인용 수치 ⊂ stats.json), 서술기는 옵셔널 |
| 프로파일 부재 데이터셋 | 자동탐지만으로 보수 동작 + 미판정 사실을 출력에 명시 |
| kn_estimator 인터페이스 변동 (이웃 세션) | optional import + 계약 문서화 + vendored 사본 고정 |
| 골든이 rv3의 미측정 셀 WARNING을 정답으로 고착 | 그 WARNING은 rv3 실측 현실과 일치(HANDOFF §2) — 정답이 맞다. 문서에 명시 |
