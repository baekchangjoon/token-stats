# kiro 하이브리드 캘리브레이션 설계 — kirocrew 구조 실측 × kiro-cli 총액 캘리브레이션 (2026-08-06)

## 배경 (2026-08-06 실증 — 재조사 불요)

GRB3 실험(petclinic 3 API × graph-rag-builder × 3러너)과 후속 프로브에서 다음이
실기기 실측으로 확정됐다:

1. **kirocrew 아키텍처**: 사용자 → kirocrew → `kiro-cli acp` 서브프로세스(JSON-RPC)
   → Kiro 백엔드. kirocrew는 모델 직결 경로가 없다. 같은 계정 크레딧을 소비한다.
2. **기록 비대칭**: `kiro-cli chat` 대화는 conversations_v2(SQLite)에 남고 크레딧은
   stderr footer 총액 1줄뿐. ACP(kirocrew) 세션은 conversations_v2에 저장되지 않고
   `~/.kiro/sessions/cli/<id>.jsonl`(+`<id>.json` 메타)에 내용이 남으며, 크레딧은
   ACP `_kiro.dev/metadata`의 meteringUsage로 턴마다 방출되어 kirocrew 원장
   (`<KIROCREW_HOME>/usage/tokens/YYYY-MM-DD.jsonl`)에 턴 단위로 영속된다.
3. **세션 파일 스키마**(실측 스냅샷, kiro-cli 2.16.x):
   - `<id>.jsonl`: 한 줄에 `{"version":"v1","kind":K,"data":{...}}` —
     `kind ∈ {Prompt, AssistantMessage, ToolResults}`. Prompt가 턴 경계.
     Prompt.data.content[].{kind:"text",data:...}, AssistantMessage.data.content[]에
     `{kind:"toolUse", data:{name, input:{command,...}}}`, ToolResults에 실행 결과.
     **usage/credit/metering 문자열 등장 0** — 사용량 메타 부재 확정.
   - `<id>.json`: `session_id`, `cwd`, `created_at`, `updated_at`, `title`,
     `session_created_reason`(ACP 유래 세션은 "subagent"), `session_state`.
   - 네이티브 서브에이전트는 **각자 별도 세션 파일**을 만든다.
4. **조인 실증**: 같은 슬롯의 kirocrew 원장 레코드(N건)와 세션 파일 Prompt(N건)를
   순서로 1:1 조인해 "턴 내용 ↔ 턴 크레딧"이 성립함을 rep3-C(3턴 프로토콜,
   0.3111/1.3713/0.7100 cr)로 확인했다.
5. **서브에이전트 계측**: 서브에이전트 모델 호출 크레딧은 같은 ACP 스트림의
   meteringUsage로 도착하며(하위 턴 완료 시점마다 프레임), kirocrew 원장은 턴
   동안의 모든 항목을 **합산해 부모 턴 레코드에 기록**한다 — 턴 합산 계측에서
   서브에이전트가 새지 않는다(프로브 합산 0.3182 cr 실측).
6. **오버헤드의 성격**: kirocrew는 턴마다 고정성 컨텍스트(~55K chars — agent
   지시문·스킬 인덱스·로드된 스킬; 원장 `ctx_blocks`에 크기 실측)를 주입한다.
   kiro-cli 대비 배수는 GRB3에서 2.2×~2.5×로 관측됐으나 **덧셈 성격이라 작업
   길이에 따라 변한다** — 상수 나눗셈 환산은 부정확하다.

## 사용자 결정 (2026-08-06 17:2x 승인)

- **하이브리드 캘리브레이션**: 구조(작업별 크레딧·비율)는 kirocrew 실측, 절대
  총액은 kiro-cli 직접 1회 실행의 footer 실측으로 눈금을 맞춘다 —
  `작업별 kiro-cli 추정 = 캘리브레이션 총액 × kirocrew 작업별 비율`.
- CLI 표면: **kiro-stats 확장**(신규 CLI 아님).
- 턴 분류: **마커+rules**(기본 마커 정규식 우선, 프로파일 `[marker_sets]` rules
  폴백). LLM 라벨링은 범위 밖.
- 문서: **별도 2문서**(상세 해설서 + 초급 튜토리얼) + guide 링크 절.
- 조인: **A안** — `--acp-session <id>` 명시 우선, 미지정 시 자동 매칭(아래 §2),
  모호하면 exit 2 + 후보 나열.

## 목표와 수용 기준

- kiro-stats가 ACP 세션 파일 + kirocrew 원장 + (선택) 캘리브레이션 총액으로
  **작업(구간)별 크레딧 실측·비율·캘리브레이션 추정** 절을 렌더한다.
- attribution 정직 게이트: kirocrew 크레딧은 `measured`, 캘리브레이션 추정은
  `calibrated`(별도 라벨 — measured로 위장 금지), 분류 불가 턴은 `unclassified`
  행으로 정직 표기.
- 신규 입력 미지정 시 **현행과 byte 동일**(기존 골든 3종 불변 — 옵트인 기능).
- 문서 2종이 초급 엔지니어 기준으로 자기완결(전제 설치부터 표 해석까지).
- 전체 스위트 green.

## 설계

### 1. ACP 세션 파일 어댑터 — `tokenstats/kiro/acp_sessions.py` (신규)

- `load_session(dir: Path, session_id: str) -> AcpSession` —
  `<dir>/<session_id>.jsonl` + `<session_id>.json`을 파싱.
  `AcpSession = {session_id, created_at, updated_at, turns: [AcpTurn]}`,
  `AcpTurn = {index(1기준), prompt_text, tool_calls: [{"name": str,
  "command": str, "path": str}], n_tool_uses}` — Prompt 라인이 턴을 열고,
  후속 AssistantMessage의 toolUse들을 그 턴에 귀속한다. **tool_calls는 이름·
  명령·경로를 모두 보존**한다(리뷰 반영 — `[marker_sets]` rules의
  `tool_names`/`path_*` 술어 평가에 필요; command는 input.command, path는
  input.path/file_path류 첫 매칭, 없으면 ""). 방어: 깨진 줄·미지 kind는
  카운터로 스킵(무크래시), Prompt 0건이면 빈 turns. 명시된 세션 파일
  (`<id>.jsonl` 또는 `<id>.json`)이 없으면 exit 2 + 사유(리뷰 반영).
- **시각 정규화(리뷰 반영)**: 세션 메타의 created_at/updated_at(ISO, Z)과
  원장 ts(로컬 오프셋 ISO)는 비교 전 **UTC aware datetime으로 정규화**한다 —
  naive 비교 금지.
- `list_sessions(dir: Path) -> (metas: [SessionMeta], n_skipped_meta: int)` —
  `<id>.json` 전부의 (session_id, created_at, updated_at, title,
  session_created_reason) + 파손 메타 스킵 카운터(리뷰 반영 — 반환 계약 확정,
  카운터는 리포트 머리말·stats.json 블록 `n_skipped_meta`로 공시). 자동
  매칭의 **턴 수는 후보 세션마다 `load_session`을 호출해 산출**하고, 그
  로드된 스냅샷을 채택 후 조인에 **그대로 재사용**한다(리뷰 반영 —
  count-then-act 레이스 제거: 재로드 금지).
- write 계열 도구 판정·경로 키(리뷰 반영 — 확정): write 계열 allow-list는
  `{"fs_write"}`(`kiro.py _TOOL_MAP` 선례 — 추가 이름 발견 시 상수 확장),
  경로 키 우선순위는 `input.path` → `input.file_path`. **input.path가 빈
  문자열이면 file_path로 폴백한다(falsy 폴백 — 의도된 동작).** 서브에이전트 판정도
  `name == "use_subagent"` 정확 일치. AcpSession 최상위 필드는
  `session_id: str, created_at: datetime(UTC), updated_at: datetime(UTC),
  turns: list[AcpTurn]`로 확정.
- 파싱은 stdlib-only, 파일 포맷 소비(kiro-cli 패키지 의존 없음). 스키마 정본은
  본 문서 §배경 3 스냅샷 — 변동 리스크는 §리스크.

### 2. 조인 — `tokenstats/kiro/calibration.py` (신규)

- 입력: 원장 레코드(기존 `crew_ledger.load_records` 산출에서 **`slot ==
  요청값 AND provider == "acp"` 필터** — 리뷰 반영: credits는 acp 레코드에만
  실리므로 같은 슬롯의 claude_code/bedrock 레코드 혼재 시 조인 수·크레딧이
  오염된다; ts 오름차순) + AcpSession.
- **명시 경로**: `--acp-session <id>` — 레코드 수 ≠ Prompt 턴 수면 exit 2
  (사유: 조인 불성립 — 수 불일치 명시).
- **자동 매칭**(`--acp-session` 미지정 + `--acp-sessions <dir>` 지정 시):
  후보 = "Prompt 턴 수 == 슬롯 레코드 수" AND "세션 [created_at, updated_at]
  구간과 레코드 [min(ts), max(ts)] 구간의 **교집합이 비어 있지 않음(양 끝
  포함)**"(리뷰 반영 — 형식화)인 세션. 유일하면 채택(리포트에 채택 세션 id
  공시), 0건 또는 2건 이상이면 exit 2 + 진단(리뷰 반영 — 구분): **2건+**는
  통과 후보 나열(각 세션 id·시간 창·턴 수·`session_created_reason`·title),
  **0건**은 검사한 세션들과 각자의 탈락 사유(턴 수 불일치/시간 불겹침/파손)
  나열. reason 필드는 배제 필터로 쓰지 않는다(실측상 ACP 유래 부모 세션도
  "subagent"로 기록 — 나열 노출로 사용자 구분만 돕는다).
- `list_sessions`의 `.json` 메타 파싱 실패·필수 필드 누락 세션은 방어적으로
  스킵하고 카운터로 공시한다(리뷰 반영 — C-13). 자동 매칭은 **메타 시간 창
  사전 필터로 후보를 좁힌 뒤 해당 세션의 jsonl만 로드**하고, exit 2 진단
  나열은 상한(예: 20건 + 총건수)을 둔다(리뷰 반영 — 대규모 디렉터리 방어).
  auto_match 반환·진단에는 대응 SessionMeta(title·reason)를 동반한다.
- 원장 레코드의 수치 필드(credits 등)는 무가공이므로(bool·문자열 혼입 가능 —
  crew_ledger 계약) **crew_view._num류 방어 coerce를 재사용/이식**해
  합산한다(리뷰 반영).
- 조인 결과: `[(AcpTurn, record)]` — 순서 1:1.

### 3. 턴 분류 (마커+rules)

- **지속형 의미론(리뷰 반영 — 기존 marker_view와 통일)**: 분류 이벤트(마커
  매칭 또는 rules 매칭)가 그 턴에서 구간을 열고, **다음 분류 이벤트 전까지의
  후속 턴들은 같은 라벨을 물려받는다**. `unclassified`는 첫 분류 이벤트
  이전의 턴들만이다. 다턴 작업에서 마커를 첫 턴에만 찍어도 새지 않는다.
- 우선순위 1 — **기본 마커 정규식**(`domain.DEFAULT_MARKER_RE`,
  `STAGE_BEGIN\s+(단계)\s+(대상|GLOBAL)`): 턴의 prompt_text + tool_calls의
  command에서 탐색, 첫 매칭의 단계가 그 턴의 라벨. (프로파일 `[markers]`
  regex 선언 시 그것.)
- 우선순위 2 — 프로파일 `[marker_sets.<이름>]` rules, 선언 순서 첫 매칭.
  **지원 술어 범위(리뷰 반영 — 명시 한정)**: 멤버십 술어 전부
  (`cmd_contains`/`cmd_regex` — tool_calls[].command 대상,
  `path_contains`/`path_suffix`/`path_regex` — tool_calls[].path 대상,
  `tool_names` — **캐논 도구명으로 매핑 후 비교**(리뷰 반영 — 기존 계약 준수:
  `tokenstats/core/kiro.py _TOOL_MAP` 확장 재사용, fs_write→Write·
  use_subagent→Task·execute_bash/shell→Bash; 미지 이름은 원문 그대로))
  + 경계 술어 `after_turn`. **after_turn의 ACP 의미(리뷰 반영 — 의도적
  이탈 명시)**: 기존 세그먼테이션의 캐논 시퀀스(a+r 턴) 인덱스가 아니라
  **AcpTurn(Prompt 턴) 1기준 인덱스**다 — ACP 세션엔 캐논 시퀀스가 없고
  재구성은 복잡도 대비 이득이 낮다. profile-schema의 acp_marker_set 절에
  이 차이를 명시한다. 규칙 평가는
  `tokenstats/segment/rules.py::label_turns`의 sentinel+any() 패턴
  (`calls = tool_calls or [("","","")]`)을 재사용해 다중 tool_calls의 OR
  평가와 0-tool_calls 턴의 위치 술어 평가를 보장한다(리뷰 반영). **`subagent_boundary`는
  미지원**(ACP 세션엔 CC Task 호출 개념이 없다 — 선언돼 있으면 그 규칙만
  무시가 아니라 exit 2 + 사유로 정직 실패). 사용할 셋 이름은
  `[segmentation] acp_marker_set = "<이름>"` 키(신규, 선택)로 지정 — 미선언
  시 rules 단계는 건너뛴다. **`acp_marker_set`은 `[segmentation] mode`
  (markers/rules/llm — tokenstats-segment용)와 완전 독립이다**(리뷰 반영 —
  mode가 무엇이든 이 기능은 항상 §3 우선순위로 동작). **path_* 술어의 ACP
  의미(리뷰 반영 — 기존 어휘 정합)**: 기존 문서가 path_*를 "write 대상
  경로"로 한정하므로, ACP tool_calls의 path는 **write 계열 도구(fs_write
  등)의 path 인자만** 채우고 읽기 도구의 path는 채우지 않는다.
  **구현 제약(리뷰 반영)**: `domain.py`의
  `_SEGMENTATION_ALLOWED_KEYS`가 모르는 키를 exit 2로 거부하므로,
  `Segmentation` dataclass·`segmentation_from_toml`·allow-list에
  `acp_marker_set`을 정식 확장해야 한다(기존 `marker_set` 키 재사용은 하지
  않는다 — 그 키는 tokenstats-segment rules 모드의 대화 세그먼테이션용으로
  이미 의미가 있고, 같은 프로파일에서 두 기능을 동시에 다른 셋으로 쓸 수
  있어야 한다).
- 둘 다 미매칭 → `unclassified` (표에 별도 행 — 침묵 흡수 금지).
- 같은 라벨의 턴들이 하나의 "작업(구간)"으로 합산된다(등장순 렌더 — 기존
  "빈 stage_schema는 실측 등장순" 관례. `[stage_schema]` 선언 시 그 순서·역할
  라벨 적용 + 스키마 밖 라벨은 unclassified가 아니라 자기 라벨 그대로 렌더하되
  스키마 순서 뒤에 배치).

### 4. 캘리브레이션 계산

- `--calibration-total <float>` (선택): **유한 양수만 허용** — 0·음수·NaN·
  ±Infinity는 exit 2 + 사유(리뷰 반영). 구간별 추정 = total × (구간 credits /
  전체 credits). **estimate 존재 진리표(리뷰 반영)**:
  | 조건 | 표의 추정 열 | stages[].estimate | total.estimate |
  |---|---|---|---|
  | total 미지정 | 열 없음 | 키 없음 | 키 없음 |
  | total 지정 + credits > 0 | 렌더 | float | 입력값 그대로 |
  | total 지정 + 전체 credits == 0 | 열 없음 + 사유 1줄 | 키 없음 | 키 없음 |
- **서브에이전트 귀속 규칙(리뷰 반영 — 명시 정의)**: 서브에이전트 크레딧은
  원장 구조상 부모 턴 레코드에 합산돼 있으므로 **부모 턴의 라벨을 그대로
  물려받는다 — 이는 알려진 근사다**(서브에이전트가 부모와 다른 작업을 하면
  오귀속 가능). 부모 세션 tool_calls에서 서브에이전트 계열 도구 호출
  (`use_subagent` 등 이름 매칭)이 감지된 턴은 표에 `⚠ 서브에이전트 포함`
  표기를 붙여 가시화한다. 리포트 머리말의 "서브에이전트 포함 규칙 1줄"은
  이 규칙(상속+근사 명시)을 서술한다.
- **unclassified 신뢰도 경고(리뷰 반영)**: unclassified credits 비중이 전체의
  **30%를 초과**하면 캘리브레이션 표 아래에 "unclassified 비중이 높아
  구간별 추정의 신뢰도가 낮습니다" 경고를 렌더한다(임계는 상수 — methodology
  문서에도 동일 가이드).
- 반올림·표기: credits 4자리, 비율 정수%, 추정 4자리 — 기존 수치 표기 관례.
  **합계 행의 추정값은 `--calibration-total` 입력값 그대로**이며 구간별 추정
  반올림 합과 오차로 불일치할 수 있음을 각주로 명시한다(리뷰 반영 —
  잔차 재배분 없음, crew_view의 독립 누산 선례와 동일 취지).

### 5. CLI·출력 계약 (kiro-stats 확장)

- 신규 옵션: `--acp-sessions <dir>`(세션 디렉터리 — 지정해야 기능 활성),
  `--acp-session <id>`(명시 세션), `--slot <name>`(원장 슬롯 필터),
  `--calibration-total <float>`.
- 의존 규칙: `--acp-sessions`는 `--kirocrew-usage`(또는 자동 탐지·[paths]) 소스
  존재를 전제 — kirocrew 소스가 없으면 exit 2 + 사유. **`--slot`은
  `--acp-sessions` 지정 시 필수**(리뷰 반영 — 슬롯 미필터 조인은 오귀속
  위험이라 금지; 미지정 exit 2 + 원장에 존재하는 슬롯 목록 나열). CLI
  `--no-kirocrew`와의 동시 지정은 exit 2 모순 처리(REQ-020 관례)이며,
  `--no-kirocrew`는 프로파일 `[paths]`의 `acp_sessions` 키도
  `kirocrew_usage`와 동일하게 병합에서 제외한다(리뷰 반영 — CLI 승 일관).
  `--acp-session`/`--slot`/`--calibration-total`은 `--acp-sessions` 없이
  지정되면 exit 2.
- **검사 배치(리뷰 반영 2차 정정 — [paths] 활성화와의 정합)**: ① 구문 모순
  검사는 **CLI 인자만으로 판정 가능한 `--no-kirocrew` × CLI(`--acp-sessions`|
  `--kirocrew-usage`) 모순만** 파싱 직후(`apply_profile_paths` 이전)에
  수행한다. **신규 옵션 간 의존 검사(--slot 필수·종속 옵션)는 병합 이후로
  이동한다** — `[paths] acp_sessions`만으로 기능이 활성화될 수 있어 병합
  전 검사는 프로파일 경로 사용자를 잘못 거부한다(리뷰 반영). ② 의미 검사
  ("kirocrew 소스
  부재", 슬롯 존재(부재 시 exit 2 + 원장 슬롯 목록), 세션 파일 존재, 조인 수
  일치, **`--acp-sessions` 경로 부재·비디렉터리·열거 불가 exit 2 + 사유**)는
  소스 해석·kirocrew 블록 산출 **이후**. 두 부류를 코드에서 분리 배치한다.
  실패 계층 구분(리뷰 반영): **명시 입력**(--acp-sessions 경로, --acp-session
  세션)의 손상·부재는 exit 2, **자동 매칭 후보의 개별 손상**은 스킵 + 카운터.
  구문 모순 exit 2 규칙은 **CLI 인자 동시 지정에만** 적용된다 — 프로파일
  `[paths]` 유래 값은 병합 제외(침묵 억제)로 처리(REQ-020 관례, 리뷰 반영).
- 리포트 신규 절 "## kiro 하이브리드 캘리브레이션" — kirocrew 사용량 로그 절
  뒤에 렌더: 머리말(방법 1줄 + 조인 세션 id + attribution 라벨 설명 + 서브
  에이전트 포함 규칙 1줄 + "추정은 calibrated — 실측 아님" 명시), 구간별 표
  `| 작업 | 턴 수 | credits(measured) | 비율 | kiro-cli 추정(calibrated) |`
  (+unclassified 행, 합계 행). `--calibration-total` 미지정 시 추정 열 생략.
- stats.json 최상위 `kiro_calibration` 블록:
  `{"attribution": "measured"|"heuristic", "estimate_basis": "calibrated",
  "session_id", "slot", "n_turns", "n_skipped_lines", "n_unknown_kind",
  "calibration_total": float|null,
  "stages": [{"stage", "n_turns", "credits", "share", "estimate": float|null}],
  "unclassified": {...동형}, "total": {...}}`. 미활성 시 키 없음.
  **attribution 어휘 준수(리뷰 반영)**: 값은 분류 경로에서 유도한다 —
  **상속 턴은 자기를 연 분류 이벤트의 출처를 물려받으며**(리뷰 반영), rules
  이벤트가 집계에 하나라도 기여하면 `heuristic`, 마커 이벤트(+unclassified)
  만이면 `measured`(기존 4종 어휘·`_SEGMENTATION_ATTRIBUTION` 매핑과 동일 —
  하드코딩 금지). 추정 라벨은 신규 어휘 `calibrated`를 별도 키
  `estimate_basis`로 분리하며, stats-json-contract.md에는 **기존 attribution
  4종 표는 불변으로 두고 별도의 `estimate_basis` 어휘 표**를 추가한다(리뷰
  반영 — 분리 원칙 유지). 블록에 `n_skipped_meta`(목록 메타 파손 카운터)도
  포함한다. 스킵 카운터
  (`n_skipped_lines`/`n_unknown_kind`)는 블록과 리포트 머리말 양쪽에
  공시한다(C-9의 공시 대상 — 리뷰 반영).
- `[paths]`에 `acp_sessions` 키 추가(기존 관례 — CLI 우선, TOML 상대 해석).

### 6. 문서 2종 + guide

- `docs/kiro-calibration-methodology.md` (해설서): 원리(하이브리드가 왜 상수
  나눗셈보다 정확한가 — 덧셈 오버헤드 §배경 6), 데이터 흐름 그림(텍스트),
  실증 근거(rep3-C·프레임 프로브·서브에이전트 프로브 수치 인용), 한계(턴 최소
  단위·조인 휴리스틱·비율 보존 가정·GetUsageLimits 지연), 로드맵(프레임 보존
  계측·kirocrew session_id — 비목표 참조).
- `docs/kiro-calibration-tutorial.md` (초급 따라하기): 전제(kiro-cli 로그인,
  kirocrew 설치·KIROCREW_HOME) → 작업을 턴으로 나눠 kirocrew로 1~3회 실행
  (마커 에코 포함 프롬프트 템플릿 제공) → kiro-cli 1회 실행해 footer 총액 읽기
  → kiro-stats 명령 1줄 → 표 해석(measured vs calibrated) → 문제 해결 FAQ
  (조인 exit 2, unclassified 다수, 로그인 만료). 전 명령 복붙 가능.
- `docs/guide.md` §12(신규): 요약 + 두 문서 링크. `docs/profile-schema.md`:
  `[paths] acp_sessions`·`[segmentation] acp_marker_set` 추가.
  `docs/stats-json-contract.md`: `kiro_calibration` 블록 스키마 추가(리뷰
  반영 — 계약 문서 동기화 의무).
- 두 문서는 writing-documentation 스킬 규칙(평이한 언어·자기평가 금지) 준수.

### 7. 비목표

- 프레임 단위 metering 영속(meteringUsage 배열·도착 시점 보존 — 서브에이전트
  하위 귀속의 전제): 후속 REQ 후보로 해설서 로드맵에만 기록.
- kirocrew 원장 session_id 필드(업스트림 기여) — 후속.
- LLM 라벨링 분류(tokenstats-segment 연동) — 후속.
- kiro-cli stderr footer 자동 파싱(캘리브레이션 총액 자동 취득) — 수동 입력.
- conversations_v2(chat 대화) 경로의 캘리브레이션 — 이 기능은 ACP 세션 전용.

## E2E / 수용 테스트 명세

| ID | 시나리오 | 기대 |
|---|---|---|
| C-1 | 합성 세션 파일(3턴, 마커 포함) + 합성 원장(슬롯 3레코드) + `--acp-sessions`/`--acp-session`/`--slot`/`--calibration-total` | 절 렌더: 구간 3행 + 합계, credits 손계산 일치, 추정 = total×비율, stats.json `kiro_calibration` 정확 일치 |
| C-2 | `--calibration-total` 미지정 | 추정 열·estimate 필드 없음, 나머지 동일 |
| C-3 | `--acp-session` 명시 + 턴/레코드 수 불일치 | exit 2 + 수 불일치 사유 |
| C-4 | 자동 매칭 유일 후보 | 채택 + 리포트에 세션 id 공시 |
| C-5 | 자동 매칭 0건/2건+ | exit 2 + 후보 나열 |
| C-6 | 마커 없는 턴 혼입 + `[marker_sets]` rules 폴백 | rules로 분류, 여전히 미매칭 턴은 unclassified 행 |
| C-7 | `--acp-sessions` 미지정(현행 호출) | 리포트·stats.json byte 동일 — 기존 골든 3종 불변 |
| C-8 | 의존 규칙 위반(`--acp-session`만, `--no-kirocrew` 동시 등) | exit 2 + 사유 |
| C-9 | 깨진 세션 파일(비JSON 줄·미지 kind) | 카운터 공시 + 정상 진행(파싱 가능 턴만) |
| C-10 | 문서 게이트 | methodology/tutorial 존재 + 핵심 문자열(calibrated·측정 아님·서브에이전트 포함 규칙) + guide §12 링크 + profile-schema 신규 키 + stats-json-contract `kiro_calibration`·`calibrated` 어휘 |
| C-11 | 전체 credits 0인 조인 결과 + `--calibration-total` 지정 | 추정 생략 + 사유 렌더(0 나눗셈 없음), exit 0 |
| C-12 | 리포트 정직 문구 | C-1 렌더 결과에 "calibrated"·"실측 아님" 머리말 문구와 `credits(measured)`/`추정(calibrated)` 열 라벨이 리터럴로 존재 |
| C-13 | `.json` 메타 파손·필드 누락 세션 혼입(자동 매칭) | 방어 스킵 + 카운터 공시, 정상 후보로 진행 |
| C-14 | 마커가 첫 턴에만 있는 3턴 세션(지속형) | 후속 턴들이 같은 라벨 상속 — unclassified 아님 |
| C-15 | 서브에이전트 도구 호출 포함 턴 | 표에 `⚠ 서브에이전트 포함` 표기 |
| C-16 | unclassified credits 비중 > 30% | 신뢰도 경고 문구 렌더. **비중 ≤ 30%면 경고 부재**(음성 통제 — 리뷰 반영) |
| C-17 | `[stage_schema]` 선언 + 스키마 밖 라벨 혼입 | 스키마 순서·역할 라벨 적용, 스키마 밖 라벨은 자기 라벨 그대로 스키마 뒤 배치 (리뷰 반영) |
| C-18 | 같은 슬롯에 provider acp/claude_code 혼재 원장 | acp 레코드만 조인(수·크레딧 오염 없음) (리뷰 반영) |
| C-19 | `--calibration-total` 0·음수·NaN·Infinity | exit 2 + 사유 (리뷰 반영) |

## 리스크와 완화

- **세션 파일 스키마 변동**(kiro-cli 업스트림): `.get` 방어 + 미지 kind 스킵
  카운터. 스냅샷 정본은 §배경 3(2026-08-06, kiro-cli 2.16.x). 실기기 캡처
  픽스처를 커밋해 회귀 앵커로 삼는다(acp handshake 픽스처 선례).
- **조인 오귀속**: 자동 매칭은 유일성 강제(모호 exit 2) + 채택 세션 id 공시로
  가시화. 명시 경로 권장을 tutorial에 명시.
- **비율 보존 가정**(kirocrew↔kiro-cli): 해설서에 가정·검증 방법(양쪽 마커
  비율 대조)을 명시 — 도구는 가정을 숨기지 않는다.
- **추정의 오용**: calibrated 라벨 + "실측 아님" 문구를 리포트·stats.json
  양쪽에 상시 포함(정직 게이트).

## 튜토리얼 전제·용어 보강 (리뷰 반영)

- tutorial 전제 목록에 token-stats 자체 설치("README.md 참고" 링크)를 명시
  항목으로 포함한다.
- 해설서의 "GetUsageLimits"는 첫 등장 시 한 줄 정의를 붙인다(kiro 계정
  사용량 API — kirocrew 계정 대비 방법, 2026-08-05 kirocrew 설계 §비목표 참조).

## 리뷰 기록 (2026-08-06, 3-벤더)

Sonnet(본)·Gemini 3.5 Flash(High)·Sonnet(Cursor 인증 실패 상습 — 선제 폴백).
판정: Gemini 6건 전부 채택(tool_calls 확장, UTC 정규화, --slot 필수, 계약 문서
동기화, 세션 파일 부재 exit 2, --no-kirocrew×[paths] acp_sessions 일관).
Sonnet 본 7건 전부 채택([segmentation] allow-list 확장 명시, attribution 어휘
준수(measured/heuristic 유도 + calibrated는 별도 키·어휘 추가), 술어 지원 범위
명시(subagent_boundary 미지원 exit 2), 검사 배치 분리, 스킵 카운터 스키마 반영,
C-11·C-12 추가). Sonnet 폴백 11건 중 10.5 채택(서브에이전트 상속 규칙+⚠표기,
지속형 마커 의미론 통일, 후보 나열에 reason 노출, path_* write 한정, unclassified
30% 경고, 겹침 형식화, 합계 반올림 정책, 메타 파손 방어 C-13, acp_marker_set
독립성, tutorial 전제, GetUsageLimits 정의) / 0.5 기각(자동 매칭에서
reason=="subagent" 기본 배제 — 실측상 ACP 유래 부모 세션도 subagent로 기록되어
배제 시 부모까지 걸러짐).
