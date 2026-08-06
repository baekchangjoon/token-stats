# token-stats 사용자 가이드

Claude Code로 실험(또는 반복 작업)을 돌리고 있고, **"토큰과 돈이 어디에 쓰였는지"**를
알고 싶은 사람을 위한 문서다. 내부 동작을 몰라도 이 가이드만으로 처음부터 끝까지
갈 수 있다. (설계 근거·계약이 궁금해지면 `docs/`의 개별 문서로 내려간다.)

> **Claude Code 안에서라면 이 가이드 대신 스킬을 쓰는 게 가장 쉽다** — 이 저장소를
> 열고 `/token-stats`(이미 돌린 것 분석) 또는 `/token-stats-instrument`(돌릴 실험
> 계측 준비)를 호출하면, 아래 전 과정을 스킬이 질문해가며 대신한다. 이 가이드는
> CLI를 직접 다루는 사람용이다.

설치 확인: 일곱 CLI(kiro-run·tokenstats-segment 포함) 모두 `--version`을 지원한다.

## 0. 무엇을 얻게 되나

- **비용이 어느 단계에 몰리는가** — 파이프라인 단계별 토큰·비용 표
- **무엇을 만드는 데 썼는가** — 산출물 유형별(테스트코드/SQL/문서…) 생성 토큰 표
- **선언한 작업이 실제로 수행됐는가** — 마커 vs 산출물 증거 대사(조용한 생략 탐지)
- 사람이 읽는 리포트(md) + 기계가 읽는 `stats.json` + (옵션) LLM 해설

## 1. 준비물 — 딱 하나, run 디렉터리

실험 run 하나마다 디렉터리 하나. **Claude Code 세션 트랜스크립트를 복사해 넣는 것이
전부다** (트랜스크립트는 `~/.claude/projects/<프로젝트>/<세션id>.jsonl`에 쌓인다):

```
runs/
  myarm-n8-r1/                  ← run_id = 디렉터리 이름 ({arm}-n{n}-r{rep} 권장)
    transcript.jsonl            ← 메인 세션 트랜스크립트 (필수)
    transcript/subagents/       ← 서브에이전트를 썼다면 (선택)
      agent-*.jsonl
      agent-*.meta.json
    result.json                 ← claude -p --output-format json 결과 (선택 — 실측 비용)
    snapshot/                   ← 산출물 스냅샷 (선택 — stage-stats 대사용)
```

run_id 이름 규칙: `{arm}-n{n}-r{rep}` — arm은 비교하려는 변형(전략) 이름, n은 표본
크기, rep은 회차. 예: `flat-n8-r1`. 다른 규칙을 쓰면 뒤에서 `--run-id-template`로
알려주면 된다.

## 2. 원장 만들기 — `tokenstats-ledger`

`token-stats`는 유닛별 토큰 회계 파일(원장)을 입력으로 받는다. 직접 만들 필요 없다:

```bash
tokenstats-ledger --runs runs/ --out run_ledger.jsonl
```

트랜스크립트가 있는 모든 run을 스캔해 원장을 만든다. 같은 run을 다시 넣으면
중복 대신 거부한다(갱신하려면 `--replace`). run_id가 표준 패턴이 아니면:

```bash
tokenstats-ledger --run runs/내맘대로이름 --out run_ledger.jsonl --arm myarm --n 8 --rep 1
```

> `stage-stats`만 쓸 거라면 이 단계는 건너뛰어도 된다 — 원장이 필요 없다.

> **계약 범위**: 재생성 parity 의 정본은 트랜스크립트형 run(`transcript.jsonl` 하나로
> 구성된 run)이다. 하네스가 세그먼트 단위로 직접 쓴 원장(`transcript.jsonl`과
> `{run_id}_*.json` 스테이지 파일이 공존하는 run)은 재생성 계약 밖이다: 도구는
> 트랜스크립트를 우선해 main/total 구조로 낸다(실행 시 stderr 로 알려준다).
> 또한 이 도구의 원장 쓰기는 read-modify-write 라 **동시 실행에 안전하지
> 않다** — 같은 원장 파일에 병렬로 쓰지 말 것.

## 3. 첫 리포트 — 프로파일 없이 바로

```bash
token-stats --ledger run_ledger.jsonl --runs runs/ --out report.md --json stats.json
stage-stats --runs runs/ --reps 1 2 3 --out stage-report.md
```

이게 끝이다. `--sut`(분석 대상 소스)나 `--endpoints`는 **없어도 된다** — 그 입력이
필요한 뷰(엔드포인트별 코드크기 대비 뷰)만 사유와 함께 생략되고 나머지는 전부 나온다.

> 자신의 run이 아직 없어도 흐름을 먼저 보고 싶다면, 저장소에 동봉된
> `examples/demo/`(합성 run 3개 + `demo` 프로파일)로 위와 같은 명령을 그대로
> 돌려볼 수 있다 — README "첫 실행" 절이 복붙 명령을 그대로 싣고 있다.

프로파일 없이 돌리면 리포트 상단에 "자동탐지 모드 — 보류한 판정 목록"이 명시된다.
데이터에 실재하는 arm만으로 표를 구성했다는 뜻이다.

## 4. 정확한 리포트 — 프로파일 TOML 1개

측정 의도(어떤 arm×모델 조합을 재려 했는지), 열 순서·라벨, 뷰별 run 묶음은
데이터만으로 알 수 없다. TOML 파일 하나로 선언한다:

```toml
schema_version = 1
name = "my-experiment"
default_reps = [1, 2, 3]
n = 8
run_id_template = "{arm}-n{n}-r{rep}"

[[cells]]                      # 측정(하려)한 조합마다 하나
label = "베이스라인/opus"       # 표에 보일 이름
arm = "myarm"                  # run_id의 {arm}
model = "opus"
topology = "direct"            # direct | subagent | template | pack_based | script_driven
template_like = false          # 모르면 둘 다 false로 시작
pack_based = false

[view_groups]                  # token-stats 뷰별 run 묶음 (안 채운 뷰는 사유와 함께 생략)
[[view_groups.B]]
label = "베이스라인 × opus"
run_ids = ["myarm-n8-r1", "myarm-n8-r2", "myarm-n8-r3"]
model = "opus"
```

```bash
token-stats --ledger run_ledger.jsonl --runs runs/ --profile my-experiment.toml --out report.md
```

**동봉 `demo` 프로파일과 마커·단계가 다르다면** 도메인 섹션까지 같은 파일에서
덮어쓴다 — 마커 문자열, 산출물 분류표, 모델 단가, 단계 체계. 전부 옵셔널이고,
필드 정의는 `docs/profile-schema.md`("도메인 설정 섹션")가 정본이다. 요지만:

```toml
[markers]                      # 단계 시작 마커 (실험 프롬프트가 이걸 echo하게 해둔다)
regex = 'MYPROJ_PHASE\s+(\w+)\s+(\S+)'
name = "MYPROJ_PHASE"

[[stage_schema.stages]]        # 파이프라인 단계 정의
id = "designing"
role = "설계"
evidence_globs = ["artifacts/design/*"]   # 이 단계의 산출물 증거 위치
skills = ["run-design"]                   # 이 단계로 집계할 실행 명령 부분문자열

[classify.token_stats]         # 산출물 분류 (Write/Edit 파일 경로 패턴)
rules = [ {kind = "Terraform", pattern = '\.tf$'} ]

[pricing.models]               # 단가가 다르면 (기본: Anthropic opus/sonnet/haiku)
opus = [5, 25]                 # [input $/M, output $/M]
```

반복 분석이면 프로파일에 `[paths]` 섹션으로 경로 기본값을 선언해 `--profile`
하나로 실행할 수 있다(CLI 인자가 우선) — `docs/profile-schema.md` 참고.

## 5. 리포트 읽는 법

- **뷰 A (단계별)**: 비용이 어느 단계에 몰리는지. `비중` = 그 run 총비용 대비 몫.
- **뷰 B (산출물 유형별)**: output 토큰이 "무언가를 만드는 데" vs "추론·탐색·보고에"
  얼마나 쓰였는지. 콘텐츠 환산(chars/4)이 주 지표.
- **대사(stage-stats)**: 단계마다 `마커(선언) vs 스킬 실행·산출물(증거)`를 교차 검증.
  **⚠️ = 선언은 했는데 증거가 없는 단계** — 조용한 생략 의심.
- **생략된 뷰**: 잘못이 아니다. 사유가 리포트 본문·stderr·stats.json 세 곳에 남는다.
- `stats.json`: 표의 모든 수치가 담긴 기계용 산출물 (스키마: `docs/stats-json-contract.md`).
- LLM 해설이 필요하면: `tokenstats-narrate --json stats.json --out 해설.md` — 산문의
  모든 수치가 stats.json에 실재하는지 환각 가드가 검증한다.

## 6. 뭔가 잘 안 될 때

| 증상 | 뜻 / 조치 |
|---|---|
| exit 2 + "경로가 없습니다" | 지정한 입력 경로 오타 |
| exit 2 + "선택된 run 0건" 진단 | 프로파일이 기대한 run_id와 실재 run_id가 안 겹침 — 진단에 두 목록과 교집합이 찍히니 rep 대역/arm 이름을 맞춘다 |
| stderr `WARNING missing: [...]` | 오류 아님 — "선언했는데 데이터에 없는 셀" 보고 (측정 의도의 기록) |
| 리포트에 "생략" | 오류 아님 — 그 뷰에 필요한 입력·선언이 없다는 사유가 함께 적혀 있다 |
| exit 2 + "도메인 섹션이 잘못됐습니다" | 프로파일 TOML 문법·타입 문제 — 메시지가 어느 섹션인지 알려준다 |
| 마커 기반 표가 비어 있음 | 실험 프롬프트가 마커를 echo하지 않았거나 `[markers]` regex가 안 맞음 (run당 마커 3개 미만이면 무효 처리) |

## 7. 한계 (알고 쓰기)

- `token-stats`/`stage-stats`의 트랜스크립트 입력은 **Claude Code 세션 JSONL**
  전용이다. 예외: `kiro-stats`는 AWS Kiro CLI의 **SQLite** 대화를 읽는다 —
  그 외 에이전트 로그는 못 읽는다.
- 엔드포인트별 코드크기 대비 뷰(C/C′)는 Java/Spring SUT 전용이다 — `--sut`/`--endpoints`를
  주지 않으면 그 뷰만 빠진 리포트가 나온다.
- 뷰 B의 귀속은 Write/Edit 도구 호출 기준 근사다 — Bash heredoc으로 쓴 파일은 "기타"로 샌다.

## 8. 다른 에이전트(Kiro 등)에서 스킬 쓰기

`.claude/skills/kiro-stats/SKILL.md`는 특정 에이전트 전용 문법이 없는 산문
지시서다. Claude Code 는 자동 발견하고, Kiro CLI 등 다른 스킬 호환
에이전트에서는 그 파일을 컨텍스트로 로드해(파일 첨부/컨텍스트 추가 등 그
제품의 방식) 같은 절차를 따르면 된다 — 구체적 로드 명령은 각 제품 문서를
따른다.

## 9. kiro 마커 전달 흐름 (kiro-run → kiro-stats)

Claude Code 쪽은 사람이 직접 세션에서 마커를 echo하지만, Kiro 쪽은 `kiro-run`이
프롬프트를 합성하므로 마커 선언이 실행 전 한 곳(`experiment.toml`)에 모인다.
전달 경로는 3단계다:

1. **선언** — `experiment.toml`의 `[markers]`(`name`/`stages`)에 마커 리터럴과
   단계 목록을 선언한다(미선언이면 단계 지시 자체가 프롬프트에서 빠진다).
2. **주입·회수** — `kiro-run`이 그 선언을 프롬프트에 단계 echo 지시로 주입해
   `kiro-cli`를 헤드리스로 구동하고, 실제 대화(SQLite `conversations_v2`)에는
   모델이 echo한 마커 리터럴이 그대로 남는다.
3. **재해석** — `kiro-stats --profile`이 profile TOML의 `[markers]`(`regex`/`name`)로
   그 리터럴을 다시 파싱하고, `[stage_schema]`로 표 순서·역할 라벨을 매긴다.

experiment.toml의 `[markers]`와 profile TOML의 `[markers]`는 **키 집합이 다른
별개 스키마**다(`stages` 목록 vs `regex` 정규식) — README "Kiro 실험 실행" 절과
`docs/profile-schema.md`가 각각의 정본이다.

## 10. 마커 없는 반복 실험 — 하이브리드 워크플로(llm → rules)

이미 끝난 세션(마커를 못 심었거나 심을 수 없는 일회성 작업)도 `tokenstats-segment`로
사후에 단계를 붙일 수 있다(`[segmentation] mode = "llm"`, `docs/profile-schema.md`
참고). 하지만 반복 실험(rep가 여럿)에서 rep마다 LLM 라벨링을 돌리면 두 문제가
생긴다 — LLM 출력은 비결정적이라 rep끼리 같은 기준으로 비교되지 않고, 라벨링
자체가 매번 비용이 든다. 권장 절차는 **대표 rep 1개만 LLM에 맡기고 나머지는
결정적 규칙으로 재적용**하는 하이브리드다.

**① 대표 rep 1개만 llm 라벨링** — `tokenstats-segment`는 `[stage_schema]`가
선언된 프로파일이 필수다(없으면 exit 2). Claude Code 입력은 `--runs`+`--run-id`,
Kiro 입력은 `--db`+`--conversation-id`:

```bash
tokenstats-segment \
  --runs runs/ --run-id myarm-n8-r1 \
  --profile my-experiment.toml \
  --out out/boundaries-r1.json
```

exit 0이면 `out/boundaries-r1.json`에 `[stage_schema]` 선언 단계로 라벨링된
구간(`{stage, start_turn, end_turn, evidence_quote}`) + 메타(대상 식별자, 턴 수,
러너, 프로파일 이름, 생성 시각)가 담긴다. exit 1이면 기계 검증 가드(선언된
단계 밖 stage / 턴 번호 부재·역행 / 구간 겹침 / 지어낸 `evidence_quote`)가
걸린 것이다 — stderr가 어느 가드가 왜 위반했는지 알려준다. `--runner`를
생략하면 입력 플랫폼과 일치하는 러너(CC 입력→`claude`, Kiro 입력→`kiro`)가
쓰인다.

**② 경계를 사람이 확인하고 `[marker_sets]` 규칙으로 굳힌다** —
`boundaries-r1.json`의 구간을 열어 실제로 맞는지 검토한 뒤, 그 경계를 만든
조건(도구 호출·명령·경로·서브에이전트 호출 등)을 `[marker_sets]` 확장 어휘
(`docs/profile-schema.md`의 멤버십/경계 술어 표)로 손으로 옮긴다. `--emit-rules`
같은 자동 변환은 없다 — 이 수동 굳힘이 검토 지점 그 자체다:

```toml
[marker_sets.myproj_hybrid]
rules = [
  {stage = "plan", cmd_contains = ["run-plan"]},
  {stage = "delegate", subagent_boundary = true},
  {stage = "build", path_suffix = [".java"]},
]

[segmentation]
mode = "rules"
marker_set = "myproj_hybrid"
```

**③ 나머지 rep에 `mode = "rules"`를 결정적으로 적용** — 라벨링에 쓴 rep을
포함해 **전체 rep을 다시 rules 모드로 해석**한다(1 rep만 `llm` 라벨로 남기지
않는다 — rep 간 비교표에 `llm`과 `heuristic` 라벨이 섞이면 어떤 rep이 어느
근거로 나온 수치인지 헷갈리므로, 비교 가능성 원칙상 모든 rep이 같은
`attribution`을 갖는다):

```bash
stage-stats --profile my-experiment.toml --runs runs/ --reps 1 2 3 --out report.md
```

리포트 머리말의 `- 세그먼테이션: mode=rules (라벨: heuristic)` 줄로 어느 근거로
집계됐는지가 항상 확인된다.

**라벨링 비용 분리**: `tokenstats-segment` 실행 자체가 LLM 러너를 호출하므로
토큰/크레딧이 든다 — stderr에 "이 라벨링 실행의 비용은 측정 대상 비용과 무관하며
합산되지 않습니다"가 매번 출력되고, `boundaries.json`의 `runner`/`generated_at`
메타로 나중에도 라벨링 실행을 분석 셀렉션에서 식별·제외할 수 있다. **라벨링은
분석 대상 프로젝트의 Claude Code 세션 key(작업 디렉터리) 밖에서 실행하는 것을
권장한다** — 같은 프로젝트 디렉터리에서 라벨링 세션을 돌리면 그 트랜스크립트가
`tokenstats-ledger`의 다음 원장 스캔에 실험 run처럼 섞여 들어갈 위험이 있다.
kiro 러너가 ACP 경로로 성공하면 이 라벨링 비용은 stderr 공시를 넘어
`boundaries.json`의 `labeling_cost` 메타로 실측·기록된다 — §11 참고.

## 11. kirocrew 사용량 로그 (measured)

[kirocrew](https://github.com/kirodotdev/kirocrew)는 kiro-cli를 감싸는
래퍼로, 실행할 때마다 turn 단위 provider 사용량(credits·토큰·cost_usd)을
`<data_home>/usage/tokens/YYYY-MM-DD.jsonl`에 남긴다. **전제: kiro-cli를
kirocrew 경유(내부적으로 ACP — Agent Client Protocol)로 실행한 이력이 있어야
이 로그가 생긴다** — kiro-cli를 직접(`kiro-cli chat` 등) 실행한 세션은 이
로그에 안 남는다. `kiro-stats`는 이 로그를 대화·원장과는 별개인 독립 절로
집계해 보여준다(§9의 마커 전달 흐름과는 무관 — 그쪽은 `experiment.toml`
기반 단계 마커 실측이고, 이 절은 kirocrew가 자체적으로 낸 provider
사용량이다).

**데이터 출처 지정 — 3단계 우선순위**:

1. **명시** — `--kirocrew-usage <dir>` 또는 프로파일 `[paths] kirocrew_usage`
   (`docs/profile-schema.md` 참고, CLI 인자가 우선). 경로가 디렉터리가
   아니면(부재·파일) exit 2.
2. **자동 탐지** — 미선언이면 `$KIROCREW_HOME`(설정 시) 또는 `~/.kiro/crew`
   아래 `usage/tokens`를 본다. **유효 파싱 레코드가 ≥1개일 때만 발동**한다 —
   디렉터리·파일이 있어도 레코드가 0건이면 조용히 미발동(kirocrew 미사용자에게
   무해). 발동하면 리포트 절 머리말에 "자동 탐지: <경로>"가 찍힌다.
3. **부재** — 명시도 자동 탐지도 없으면 리포트·`stats.json` 양쪽에서
   kirocrew 관련 내용이 전부 빠진다(기존 골든과 byte 동일 — 하위호환).

명시 경로가 존재하지만 레코드가 0건(빈 디렉터리·전부 깨진 줄)이면 exit 2가
아니라 `n_records: 0` 빈 절이 렌더된다 — 경로 자체는 유효하기 때문이다.

**`--no-kirocrew` — 자동 탐지 억제**: 위 3단계 우선순위 중 "명시"·"자동
탐지" 둘 다를 끄고 강제로 "부재"와 동일하게 만드는 옵트아웃이다(kirocrew
REQ-020). `--kirocrew-usage`와 동시 지정은 같은 명령줄의 자기모순이라 exit
2(설정 오류 + stderr 사유). 프로파일 `[paths] kirocrew_usage`만 선언된
경우는 **CLI가 이긴다** — 억제가 적용되고 프로파일 키는 무시된다(기존
"CLI 인자가 프로파일보다 우선" 원칙의 일관 적용, 공유 프로파일을 쓰되 이번
실행만 끄고 싶은 경우의 실사용 경로). **적용 범위**: 이 플래그는
`kiro-stats`의 사용량 로그 자동 탐지만 억제한다 — `tokenstats-segment`의
ACP 라벨링(실제 크레딧을 소비하는 쪽)에는 영향을 주지 않는다.

**권한 실패는 명시/자동 탐지에서 처리가 갈린다(의도적 비대칭)**: `is_dir()`는
통과해도 그 안의 파일을 여는(iterdir) 단계에서 권한 등으로 실패
(`OSError`)할 수 있다 — 명시 경로에서는 이 실패가 exit 2 + 사유로 그대로
드러나지만, 자동 탐지 경로에서는 조용히 미발동(레코드 0건·소스 부재와 동일
취급)으로 삼킨다. 명시는 사용자가 그 경로를 쓰겠다고 선언한 것이라 실패를
숨기지 않고, 자동 탐지는 선택적 부가 계층이라 kirocrew 미사용자에게 소음을
내지 않는다는 원칙(REQ-007)을 따른 결과다(`tokenstats/cli_kiro.py`의 두
`except OSError` 분기 주석과 같은 논지).

**절 구성**: "## kirocrew 사용량 로그 (measured)" 절이 근사 토큰 절(있으면)
뒤·한계(limits) 절 앞에 렌더된다 — 일별×provider 표(턴·credits·input·output·
cache_read·cache_write·cost_usd), 합계 행, `n_records`/`n_skipped_lines`/
`n_skipped_shards` 카운터, slot 상위 8 표. `cost_usd`는 provider 자체
보고값(청구 실측 아님)이고 credits가 backend metering 실측이다 —
`stats.json`의 최상위 `kirocrew` 블록에 같은 수치가 기계 판독용으로도
실린다(스키마: `docs/stats-json-contract.md`).

**ACP 라벨링(`tokenstats-segment`)**: `tokenstats-segment --runner kiro`
(또는 Kiro 입력에서 `--runner` 생략)는 라벨링 프롬프트를 먼저 **ACP** 경로
(`kiro-cli acp`, `tokenstats/core/acp_runner.py::run_kiro_acp`)로 시도한다 —
성공하면 그 라벨링 턴의 실측 usage(credits·turn_duration_ms·
context_usage_pct)를 ACP 스트림에서 직접 받는다. 실패하면(`RunnerFailed` —
kiro-cli 부재, 핸드셰이크·타임아웃, metering 미수신 등) stderr에 사유를
공시("kiro ACP 불가(<사유>) — kiro-cli chat 폴백, 라벨링 비용 실측 불가(ACP
턴이 이미 과금됐을 수 있음)")한 뒤 기존 `kiro-cli chat` 폴백으로 내려간다 —
그 재실패는 기존 exit 3 계약이 그대로 잡는다. **최악의 경우 대기 시간은
ACP 타임아웃(기본 300초) + chat 폴백 타임아웃(기본 300초) ≈ 600초다** —
ACP가 완전히 응답 불능(hang)이면 그 백스톱까지 기다린 뒤에야 폴백이
시작되기 때문이다.

**`labeling_cost` 메타(`boundaries.json`) — 이중 과금 회계
(kirocrew REQ-021)**: `tokenstats-segment`가 만드는 `boundaries.json`에는
`labeling_cost` 키가 **항상** 존재하고, 그 안의 `acp_attempted`(bool)로
"ACP를 시도했는가"를 기계 판독 가능하게 기록한다 — 3가지 상태:

| 경로 | `labeling_cost` |
|---|---|
| ACP 성공 | `{"credits": ..., "turn_duration_ms": ..., "context_usage_pct": ..., "source": "acp_metering", "acp_attempted": true}` |
| kiro 러너, chat 폴백(ACP 실패) | `{"source": "unavailable", "acp_attempted": true}` |
| kiro 외 러너(애초에 ACP 미시도) | `{"source": "unavailable", "acp_attempted": false}` |

폴백 경로에서도 `acp_attempted`가 `true`인 이유: ACP가 라벨링 턴을 이미
과금한 **뒤** 실패해 chat 폴백이 두 번째 과금 턴을 돌릴 수 있다(이중 과금)
— `source: "unavailable"`만으로는 이 사실이 소실되므로, `acp_attempted`가
그 흔적을 보존한다. ACP·chat 둘 다 실패하면 exit 3이고 `boundaries.json`
자체가 생성되지 않으므로 이 표는 적용 대상 외다.

ACP로 크레딧이 확정되면 기존 비용 분리 문구("주의: 이 라벨링 실행의
비용...")와는 **별도의 stderr 줄**로 실측 비용을 병기한다("라벨링 실측
비용: N credits — 측정 대상 비용과 무관"). 이 `labeling_cost`는
`boundaries.json` 전용 메타다 — kiro-stats `stats.json`의 `kirocrew` 블록과는
완전히 별개 산출물이며 서로 섞이지 않는다(`docs/stats-json-contract.md`
"음성 명시" 참고).

**재캡처 러너북**: ACP `initialize` 파라미터(`protocolVersion` 등)는
`tests/fixtures/acp/handshake.json`에 실기기 캡처값으로 고정돼 있다. kiro-cli
업그레이드로 acp_runner 테스트가 깨지면 `tests/fixtures/acp/
capture_handshake.py`(전제: 이 머신에 로그인된 `kiro-cli`가 PATH에 있어야
함)를 다시 실행해 `handshake.json`을 갱신한다 — 정기 CI가 아니라 수동
러너북이다(CI에는 실기기 kiro-cli가 없다). **재캡처 주기: 분기(3개월) 1회
수동 재캡처를 권고한다** — 캘린더 등록 대신 이 문서 명시로 갈음한다.

## 12. kiro 하이브리드 캘리브레이션

`kiro-stats`는 `--acp-sessions <dir>`(ACP 세션 파일 디렉터리) +
`--slot <name>`(kirocrew 원장 슬롯)을 지정하면, kirocrew 실측 원장과 ACP
세션 파일을 조인해 작업(구간)별 credits·비율을 보여주고, 여기에
`--calibration-total <float>`(kiro-cli 직접 실행 1회의 footer 총액)을 더
지정하면 "kirocrew 오버헤드 없이 kiro-cli로 직접 실행했다면 이 작업이 얼마
들었을지" 추정값(`calibrated`)까지 낸다. §11의 kirocrew 사용량 로그가
"이번 실행이 실제로 쓴 크레딧"이라면, 이 절은 그 실측 위에 "다른 실행
방식이었다면 얼마였을까"를 계산으로 얹은 것이다 — 옵트인 기능이라
`--acp-sessions`를 지정하지 않으면 기존 리포트와 완전히 동일하다.

- 처음 써 본다면 `docs/kiro-calibration-tutorial.md`를 그대로 따라 한다
  (설치 확인부터 명령 실행·표 읽는 법까지).
- 왜 이 계산 방식(상수 배수가 아니라 하이브리드 캘리브레이션)이 정확한지,
  실증 근거와 한계는 `docs/kiro-calibration-methodology.md`를 읽는다.
- CLI 옵션·검사 규칙 상세는 `--help` 출력과 `docs/profile-schema.md`의
  `[paths] acp_sessions`/`[segmentation] acp_marker_set` 절, stats.json
  스키마는 `docs/stats-json-contract.md`의 `kiro_calibration` 블록 절을
  본다.
