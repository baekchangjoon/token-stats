# kiro 하이브리드 캘리브레이션 요구사항명세

> 출처(design spec): docs/superpowers/specs/2026-08-06-kiro-calibration-design.md
> 완료 정의(DoD): 커버리지 대상 요구사항이 모두 ≥1개의 통과 수용 테스트를 가짐
> (대상 매트릭스 전부 green).
>
> **REQ-ID 네임스페이스**: kiro-calibration 미션. 코드·테스트 인용 시
> `kcal REQ-NNN`(주석·docstring) / **`test_kcal_reqNNN_*`**(테스트명) 접두 관례
> (기존 `test_gen_*`/`test_seg_*`/`test_kc_*` 선례).

## 요구사항 목록

### REQ-001 — ACP 세션 파일 파싱 계약 (`acp_sessions.load_session`)
- 유형: Functional
- 우선순위: Must
- 설명: `load_session(sessions_dir, session_id) -> AcpSession`.
  `AcpSession = {session_id: str, created_at: datetime(UTC), updated_at:
  datetime(UTC), turns: list[AcpTurn]}` — `<id>.jsonl`(kind:
  Prompt/AssistantMessage/ToolResults) + `<id>.json` 메타 파싱, 시각은 UTC
  aware 정규화. AcpTurn = `{index(1기준), prompt_text, tool_calls[{name,
  command, path}], n_tool_uses}`. **write 계열 allow-list는 `{"fs_write"}`**
  (`kiro.py _TOOL_MAP` 선례), **경로 키 우선순위 `input.path` →
  `input.file_path`** — 비-write 도구의 path는 빈 문자열. 깨진 줄·미지 kind는
  카운터(`n_skipped_lines`/`n_unknown_kind`)로 스킵(무크래시). Prompt 0건이면
  빈 turns(무크래시).
- 수용기준:
  - Given 실측 스냅샷 형태의 합성 세션(3턴, name/command/path 혼재, 깨진 줄·
    미지 kind 포함), When load_session, Then 턴 수·tool_calls 필드·카운터
    기대값 일치, 크래시 없음.
  - Given 비-write 도구의 path 인자와 fs_write의 path/file_path 동시 존재
    케이스, When 파싱, Then 비-write는 ""·fs_write는 input.path 우선.
  - Given Prompt 0건 세션, When load_session, Then turns == [] (무크래시).
  - Given 손상 세션이 섞인 입력으로 **kiro-stats 전체 실행**(자동 매칭 경로가
    아닌 명시 세션은 정상본), When 실행, Then exit 0 + 카운터가 리포트·JSON에
    전파 (C-9 — E2E 승격).
- 검증 레벨: integration + E2E black-box (C-9)

### REQ-002 — 세션 목록·메타 파손 방어 (`acp_sessions.list_sessions`)
- 유형: Functional
- 우선순위: Must
- 설명: `list_sessions(dir) -> (metas: [SessionMeta], n_skipped_meta: int)` —
  SessionMeta = (session_id, created_at, updated_at, title,
  session_created_reason). 파싱 실패·필수 필드 누락 메타는 스킵 +
  `n_skipped_meta` 카운트(리포트 머리말·stats.json 블록으로 공시는 REQ-008/009).
- 수용기준:
  - Given 정상 + 파손 메타 혼입 디렉터리, When list_sessions, Then 정상만
    반환 + n_skipped_meta 일치.
- 검증 레벨: integration

### REQ-003 — 명시 세션 조인 (`--acp-session`)
- 유형: Functional
- 우선순위: Must
- 설명: 명시 세션과 원장 레코드를 순서 1:1 조인. **레코드 필터 = `slot ==
  --slot 값 AND provider == "acp"`**(비-acp 레코드 혼재 시 제외 — 조인 수·
  크레딧 오염 방지), ts 오름차순. 세션 파일 부재 → exit 2. 레코드 수 ≠
  Prompt 턴 수 → exit 2 + 수 불일치 사유.
- 수용기준:
  - Given 3턴 세션 + 슬롯 3 acp 레코드, When 실행, Then 조인 성공(절 렌더) (C-1 전제).
  - Given 같은 슬롯에 acp 3건 + claude_code 2건 혼재, When 실행, Then acp만
    조인(성공, 크레딧 오염 없음) (C-18).
  - Given 부재 세션 id, When 실행, Then exit 2 + 사유 (C-3).
  - Given 3턴 세션 + 슬롯 acp 2레코드, When 실행, Then exit 2 + 수 불일치 (C-3).
- 검증 레벨: E2E black-box

### REQ-004 — 자동 매칭
- 유형: Functional
- 우선순위: Must
- 설명: `--acp-session` 미지정 시, 각 후보 세션을 **`load_session`으로 로드해
  턴 수를 산출**하고(그 스냅샷을 채택 후 조인에 그대로 재사용 — 재로드 금지,
  count-then-act 레이스 제거), 후보 = "Prompt 턴 수 == 슬롯 acp 레코드 수"
  AND "[created_at, updated_at] ∩ [min(ts), max(ts)] ≠ ∅(양 끝 포함)".
  유일 → 채택 + 세션 id 공시. **2건+** → exit 2 + 통과 후보 나열(id·시간 창·
  턴 수·reason·title). **0건** → exit 2 + 검사 세션들과 각자의 탈락 사유
  (턴 수 불일치/시간 불겹침/파손) 나열. reason=="subagent" 배제 필터 금지
  (부모 세션도 subagent — 실측). 후보 개별 손상(jsonl·메타)은 스킵+카운터
  (명시 입력과 달리 exit 2 아님).
- 수용기준:
  - Given 유일 후보(+다턴수 세션·시간 밖 세션 혼재), When 실행, Then 채택 +
    id 공시 + 턴 수 필터 정확 적용 (C-4).
  - Given 후보 0건, When 실행, Then exit 2 + 탈락 사유별 나열 (C-5).
  - Given 후보 2건, When 실행, Then exit 2 + 통과 후보 나열(reason 포함) (C-5).
  - Given 파손 메타·파손 jsonl 세션 혼입 + 유일 정상 후보, When 실행, Then
    정상 후보 채택 + 스킵 카운터 공시 (C-13 — E2E).
- 검증 레벨: E2E black-box

### REQ-005 — 턴 분류: 지속형 마커 + rules 폴백 + unclassified
- 유형: Functional
- 우선순위: Must
- 설명: 분류 이벤트(마커: DEFAULT_MARKER_RE 또는 [markers] regex —
  prompt_text·tool_calls[].command 대상; rules: `[marker_sets.<이름>]` 멤버십
  술어 cmd_contains/cmd_regex/path_contains/path_suffix/path_regex/tool_names
  + after_turn)가 구간을 열고 다음 이벤트까지 후속 턴이 라벨 **및 출처
  (마커/rules)를 함께 상속**한다(지속형). 첫 이벤트 이전 턴은 `unclassified`.
  마커 우선, rules 폴백(`[segmentation] acp_marker_set`). path_* 술어는
  write 계열 도구의 path만 대상(REQ-001 계약). **tool_names는 캐논 도구명
  매핑 후 비교**(core/kiro.py _TOOL_MAP 확장 — fs_write→Write·use_subagent→
  Task·execute_bash/shell→Bash). **after_turn은 AcpTurn(Prompt) 1기준
  인덱스**(캐논 시퀀스 아님 — 의도적 이탈, profile-schema에 명시). 규칙
  평가는 segment/rules.py label_turns의 sentinel+any() 패턴 재사용(0-tool_calls
  턴 위치 술어 보장). `subagent_boundary` 선언 시 exit 2 + 사유.
- 수용기준:
  - Given 마커가 첫 턴에만 있는 3턴 세션, When 분류, Then 후속 턴 라벨·출처
    상속 (C-14).
  - Given 마커 없는 턴 + rules 셋(cmd_contains), When 분류, Then rules 분류,
    미매칭 턴 unclassified 행 (C-6).
  - Given `tool_names: ["Write"]` 규칙(캐논명)과 fs_write 호출 턴, When 분류,
    Then 매칭(캐논 매핑 경유). Given `path_suffix: [".md"]` 규칙과 비-write
    도구의 .md path 인자만 있는 턴, When 분류, Then **비매칭**(write 한정
    음성 통제). Given tool_calls가 빈 턴과 `after_turn` 규칙, When 분류,
    Then 위치 술어가 평가된다(sentinel 보장).
  - Given subagent_boundary 포함 셋, When 실행, Then exit 2.
- 검증 레벨: E2E black-box

### REQ-006 — `[segmentation] acp_marker_set` 키 확장
- 유형: Functional
- 우선순위: Must
- 설명: Segmentation dataclass·`_SEGMENTATION_ALLOWED_KEYS`·
  `segmentation_from_toml`에 `acp_marker_set`(str, 선택) 추가 — `mode`/
  `marker_set`과 독립. 미정의 셋 참조 시 exit 2.
- 수용기준:
  - Given 선언 프로파일, When 로드, Then 파싱 성공·값 노출. Given 미정의 셋
    참조, When 실행, Then exit 2.
  - Given 기존 [segmentation] 프로파일(demo 등), When 로드·실행, Then 회귀 없음.
- 검증 레벨: integration + E2E

### REQ-007 — 캘리브레이션 계산
- 유형: Functional
- 우선순위: Must
- 설명: `--calibration-total`은 **유한 양수만 허용**(0·음수·NaN·±Infinity는
  exit 2). 구간별 추정 = total × (구간 credits / 전체 credits). estimate 존재
  진리표(설계 §4): 미지정 → 열·키 전부 부재 / 지정+credits>0 → 렌더, total
  행은 입력값 그대로(반올림 잔차 각주) / 지정+전체 credits==0 → 열·키 부재 +
  사유 1줄.
- 수용기준:
  - Given 손계산 픽스처 + total, When 실행, Then 추정 수치 정확 일치 + 합계
    행 = 입력값 (C-1).
  - Given total 미지정, When 실행, Then 추정 열·estimate 키 전부 부재 (C-2).
  - Given 전 acp 레코드 credits 0 + total, When 실행, Then 추정 생략 + 사유,
    exit 0 (C-11).
  - Given total ∈ {0, -1, nan, inf}, When 실행, Then 각각 exit 2 (C-19).
- 검증 레벨: E2E black-box

### REQ-008 — 리포트 절 렌더·정직 문구·경고
- 유형: Functional
- 우선순위: Must
- 설명: "## kiro 하이브리드 캘리브레이션" 절 — kirocrew 사용량 로그 절 뒤.
  머리말: 방법 1줄·조인 세션 id·attribution 설명·서브에이전트 상속 규칙
  1줄(판정 기준 `name == "use_subagent"` 정확 일치)·"추정은 calibrated —
  실측 아님"·**스킵 카운터 3종(n_skipped_lines/n_unknown_kind/n_skipped_meta)
  공시**. 표 `| 작업 | 턴 수 | credits(measured) | 비율 | kiro-cli 추정(calibrated) |`
  — unclassified 행 라벨은 리터럴 **"unclassified"**, 합계 행. 서브에이전트
  호출 감지 구간 `⚠ 서브에이전트 포함` 표기. unclassified credits 비중 >
  30% → 신뢰도 경고(≤ 30%면 경고 부재). `[stage_schema]` 선언 시 순서·역할
  라벨 적용, 스키마 밖 라벨은 자기 라벨 그대로 스키마 뒤 배치.
- 수용기준:
  - Given C-1 픽스처, When 렌더, Then 절 위치·표 구성·머리말 문구("calibrated"·
    "실측 아님" 리터럴)·열 라벨·스킵 카운터 3종 존재 (C-12, C-9 공시).
  - Given 서브에이전트(use_subagent) 호출 포함 턴, When 렌더, Then ⚠ 표기 (C-15).
  - Given unclassified 비중 > 30% / ≤ 30% 픽스처 각각, When 렌더, Then 경고
    존재 / 부재 (C-16 양·음성).
  - Given [stage_schema] 선언 + 스키마 밖 라벨, When 렌더, Then 순서·역할
    적용 + 뒤 배치 (C-17).
- 검증 레벨: E2E black-box

### REQ-009 — stats.json `kiro_calibration` 블록
- 유형: Functional
- 우선순위: Must
- 설명: `{"attribution": "measured"|"heuristic"(rules 이벤트가 집계 기여 시
  heuristic — 상속 출처 포함, 마커+unclassified만이면 measured),
  "estimate_basis": "calibrated", "session_id", "slot", "n_turns",
  "n_skipped_lines", "n_unknown_kind", "n_skipped_meta",
  "calibration_total": float|없음(진리표), "stages": [...], "unclassified":
  {...}, "total": {...}}`. 미활성 시 키 없음.
- 수용기준:
  - Given C-1 픽스처(마커만), When `--json`, Then 스키마·수치 정확 일치 +
    attribution=="measured".
  - Given rules 폴백이 집계에 기여한 픽스처(상속 포함), When `--json`, Then
    attribution=="heuristic".
  - Given 미활성 실행, When `--json`, Then 키 없음.
- 검증 레벨: E2E black-box

### REQ-010 — CLI 의존 규칙·검사 배치
- 유형: Functional
- 우선순위: Must
- 설명(리뷰 2차 정정 — [paths] 활성화 정합): 구문 검사(파싱 직후, 병합 이전 —
  CLI 인자만으로 판정 가능한 것만): ① CLI `--no-kirocrew` ×
  CLI(`--acp-sessions`|`--kirocrew-usage`) 모순 exit 2. 병합 후 검사:
  ② acp_sessions 소스(CLI 또는 [paths])가 없는데 `--acp-session`/`--slot`/
  `--calibration-total` 지정 exit 2 ③ acp_sessions 소스 활성인데 `--slot`
  미지정 exit 2. 의미 검사(소스 해석 후): ④ kirocrew 소스 부재 exit 2
  ⑤ 슬롯 부재 exit 2 + 원장 슬롯 목록 ⑥ acp_sessions 경로 부재·비디렉터리·
  열거 불가 exit 2. ([paths] acp_sessions만으로도 기능이 활성화된다 — 병합
  전 의존 검사는 프로파일 사용자를 오거부하므로 금지.)
- 수용기준:
  - Given 위 ①~⑥ 각 위반 유형(6종 개별 — 조합 전수 아님), When 실행, Then
    exit 2 + 해당 사유 (C-8).
  - Given ⑤에서 존재하지 않는 슬롯, When 실행, Then 사유에 존재 슬롯 목록.
- 검증 레벨: E2E black-box

### REQ-011 — 하위호환: 미지정 시 byte 동일
- 유형: Functional
- 우선순위: Must
- 설명(리뷰 정정 — 결정적 기준만 사용): 신규 옵션 전부 미지정이면 현행과
  동일 — 검증 방식은 기존 test_kc_req007 확립 관례: **커밋된 골든 md와 byte
  동일 + stderr == "" + stats.json에 신규 키 부재**. (브랜치 전/후 이중 실행
  비교는 회귀 기준이 될 수 없어 쓰지 않는다.) 기존 골든 3종 불변.
- 수용기준:
  - Given 기존 demo/fixture 호출(신규 옵션 없음), When 실행, Then 골든 md와
    byte 동일 + stderr 빈 문자열 + stats.json에 kiro_calibration 키 없음 (C-7).
- 검증 레벨: E2E black-box (기존 골든 게이트 + byte 비교)

### REQ-012 — `[paths] acp_sessions` 키
- 유형: Functional
- 우선순위: Must
- 설명: `[paths]`에 `acp_sessions` 추가(TOML 기준 상대 해석, CLI 우선).
  CLI `--no-kirocrew` 지정 시 `kirocrew_usage`와 동일하게 병합 제외(침묵
  억제 — 모순 exit 2는 CLI 동시 지정만).
- 수용기준:
  - Given [paths] 선언 + CLI 미지정, When 실행, Then TOML 기준 경로 적용.
  - Given `--no-kirocrew` + [paths] acp_sessions, When 실행, Then 병합 제외,
    exit 0(kirocrew 억제와 동일 결과).
- 검증 레벨: E2E black-box

### REQ-013 — 해설서 (`docs/kiro-calibration-methodology.md`)
- 유형: Non-functional
- 우선순위: Must
- 설명: 원리(하이브리드 vs 상수 나눗셈 — 덧셈 오버헤드), 데이터 흐름, 실증
  근거(rep3-C·프레임 프로브·서브에이전트 프로브 수치), 한계(턴 최소 단위·
  조인 휴리스틱·비율 보존 가정·unclassified 30% 가이드·GetUsageLimits(첫
  등장 시 한 줄 정의) 지연), 로드맵(프레임 보존 계측·kirocrew session_id).
- 수용기준:
  - Given 문서, When 게이트 테스트, Then 핵심 문자열(calibrated·실측 아님·
    서브에이전트·30%·프레임 보존·**GetUsageLimits**) 존재 (C-10 일부).
- 검증 레벨: E2E (문서 게이트)

### REQ-014 — 초급 튜토리얼 (`docs/kiro-calibration-tutorial.md`)
- 유형: Non-functional
- 우선순위: Must
- 설명: 전제(token-stats 설치 README 링크·kiro-cli 로그인·kirocrew 설치) →
  마커 에코 프롬프트 템플릿으로 kirocrew 1~3회 → kiro-cli 1회 footer 총액 →
  kiro-stats 명령 → 표 해석(measured vs calibrated) → FAQ(조인 exit 2·
  unclassified 다수·로그인 만료). 전 명령 복붙 가능, 자기완결.
- 수용기준:
  - Given 문서, When 게이트 테스트, Then 전제 절(README 참조)·명령 블록·FAQ
    절 존재 (C-10 일부).
- 검증 레벨: E2E (문서 게이트)

### REQ-015 — 계약 문서 동기화
- 유형: Non-functional
- 우선순위: Must
- 설명: guide.md §12(요약+두 문서 링크), profile-schema.md(`[paths]
  acp_sessions`·`[segmentation] acp_marker_set`), stats-json-contract.md
  (`kiro_calibration` 블록 전체 필드 스키마 + **기존 attribution 4종 표 불변,
  별도 `estimate_basis` 어휘 표 추가**). README 1줄.
- 수용기준:
  - Given 문서들, When 게이트 테스트, Then 각 문서에 신 계약 문자열
    (kiro_calibration·estimate_basis·acp_sessions·acp_marker_set) 존재 +
    attribution 4종 표의 기존 어휘 불변 (C-10).
- 검증 레벨: E2E (문서 게이트)

## 공통 전제

kiro-stats 기존 계약상 `--db`/`--ledger`/`--out` 필수 — 모든 E2E는 기존
`tests/fixtures/kiro/build.py` 최소 픽스처로 선행 요건 충족.

**ACP 세션 픽스처 빌더(신규 — `tests/fixtures/acp_sessions/build.py`)의 준수
계약(리뷰 반영 — SPOF 방지)**: design §배경 3 실측 스냅샷 스키마를 정확히
재현한다 — jsonl 라인 `{"version":"v1","kind":K,"data":{...}}`, kind 3종
(Prompt/AssistantMessage/ToolResults), Prompt.data.content[].{kind:"text"},
AssistantMessage의 toolUse.data.{name, input.command/path/file_path},
`.json` 메타 7필드(session_id/cwd/created_at/updated_at/title/
session_created_reason/session_state). 엣지 생성 파라미터: 깨진 줄·미지
kind·파손 메타·write/비-write path·use_subagent 호출. **실기기 캡처는
새니타이즈한 최소 스키마 스냅샷 픽스처**(`tests/fixtures/acp_sessions/
schema_snapshot.json` — 개인 경로·내용 제거)로 커밋해 회귀 앵커로 삼는다
(handshake.json 선례; 공개 저장소라 원본 세션 파일 커밋 금지).

## 명시 배제

- 프레임 단위 metering 영속(후속 — 해설서 로드맵), kirocrew 원장 session_id
  (업스트림 후속), LLM 라벨링 분류·footer 자동 파싱·conversations_v2 경로
  (design §7).
- 튜토리얼 명령의 픽스처 실행 검증(리뷰 GPT I10 일부): 기각 — E2E가 동일
  CLI 경로를 이미 검증하며 문서 명령 실행 테스트는 유지비 대비 이득이 낮다
  (문자열 게이트로 갈음).

## 추적 매트릭스

| REQ-ID | 요구사항 | 수용 테스트 | Level | Status |
|--------|----------|-------------|-------|--------|
| REQ-001 | 세션 파일 파싱 | tests/unit/test_acp_sessions.py::test_kcal_req001_* + tests/e2e/test_kiro_stats.py::test_kcal_req001_e2e_* | integration+E2E | 🟡 unit green — E2E(C-9, 카운터 전파) 절반은 Task 3에서 마감 |
| REQ-002 | 목록·메타 방어 | tests/unit/test_acp_sessions.py::test_kcal_req002_* | integration | 🟢 green |
| REQ-003 | 명시 세션 조인 | tests/unit/test_calibration.py::test_kcal_req003_* + tests/e2e/test_kiro_stats.py::test_kcal_req003_* | integration+E2E | 🔴 planned — 코어 unit green(Task 2), E2E는 Task 3 |
| REQ-004 | 자동 매칭 | tests/unit/test_calibration.py::test_kcal_req004_* + tests/e2e/test_kiro_stats.py::test_kcal_req004_* | integration+E2E | 🔴 planned — 코어 unit green(Task 2), E2E는 Task 3 |
| REQ-005 | 턴 분류 | tests/unit/test_calibration.py::test_kcal_req005_* + tests/e2e/test_kiro_stats.py::test_kcal_req005_* | integration+E2E | 🟡 코어 unit green(Task 2) — E2E는 Task 3 |
| REQ-006 | acp_marker_set 키 | tests/unit/test_domain_config.py::test_kcal_req006_* + tests/e2e/test_kiro_stats.py::test_kcal_req006_e2e_* | integration+E2E | 🟡 unit green(Task 2) — E2E는 Task 3 |
| REQ-007 | 캘리브레이션 계산 | tests/unit/test_calibration.py::test_kcal_req007_* + tests/e2e/test_kiro_stats.py::test_kcal_req007_* | integration+E2E | 🟡 코어 unit green(Task 2) — E2E는 Task 3 |
| REQ-008 | 리포트 렌더·정직 | tests/unit/test_calibration.py::test_kcal_req008_* + tests/e2e/test_kiro_stats.py::test_kcal_req008_* | integration+E2E | 🔴 planned — 코어 unit green(Task 2, 30% 경고 판정), 렌더 자체는 Task 3 |
| REQ-009 | stats.json 블록 | tests/unit/test_calibration.py::test_kcal_req009_* + tests/e2e/test_kiro_stats.py::test_kcal_req009_* | integration+E2E | 🔴 planned — 코어 unit green(Task 2, attribution 유도·블록 형태), 직렬화는 Task 3 |
| REQ-010 | CLI 의존·배치 | tests/e2e/test_kiro_stats.py::test_kcal_req010_* | E2E | 🔴 planned |
| REQ-011 | byte 동일 | tests/e2e/test_kiro_stats.py::test_kcal_req011_* + 기존 골든 | E2E | 🔴 planned |
| REQ-012 | [paths] 키 | tests/e2e/test_kiro_stats.py::test_kcal_req012_* | E2E | 🔴 planned |
| REQ-013 | 해설서 | tests/e2e/test_kiro_stats.py::test_kcal_req013_docs_methodology | E2E | 🔴 planned |
| REQ-014 | 튜토리얼 | tests/e2e/test_kiro_stats.py::test_kcal_req014_docs_tutorial | E2E | 🔴 planned |
| REQ-015 | 계약 문서 동기화 | tests/e2e/test_kiro_stats.py::test_kcal_req015_docs_contracts | E2E | 🔴 planned |

Coverage: 1/15 green (7%) — target 100% (대상: Must 15 전부 — Should/Could/Won't
없음. 명시 배제 4항은 REQ 미생성.) REQ-001/005/006/007은 🟡(unit green, E2E는
Task 3). REQ-003/004/008/009는 🔴로 남지만 코어(join_explicit/auto_match/
classify_turns/build_view) unit 테스트는 이미 green(Task 2) — 남은 것은 Task 3의
cli_kiro 배선·렌더·stats.json 직렬화 E2E뿐이다.

## 커버리지 규칙

- 분모 = Must 15개 전부. 테스트 파일 배치는 plan에서 조정 가능하되
  `test_kcal_reqNNN_*` 대응 유지. 상태 갱신은 구현 에이전트가 🔴→🟡→🟢.

## 리뷰 기록 (2026-08-06, 3-벤더 — 신 지침 구성)

Sonnet(본) + Gemini(gemini-3.6-flash-high) + GPT(gpt-5.6-sol-high, cursor —
**신 지침 첫 성공**) + 참고 2건(구 지침으로 착수했던 Gemini 3.5·Sonnet 폴백 —
근거 기반 판정에 합산). 총 34건 판정: **33건 채택 / 1건 부분 기각**(GPT I10 중
튜토리얼 명령 픽스처 실행 — 비례성 사유, 명시 배제에 기록). 주요 반영:
provider=="acp" 조인 필터(C-18), 자동 매칭 턴 수 출처+스냅샷 재사용(레이스
제거), estimate 진리표+total 유한 양수 검증(C-19), attribution 상속 출처
전파, estimate_basis 별도 어휘 표(attribution 4종 불변), 입력 실패 계층
구분, byte 완전 비교 명시, write allow-list·경로 키 우선순위 확정,
stage_schema C-17, C-9/C-13 E2E 승격, 30% 음성 통제, 픽스처 빌더 계약+
새니타이즈 스냅샷, 후보 0건 탈락 사유 진단, GetUsageLimits 게이트 등.
design spec에도 동일 항목 역전파 완료.
