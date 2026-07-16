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
| `stage_stats.py:222-223` | `for f in (...).glob(...): pass` — 본문이 `pass`뿐인 no-op 루프 | 없음 |

> **⚠️ 삭제 범위 주의 (리뷰 C3 지적 — 초안의 오기술을 정정).** `:221`의
> `if is_template_like(arm):` 블록 **전체가 no-op이 아니다.** 그 안에는 두 루프가 있다:
>
> ```python
> 221    if is_template_like(arm):
> 222        for f in (RUNS / run_id / "diagnostics").glob("../snapshot/**/specs/*.json"):
> 223            pass                     # ← 진짜 no-op. 삭제 대상
> 224        for f in snap.glob("**/specs/*.json"):
> 225            try:
> 226                vtc += sum(1 for t in json.loads(f.read_text()).get("tests", [])
> 227                           if t.get("name", "").startswith("VTC_"))   # ← 살아있는 로직!
> ```
>
> `:224-229`는 spec JSON의 `VTC_` 케이스를 step2b 증거에 가산하는 **실동작 코드**이며,
> 이것이 골든의 `prebundled/opus` step2b = **144**를 만든다(§3.3). `if` 블록 전체를
> 지우면 P1 byte-identical과 REQ-007이 함께 깨진다. **삭제 대상은 `:222-223`과
> `:262`뿐이고, `:221` 및 `:224-229`는 유지·보호한다.**
| `stage_stats.py:212` | `artifacts/vtc-red/*` + `artifacts/vtc*/*` — 후자가 전자를 포함해 **중복집계** | **데이터 의존** — 아래 참조 |
| `token_stats.py:316` | `rt/(rt+gen_total)` div/0 | 크래시 |
| `token_stats.py:388` | 빈 `rows_c`에서 `min()` ValueError | 크래시 |

**`:212` 중복집계의 정확한 사실관계** (리뷰어 2명이 상반된 주장을 해 직접 재확인):

| 데이터셋 | `vtc-red/` 존재 | 이중집계 |
|---|---|---|
| rv3 (`results/runs/`) | **없음** (0건) | 발생 안 함 → **골든 `stage-stats.md` 수치는 안전** |
| 세션1 (`results/prior-e44fa24/runs/`) | **있음** — `batched-n8-r3`에 8건 | `vtc-red/*=8` + `vtc*/*=8` → **8건이 실제로 중복 계상됨** |

즉 이 버그는 "잠복"이 아니라 **저장소 안의 세션1 데이터에서 이미 살아 있다.** 다만
`stage_stats`는 현재 rv3 셀에만 물려 있어 그 경로를 타지 않는다. **P1에서 데이터 루트를
파라미터화하는 순간 `stage-stats --profile session1`이 가능해지고, 그때 즉시 발현한다.**
이것이 §6에서 P6(수정)의 위치와 검증 방법에 영향을 준다.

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

3층 합성은 **파일 이어붙이기**로 족하다 (리뷰 C9 반영 — YAGNI):
`cat report.md report.commentary.md > report.full.md`. 전용 도구를 만들지 않는다.
1층 산출물이 그 자체로 완결된 리포트이고, 2층은 덧붙는 해설이기 때문이다.

근거: 해설에는 두 종류가 섞여 있다. **수치 주장**("step3+step4가 83%")은 계산으로
유도 가능하지만, **인과 해석**("고정 스폰 오버헤드가 단계 수×EP 수만큼 곱해진 결과")은
사람이 트랜스크립트를 읽고 내린 판단이라 어떤 문자열 템플릿으로도 재생성되지 않는다.
LLM 서술기는 표를 읽고 두 종류를 모두 쓸 수 있으면서, 결정적 도구를 오염시키지 않는다.

**환각 가드 (필수).** 서술기가 숫자를 지어내면 §1-5의 병("박제된 거짓 숫자")이 형태만
바꿔 재발한다. 따라서 서술기 산출물은 **인용한 모든 수치가 `stats.json`에 실재하는지
기계적으로 검증**하고, 미검증 수치가 있으면 실패로 처리한다.

검증 알고리즘 (소박한 문자열 대조로는 오탐이 난다 — `$5.43`이 JSON엔 `5.4321`로 있고,
산문엔 날짜·`n=8` 같은 비통계 수치도 섞이므로):

1. **허용 집합 구성** — `stats.json`의 모든 리프 수치를 모아, 각 값마다 리포트가 쓰는
   표현형들을 함께 등록한다: 원값, 반올림 표현(`$5.43`, `54%`, `12.3K`, `1.2M`),
   그리고 정수 카운트.
2. **산문에서 수치 토큰 추출** — 정규식으로 `$X.XX` / `N%` / `N.NK` / `N.NM` / `α=X.XX`
   / `r=X.XX` / 맨숫자를 뽑는다.
3. **대조** — 각 토큰이 허용 집합에 있는지 확인. 부동소수 비교는 **표시 정밀도 기준**
   (리포트가 `.2f`로 찍으면 소수 2자리까지 일치하면 통과).
4. **화이트리스트** — 통계값이 아닌 수치는 면제: 문서 내 날짜, `stats.json`의 메타 필드
   (`schema_version`, `n`, `reps`), 그리고 서술기 프롬프트가 제공한 상수.
5. **판정** — 허용 집합에도 화이트리스트에도 없는 토큰이 하나라도 있으면 **실패**
   (종료코드 비0) + 어느 토큰이 어디서 나왔는지 보고.

가드는 **보수적으로 실패**하는 쪽이다: 오탐(멀쩡한 산문을 반려)은 프롬프트를 고치면
되지만, 미탐(거짓 숫자 통과)은 이 설계의 존재 이유를 무너뜨린다.

### 3.2 2단 게이트 — 리팩토링과 의도된 변경을 분리

`§4` 게이트는 byte-identity가 가장 강한 증거인데, 산문을 손대는 순간 그 증거를 잃는다.
그래서 순서를 나눈다.

| 단계 | 무엇을 하나 | 게이트 |
|---|---|---|
| **P1 리팩토링** | 패키지화·경로 파라미터화·자동탐지. 산문은 **손대지 않음** | 양 도구 **byte-identical** (diff 완전히 빔) |
| **P3 산문 제거** | 정적 산문 삭제 + JSON 산출 | **표·수치 동일** (산문 diff는 명시적 리뷰) |

한 번에 하면 diff 수백 줄 안에 회귀(`$12.34 → $11.02`)가 섞여도 "산문 바꿔서 그렇겠지"로
넘어가 정답지가 오염된다. P1에서 diff가 한 글자라도 뜨면 그건 100% 회귀이므로 즉시 잡힌다.

### 3.3 하이브리드 설정 — 프로파일이 정본, 자동탐지는 폴백

> 이 절은 3벤더 리뷰 C1 지적을 반영해 개정됐다. 초안은 "자동탐지가 정본"이었으나
> **실현 불가능**함이 실측으로 확인됐다. 근거:
>
> `stage_stats.CELLS`의 10개 셀 중 `flat_sonnet`·`flat_template_sonnet`·
> `prebundled_sonnet`·`graph_rag_sonnet`·`ctx_clear_sonnet` **5개는 원장에도 `runs/`에도
> 존재하지 않는다.** 그런데 골든 `results/stage-stats.md`는 그 열들을 **빈 값으로
> 렌더한다**. 자동탐지는 "없는 것"을 볼 수 없으므로 이 열들을 통째로 떨어뜨리고,
> P1의 byte-identical 게이트는 즉시 깨진다.
>
> 이 사실이 오히려 프로파일의 존재 이유다: **CELLS 매트릭스는 데이터에서 읽는 사실이
> 아니라 실험 설계의 선언이다.** "flat/sonnet 열이 비어 있다"는 것 자체가 정보다 —
> *측정하려 했으나 미측정*(HANDOFF §2의 "미측정 셀 WARNING은 rv3 실측 현실과 일치").
> 데이터에 없는 것의 부재를 데이터로부터 유도할 수는 없다.

| 정보 | 출처 | 이유 |
|---|---|---|
| **측정 매트릭스** — 어떤 셀을 측정하려 했는가, 라벨·열 순서 | **프로파일 (정본)** | 설계 선언 — 미측정 셀의 부재는 데이터에서 유도 불가 (위 근거) |
| arm의 토폴로지 의미 (pack-based인가, 서브에이전트를 쓰는가) | **프로파일 (정본)** | 이름에서 유도 불가 — 실험 설계자만 아는 사실 |
| 어떤 variant·rep·role·model이 **실제로** 존재하는가 | **원장/`runs/`에서 자동탐지** | 기계적 사실. 프로파일 셀과 대조해 미측정 셀을 WARNING으로 보고 |

**정본/폴백 규약** (P1 게이트가 실현 가능하려면 필수):

1. `--profile`이 주어지면 **프로파일이 셀 집합·라벨·열 순서·rep 대역을 고정**한다.
   자동탐지는 "그 셀이 실제로 존재하는가"를 채우는 데만 쓰이고, **셀 목록을 늘리거나
   줄이지 않는다.** 골든 재현 경로가 이것이다.
2. `--profile`이 없으면 순수 자동탐지로 셀을 구성한다 — 편의 기능이며 **골든 게이트
   대상이 아니다**(열 순서가 데이터에 의존하므로 애초에 고정 불가).
3. 프로파일에 선언됐으나 데이터에 없는 셀 → 빈 열 + WARNING (현 동작 보존).
   데이터에 있으나 프로파일에 없는 셀 → 집계에서 제외하되 **그 사실을 stderr에 보고**
   (조용한 생략 금지, §5).

`rv3.toml`은 현 `CELLS` 상수를, `session1.toml`은 `token_stats`에 박힌 run_id 목록을
그대로 옮겨 담는다 — **P1은 하드코딩을 삭제하는 게 아니라 코드에서 프로파일로 이사시키는
것**이고, 그래서 byte-identical이 유지된다.

현재 `is_template_like(arm)`이나 "prebundled는 프리번들 수행이므로 마커 부재가 정상"
같은 지식이 코드에 박혀 있다. 이것이 프로파일로 나간다. 프로파일이 없으면 자동탐지만으로
보수적으로 동작한다(의미론이 필요한 판정은 보류하고 그 사실을 출력에 명시).

프로파일 스키마 (TOML). `rv3.toml` — `stage_stats.CELLS` 상수의 이사처:

```toml
schema_version = 1
name = "rv3"
default_reps = [41, 42, 43]
run_id_template = "{arm}-n{n}-r{rep}"     # 현 코드의 f"{arm}-n8-r{rep}"
n = 8

# cells 배열의 순서 = 리포트 열 순서 (골든 고정). 5개 sonnet 셀은 데이터에
# 존재하지 않지만 '측정 의도'로 선언되며, 빈 열 + WARNING으로 렌더된다.
[[cells]]
label = "flat/opus"
arm = "flat"
topology = "direct"          # pack_based | template | direct | subagent | script_driven
model = "opus"

[[cells]]
label = "flat/sonnet"
arm = "flat_sonnet"
topology = "direct"
model = "sonnet"
template_like = false
pack_based = false
# ... prebundled/graph_rag/ctx_clear × opus/sonnet 동일 패턴

# token-stats 뷰 A를 rv3에서 구동하려면 이것이 필요하다 (아래 근거 참조)
[view_groups.A]
groups = [
  { label = "flat × opus",        run_ids = ["flat-n8-r41"],          model = "opus",
    attribution = "heuristic", markers = "flat" },
  { label = "flat+template × opus", run_ids = ["flat_template-n8-r41"], model = "opus",
    attribution = "heuristic", markers = "template" },
]
```

**`view_groups.A`가 rv3에 반드시 필요한 이유** (리뷰 I3 지적, 실측 확인):

`token_stats.view_stage()`의 서브에이전트 분기는 원장의 `role=subagent` + `unit ∈
STAGE_ORDER`(`legacy-exp-stepN`)에 의존한다. rv3 원장 실측:

- `role=subagent` 행: **20건, 전부 `ctx_clear`**
- 그 `unit` 이름: `seg00_global`, `seg01_SampleController_getNotice`, …
- `STAGE_ORDER`와 매칭되는 unit: **0건**

즉 rv3의 어떤 arm도 서브에이전트 분기를 타지 못한다. 뷰 A가 rv3에서 무언가를 렌더하려면
**오직 `_flat_stage_section`의 마커-휴리스틱 경로**뿐인데, 그 함수는 현재 세션1 rep 대역
(`flat-n8-r1..r3`)을 인자로 박아 호출된다 — rv3는 `flat-n8-r41`이다. 그래서 프로파일이
run_id를 공급하지 않으면 **뷰 A는 rv3에서 헤더만 남고 빈다.**

`markers` 필드는 어느 마커 세트를 쓸지 고른다 (`FLAT_MARKERS` vs `TPL_MARKERS` —
현재 코드가 호출부에서 고르는 것의 이관처). `attribution`은 §4.2의 동명 필드로 전달돼
서술기가 "실측"과 "추정"을 뒤섞지 않게 한다.

`session1.toml` — `token_stats` 본문에 박힌 run_id 목록의 이사처:

```toml
schema_version = 1
name = "session1"
n = 8

# 뷰 A의 서브에이전트 암 (원장 실측 집계)
[[cells]]
label = "batched (스테이지당 1스폰)"
arm = "batched"
topology = "subagent"
model = "sonnet"

# 뷰별 명시적 run 선택 — 현재 코드가 함수 본문에 박아둔 목록
[view_groups.B]
groups = [
  { label = "flat × opus (직접 저작)",  run_ids = ["flat-n8-r1", "flat-n8-r2", "flat-n8-r3"], model = "opus" },
  { label = "batched × sonnet(서브에이전트)", run_ids = ["batched-n8-r1", "batched-n8-r2", "batched-n8-r3"], model = "sonnet" },
]

[view_groups.C]
run_ids = ["per_endpoint-n8-r1", "per_endpoint-n8-r2", "per_endpoint-n8-r3"]

[view_groups.D]
stub_manifest_runs = ["batched-n8-r3", "flat-n8-r1"]   # 현 코드의 스텁 EP 탐지 소스
```

**보수 모드 (프로파일 없음)에서 보류되는 판정** — 그리고 그 사실이 출력에 명시된다:

| 보류되는 것 | 이유 | 보수적 동작 |
|---|---|---|
| pack_based 예외 처리 | 어느 arm이 프리번들인지 모름 | "△ 프리번들 수행(정상)" 대신 표준 판정 적용 + 주석 |
| 미측정 셀 WARNING | 무엇을 측정하려 했는지 모름 | 존재하는 셀만 렌더 (WARNING 없음) |
| 열 순서·표시 라벨 | 선언이 없음 | arm 이름 알파벳순 |
| 뷰 C/D의 run 선택 | 어느 arm이 EP 귀속 가능한지 모름 | 원장 role=subagent + meta의 E# 존재로 추론, 실패 시 뷰 생략 + 사유 |

#### topology와 두 개의 독립 술어 (P1 게이트의 급소)

> 리뷰 I1 지적을 실측 확인해 개정. 초안은 두 술어를 하나로 뭉개 서술했고, 그대로
> 구현하면 **P1 byte-identical이 깨진다.**

현재 코드에는 **서로 다른 두 술어**가 있고, 적용 범위가 다르다:

```python
# stage_stats.py:41 — 넓은 집합 (8/10 셀)
def is_template_like(arm):
    return "template" in arm or arm.startswith(("prebundled", "graph_rag", "ctx_clear"))

# stage_stats.py:235 — 좁은 집합 (6/10 셀). flat_template* 를 제외한다
pack_based = is_template_like(arm) and not ("template" in arm)
```

실측한 참값 (10개 셀 전수):

| arm | `is_template_like` (넓음) | `pack_based` (좁음) |
|---|---|---|
| `flat`, `flat_sonnet` | False | False |
| `flat_template`, `flat_template_sonnet` | **True** | **False** ← 두 술어가 갈리는 지점 |
| `prebundled*`, `graph_rag*`, `ctx_clear*` | True | True |

두 술어가 켜는 것이 다르다:

| 술어 | 켜는 동작 | 코드 위치 |
|---|---|---|
| `template_like` (넓음) | **VTC-in-spec 카운팅** — spec JSON의 `VTC_` 케이스를 step2b 증거에 가산 | `:221` `if is_template_like(arm):` |
| `pack_based` (좁음) | **마커 부재 + 증거 존재 = 정상** 판정("△ 프리번들 수행") | `:235`, `:238` |

**왜 급소인가**: 골든 `results/stage-stats.md`의 `prebundled/opus` 대사 표는
`step2b` 증거 = **144**를 렌더하는데, 이 값은 VTC-in-spec 보너스를 **포함한** 값이다
(`prebundled`는 `is_template_like`=True이므로). 구현자가 위 표 없이 "template → VTC 카운팅"
이라고만 읽으면 `prebundled`에 보너스를 적용하지 않아 144가 무너진다.

따라서 프로파일은 **두 불리언을 독립 필드로** 갖는다 — enum 하나에서 파생시키지 않는다:

```toml
[[cells]]
label = "prebundled/opus"
arm = "prebundled"
model = "opus"
topology = "pack_based"   # 표시·문서용
template_like = true      # VTC-in-spec 카운팅 (넓은 술어)
pack_based    = true      # 마커부재=정상 판정 (좁은 술어)

[[cells]]
label = "flat+template/opus"
arm = "flat_template"
model = "opus"
topology = "template"
template_like = true      # ← True
pack_based    = false     # ← False. 두 술어가 갈린다
```

나머지 topology 값의 의미:

| topology | 효과 | 현재 코드 대응 |
|---|---|---|
| `direct` | 표준 판정 (마커만 = 생략 의심) | 기본 |
| `subagent` | 스테이지가 별도 유닛으로 분리 — 원장 실측 그대로 집계 | 뷰 A의 `batched/per_endpoint/tiering` 분기 |
| `script_driven` | 오케스트레이터 없는 스테이지별 독립 호출 | 뷰 A의 `script_driven` 분기 |

### 3.4 `ART_PATTERNS`는 공유하지 않는다

두 도구의 분류 규칙은 **실제로 다르다** — `stage_stats`의 catch-all은 `환경/기타 파일`,
`token_stats`는 `환경(docker 등)`·`계측(diagnostics)`·`기타`로 분기한다. 억지로 통합하면
조용한 수치 변경이 발생한다. `Classifier(rules)`로 **기계만 공유**하고 규칙표는 각자 둔다.

## 4. 목표 구조

```
tokenstats/
  core/      pricing.py      PRICING, msg_cost(usage, model), resolve_model()
             transcript.py   message.id 병합 시퀀스 로딩
                             ※ 소비처가 3종이고 요구가 다르다 — 시그니처로 흡수:
                               load_sequence(path, include_tool_results: bool)
                               (1) stage_stats.load_entries: assistant+tool_result 순서대로
                               (2) token_stats._segment_session: assistant만
                               (3) token_stats.view_artifacts: assistant만, main+subagent 파일별
             ledger.py       원장 로드·필터
             endpoints.py    endpoints.json + harness/endpoints.py **전체** 이관
                             (_methods뿐 아니라 scan/select_n8/_attr까지 — vendored
                              kn_estimator가 `import endpoints`로 이 모듈을 통째 기대하므로
                              API를 쪼개면 §4.3 어댑터가 깨진다)
             elasticity.py   log-log 회귀 → (alpha, r, n)
             stats.py        med()
             dataset.py      Dataset(runs, endpoints, sut, ledger=None) + 프로파일 병합
                             ※ ledger는 **optional** — stage_stats는 원장을 읽지 않는다
                               (실측: `run_ledger` 참조 0건). 셀 존재 여부를 `runs/`
                               디렉터리 존재로 판정한다. 원장은 token_stats 전용.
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
  fixtures/  vtc_double_count/          ← vtc-red + vtc-* 동시 보유 합성 run (P6 검증용)
             no_kn_estimator/           ← E2E-5용
  unit/      마커 파싱 · 분류(Classifier) · 탄성 회귀 · 프로파일 병합 · 빈입력 가드
             · vtc glob 중복집계 방지 · 환각 가드 매칭(허용집합/화이트리스트/반올림)
pyproject.toml   requires-python = ">=3.12"   (HANDOFF §5 작업 규약)
                 콘솔 스크립트: stage-stats / token-stats / tokenstats-narrate
```

`harness/`의 거취: `harness/endpoints.py`는 `tokenstats/core/endpoints.py`로 **이관**되고
원본 디렉터리는 **삭제**한다. 두 도구 외에 이 저장소에서 `harness/`를 쓰는 코드는 없다
(vendored `kn_estimator/scan.py`가 유일한 추가 소비자이며 §4.3 어댑터가 대체한다).
E2E-5가 `harness/` 삭제 상태를 검증하므로 잔존 의존이 있으면 그 테스트가 잡는다.

### 4.1 CLI 계약

```
stage-stats  --runs DIR --endpoints FILE --sut DIR --out FILE [--json FILE]
             [--reps 41 42 43] [--profile NAME|FILE]
             # --ledger 없음: stage_stats는 원장을 읽지 않는다 (실측 확인, §4 dataset.py)

token-stats  --ledger FILE --runs DIR --endpoints FILE --sut DIR --out FILE
             [--json FILE] [--reps 1 2 3] [--profile NAME|FILE]

tokenstats-narrate --json FILE --out FILE
             [--runner claude|agy|cursor-agent|gemini] [--no-verify]
```

`--sut`가 필요한 이유의 실물 근거: `legacy-sut/`는 gitignore라 저장소에 없다(핀 전용 클론).
경로가 박혀 있으면 워크트리·CI·타 머신에서 도구가 즉시 깨진다 — 이 설계 작업용 워크트리에서
실제로 발생해 심링크로 우회해야 했다.

`token-stats --reps` (리뷰 G-I5 반영): 현재 코드는 세션1의 `r1/r2/r3`를 run_id 문자열에
박아두었다. 프로파일이 기본 rep 대역을 주고 `--reps`가 그것을 덮어쓴다 — `stage-stats`와
동일한 규약이다. 미지정 시 프로파일의 `default_reps`.

**러너 실행 방식** (리뷰 G-I4 반영). 모두 **비대화형 서브프로세스 1회 실행**이며,
프롬프트는 stdin, 산출물은 stdout으로 받는다. 인증은 각 CLI의 기존 로그인 세션을 쓰고
**이 도구는 API 키를 읽지도 저장하지도 않는다.**

| 러너 | 호출 | 전제 |
|---|---|---|
| `claude` (기본) | `claude -p <프롬프트>` | 이 머신에 설치·인증됨 (2.1.211 확인) |
| `agy` | `agy` 헤드리스 (`~/.claude/bin/doc-review-external.sh` 규약 참조) | CLI 설치 |
| `cursor-agent` | `cursor-agent` 헤드리스, 모델 `auto` | CLI 설치 |
| `gemini` | `gemini` 헤드리스 | CLI 설치 |

러너 부재/실패(비0 종료·타임아웃·빈 출력) → **서술 단계만 실패**(exit 비0 + 사유).
1층 도구 산출물은 이미 디스크에 있으므로 영향받지 않는다 — 3층 분리의 실질적 이득이다.

### 4.2 `stats.json` 계약 (도구 ↔ 서술기)

표에 렌더된 **모든** 수치를 기계가 읽을 수 있게 담는다 — 서술기는 md를 재파싱하지 않고
이 JSON만 읽으며, §3.1 환각 가드의 허용 집합도 여기서 나온다. 스키마는
`docs/stats-json-contract.md`에 문서화하고 변경 시 `schema_version`을 올린다.

```jsonc
{
  "schema_version": 1,
  "tool": "token-stats",
  "dataset": { "name": "session1", "ledger": "...", "runs": "...", "profile": "session1" },
  "selection": { "arms": ["batched", "flat", ...], "reps": [1, 2, 3], "n": 8 },
  "views": {
    "A": {
      "rendered": true,
      "groups": [{
        "label": "batched (스테이지당 1스폰)",
        "arm": "batched", "topology": "subagent", "attribution": "measured",
        "stages": [{ "stage": "legacy-exp-step3", "role": "분석+SQL+스텁",
                     "cost_usd": 5.4321, "share": 0.41,
                     "output_tokens": 12345, "cache_read_tokens": 1200000,
                     "cache_write_tokens": 34000 }],
        "total_usd": 13.2
      }]
    },
    "B": { "rendered": true, "groups": [...] },
    "C": { "rendered": false, "skipped_reason": "kn_estimator 미설치 — 슬라이스 계산 불가" },
    "D": { "rendered": false, "skipped_reason": "원장에 per_endpoint arm 없음 — EP 귀속 불가" }
  },
  "warnings": ["..."],
  "limits": ["..."]
}
```

두 가지 설계 의도:

- **`rendered: false` + `skipped_reason`** — 생략을 데이터에 명시적으로 남긴다. §5의
  "조용한 생략 금지"가 JSON 층에서도 강제된다.
- **`attribution: "measured" | "heuristic"`** — 뷰 A는 서브에이전트 암이면 원장 실측,
  flat 계열이면 마커 휴리스틱 귀속이다. 이 구분이 지금은 md 산문의 주석으로만 있는데,
  서술기가 "실측"과 "추정"을 뒤섞어 말하지 않으려면 기계가 읽을 수 있어야 한다.

### 4.3 kn_estimator 인터페이스 계약

뷰 C의 `scan.build_slices(root, eps) -> [{endpoint, w_tokens, external_call, ...}]`
한 함수에만 의존한다. optional import로 감싸고 이 계약을 `docs/`에 명시한다. 이웃 세션
(`../kn-estimator`)에서 독립화가 병행 중이므로 vendored 사본 기준으로 작업한다.

**숨은 경로 결합 (리뷰 C6 지적, 실측 확인).** vendored `tools/kn_estimator/scan.py:15-16`은

```python
sys.path.insert(0, str(HERE.parent.parent / "harness"))
import endpoints as _ep
```

즉 **저장소 레이아웃(`../../harness/`)을 가정한다.** 설계는 `harness/endpoints.py`를
`tokenstats/core/endpoints.py`로 이관하므로, 아무 조치 없이 vendor로 옮기면 뷰 C가
"kn_estimator 없음 → 생략"이 아니라 **`ImportError`로 크래시**한다. E2E-5가 잡지 못하는
경로다(그 테스트는 "패키지 부재"만 본다).

조치: **얇은 어댑터로 감싸 vendor에서 harness 의존을 제거한다.**

```python
# tokenstats/views/c_endpoint.py
def load_build_slices():
    """kn_estimator.scan.build_slices를 가져오되, 그 모듈의 harness 의존을
    core.endpoints로 미리 충족시킨다.

    반환: (build_slices | None, reason | None) — 성공/실패 모두 동일한 2-튜플.
    """
    try:
        import sys
        from tokenstats.core import endpoints as _core_ep
        sys.modules.setdefault("endpoints", _core_ep)   # vendored scan의 import 충족
        from tokenstats.vendor.kn_estimator import scan
        return scan.build_slices, None
    except Exception as e:
        return None, f"kn_estimator 사용 불가: {e}"
```

반환 타입은 성공·실패 경로가 **같은 arity**여야 한다 (리뷰 I2 지적 — 초안은 성공 시
콜러블, 실패 시 2-튜플이라 호출부가 언패킹할 수 없었다). 호출부:
`fn, reason = load_build_slices(); if fn is None: skip_view("C", reason)`.

전제: `core.endpoints`가 `harness.endpoints`의 API(`_methods`, `scan`, `select_n8`)를
그대로 제공한다. P1에서 이관 시 **API를 바꾸지 않는다**(바꾸면 vendored scan이 조용히
깨진다). 이 전제는 E2E-5로 검증한다.

### 4.4 뷰 C ↔ 뷰 D 결합 해체 (필수)

리뷰어 2명이 독립적으로 지적했고 코드로 확인된 사실: **뷰 D는 뷰 C의 반환값을 그대로
먹는다.**

```python
# token_stats.py:468-470
c_out, pairs, ext_flag, per_ep = view_per_endpoint(rows)
parts += view_external(pairs, ext_flag, per_ep)

# token_stats.py:328 — import가 함수 본문 안에 있다
def view_per_endpoint(rows):
    import scan          # ← kn_estimator 부재 시 여기서 ImportError
```

귀결: 현 구조에서 kn_estimator가 없으면 **뷰 C만이 아니라 `main()` 전체가 크래시**한다.
그러므로 §4의 `views/c_endpoint.py` / `views/d_external.py` 분리는 다음 해체를 **포함해야**
E2E-5가 성립한다:

| 데이터 | kn_estimator 의존 | 조치 |
|---|---|---|
| `per_ep` (EP별 비용/output) | **없음** — 서브에이전트 meta의 `E#`에서만 나옴 | `core`(또는 `views/_ep_attribution.py`)로 독립. 뷰 C·D가 공유 |
| `pairs` (w vs cost 쌍) | 있음 (`w_tokens`) | 뷰 C 전용 |
| `ext_flag` (external_call) | **있음 — 대체 출처 없음** | 뷰 D에서 **그 항목만 생략 + 사유 명시** |

`ext_flag`를 빈 dict로 두면 뷰 D가 "정적 스캔 external_call 플래그: **0건/8**"을 찍는다 —
데이터가 없어서인데 "외부연동이 없다"로 읽히는 **조용한 왜곡**이다. §5의 "조용한 생략
금지"가 정확히 금지하는 것이므로, 반드시 생략+사유로 처리한다.

## 5. E2E / 수용 테스트 (완료 정의)

이 프로젝트의 최고 실현가능 E2E는 **CLI를 실제로 실행해 산출물을 검사하는 out-of-process
블랙박스 테스트**다 (서버·컨테이너 없음 → 이것이 진짜 end-to-end).

모든 E2E는 **`python3.12`**로 실행한다 (HANDOFF §5 작업 규약).

| ID | 시나리오 | 판정 |
|---|---|---|
| E2E-1 | `stage-stats --profile rv3 --reps 41 42 43` | 골든 `stage-stats.rv3.md`와 **byte-identical** (P1) / **수치 동일** (P3 이후). exit 0 |
| E2E-2 | `token-stats --profile session1` (세션1 데이터) | 골든 `token-stats.session1.md`와 **byte-identical** (P1) / **수치 동일** (P3 이후). exit 0 |
| E2E-3 | `token-stats --profile rv3` (rv3 데이터) | **exit 0**. 뷰 A는 rv3.toml의 `view_groups`로 렌더(아래 근거), **뷰 C·D는 생략 + 사유 명시**. `ZeroDivisionError`/`ValueError` 없음 |
| E2E-3b | `token-stats --profile session1`을 **rv3 데이터**에 강제 | **exit 2** + 진단("원장 arm=[ctx_clear, flat, …] ∩ 프로파일 기대 arm=[batched, …] = 0건"). 리포트 미생성 |
| E2E-4 | 두 CLI를 저장소 밖 임의 경로(`--runs`/`--sut`/`--endpoints`)로 실행 | 저장소 루트 가정 없이 동작. exit 0 |
| E2E-5 | kn_estimator 부재 **및 `harness/` 디렉터리 삭제** 상태에서 `token-stats` 실행 | exit 0. **뷰 C 전체 생략 + 사유**, **뷰 D의 `external_call` 항목만 생략 + 사유**(스텁-유무 비교는 `per_ep` 기반이므로 정상 렌더). `ImportError` 크래시 없음 (§4.3·§4.4 검증) |
| E2E-6 | `tokenstats-narrate`가 `stats.json`에서 해설을 생성하고 가드를 통과 | exit 0으로 해설 md 생성. 인용 수치가 전부 허용 집합 ∪ 화이트리스트에 속함 (양성 경로) |
| E2E-7 | 조작한 산문(존재하지 않는 수치 삽입)에 환각 가드 적용 | **반드시 실패**(exit 비0 + 위반 토큰 보고). 가드가 실제로 문다는 음성 통제(negative control) |

**P0의 호출 형태** (리뷰 C1 지적): P0 시점에는 `--profile`도 콘솔 스크립트도 아직 없다
(그것들은 P1의 산출물이다). 따라서 P0의 골든 하네스는 **현행 진입점**을 그대로 부른다:

```bash
python3.12 tools/stage_stats.py 41 42 43      # → results/stage-stats.md
python3.12 tools/token_stats.py               # → results/token-stats.md (세션1 루트에서)
```

P1에서 CLI가 생기면 하네스의 호출부만 `stage-stats --profile rv3 --reps 41 42 43` 형태로
바꾼다 — **골든 파일과 비교 로직은 그대로**다. 즉 E2E-1/E2E-2는 P0(현행 진입점)와
P1 이후(CLI) 두 형태를 갖고, 골든은 하나다.

**"수치 동일"의 정의** (리뷰 G3 지적을 반영해 정밀화):

> 초안은 "리포트에서 수치 토큰을 추출해 골든과 비교"였는데, **그대로는 P3에서 반드시
> 실패한다.** P3이 제거하는 정적 산문 안에 숫자가 들어 있기 때문이다("batched는
> step3+step4가 **83%**"). 산문이 사라지면 그 숫자도 사라지므로, P0 골든의 전체 수치
> 순서열과는 절대 일치할 수 없다. 그런데 그건 **회귀가 아니라 의도한 변경**이다.

따라서 비교 대상을 **표(table) 행으로 한정**한다:

1. 리포트에서 `|`로 시작하는 줄(마크다운 표 행)과 코드펜스 안의 `α(실측) = …` 줄만
   추출한다 — 즉 **도구가 계산한 값이 사는 곳**.
2. 그 안에서 수치 토큰(`$X.XX`, `N%`, `N.NK`, `N.NM`, `α=X.XX`, `r=X.XX`, 정수)을
   순서대로 뽑아 목록을 만든다.
3. 골든의 같은 방식 추출 결과와 **완전히 일치**해야 한다.

산문 줄의 숫자는 비교 대상이 아니다. 이 정의는 게이트의 의도("리팩토링이 계산 결과를
바꾸지 않았다")를 정확히 포착하면서, 의도된 산문 제거를 회귀로 오인하지 않는다.

**골든 파일 운용**: P0 골든(`tests/golden/*.md`)은 **P3에서도 교체하지 않는다.** 산문이
빠진 P3 출력과 산문이 있는 P0 골든을 위 표-한정 추출로 비교하면 동일해야 하며, 이것이
"수치는 그대로, 산문만 빠졌다"의 가장 강한 증명이다. (골든을 P3에서 갈아끼우면 그
증명력이 사라진다.)

**종료코드 규약** (E2E-3의 판정 기준):

| 상황 | 종료코드 | 출력 |
|---|---|---|
| 요청한 뷰가 전부 산출됨 | 0 | 리포트 |
| 일부 뷰가 데이터 부족으로 생략 (예: rv3엔 `per_endpoint` arm이 없어 뷰 C/D 불가) | 0 | 리포트 + 생략된 뷰와 **그 사유**를 리포트 본문·stderr 양쪽에 명시 |
| 선택된 run이 0건 — 산출할 것이 없음 | 2 | 리포트 미생성. 무엇을 찾았고 무엇을 기대했는지 진단 — **run_id 수준**으로 보고 (아래) |
| 입력 경로 부재·손상 | 2 | 어느 경로가 왜 실패했는지 |

**진단은 arm이 아니라 run_id 수준으로 낸다** (리뷰 G5 지적, 실측 확인). rv3와 세션1의
arm 집합은 **겹친다** — 교집합이 `{flat, flat_template}`로 2건이다. 0인 것은 run_id
수준이다: 세션1 프로파일이 고르는 `flat-n8-r1..r3`은 rv3(`flat-n8-r41..43`)에 하나도
없다. 따라서 "arm 교집합 0"은 **거짓 진단**이고, 다음처럼 보고해야 한다:

```
선택된 run 0건 — 리포트를 생성하지 않습니다.
  프로파일 'session1'이 기대한 run_id: batched-n8-r1, …, flat-n8-r1, …  (총 N건)
  runs/에 실재하는 run_id 표본:        flat-n8-r41, flat_template-n8-r41, …  (총 M건)
  교집합: 0건
  힌트: arm은 {flat, flat_template}가 겹치나 rep 대역이 다릅니다 (기대 r1~r3 vs 실재 r41~r43).
        --profile rv3 또는 --reps 41 42 43을 의도하셨습니까?
```

핵심: **조용한 생략 금지.** 데이터가 없어 뷰를 건너뛰었으면 반드시 말한다 — 이 도구의
존재 이유 자체가 "조용한 생략 탐지"이므로 도구가 그 죄를 지어서는 안 된다.

## 6. 단계 계획

> **선행 단계**: 이 설계 승인 후 **요구사항명세**(REQ-ID + Given-When-Then + 추적
> 매트릭스)를 먼저 작성하고, 그 다음 writing-plans로 아래를 task 계획으로 전개한다
> (전역 `dev-workflow.md`의 "요구사항명세" 규칙 — brainstorming의 지시를 오버라이드한다).
> 이 §6은 단계 골격이지 실행 계획이 아니다.

| 단계 | 내용 | 종료 게이트 |
|---|---|---|
| P0 | 골든 회귀 하네스 신설 (커밋본 → `tests/golden/`) + HANDOFF §4 게이트 문구 동기화 (§8) | E2E-1, E2E-2 byte-identical로 green |
| P1 | 패키지화 + 경로 파라미터화 + **하드코딩→프로파일 이사**(두 술어 분리 §3.3) + 죽은코드 삭제 + kn_estimator 어댑터(§4.3) + 뷰 C↔D 해체(§4.4) | E2E-1·E2E-2 **여전히 byte-identical**, E2E-4·E2E-5 green |
| P2 | 빈 셀/빈 선택 가드 + 종료코드 규약 + rv3.toml `view_groups` | E2E-3, E2E-3b green **+ E2E-1·E2E-2 유지** |
| P3 | `stats.json` 산출 + 정적 산문 제거 | E2E-1/2가 **수치 동일**로 전환, 산문 diff 리뷰 **+ 이전 게이트 유지** |
| P4 | `tokenstats-narrate` (러너 교체가능 + 환각 가드) | E2E-6, E2E-7 green **+ 이전 게이트 유지** |
| P5 | 문서 — README, JSON 계약, kn_estimator 계약, 세션1 해설 리포트 이관 | 문서동기화 게이트 **+ 이전 게이트 유지** |
| P6 | **`stage_stats.py:212` vtc-red 중복집계 수정** (§1.1) | 별도 커밋 + 아래 검증 |

**모든 단계에서**: 그 단계까지 확보한 골든 동등성이 유지돼야 한다 (리뷰 반영). 각 단계
종료 시 골든 스위트 **전체**를 돌린다 — 새 게이트만 보고 이전 것을 놓치지 않는다.

순서 원칙:

- **P0가 P1보다 먼저** — 안전그물을 먼저 친다.
- **P6는 별도 커밋** — §3.2의 "리팩토링과 의도된 변경을 분리" 원칙을 버그 수정에도 적용.

**P6의 검증 문제 (리뷰 지적 반영)**: 이 버그는 rv3 골든으로는 **원리적으로 검증
불가능**하다(rv3에 `vtc-red/`가 0건이므로 수정 전후 출력이 같다). 반면 세션1 데이터엔
`batched-n8-r3`에 8건이 실재해 이미 이중집계 중이다. 따라서:

1. **합성 fixture 유닛 테스트** — `snapshot/artifacts/vtc-red/`와 `vtc-*/`를 함께 가진
   최소 run 디렉터리를 `tests/fixtures/`에 만들고, 수정 전 이중집계 → 수정 후 정상집계를
   단언한다. 골든이 못 잡는 구멍을 여기서 막는다.
2. **P1 종료 스모크** — `stage-stats --profile session1`이 크래시하지 않는지 확인(수치
   정합성은 P6 이후에 논한다). P1이 세션1 경로를 열어주므로 이 스모크가 필요하다.
3. 골든에 세션1×stage_stats 조합은 **추가하지 않는다** — 그 조합의 "정답"이 P6 전에는
   버그 있는 값이라 골든으로 고착시키면 안 된다.

## 7. 범위 밖 (YAGNI)

- kn_estimator 자체의 독립화 — 이웃 세션 담당. vendored 사본 기준으로 작업.
- 원 실험 저장소 수정 — 읽기 전용 참조.
- 새 통계 뷰 추가 — 분리·개선이지 기능 확장이 아니다.
- 세션1 해설의 **내용** 재작성 — P5에서 리포트 문서로 이관만 하고 문장은 보존.

## 8. HANDOFF §4와의 관계 — 의도적 강화

리뷰 C7이 교차 문서 불일치를 지적했다. 사실관계:

| 문서 | stage_stats 게이트 |
|---|---|
| `HANDOFF.md` §4 | "수치 동일 — 포맷 개선은 허용하되 diff로 명시" |
| 본 설계 P0/P1 | **byte-identical** (더 강함) |

이는 **의도적 강화**다. 근거: 기준선이 실제로 byte-identical로 재현됨을 확인했으므로
(§2), 더 약한 게이트를 쓸 이유가 없다. 포맷 개선은 P3에서 산문과 함께 의도적 변경으로
다루고, 그때 게이트가 HANDOFF의 원래 문구("수치 동일 + diff 명시")로 완화된다. 즉 본
설계는 HANDOFF를 **위반하지 않고 단계별로 조인다.**

조치: **P0에서 `HANDOFF.md` §4에 이 강화를 반영**한다 — 문서 둘이 다른 게이트를 말하면
후속 세션이 어느 쪽을 적용할지 갈린다. HANDOFF는 이 저장소의 시작점이므로(CLAUDE.md)
정본으로 유지돼야 한다.

## 9. 위험

| 위험 | 완화 |
|---|---|
| 리팩토링 중 조용한 수치 변경 | P1 byte-identical 게이트 — diff가 뜨면 즉시 회귀 |
| LLM 서술기 환각 | §3.1 환각 가드 (인용 수치 ⊂ stats.json), 서술기는 옵셔널 |
| 프로파일 부재 데이터셋 | 자동탐지만으로 보수 동작 + 미판정 사실을 출력에 명시 |
| kn_estimator 인터페이스 변동 (이웃 세션) | optional import + 계약 문서화 + vendored 사본 고정 |
| vendored `scan.py`의 `harness/` 경로 결합 (실측 확인, §4.3) | 어댑터로 `sys.modules` 선주입 + `core.endpoints` API 불변 유지. E2E-5가 `harness/` 삭제 상태까지 검증 |
| 프로파일이 코드 하드코딩을 그대로 옮겨 담아 "설정으로 위장한 하드코딩"이 됨 | 사실이며 **P1에서는 의도된 것** — byte-identical 유지가 목적. 다만 프로파일은 데이터와 함께 버전관리되고 코드 수정 없이 교체 가능하므로, 새 데이터셋 지원 비용이 "코드 수정"에서 "TOML 1개 추가"로 내려간다. 이것이 독립화의 실질 |
| 골든이 rv3의 미측정 셀 WARNING을 정답으로 고착 | 그 WARNING은 rv3 실측 현실과 일치(HANDOFF §2) — 정답이 맞다. 문서에 명시 |
