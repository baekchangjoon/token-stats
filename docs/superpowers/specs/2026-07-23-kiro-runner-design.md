# Kiro 실험 실행 러너 설계 (서브프로젝트 2)

> 상위: token-stats를 AWS Kiro CLI에 적용하는 2-서브프로젝트 분해의 두 번째.
> 서브프로젝트 1(분석기 `kiro-stats`)은 완료·머지됨(PR #7, origin/main).
> 이 문서는 그 분석기가 소비할 원장을 **실제 kiro-cli 실행**으로 생산하는 러너를 설계한다.
> **개정 이력:** 3-벤더 design 리뷰(Claude/Gemini/Cursor) 반영 — linker 오조인·크레딧
> 헤드리스 부재 가능성·subagent 크레딧 중복·암 순도·스키마 충돌을 봉합.

## 0. 배경 · 연구 질문 · 미확인 전제

서브프로젝트 1의 분석기는 fixture로만 검증됐다(크레딧 0). 실제 Kiro 데이터가 아직 없다.
이 서브프로젝트는 실제 `kiro-cli`를 프롬프트로 헤드리스 구동해 실험을 돌리고 원장을 생산한다.

**연구 질문:** Kiro에서 **flat(직접 수행)** 대 **subagent_per_endpoint(엔드포인트당 서브에이전트
위임)** 2암을 비교해 — *위임이 비용(chars·구조, 가능하면 크레딧)·단계구조를 어떻게 바꾸는가?*

**실현가능성(실측 확인, kiro-cli v2.13.1):**
- `kiro-cli chat "<INPUT>" --no-interactive --trust-all-tools --model <M> --agent <A>`가
  비대화식·도구자동신뢰로 실행된다. 에이전트는 `execute_bash`로 마커를 echo, `fs_write`로
  산출물을 쓴다(서브프로젝트 1 리더가 Bash/Write로 번역).
- `--trust-tools=<집합>`으로 **특정 도구만 신뢰** 가능(빈 값=전부 불신). → flat 암 순도 가드에 사용.
- 대화는 전역 SQLite(`~/Library/Application Support/kiro-cli/data.sqlite3`) `conversations_v2`에
  **cwd(프로젝트 경로)를 key로** 저장. PK=(key, conversation_id) — **동일 cwd에 여러 대화 공존**.
  `created_at`/`updated_at`은 **epoch 밀리초**(실측: 1784621027581).
- 로컬 과금모드는 **plan_credit**(rate_unit="Credit", model_id="auto") — 실측.

**크레딧 헤드리스 캡처 — 실측으로 확정됨(프로브 1런, 0.04 크레딧 소비):**
`kiro-cli chat "<prompt>" --no-interactive`의 **stderr**에 정확히
` ▸ Credits: 0.04 • Time: 2s`가 (ANSI 색코드로 감싸여) 나온다. ANSI escape를 제거한 뒤
정규식 `▸\s*Credits?:\s*([0-9]+\.?[0-9]*)`로 `0.04`가 매칭됨(실측 검증). 대화는 SQLite에
저장되고(대화수 10→11), value에 프롬프트 문자열이 포함돼 **run_id 내용 매칭이 성립**하며,
`updated_at`은 ms(1784768760676), 토큰 필드는 전부 null(plan_credit 확정). → 리뷰 I4의
"헤드리스 크레딧 부재 가능" 우려는 실측으로 해소. 그럼에도 §1은 chars를 1차 신호로 두어
크레딧 파싱이 실패하는 예외(형식 변화 등)에도 실험이 무너지지 않게 한다(방어적 설계).

**크레딧은 per-prompt 값 — 동시성에도 오염 안 됨(강한 대비 프로브로 확정):** A(bash `sleep 90`+ls,
저비용·장시간)를 먼저 띄우고 그 창 안에서 B(고비용 에세이, 단독 0.43)를 겹쳐 실행했다. B는 A가
도는 동안 완료(0.41 소비)했는데도 **A footer는 0.07(자기 비용)만** 나왔다 — 잔액 델타였다면
A≈0.48로 부풀 것. 즉 footer 크레딧은 그 요청의 서버 계산 비용이지 실행 창의 계좌 잔액 델타가
아니다. "A가 도는 동안 B가 소비하면 A footer가 합산된다"는 가설은 **결정적으로 반증됨**.
(그래도 순차 실행은 §7 (1) 산출물 충돌 때문에 유지.)

**남은 미확인 전제 (구현 첫 task = 프로브가 확정, §10 역전파 대상):**
1. **use_subagent가 `--no-interactive`에서 동작하는가** — subagent 암의 전제. 안 되면 실험 재정의.
   (크레딧·링크·토큰 전제는 위에서 실측 확정 완료.)

## 1. 비용 신호 설계 (리뷰 I4 봉합 — 이 서브프로젝트의 핵심 판단)

plan_credit 모드는 토큰을 SQLite에 저장하지 않고(서브프로젝트 1 실측), 크레딧도 헤드리스로
못 얻을 수 있다(§0.2). 따라서 비용 비교를 크레딧에만 걸면 실험이 무너진다. **재구성:**

- **1차 비용신호 = chars + 구조 (러너가 직접 실측, 항상 가능).** `context_*_chars`(프롬프트에서),
  `output_chars`(에이전트 `fs_write` 산출물 바이트 합), 단계/산출물 구조(분석기가 트랜스크립트에서).
  flat vs subagent 비교는 **이것만으로 성립**한다(연구 질문에 답 가능).
- **2차 비용신호 = 크레딧 (실측 확정 — §0 프로브).** 헤드리스 stderr에서 캡처 가능함이
  확인됐다(` ▸ Credits: 0.04 • Time: 2s`). 파싱은 ANSI 제거 후 정규식. 파싱 실패/형식 변화 등
  예외 시 **`credits=null` + limit `credit_capture_unavailable_headless`**로 정직 표기 —
  이 경우에도 1차 신호(chars)로 실험은 성립한다.
- 토큰은 plan_credit이라 애초에 없음(서브프로젝트 1 정직 게이트가 렌더 억제).

## 2. 범위 · 비범위

**범위:** 실험 설정 → 프롬프트 합성 → kiro-cli 헤드리스 구동 → 대화 링크(내용 기반) → chars 실측
+ 크레딧 best-effort → 정본 원장 생산. 콘솔 스크립트 `kiro-run`.

**비범위:** 분석·리포트(서브프로젝트 1 `kiro-stats`). SUT 준비(사용자가 `--sut`로 클론 제공).
bedrock_token 실행(로컬은 plan_credit만). 인과 해석 산문(`docs/reports/`).

## 3. 아키텍처 (단위 · 경계 · 인터페이스)

| 단위 | 파일 | 책임 | 인터페이스(핵심) |
|---|---|---|---|
| 실험 설정 | `tokenstats/runner/experiment.py` | TOML→Experiment 로드·검증 | `load_experiment(path) -> Experiment` |
| 프롬프트 합성 | `tokenstats/runner/prompt_builder.py` | 설정+런 파라미터→프롬프트(마커+RUN_ID+토폴로지) | `build_prompt(exp, arm, endpoints, run_id) -> str` |
| kiro 구동 | `tokenstats/runner/kiro_runner.py` | subprocess 실행·캡처·크레딧 파싱(best-effort)·타이밍 | `run_once(prompt, arm, cwd, *, invoker, timeout_s) -> RunResult` |
| 대화 링크 | `tokenstats/runner/linker.py` | run_id **내용 매칭**으로 conversation_id 확보(+재시도) | `link_conversation(db_path, project_key, run_id, *, retries) -> LinkResult` |
| 원장 기록 | `tokenstats/runner/ledger_writer.py` | RunResult+Link→정본 원장 행(들) | `rows_for(run, link, arm, endpoints) -> list[dict]` |
| 오케스트레이션 | `tokenstats/runner/orchestrator.py` | 암×EP×rep 루프, 원장 조립 | `run_experiment(exp, matrix, db_path, sut, *, invoker, dry_run) -> LedgerBundle` |
| CLI | `tokenstats/cli_kiro_run.py` | 인자·비용게이트·`--dry-run`·원장 출력 | `main(argv) -> int` (console `kiro-run`) |

**핵심 이음새 — `invoker`:** `run_once`는 실제 subprocess 호출을 `invoker`(호출가능)로 주입받는다.
기본 invoker는 실제 `kiro-cli`를 부르고, 테스트/`--dry-run`은 **가짜 invoker**(마커+RUN_ID echo,
(선택)크레딧 라인, fixture SQLite에 대화 write)를 주입한다. 전 파이프라인을 **크레딧 0**으로
E2E 테스트 가능(서브프로젝트 1 fixture 철학 계승).

### 3.1 데이터 타입 스케치 (plan 분해용 — 리뷰 I13)

```python
@dataclass(frozen=True)
class Arm:            name:str; topology:str; model:str|None; agent:str|None; effort:str|None
@dataclass(frozen=True)
class Experiment:     name:str; arms:list[Arm]; model:str; sut_hint:str; est_credits_per_run:float;
                     timeout_s:int;                                   # kiro-cli 런 타임아웃(기본 1800)
                     execution:str; max_parallel:int                 # 'sequential'(기본)|'parallel'; 병렬 동시성 상한
@dataclass(frozen=True)
class RunResult:      run_id:str; arm:str; endpoints:list[str]; ts_start_ms:int; ts_end_ms:int;
                     stdout:str; stderr:str; returncode:int; credits:float|None;
                     output_chars:int; context_shared_chars:int; context_variable_chars:int;
                     used_subagent:bool; warnings:list[str]         # used_subagent=사후 트랜스크립트 검사
@dataclass(frozen=True)
class LinkResult:     conversation_id:str|None; ambiguous:bool; warning:str|None
LedgerBundle = {"rows": list[dict], "warnings": list[str], "failures": list[dict]}
```

## 4. 데이터 흐름

```
experiment.toml + matrix(암·endpoint_set·rep) + --sut(cwd) + --db(SQLite)
 └ orchestrator: 각 (arm, endpoint_set, rep) 셀에 대해 → run_id 생성(arm-<n>-r<rep>)
    ├ prompt_builder: 마커 프로토콜 + `echo "LEGACY_RUN_ID <run_id>"` + 토폴로지 지시 합성
    ├ kiro_runner.run_once(invoker):
    │    invoker → (실) kiro-cli chat "<prompt>" --no-interactive
    │              flat 암: --trust-tools=<use_subagent 제외 집합>  |  subagent 암: --trust-all-tools
    │              (cwd=SUT), 타임아웃 timeout_s
    │    ← stdout/stderr/rc/시간; 크레딧 파싱(best-effort, 부재=None); output_chars=산출물 바이트;
    │      used_subagent=stdout/트랜스크립트에 Task/use_subagent tool_use 유무
    ├ linker.link_conversation(db, cwd_key, run_id):
    │    SQLite에서 value에 run_id 문자열을 **포함**하는 대화를 찾음(내용 매칭) — 타임스탬프만
    │    신뢰 안 함. 없으면 최대 retries회 짧은 백오프로 재시도(flush lag 대응). 다수면 ambiguous+warning.
    └ ledger_writer.rows_for: 정본 원장 행 (flat=orchestrator 1행; subagent=orchestrator+role=subagent 행들)
 └ LedgerBundle → --out 경로에 run_ledger 기록(overwrite)
→ (별도) kiro-stats --db … --ledger <out> --endpoints <같은 json> : 서브프로젝트 1이 분석
```

## 5. 실험 설정 계약 (`experiment.toml`)

```toml
name = "kiro-flat-vs-subagent"
sut_hint = "Java/Spring — 빌드 체계는 에이전트가 탐지"
model = "auto"
est_credits_per_run = 0.05          # 비용 게이트 추정 기준(첫 실런 후 보정 — §9)
timeout_s = 1800                    # kiro-cli 런 기본 타임아웃
execution = "sequential"            # "sequential"(기본) | "parallel"
max_parallel = 2                    # execution="parallel" 동시 실행 상한(기본 2=실측값; 3+는 프로브 후)

[[arms]]
name = "flat"
topology = "flat"                   # 직접 순차 수행, 위임 금지 (프롬프트 + --trust-tools 하드가드)

[[arms]]
name = "subagent_per_endpoint"
topology = "subagent_per_endpoint"  # 엔드포인트당 use_subagent 위임 지시
```

- **엔드포인트 주입:** 실행 시 `--endpoints <json> --n <key>`(기본 `n1`, 서브프로젝트 1
  `endpoints.json`의 `n1`/`n8` 키 — kiro-stats는 `n8`을 읽으므로 분석 시 동일 파일·동일 키 전달).
  기본 슬라이스: 지정 키의 **상위 3 엔드포인트**(비용 절감).
- **`variant`는 닫힌 enum이 아니라 자유 라벨**(서브프로젝트 1 `ledger_view`가 그룹키로만 사용).
  이 실험은 `flat`/`subagent_per_endpoint` 2종을 새로 명명(설계 §4의 예시 enum과 무관).
- **검증:** 알 수 없는 topology, 빈 arms, 중복 name, **알 수 없는 `execution` 값, `max_parallel<=0`**
  → `ExperimentError`(exit 2, 정직한 진단 — 조용한 폴백 금지).

### 5.1 프롬프트 토폴로지 지시 템플릿 (인라인 — 리뷰 I11)

`prompt_builder`가 아래 골격을 합성한다(LEGACY 마커 규약은 서브프로젝트 1 도메인 기본값).

- **공통 머리말:** 대상 SUT 설명(sut_hint), 엔드포인트 표, 산출물 요구(엔드포인트별 RestAssured
  블랙박스 테스트 + 전처리 SQL + WireMock 스텁), 그리고 **계측 지시**:
  - 런 시작 직후 정확히 한 줄: `echo "LEGACY_RUN_ID <run_id>"` (linker 내용 매칭용).
  - 각 단계 시작 직전: `echo "LEGACY_STAGE_BEGIN <단계> <대상>"` (단계∈prestep|step1|step0|step2|
    step2b|step3|step4|step5; 대상=GLOBAL 또는 "<METHOD> <path>"). 저작(테스트/spec write)은 step4.
- **flat 토폴로지 규칙:** "서브에이전트 위임 툴(use_subagent/Task)을 사용하지 마라. 전 단계를 네가
  직접 순서대로 수행하라." (+ 런타임은 `--trust-tools`로 use_subagent를 **하드 배제**.)
- **subagent_per_endpoint 규칙:** "각 엔드포인트의 단계 작업을 use_subagent로 **엔드포인트당 하나의
  서브에이전트에 위임**하라. 오케스트레이터는 위임·수합만 한다."

## 6. 원장 계약 (서브프로젝트 1 정본 준수 + 드리프트 가드)

`ledger_writer`는 서브프로젝트 1 설계 §4 정본 스키마를 **그대로** 생산한다. 필드: `schema_version:1,
run_id, variant, role, stage, agent_name, model_requested, model_resolved, endpoints,
endpoint_count, ts_start_epoch, ts_end_epoch, context_shared_chars, context_variable_chars,
output_chars, credits_reported, input_tokens/output_tokens/cache_*_tokens(=null), notes,
conversation_id, credits`.

- **chars 채움(리뷰 I6):** `context_shared_chars`=암 공통 프롬프트 머리말 길이;
  `context_variable_chars`=엔드포인트별 가변부 길이; `output_chars`=에이전트 `fs_write` 산출물
  바이트 합(트랜스크립트 Write 블록에서). 측정 불가한 값은 `null`(0으로 뭉개지 않음).
- **stage:** 러너 행의 `stage`는 보통 `null` — **단계 귀속은 분석기 marker view가 트랜스크립트에서**
  한다(러너는 마커를 프롬프트로 지시할 뿐).
- **credits(리뷰 I2 — 중복집계 방지):** plan_credit 런의 총 크레딧은 **orchestrator 행에만** 기입.
  **role=subagent 행의 `credits`는 반드시 `null`** (서브프로젝트 1 `ledger_view`는 `credits!=None`
  행을 role 무관하게 median에 넣으므로, subagent 행이 총합을 반복하면 왜곡됨 — 실측 확인). 크레딧
  부재 시 orchestrator 행도 `null` + limit.
- **subagent 행 endpoints(리뷰 I2):** 그 서브에이전트가 **위임받은 단일 엔드포인트**(오케스트레이터
  전체 목록 아님). `agent_name`=서브에이전트 식별자.
- **conversation_id:** linker가 내용 매칭으로 확보. 실패/모호 시 `null` + warning(조용한 드롭 금지).
- **subagent 조인 카디널리티:** 첫 프로브가 확정. (a) 서브에이전트가 별도 대화면 그 고유
  conversation_id. (b) 중첩이면 오케스트레이터 conversation_id 공유. 서브프로젝트 1 조인이 두 경우 처리.
- **파일명/스키마 충돌 가드(리뷰 I5):** 기존 token-stats `run_ledger.jsonl`(필드 `unit`/`cost_usd`/
  `n`)과 스키마가 다르다. 러너 기본 출력명은 **`kiro_run_ledger.jsonl`**로 구분하고, 모든 행에
  `schema_version:1`을 넣는다. (서브프로젝트 1 kiro-stats는 이 스키마를 읽는다.)

## 7. 실행 모델 · 에러 처리 · 정직 게이트

- **실행 모드 (순차 기본 · 병렬 옵션):** orchestrator는 `execution` 설정에 따라 셀을 구동한다.
  귀속 안전성의 실측 근거: 크레딧은 per-prompt(§0 — 동시라도 값 오염 없음), stderr는 프로세스별
  분리, 링크는 run_id 내용매칭. **식별된 병렬 위험은 세 가지**(추가 위험도 계속 검토): (1) 공유 SUT
  `fs_write` 충돌, (2) 전역 SQLite 동시 write 경합, (3) 격리 사본 lifecycle(고아 worktree 누적).
  - **`sequential`(기본):** 셀을 한 번에 하나씩. 각 런 전 공유 `--sut`를 클린 리셋(git repo면
    `git -C <sut> checkout -- . && git -C <sut> clean -fd`; 아니면 스냅샷 복원). 가장 단순·안전.
  - **`parallel`:** 최대 `max_parallel`개를 동시 구동. **각 런은 격리된 SUT 작업 사본(별도 cwd)**
    에서 돈다 — git repo면 `git worktree add`(싸다, .git 공유), 아니면 디렉터리 복사. 격리 cwd라
    (1) fs_write 충돌이 없고, SQLite에서 **런별 project_key가 달라** 링크가 더 깨끗하다.
- **(위험 2) SQLite 경합:** 여러 kiro-cli가 전역 DB에 동시 write하나, 실측상 2-way 동시 실행이
  둘 다 성공(대화 저장, exit 0). `max_parallel` **기본 2**(실측된 값 — 3+는 3-way 프로브로 확인
  후 상향, "측정한 것만 주장" 규율), SQLITE_BUSY 등 관측 시 그 런을 재시도/failures로 처리.
- **(위험 3) 격리 사본 정리(REQ-027):** 런별 사본/worktree는 성공·실패·타임아웃 등 **모든 종료
  경로에서 teardown**(worktree remove / 사본 삭제)하고, 오케스트레이터 시작 시 이전 세션의 고아
  사본을 prune(`git worktree prune` / 접두어 스윕)한다 — 고아 worktree가 같은 경로 재사용 런의
  `worktree add`를 실패시키기 때문(dev-workflow "테스트 자원 정리" 규율).
- **SUT 준비 실패:** 순차 리셋 또는 병렬 사본 생성이 실패하면 그 런을 시도하지 않고 `failures[]`에
  사유 기록(다음 런 계속).
- **비용 확인 게이트(비가역·자금 — 리뷰 I8/I10):** 실 invoker 실런은 CLI가 **예상 크레딧 =
  `실행런수 × est_credits_per_run` → `[lo,hi]`(±50%)와 런수·암을 stderr에 출력**하고, `--yes`
  없이는 실행하지 않는다(종료코드 3=미확인 게이트). `--dry-run`은 가짜 invoker로 크레딧 0.
  첫 실런 1회 뒤 실측 크레딧으로 `est_credits_per_run`을 보정하고 **나머지 실행 전 재확인**한다.
- **암 순도(리뷰 I3):** flat 암은 `--trust-tools`로 use_subagent 하드 배제 + 사후 트랜스크립트에
  Task/use_subagent tool_use가 있으면 `used_subagent=True` → notes/warnings에 "arm_purity_violation".
- kiro-cli 비0 종료/타임아웃(`timeout_s`, 기본 1800) → 그 런을 `failures[]`+원장 notes에 사유 기록
  (조용한 누락 금지), 후속 런 계속, 실패율 요약 보고.
- 크레딧/대화 링크 부재 → §6대로 null + warning/limit.
- SUT 경로 부재·설정 손상·db 경로 부재 → 종료코드 2 + 진단(서브프로젝트 1 CLI 규약).
- **원장 출력:** `--out` 경로에 **overwrite**(실험 1회 = 원장 1개). append 아님(중복 run_id 모호성 회피).

## 8. E2E / 수용 테스트 (완료 정의 · 이중 루프 외부 루프)

모두 **가짜 invoker + fixture SQLite로 크레딧 0** 검증. 실 kiro-cli 실런은 별도 최종 검증(§9).

- **E2E-1 (파이프라인 관통):** 가짜 invoker(마커≥3 + LEGACY_RUN_ID echo + fixture SQLite에 대화
  write)로 flat 1암 3EP 런 → 유효 `kiro_run_ledger.jsonl` → 그 원장+fixture db를 **서브프로젝트 1
  `kiro-stats`가 종료코드 0으로 분석**하고 그 대화가 리포트에 나타남.
- **E2E-2 (크레딧 캡처):** invoker stderr에 크레딧 라인이 있으면 orchestrator 행 `credits`가 그 값.
- **E2E-3 (크레딧 부재 정직):** 크레딧 라인이 없으면 `credits=null` + limit `credit_capture_
  unavailable_headless`, 트레이스백 없음.
- **E2E-4 (subagent 원장 형태 + 값):** subagent_per_endpoint 암이 orchestrator + role=subagent
  행(들)을 emit; **subagent 행 credits=null**(중복집계 방지); subagent 행 endpoints=위임받은 단일
  EP; conversation_id 카디널리티가 프로브 확정 케이스대로.
- **E2E-5 (링크: 내용 매칭 + 실패 정직):** linker가 run_id를 **포함하는** 대화를 매칭(같은 cwd의
  다른 run_id 대화가 있어도 오조인 안 함); 대상 대화가 없으면 재시도 후 `conversation_id=null` +
  warning(조용한 드롭 금지); 다수 매칭 시 ambiguous+warning.
- **E2E-6 (암 순도):** flat 트랜스크립트에 use_subagent가 있으면 `used_subagent=True` + notes에
  "arm_purity_violation" 기록(조용히 넘기지 않음).
- **E2E-7 (비용 게이트):** `--yes` 없이 실 invoker 경로 요청 시 실행 거부 + 예상 크레딧 출력,
  종료코드 3(실제 kiro-cli 미호출). `--dry-run`은 게이트 없이 통과(크레딧 0).
- **E2E-8 (원장 스키마 계약):** 생성된 행이 서브프로젝트 1 정본 필드셋·타입과 일치하고
  `schema_version==1`; 기본 출력명이 `kiro_run_ledger.jsonl`.
- **E2E-9 (epoch 단위):** linker/원장의 시간이 **ms**로 일관(SQLite ms와 비교 시 단위 변환 정확).
- **E2E-10 (실패·타임아웃·입력 검증):** invoker 비0 종료/타임아웃 런이 failures[]+원장(측정 불가
  지표 null+notes)에 기록되고 후속 런 계속; --sut/--db/--endpoints/experiment.toml 부재·손상 →
  종료코드 2 + 진단(트레이스백 아님).
- **E2E-11 (병렬 격리 + 정리):** execution=parallel에서 동시 실행되는 런들이 서로 다른 격리
  cwd(사본)를 받아 동시 실행 수가 max_parallel을 넘지 않고, 각 런 output_chars가 다른 런 산출물에
  오염되지 않으며(각자 사본 집계), 링크가 런별 project_key로 정확히 귀속되고, **각 격리 사본이
  성공·실패 종료 후 teardown되며 시작 시 고아가 prune된다**. (가짜 invoker + fixture SQLite.)

**완료 정의:** E2E-1~11 전부 green(크레딧 0) + 요구사항 매트릭스 100%(requirements-spec이 REQ-001~
027 매트릭스 생성, REQ-023은 🔵 deferred → 분모 26). 실런(§9)은 그 다음.

## 9. 실런 계획 (완료 정의 이후 · 비용 게이트 뒤)

기본 매트릭스 셀 = **(arm, endpoint_set, rep)**. 기본: **2암 × endpoint_set(상위 3 EP) × 1rep =
2 런**(리뷰 I8 — 3EP를 한 런에 넣는 단일 대화, EP당 독립 런 아님). 비용 게이트가
`2 × est_credits_per_run`을 출력 → `--yes` 확인 → **첫 프로브 1런**으로 (i) use_subagent 헤드리스
동작, (ii) 크레딧 관측 가능 여부, (iii) 링크 내용 매칭을 실측 확정하고 `est_credits_per_run` 보정 →
**재확인 후** 나머지 실행. 결과 원장을 `kiro-stats`로 분석해 flat vs subagent를 chars·구조(+가능 시
크레딧)로 비교. 규모 확장은 결과 보고 후 결정.

## 10. 범위 확장 역전파 (요구사항명세와 연동)

첫 프로브가 §0.2(크레딧 부재)·subagent 미지원·크레딧 형식 차이·링크 실패 패턴을 밝히면 STOP →
이 spec + 요구사항 갱신 → 해당 E2E 조정 → plan task 확장 → 재개. 즉흥 phase 금지. 갱신부는
design 리뷰 재실행(변경 부분만).
