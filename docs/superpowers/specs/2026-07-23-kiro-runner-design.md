# Kiro 실험 실행 러너 설계 (서브프로젝트 2)

> 상위: token-stats를 AWS Kiro CLI에 적용하는 2-서브프로젝트 분해의 두 번째.
> 서브프로젝트 1(분석기 `kiro-stats`)은 완료·머지됨(PR #7, origin/main).
> 이 문서는 그 분석기가 소비할 `run_ledger.jsonl`을 **실제 kiro-cli 실행**으로 생산하는
> 러너를 설계한다.

## 0. 배경 · 연구 질문

서브프로젝트 1의 분석기는 fixture로만 검증됐다(크레딧 0). 실제 Kiro 데이터가 아직 없다.
이 서브프로젝트는 실제 `kiro-cli`를 프롬프트로 헤드리스 구동해 실험을 돌리고, 각 런의
**크레딧을 런타임 stderr에서 캡처**(SQLite엔 미저장)해 원장을 생산한다.

**연구 질문:** Kiro에서 **flat(직접 수행)** 대 **subagent_per_endpoint(엔드포인트당
서브에이전트 위임)** 2암을 비교해 — *위임이 크레딧/토큰/단계구조를 어떻게 바꾸는가?*
서브프로젝트 1이 "주 타깃"으로 만든 subagent 조인(use_subagent→Task, 중첩/별도
conversation_id)을 실데이터로 실증한다.

**실현가능성(확인됨):** `kiro-cli chat "<INPUT>" --no-interactive --trust-all-tools
--model <M> --agent <A>`가 비대화식·도구자동신뢰로 실행된다. 에이전트는 `execute_bash`로
LEGACY 마커를 echo하고 `fs_write`로 산출물을 쓴다 — 서브프로젝트 1 리더가 이미 이 두 도구를
캐논(Bash/Write)으로 번역한다. 대화는 전역 SQLite(`~/Library/Application Support/kiro-cli/
data.sqlite3`)에 **cwd(프로젝트 경로)를 키로** 저장된다.

**미확인(첫 구현 task가 프로브로 확정):** `--no-interactive`에서 `use_subagent`(서브에이전트
위임)가 동작하는가. 안 되면 그 자리에서 실험 정의를 재조정(§9 역전파).

## 1. 범위 · 비범위

**범위:** 실험 설정 → 프롬프트 합성 → kiro-cli 헤드리스 구동 → 크레딧 캡처 → 대화 링크 →
정본 원장 생산 → (분석은 서브프로젝트 1 `kiro-stats`에 위임). 콘솔 스크립트 `kiro-run`.

**비범위:** 분석·리포트(서브프로젝트 1). SUT 준비(사용자가 `--sut`로 클론 경로 제공).
bedrock_token 모드 실행(로컬은 plan_credit만 — bedrock은 fixture/추론으로만 둠). 실험
결과의 인과 해석 산문(별도 `docs/reports/`).

## 2. 아키텍처 (단위 · 경계 · 인터페이스)

작은 단위, 명확한 경계, import 가능한 라이브러리 코드(진입점은 CLI 하나).

| 단위 | 파일 | 책임 | 인터페이스(핵심) |
|---|---|---|---|
| 실험 설정 | `tokenstats/runner/experiment.py` | TOML→Experiment 로드·검증 | `load_experiment(path) -> Experiment` |
| 프롬프트 합성 | `tokenstats/runner/prompt_builder.py` | 설정+런 파라미터→프롬프트 문자열 | `build_prompt(exp, arm, endpoints, run_id) -> str` |
| kiro 구동 | `tokenstats/runner/kiro_runner.py` | subprocess 실행·캡처·크레딧 파싱·타이밍 | `run_once(prompt, arm, cwd, *, invoker) -> RunResult` |
| 대화 링크 | `tokenstats/runner/linker.py` | 런 후 SQLite에서 conversation_id 확보 | `link_conversation(db, project_key, since_epoch) -> str \| None` |
| 원장 기록 | `tokenstats/runner/ledger_writer.py` | RunResult→정본 원장 행(들) | `rows_for(run, link, arm) -> list[dict]` |
| 오케스트레이션 | `tokenstats/runner/orchestrator.py` | 암×EP×rep 루프, 원장 조립 | `run_experiment(exp, matrix, *, invoker, dry_run) -> LedgerBundle` |
| CLI | `tokenstats/cli_kiro_run.py` | 인자·비용게이트·`--dry-run`·원장 출력 | `main(argv) -> int` (console `kiro-run`) |

**핵심 이음새 — `invoker`:** `kiro_runner.run_once`는 실제 subprocess 호출을 `invoker`
(호출가능 객체)로 주입받는다. 기본 invoker는 실제 `kiro-cli`를 부르고, 테스트/`--dry-run`은
**가짜 invoker**(마커+크레딧 라인 emit, fixture SQLite에 대화 write)를 주입한다. 이 이음새가
전 파이프라인을 **크레딧 0**으로 E2E 테스트 가능하게 한다(서브프로젝트 1의 fixture 철학 계승).

## 3. 데이터 흐름

```
experiment.toml + matrix(암·EP·rep)
   └─ orchestrator: 각 (arm, endpoints, rep)에 대해
        ├─ prompt_builder: LEGACY 마커 프로토콜 내장 프롬프트 합성
        ├─ kiro_runner.run_once(invoker):
        │     invoker → kiro-cli chat "<prompt>" --no-interactive --trust-all-tools …  (cwd=SUT)
        │     ← stdout(마커·산출물 로그), stderr(크레딧), 종료코드, 소요시간
        │     크레딧 파싱: "▸ Credits: <float>" (부재 시 None + warning)
        ├─ linker.link_conversation(db, cwd_key, ts_start): 최신 대화 → conversation_id
        └─ ledger_writer.rows_for: 정본 원장 행 (subagent 암은 orchestrator+subagent 행)
   └─ LedgerBundle → run_ledger.jsonl 기록
→ (별도) kiro-stats --db … --ledger run_ledger.jsonl … : 서브프로젝트 1이 분석
```

## 4. 실험 설정 계약 (`experiment.toml`)

token-stats 프로파일 철학과 일관 — 실험을 코드에 박지 않고 TOML로 선언.

```toml
name = "kiro-flat-vs-subagent"
sut_hint = "Java/Spring"           # 프롬프트에 들어갈 대상 설명(선택)
model = "auto"                     # 기본 모델(암에서 덮어쓰기 가능)

[[arms]]
name = "flat"
topology = "flat"                  # prompt_builder가 토폴로지 규칙 선택
# model/agent/effort 생략 시 최상위 기본값

[[arms]]
name = "subagent_per_endpoint"
topology = "subagent_per_endpoint" # 엔드포인트당 use_subagent 위임 지시
# agent = "..."                    # 필요 시 kiro 에이전트 지정

# 엔드포인트 목록은 실행 시 --endpoints <json>으로 주입(서브프로젝트 1의 endpoints.json 재사용).
# 단계 체계·마커는 서브프로젝트 1 도메인 기본값(LEGACY)을 그대로 참조.
```

- `topology`가 `subagent_*`면 prompt_builder가 "엔드포인트별 서브에이전트 위임" 지시를,
  `flat`이면 "직접 순차 수행, 위임 금지" 지시를 넣는다(기존 rv3 prompt.md 문구 재사용).
- **검증:** 알 수 없는 topology, 빈 arms, 중복 arm name → `ExperimentError`(정직한 실패).

## 5. 원장 계약 (서브프로젝트 1 정본 준수)

`ledger_writer`는 서브프로젝트 1 설계 §4의 정본 스키마를 **그대로** 생산해야 한다
(드리프트 시 분석기가 깨진다). 필드: `schema_version:1, run_id, variant, role, stage,
agent_name, model_requested, model_resolved, endpoints, endpoint_count, ts_start_epoch,
ts_end_epoch, context_shared_chars, context_variable_chars, output_chars, credits_reported,
input_tokens/output_tokens/cache_*_tokens(=null), notes, conversation_id, credits`.

- `stage`: 러너는 단계 마커를 프롬프트로 지시하지만, **단계 귀속은 분석기(marker view)가
  트랜스크립트에서 한다** — 러너 원장 행의 `stage`는 flat 단일-대화 런에서 보통 `null`
  (분석기가 채움). subagent 암은 orchestrator 행 + role=subagent 행(들)을 emit.
- `credits`: plan_credit 런에서 stderr 캡처값. 부재 시 `null` + warning(**날조 금지**).
- `conversation_id`: linker가 확보. 실패 시 `null` + warning(분석기가 조인 경고로 처리).
- **subagent 조인 카디널리티:** 첫 프로브(§0)가 확정. (a) 서브에이전트가 별도 대화면
  role=subagent 행에 그 고유 conversation_id. (b) 중첩(오케스트레이터 대화 내 use_subagent
  블록)이면 role=subagent 행이 오케스트레이터 conversation_id를 공유. 서브프로젝트 1 조인은
  이미 두 경우를 처리한다.

## 6. 크레딧 캡처 (이 서브프로젝트의 핵심 · fixture가 증명 못 한 것)

plan_credit 모드는 토큰을 SQLite에 저장하지 않고, 크레딧은 런타임에만 노출된다(서브프로젝트
1 실측). 러너는 kiro-cli **stderr**에서 크레딧을 파싱한다.

- 파싱 대상 정규식: `▸\s*Credits?:\s*([0-9]+\.?[0-9]*)` (첫 프로브가 실제 출력으로 확정 —
  형식이 다르면 정규식을 실측에 맞춰 조정하고 spec을 역전파).
- 여러 줄이면 마지막(런 총합)을 취하되, 합/최종 판단은 프로브 결과로 확정.
- **부재/불일치 시 `credits=null` + warning** — 조용한 0 금지(정직 게이트).

## 7. 에러 처리 · 정직 게이트

- **비용 확인 게이트(비가역·자금):** 실제 invoker로의 실런은 CLI가 **암×EP×rep 수와 예상
  크레딧 범위를 stderr에 출력하고 명시적 확인(`--yes` 또는 프롬프트)** 없이는 실행하지
  않는다. `--dry-run`은 가짜 invoker로 크레딧 0.
- kiro-cli 비0 종료/타임아웃 → 그 런을 `notes`에 실패 사유 기록 + 원장에 남기되(조용한
  누락 금지) 후속 런 계속. 실패율을 요약에 보고.
- 크레딧/대화 링크 부재 → §5·§6대로 null + warning.
- SUT 경로 부재·설정 손상 → 종료코드 2 + 진단(서브프로젝트 1 CLI 규약과 동일).

## 8. E2E / 수용 테스트 (완료 정의 · 이중 루프 외부 루프)

모두 **가짜 invoker + fixture SQLite로 크레딧 0**에서 검증(실런 전 완료 정의). 실제 kiro-cli
실런은 별도 최종 검증(§10).

- **E2E-1 (파이프라인 관통):** 가짜 invoker(마커≥3 echo + `▸ Credits: 0.05` + fixture
  SQLite에 대화 write)로 flat 1암 1EP 런 → 유효 `run_ledger.jsonl` 생성 → 그 원장 + fixture
  db를 **서브프로젝트 1 `kiro-stats`가 종료코드 0으로 분석**하고 리포트에 그 대화가 나타남.
- **E2E-2 (크레딧 캡처):** stderr에 크레딧 라인이 있으면 원장 `credits`가 그 값.
- **E2E-3 (크레딧 부재 정직):** stderr에 크레딧 라인이 없으면 `credits=null` + warning,
  트레이스백 없음.
- **E2E-4 (subagent 2암 원장 형태):** subagent_per_endpoint 암이 orchestrator + role=subagent
  행(들)을 emit하고, conversation_id 카디널리티가 프로브 확정 케이스대로 채워짐.
- **E2E-5 (대화 링크 실패 정직):** linker가 대화를 못 찾으면 `conversation_id=null` +
  warning(조용한 드롭 금지).
- **E2E-6 (비용 게이트):** `--yes` 없이 실 invoker 경로를 요청하면 실행 거부 + 예상 비용
  출력, 종료코드 비0(실제 kiro-cli 미호출).
- **E2E-7 (원장 스키마 계약):** 생성된 원장 행이 서브프로젝트 1 정본 필드셋과 일치
  (필드명·타입) — 분석기 계약 드리프트 방지.

**완료 정의:** E2E-1~7 전부 green(크레딧 0) + 요구사항 매트릭스 100%. 실런(§10)은 그 다음.

## 9. 실런 계획 (완료 정의 이후 · 비용 게이트 뒤)

기본 매트릭스: **2암 × 3엔드포인트 × 1rep** (소규모 신호). CLI가 예상 크레딧을 출력하고
확인받은 뒤 실행. 첫 1런으로 크레딧 형식·대화 링크를 실측 보정(§6 역전파 가능성) 후 나머지
구동. 결과 원장을 `kiro-stats`로 분석해 flat vs subagent를 비교. 규모 확장은 결과 보고 후 결정.

## 10. 범위 확장 역전파 (요구사항명세와 연동)

첫 프로브가 subagent 미지원을 밝히거나 크레딧 형식이 예상과 다르면 STOP → 이 spec + 요구사항
갱신 → 해당 E2E 조정 → plan task 확장 → 재개. 즉흥 phase 금지.
