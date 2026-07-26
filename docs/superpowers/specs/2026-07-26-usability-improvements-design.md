# token-stats 사용성 개선 설계 (2026-07-26)

## 배경

2026-07-26 동작 검증(설치→실행→오류경로→전체 테스트→실 LLM E2E)에서 도구는 문서가
약속한 대로 동작함을 확인했고, 그 과정에서 표면별 마찰 지점이 관찰됐다. 사용자는
"리포트 읽는 사람 / CLI 직접 실행자 / 신규 온보딩 / Claude Code 스킬 사용자 /
Kiro CLI 스킬 사용자" 다섯 관점 전부의 사용성 개선(전면 개편 안)을 승인했다.

관찰된 마찰 지점:

1. `kiro-stats` MD 리포트에 단계(stage) 섹션이 없다 — `views.marker.stages`는 JSON에만
   있고, README("단계·산출물 **구조**만 렌더된다")·설계 E2E-1("단계·산출물 구조 렌더")
   문구와 어긋난다.
2. README "첫 실행" 명령이 `--sut /path/to/legacy-sut`를 포함해, SUT 클론이 없는 신규
   사용자는 명령을 고쳐야 돌아간다(SUT는 gitignore된 별도 클론이라 대부분 없다).
3. `tokenstats-ledger`에 하네스 세그먼트형 run 디렉터리(rv3 스타일, `*_seg*.json`)를
   넣으면 계약 밖인데 아무 안내 없이 커밋 원장과 다른 구조(main/total 2행)를 낸다 —
   검증 세션에서 실제로 혼동을 유발했다.
4. 경로 인자 4~5개(`--ledger`/`--runs`/`--endpoints`/`--sut`/`--out`)를 매 실행 반복
   입력해야 한다.
5. `/token-stats` 스킬이 "CLI 4종"이라는 낡은 문구를 갖고 있고 kiro 데이터를 인지하지
   못한다. Kiro CLI 안에서 쓸 수 있는 스킬은 아예 없다.

## 목표

코드를 아는 사람 없이도 다섯 표면 각각에서 "설명서만 보고 끝까지" 갈 수 있게 한다.
모든 변경은 골든 테스트 안전그물(수치 불변)과 정직 게이트(측정 안 된 값을 측정된
것처럼 렌더하지 않음)를 유지한다.

## 범위 (6항목)

### 1. kiro-stats MD 리포트에 단계 섹션

`tokenstats/kiro/report.py`의 "마커 분석" 절에 단계 표를 추가한다. 데이터 원천은
`stats["views"]["marker"]["stages"]` — **분석 로직·JSON 스키마는 무변경**, 렌더만 추가.

- 모든 과금모드: 단계 이름 행을 가진 표를 렌더한다(구조).
- `billing.mode == "bedrock_token"`일 때만 `cost_usd`·`out_tokens` 열을 추가한다.
- `plan_credit`/`mixed`/`unknown`: 수치 열(헤더 포함)이 아예 생성되지 않는다.
  기존 음성통제(`"$" not in md`, `"cost_usd" not in md`)는 계속 성립해야 한다.
- stages가 비면(마커<3 대화만 있던 경우) 표를 생략하고 사유 한 줄을 남긴다.

### 2. Kiro CLI 호환 kiro-stats 스킬 신설

`.claude/skills/kiro-stats/SKILL.md` — tia 스킬 선례를 따르는 **에이전트 무관 thin
wrapper**. Claude 전용 도구명·문법을 쓰지 않는 산문 지시서로 작성한다.

스킬 흐름: ① Kiro DB 기본 위치(`~/Library/Application Support/kiro-cli/data.sqlite3`)
존재 확인, 없으면 사용자에게 경로 질문 → ② 원장(run_ledger.jsonl) 유무 확인 — 없으면
분석 대상 conversation_id를 사용자와 정해 최소 원장(1행/run)을 만들어 준다(스킬이
대신 작성) → ③ `kiro-stats` CLI 실행(엔진 준비 절차 포함 — venv 없으면 README 설치
절차 안내) → ④ 리포트의 과금모드·limits를 요약해 그대로 전달(수치 창작 금지, 생략
사유 그대로).

`docs/guide.md`에 "다른 에이전트(Kiro 등)에서 이 스킬 쓰기" 절을 추가한다: SKILL.md는
평문 지시서이므로 Kiro CLI에서는 해당 파일을 컨텍스트로 로드해(예: 파일 첨부/컨텍스트
추가 기능) 같은 절차를 밟으면 된다는 안내. 특정 에이전트의 명령 문법은 그 제품 문서로
위임한다(검증 불가한 타사 명령을 지어내지 않는다).

### 3. 온보딩 명령 정비 (README/guide)

- README "첫 실행"의 기본 명령에서 `--sut`를 뺀다 — 저장소 클론 직후 그대로 복붙해
  종료코드 0이 나오는 형태가 기본. `--sut`를 포함한 변형(뷰 C/w_m까지 재현)을 바로
  아래에 부기하고, 현재의 "생략하면 뷰만 빠진다" 설명은 유지한다.
- `docs/guide.md`에 `tokenstats-ledger` 계약 범위를 명시한다: parity 정본은 세션1
  트랜스크립트형 run이며, 하네스가 세그먼트 단위로 쓴 원장(rv3 스타일)은 재생성
  계약 밖(재생성 시 main/total 2행 구조가 된다)이라는 사실.

### 4. CLI 인체공학

**4a. 프로파일 `[paths]` 섹션(신규, 옵셔널).** 프로파일 TOML이 이미 데이터셋별 설정의
정본이므로 별도 설정파일을 만들지 않고 여기 얹는다.

```toml
[paths]
ledger    = "results/prior-e44fa24/run_ledger.jsonl"
runs      = "results/prior-e44fa24/runs"
endpoints = "results/prior-e44fa24/endpoints.json"
sut       = "../legacy-sut"          # 옵셔널
out       = "out/token-stats.md"
json      = "out/token-stats.json"   # 옵셔널
db        = "~/Library/Application Support/kiro-cli/data.sqlite3"  # kiro-stats 전용
```

- 적용 대상: `token-stats`, `stage-stats`, `kiro-stats` (각 CLI는 자기가 아는 키만
  사용하고 나머지는 무시한다).
- `kiro-stats`에는 `--profile` 플래그가 없으므로 추가한다 — **이 단계에서는 `[paths]`
  해석 용도로만** 쓴다(`[pricing]` 등 도메인 섹션의 kiro 적용은 이번 범위 밖).
- 구현 방식: 현재 argparse `required=True`인 경로 인자들을 옵션화하고, `[paths]`
  병합 후 누락을 검증한다. argparse의 required 에러도 종료코드 2였으므로 "누락 시
  종료코드 2 + 어떤 인자가 없는지 진단"이라는 외부 계약은 그대로다.
- 우선순위: **CLI 인자 > `[paths]`**. 상대경로는 TOML 파일 위치 기준으로 해석,
  `~` 확장 지원.
- 내장 프로파일(rv3/session1)에는 `[paths]`를 넣지 않는다(저장소 밖 실행을 가정할 수
  없으므로) — 문서 예시로만 안내.
- 필수 인자가 CLI에도 `[paths]`에도 없으면 기존과 동일한 에러(argparse required 또는
  종료코드 2 진단).
- `docs/profile-schema.md`에 섹션 추가.

**4b. `--version`.** 5개 CLI 전부 `--version` 플래그 추가 — `importlib.metadata.version("tokenstats")` 기반, argparse 표준 동작(출력 후 exit 0).

**4c. ledger 계약 밖 입력 안내.** `tokenstats-ledger`가 run 디렉터리에서 세그먼트형
흔적(글롭 `*_seg*.json`)을 감지하면 stderr 1줄 경고를 낸다: 이 run은 하네스 원장
방식으로 보이며, 재생성 원장은 트랜스크립트 기준 main/total 구조가 된다는 안내.
**동작·산출물은 불변** — 안내만 추가. 종료코드도 불변.

### 5. /token-stats 스킬 갱신

- "CLI 4종" → 5종(`kiro-stats` 포함)으로 갱신.
- 대상 확인(질문 1) 단계에 분기 추가: 분석 대상이 Kiro CLI 대화(SQLite)이면
  `.claude/skills/kiro-stats/SKILL.md` 절차로 라우팅한다.
- 실행 규칙에 `[paths]` 프로파일 활용을 반영(반복 분석 시 프로파일에 경로를 넣어주는
  것을 권장하는 한 줄).

### 6. 문서 동기화

- README: kiro-stats 절에 "단계 표는 MD에도 렌더되며 bedrock 모드에서만 비용 열이
  붙는다" 명시(1번과 동기), 첫 실행 절 개편(3번), `[paths]`·`--version` 소개(4번),
  스킬 2종 안내(2·5번).
- `docs/profile-schema.md`: `[paths]` 섹션.
- `CLAUDE.md`: 변경 없음(안전그물·산문 금지 원칙 그대로).

## 비목표

- token-stats/stage-stats 리포트 본문·수치 변경 없음. 특히 리포트 헤더의
  `tools/token_stats.py` 문구는 **불변** — legacy 골든과의 byte-parity 계약이다.
- 리포트에 해석 산문 추가 금지(도구는 수치·표만 — CLAUDE.md 원칙).
- `tokenstats-narrate` 무변경.
- kiro-stats JSON 스키마 무변경(렌더만 추가).
- 별도 전역 설정파일(`~/.config/...`) 도입하지 않음 — 프로파일이 설정의 정본.

## E2E / 수용 테스트 명세

기존 스위트(197 passed + 골든)는 전부 green 유지가 전제다. 신규는 전부 설치된
CLI/모듈을 서브프로세스로 구동하는 블랙박스 수준(이 저장소의 기존 E2E 관례)으로 쓴다.

| ID | 시나리오 | 기대 |
|---|---|---|
| E2E-U1 | bedrock fixture로 `kiro-stats` 실행 | MD에 단계 표 + `cost_usd`/`out_tokens` 열(수치는 JSON과 동일 값) |
| E2E-U2 | plan fixture | MD에 단계 표(이름 행)는 있고 `$`·`cost_usd`·토큰 열은 부재 — 기존 음성통제 그대로 통과 |
| E2E-U3 | mixed fixture | E2E-U2와 동일한 억제 + `mixed_billing_modes` 경고 유지 |
| E2E-U4 | `[paths]`만 있는 프로파일 TOML로 `token-stats --profile p.toml` 단독 실행 | exit 0, out/json 생성. 상대경로가 TOML 위치 기준으로 해석됨 |
| E2E-U5 | `[paths]`와 CLI 인자 동시 지정 | CLI 인자가 이긴다 |
| E2E-U6 | `[paths]` 일부 키 누락 + CLI 인자도 없음 | 기존과 동일한 에러 경로(회귀 없음) |
| E2E-U7 | 5개 CLI 각각 `--version` | exit 0 + 패키지 버전 문자열 |
| E2E-U8 | 세그먼트형 흔적이 있는 run으로 `tokenstats-ledger` | stderr에 안내 1줄, 산출 원장·종료코드는 기존과 동일 |
| E2E-U9 | 트랜스크립트형 run(세션1) | 안내 없음 — parity 테스트(REQ-037) 불변 통과 |
| E2E-U10 | `stage-stats`/`kiro-stats`에서도 `[paths]` 적용 | 각 CLI가 자기 키만 사용, 모르는 키 무시 |

스킬 2종(신설 kiro-stats 스킬, /token-stats 갱신)은 산문 지시서라 자동 E2E가
불가하다 — 다음으로 대체하고 이 사실을 plan에 명시한다: ① 프론트매터/구조 lint,
② 프로젝트 컨텍스트 없는 신선한 서브에이전트가 SKILL.md만 보고 픽스처 DB 분석을
끝까지 수행하는 워크스루 1회.

## 리스크와 완화

- **kiro MD 렌더 변경이 음성통제를 깨뜨릴 위험** → E2E-U2/U3이 기존 테스트와 함께
  이중으로 잠근다. 수치 열은 문자열 조립 단계에서 모드 분기(열 헤더 자체를 만들지
  않음)로 구현해 "빈 칸 렌더"류 누출을 차단.
- **`[paths]` 도입이 기존 호출을 바꿀 위험** → 키 부재 시 동작이 기존과 바이트
  동일해야 한다(E2E-U6). 내장 프로파일 무변경.
- **골든 파장** → 리포트 본문 변경은 kiro MD뿐이고 kiro 골든은 없다. token-stats/
  stage-stats 골든 대상 출력은 건드리지 않는다.
