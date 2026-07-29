# token-stats 사용자 가이드

Claude Code로 실험(또는 반복 작업)을 돌리고 있고, **"토큰과 돈이 어디에 쓰였는지"**를
알고 싶은 사람을 위한 문서다. 내부 동작을 몰라도 이 가이드만으로 처음부터 끝까지
갈 수 있다. (설계 근거·계약이 궁금해지면 `docs/`의 개별 문서로 내려간다.)

> **Claude Code 안에서라면 이 가이드 대신 스킬을 쓰는 게 가장 쉽다** — 이 저장소를
> 열고 `/token-stats`(이미 돌린 것 분석) 또는 `/token-stats-instrument`(돌릴 실험
> 계측 준비)를 호출하면, 아래 전 과정을 스킬이 질문해가며 대신한다. 이 가이드는
> CLI를 직접 다루는 사람용이다.

설치 확인: 여섯 CLI(kiro-run 포함) 모두 `--version`을 지원한다.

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
