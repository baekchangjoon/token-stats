# token-stats

임의의 에이전트 실험·세션에서 **단계별·산출물종류별·엔드포인트별 토큰 사용량**을
추출하는 범용 통계 도구. 도메인(마커 문자열, 파이프라인 단계 이름, 산출물 분류,
모델 단가)은 코드에 박혀 있지 않고 프로파일 TOML로 선언한다 — 특정 실험 하나를
위해 만들어진 도구가 아니다.

**처음 쓴다면**: Claude Code 안이면 `/token-stats` 스킬(대화형 — 질문에 답하면
끝까지 알아서) (Kiro CLI 데이터는 `.claude/skills/kiro-stats/SKILL.md` — Kiro 등
다른 스킬 호환 에이전트에서도 쓸 수 있는 산문 지시서), CLI를 직접 쓰려면
`docs/guide.md`(사용자 가이드). 돌릴 실험을 미리 계측하려면
`/token-stats-instrument`. 이 README의 "첫 실행"은 저장소에 동봉된 합성
예제(`examples/demo/`)로 그대로 복붙해 재현할 수 있다 — 실제 실험 데이터는 전혀
필요 없다.

- `tokenstats-ledger` — Claude Code 트랜스크립트에서 run 원장(run_ledger.jsonl) 생성
- `stage-stats` — 단계별 토큰·비용 + 마커-증거 대사(조용한 생략 탐지)
- `token-stats` — 다중 뷰(단계별 / 산출물 유형별 / 엔드포인트별·코드크기 대비 / 외부연동 유무별)
- `tokenstats-narrate` — (옵셔널) 위 산출물의 JSON을 LLM에 물려 해설 산문 생성
- `tokenstats-segment` — 마커 없는(또는 이미 끝난) 세션을 LLM으로 사후 라벨링해
  `boundaries.json`을 만든다. `stage-stats`/`kiro-stats`의 `[segmentation] mode =
  "rules" | "llm"`이 소비하는 세 번째 단계 귀속 경로 — 하이브리드 워크플로는
  `docs/guide.md` 참고.
- `kiro-stats` — AWS Kiro CLI(구 Amazon Q Developer CLI)의 **SQLite 대화**를 대상으로 한
  단계/암/산출물 분석. 과금모드(plan_credit/bedrock_token)를 자동 인지하고, 토큰이 없는
  plan 모드에서는 $·토큰 열을 렌더하지 않는다(정직 게이트). 아래 별도 절 참고.
- `kiro-run` — 실제 `kiro-cli`를 헤드리스로 구동해 flat vs subagent 실험을 돌리고,
  크레딧(stderr)·chars·대화 링크를 모아 `kiro-stats`가 소비하는 원장을 생산한다.
  **실 크레딧 소비** — 비용 확인 게이트(`--yes`) + 크레딧 0 dry-run. 아래 별도 절 참고.

두 CLI(`stage-stats`/`token-stats`)는 수치·표만 낸다. 해석 산문은 별도 층
(`tokenstats-narrate`)이나 사용자가 작성하는 리포트가 담당한다 — 이유는
`CLAUDE.md` 참고.

## 전제조건

- **Python 3.12 이상.** 이 프로젝트는 `requires-python = ">=3.12"`를 강제한다 — 시스템에
  기본으로 깔린 python3가 3.9나 3.10이면 설치가 바로 실패한다(실제로 확인한
  에러: `Package 'tokenstats' requires a different Python: 3.9.6 not in '>=3.12'`).
  Python 3.12를 별도로 설치하고(`brew install python@3.12`, `pyenv install 3.12` 등) 그
  인터프리터로 가상환경을 만든다. `uv venv --python 3.12`는 PATH에서 `python3.12`를
  찾는다 — 설치했는데도 `uv`가 못 찾으면 `which python3.12`로 PATH에 있는지 먼저
  확인한다.
- **SUT(테스트 대상) 소스 트리 — 선택 입력.** `method_sizes`/`build_slices` 계산에
  코드 크기를 재는 용도로 쓰인다. 자신의 실험을 분석할 때는 실제 Spring 프로젝트
  소스 루트(`src/main/java/...`가 그 아래 있는 디렉터리)를 `--sut`로 넘긴다 —
  `endpoints.json`에 적힌 컨트롤러 파일 경로가 그 루트 기준 상대경로이기 때문이다.
  **없으면 생략해도 된다** — 코드크기 대비 뷰(C/C′)만 사유와 함께 빠지고 나머지는
  전부 나온다. 동봉 합성 예제는 저장소에 이미 SUT(`examples/demo/sut`)가 들어 있어
  별도 클론 없이 이 뷰까지 재현할 수 있다.
- 실험 데이터(run 원장·트랜스크립트)도 마찬가지로 경로 인자(`--runs`, `--ledger`,
  `--endpoints`)로 명시해서 넘긴다 — 저장소 루트를 기준으로 자동으로 찾지 않는다.

## 설치

```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
```

`uv`가 없으면 `python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"`로 대체할 수
있다. 설치가 끝나면 `.venv/bin/`에 `stage-stats`, `token-stats`, `tokenstats-narrate`,
`tokenstats-ledger`, `kiro-stats`, `kiro-run`, `tokenstats-segment` 일곱 콘솔
스크립트가 생긴다.

설치 확인은 아무 CLI나 `--version`을 지원한다 — 예: `.venv/bin/token-stats --version`.

## 첫 실행

저장소에 동봉된 합성 예제 데이터셋(`examples/demo/` — 단일 세션 arm 2회 + 서브에이전트
arm 1회, `endpoints.json` 3개, 대응 `demo` 프로파일)으로 클론 직후 아래 두 명령을
그대로 복붙해 돌릴 수 있다(산출물은 미커밋 `out/` 아래):

```bash
.venv/bin/stage-stats \
  --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json \
  --profile demo --reps 1 2 \
  --out out/stage-stats.md
```

```bash
.venv/bin/token-stats \
  --ledger examples/demo/run_ledger.jsonl \
  --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json \
  --profile demo \
  --out out/token-stats.md --json out/token-stats.json
```

표준에러의 `WARNING missing: [...]`(stage-stats)은 정상이다 — 측정하지 않은
셀을 조용히 넘기지 않고 보고하는 것이다(demo 프로파일은 `team` arm의 2번째
rep을 측정 의도로 선언했지만 데이터에는 1회분만 있다). `--sut`가 없으므로
코드크기 대비 뷰(C/C′)는 사유와 함께 생략된다 — 나머지는 전부 나온다.

`token-stats`에는 `--reps`가 없다 — `stage-stats`와 달리 어느 rep을 볼지는 항상
프로파일의 `default_reps`를 그대로 따른다(이유: `docs/profile-schema.md` 참고).

### 전체 뷰(동봉 SUT 포함)

`examples/demo/sut`는 저장소에 동봉돼 있으므로 별도 클론 없이 아래 명령도
그대로 복붙할 수 있다 — 코드크기 대비 뷰(C/C′)까지 전부 렌더된다:

```bash
.venv/bin/stage-stats \
  --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json \
  --sut examples/demo/sut \
  --profile demo --reps 1 2 \
  --out out/stage-stats.md
```

```bash
.venv/bin/token-stats \
  --ledger examples/demo/run_ledger.jsonl \
  --runs examples/demo/runs \
  --endpoints examples/demo/endpoints.json \
  --sut examples/demo/sut \
  --profile demo \
  --out out/token-stats.md --json out/token-stats.json
```

## 새 데이터셋 쓰기

프로파일 TOML 하나를 추가하면 된다 — **코드를 고치지 않는다.** 필드 설명은
`docs/profile-schema.md`를 참고한다.

자신의 실험이 이 저장소의 `demo` 프로파일과 다른 마커 문자열·단계 이름·산출물
분류·모델 단가를 쓴다면, 도메인 설정 섹션(`[pricing]`/`[markers]`/`[classify]`/
`[stage_schema]`/`[marker_sets]`)까지 프로파일에서 선언한다 — 전부 옵셔널이며,
가격표·분류표는 생략하면 범용 기본값이 쓰이고, 마커·단계 체계·marker_sets는
생략하면 **빈 기본값**이라 그 값에 의존하는 뷰가 "미선언" 사유와 함께 정직하게
생략된다(선언 없이는 특정 실험의 규약을 다른 데이터셋에 강요하지 않는다). 남는
전제는 트랜스크립트 형식(Claude Code 세션 JSONL)과 뷰 C의 Java SUT 스캔뿐이다
(후자는 없으면 뷰 C만 생략된다).

```bash
.venv/bin/token-stats --profile /path/to/my-dataset.toml \
  --ledger /path/to/run_ledger.jsonl --runs /path/to/runs \
  --endpoints /path/to/endpoints.json --sut /path/to/sut \
  --out /path/to/out/token-stats.md
```

(`--ledger`/`--runs`/`--endpoints`/`--sut`/`--out`는 위 "첫 실행" 절과 같은 인자다 —
바뀌는 건 데이터가 가리키는 경로와 `--profile`뿐이다.)

`--profile`을 아예 생략하면 자동탐지만으로 동작한다. 다만 어느 arm이 프리번들(사전
번들링) 수행인지, 어느 셀을 측정하려다 실패했는지처럼 데이터만으로는 알 수 없는
판정은 보류하고, 그 사실을 리포트 상단에 명시한다.

반복 실행이 잦으면 프로파일 TOML에 `[paths]` 섹션으로 경로 기본값을 선언해
`--profile`만으로 실행할 수 있다(CLI 인자가 우선, 상대경로는 TOML 위치 기준
— `docs/profile-schema.md` 참고). 로컬 경로가 담기므로 그런 프로파일은
`*.local.toml`로 두고 커밋하지 않는 것을 권장한다.

## Kiro CLI 데이터 분석 (kiro-stats)

`stage-stats`/`token-stats`가 Claude Code의 JSONL 트랜스크립트를 읽는 데 반해,
`kiro-stats`는 **AWS Kiro CLI가 대화를 저장하는 SQLite DB**(`conversations_v2` 테이블)를
읽어 같은 단계/암/산출물 분석을 낸다. 실험 원장(`run_ledger.jsonl`)을 대화의
`conversation_id`로 조인해 arm·role·stage·EP·크레딧을 집계한다.

```bash
.venv/bin/kiro-stats \
  --db "~/Library/Application Support/kiro-cli/data.sqlite3" \
  --ledger /path/to/run_ledger.jsonl \
  --out out/kiro-stats.md --json out/kiro-stats.json \
  --endpoints /path/to/endpoints.json
```

`--profile`을 주면 `[markers]`/`[stage_schema]`/`[classify]`가 그대로 적용된다 —
커스텀 단계 체계로 kiro 대화를 분석할 수 있다는 뜻이다. 다만 이 경로(기존 kiro
대화 분석)에서 실제로 매칭을 바꾸는 것은 `[markers].regex`뿐이다 — `[markers].name`은
리포트 머리말 표기용 문자열일 뿐 매칭 리터럴을 바꾸지 않는다(`kiro-run`이 프롬프트에
심는 마커 echo는 별개 스키마 — 아래 "Kiro 실험 실행" 절 참고). `[pricing]`은
범위 밖 — 아래 "과금모드 자동 인지" 참고. 단계 구조 표는 MD 리포트에도 렌더되며,
비용(cost_usd)·출력토큰 열은 bedrock_token 모드에서만 붙는다.

**과금모드 자동 인지 (핵심).** Kiro는 두 방식으로 과금될 수 있고, `kiro-stats`는 이를
대화의 `model_info`에서 자동 판정한다:

- `plan_credit` — Kiro 자체 구독 플랜(`rate_unit=="Credit"`). **SQLite에 토큰을 저장하지
  않는다**(실측: 전부 null). 따라서 리포트·JSON에 `cost_usd`·토큰 열이 **나타나지 않는다**
  — null을 0으로 뭉개 `$0.00`을 "측정값"처럼 보이게 하지 않는다(정직 게이트). 단계·산출물
  **구조**만 렌더된다.
- `bedrock_token` — 사용자 자신의 AWS Bedrock 경유. 토큰이 저장되므로 per-turn USD를
  계산해 단계별로 분해한다(리전 서차지 미반영 근사 — limits에 명시).
- `unknown` — 판정 불가. 비용 계산을 생략하고 사유를 남긴다.
- `mixed` — 한 원장에 plan·bedrock 대화가 섞이면 CLI가 이 상태를 부여해 USD/토큰 렌더를
  끄고 `mixed_billing_modes` 경고를 남긴다(신뢰할 수 없는 비용 억제).
- `[pricing]`(프로파일 도메인 섹션)은 kiro-stats에는 적용되지 않는다 — bedrock USD는
  과금모드 자동 판정 하의 도메인 기본 단가로 계산되는 별도 체계다(`docs/profile-schema.md`
  참고).

[kirocrew](https://github.com/kirodotdev/kirocrew) 경유로 kiro-cli를 실행한
이력이 있으면 `kiro-stats`가 그 turn 단위 provider 사용량 로그를 `--kirocrew-usage`
(미선언 시 자동 탐지)로 읽어 별도 "kirocrew 사용량 로그 (measured)" 절에 보여준다
— 상세는 `docs/guide.md` §11 참고.

`--acp-sessions`/`--slot`(+선택 `--calibration-total`)을 더 지정하면 kirocrew
실측 구조에 kiro-cli 직접 실행 총액을 눈금 맞춘 "kiro 하이브리드 캘리브레이션"
추정(`calibrated`)까지 낸다 — 따라 하기는
`docs/kiro-calibration-tutorial.md`, 원리·한계는
`docs/kiro-calibration-methodology.md`, guide 요약은 `docs/guide.md` §12
참고.

`--endpoints`를 생략하면 EP 교차보정이 비활성화되며, 그 사실을 `ep_cross_correction_disabled`
limit으로 리포트에 **명시**한다(조용히 끄지 않는다). `--profile`의 `[stage_schema]`가
선언됐는데 데이터의 마커가 그 스키마와 전혀 안 맞아 파이프라인 run이 하나도 안 잡히면,
"마커가 없다"는 거짓 사유 대신 `schema_stage_mismatch` limit으로 "마커는 있지만 선언된
스키마 밖"이라는 사실을 명시한다. 손상된 `--db`/`--endpoints`나 존재하지
않는 입력 경로, 전체 conversation_id 불일치는 raw 트레이스백 대신 종료코드 2 + 진단으로
끝낸다.

## Kiro 실험 실행 (kiro-run)

`kiro-stats`가 **이미 있는** Kiro 대화를 분석하는 데 반해, `kiro-run`은 실제 `kiro-cli`를
헤드리스로 구동해 실험을 **생성**한다. `experiment.toml`(암·토폴로지·모델)에서 프롬프트를
합성해 `kiro-cli chat --no-interactive`로 돌리고, 크레딧(stderr `▸ Credits`)·산출물 chars·
대화 conversation_id를 모아 `kiro-stats`가 소비하는 `kiro_run_ledger.jsonl`을 낸다.
연구 질문: **flat(직접 수행) vs subagent_per_endpoint(엔드포인트당 위임)가 비용·구조를
어떻게 바꾸나.**

최소 동작 `experiment.toml`은 이렇게 생겼다(암 1개만으로도 동작한다 —
`model`은 kiro-cli 모델명, 단계 마커가 필요하면 아래 `[markers]` 절 참고):

```toml
name = "my-experiment"
model = "auto"
[[arms]]
name = "flat"
topology = "flat"
```

`--sut`는 분석 대상 Java/Spring 클론 경로다 — 따로 준비한 SUT가 없다면
저장소 동봉 데모(`examples/demo/sut`)를 그대로 써도 된다. dry-run에서
`reset_sut: ... is not a git repo` 경고가 나오는 것은 git 저장소가 아닌
SUT 경로에 대한 정상 안내다(실행은 계속된다).

```bash
# 크레딧 0 dry-run (가짜 invoker — 파이프라인 점검용, 실제 kiro-cli 미호출)
.venv/bin/kiro-run --experiment experiment.toml --db "$KIRO_DB" \
  --sut /path/to/java-sut --endpoints /path/to/endpoints.json --n n8 \
  --out /path/to/kiro_run_ledger.jsonl --dry-run

# 실제 실행 (실 크레딧 소비 — 비용 확인 게이트)
.venv/bin/kiro-run --experiment experiment.toml --db "$KIRO_DB" \
  --sut /path/to/java-sut --endpoints /path/to/endpoints.json --yes
# → 그 다음: kiro-stats --db "$KIRO_DB" --ledger /path/to/kiro_run_ledger.jsonl ... 로 분석
```

**핵심 안전·정직 장치:**
- **비용 확인 게이트:** `--yes` 없이 실 실행을 요청하면 예상 크레딧(런수 × 추정치 ±50%)을
  출력하고 **종료코드 3으로 거부**한다(실제 kiro-cli 미호출). `--dry-run`은 가짜 invoker로
  크레딧 0.
- **크레딧 캡처:** plan_credit 모드는 토큰을 저장하지 않으므로 크레딧을 헤드리스 stderr에서
  캡처한다(실측 확정). 못 잡으면 `null` + 경고(0 날조 금지).
- **암 순도:** flat 암은 `--trust-tools`로 use_subagent를 하드 배제(위임 불가 보장).
- **실행 모드:** `execution=sequential`(기본, 공유 SUT 클린 리셋) | `parallel`(런별 격리 SUT
  사본 + `max_parallel` 상한 + 모든 종료 경로 teardown). 병렬이라도 크레딧은 per-prompt라
  귀속이 안전(실측 확인).
- **단계 마커(옵셔널, `[markers]`):** experiment.toml에 아래처럼 선언하면 kiro-run이
  합성하는 프롬프트에 단계 echo 지시가 주입되고, 그 대화를 `kiro-stats`가 단계 분석에 쓸 수
  있다. **미선언(기본)이면 단계 지시 절 자체가 생략된다** — 선언 없이는 특정 실험의 단계
  체계를 임의로 강요하지 않는다(선언 우선 철학).

  ```toml
  [markers]
  name = "STAGE_BEGIN"          # 기본값. 프롬프트가 echo할 마커 리터럴
  stages = ["plan", "build", "verify"]   # 프롬프트에 나열할 단계 id 목록
  ```

  (profile TOML의 `[markers]`(`kiro-stats --profile`용, `regex`/`name`/`ep_ref` 키 —
  아래 "새 데이터셋 쓰기" 절과 `docs/profile-schema.md` 참고)와는 **별개의 스키마**다 —
  키를 서로 옮겨 쓰면 모르는 키로 거부된다.)

전제: 대상 SUT(Java/Spring) 클론을 `--sut`로 준다.

## 종료코드

`stage-stats` / `token-stats` / `kiro-stats` 공통:

| 코드 | 뜻 |
|---|---|
| 0 | 리포트 산출 완료(일부 뷰가 데이터 부족으로 생략됐으면 사유를 리포트 본문·표준에러 양쪽에 명시) |
| 2 | 선택된 run이 0건이거나(프로파일이 기대한 run_id와 실제 데이터가 안 겹침), 입력 경로가 없거나 손상됨 |

`kiro-run`은 위 0·2에 더해 **비용 게이트 코드**가 있다:

| 코드 | 뜻 |
|---|---|
| 0 | 실험 실행 완료(원장 생성; 실패 런은 failures로 기록되고 실패율 보고) |
| 2 | 입력 경로 부재·손상(--experiment/--db/--sut/--endpoints), 설정 검증 실패 |
| 3 | 비용 확인 게이트 — 실 실행을 `--yes` 없이 요청(예상 크레딧 출력 후 kiro-cli 미호출) |

`tokenstats-narrate`(서술기)는 두 코드가 더 있다 — 도구(1층)와 서술기(3층)의 실패
원인이 다르기 때문에 따로 구분한다:

| 코드 | 뜻 |
|---|---|
| 0 | 해설 산문 생성 완료, 환각 가드 통과 |
| 1 | 환각 가드 위반 — 산문이 `stats.json`에 없는 수치를 인용함 |
| 2 | 입력 문제 — `--json` 경로 부재, JSON 파싱 실패, `schema_version` 불일치 |
| 3 | 러너(LLM CLI) 실패 — 미설치, 비0 종료, 타임아웃, 빈 출력 |

## 테스트

```bash
.venv/bin/python -m pytest tests -v
```

골든 테스트(`tests/golden/`)는 `examples/demo` 산출을 정답지로 삼아 회귀를 잡는다.
자세한 안전그물 설명은 `CLAUDE.md` 참고.

`TOKENSTATS_E2E_LLM=1`을 주면 실제 LLM CLI를 호출하는 서술기 E2E도 함께 돈다(기본은
건너뜀 — 로컬에 인증된 CLI가 필요하기 때문).

## 더 읽기

- `examples/demo/README.md` — 동봉 합성 데이터셋이 무엇으로 만들어졌는지
- `docs/guide.md` — CLI 사용자 가이드(준비물부터 리포트 읽는 법까지)
- `docs/stats-json-contract.md` — `--json` 산출물의 스키마
- `docs/profile-schema.md` — 프로파일 TOML 필드(도메인 설정 섹션 포함)
- `docs/kn-estimator-contract.md` — 뷰 C가 기대하는 `build_slices` 인터페이스
- `docs/ledger-contract.md` — `run_ledger.jsonl` 입력 계약

## 라이선스

MIT — `LICENSE` 참고. `tokenstats/vendor/kn_estimator/`는 서드파티가 아니라
같은 저자의 별도 도구를 이 저장소로 이관한 것이며 동일 라이선스를 따른다.
