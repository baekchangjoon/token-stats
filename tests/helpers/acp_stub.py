"""ACP 스텁 서버 — PATH용 상태형 가짜 `kiro-cli` (kirocrew REQ-012/013/018 테스트
인프라, design spec §2 "스텁 ACP 서버는 신규 테스트 인프라 컴포넌트다").

`write_acp_stub(bin_dir, *, variant="ok", chat_ok=True)`가 `bin_dir/kiro-cli`에
파이썬 스크립트를 써낸다. `sys.argv[1]`로 서브커맨드 분기:

- `chat`: `chat_ok`가 True면 stdout 1줄 내고 exit 0, False면 exit 1(REQ-015 폴백
  경로용 — Task 5가 이 분기만 쓴다. 이 모듈은 Task 5를 위해 수정하지 않는다).
- `acp`: stdin 줄 단위 JSON-RPC 요청에 id 매칭 응답을 내는 상태형 응답기.
  initialize 응답과 `_kiro.dev/metadata` 예시 값은 `tests/fixtures/acp/
  handshake.json`(REQ-018 캡처 픽스처)에서 로드해 재생한다. session/new
  응답은 고정 최소값(`sessionId`만)으로 하드코딩한다 — 핸드셰이크가 진행되는
  데는 sessionId만 있으면 충분하고, 실 캡처의 modes/models 목록(용량이 크고
  이 테스트 목적과 무관)을 재생할 필요가 없다(REQ-018은 initialize 파라미터
  일치만 요구한다).

variant(acp 분기 동작):

- `"ok"`: 정상 왕복. initialize 응답 직후 **비-JSON 로그 줄 1개** + **JSON이지만
  object가 아닌 배열 줄 1개**를 섞어 방출해 리더의 "무시하고 계속" 계약을
  두 형태 모두 상시 검증한다(REQ-013).
- `"no_metadata"`: 핸드셰이크·텍스트 응답은 정상이나 `_kiro.dev/metadata`
  알림을 **한 번도** 방출하지 않는다 — "metering 미수신 시 credits=0을 조용히
  성공 반환하지 않고 RunnerFailed로 fail-fast한다"는 계약(REQ-013 확장,
  self-review 발견) 검증용.
- `"bad_metering"`: `_kiro.dev/metadata` 알림은 정상 방출하되 `meteringUsage`
  의 credit 엔트리 `value`를 수치가 아닌 문자열(`"abc"`)로 방출한다 —
  `float()` 변환 실패를 트레이스백이 아니라 `RunnerFailed`로 흡수하는 방어
  계약(final-fix I1) 검증용.
- `"late_metadata"`: `_kiro.dev/metadata` 알림을 session/prompt **응답 뒤**에
  방출 — 유예 드레인(REQ-012) 검증용.
- `"multi_metadata"`: 응답 **전**에 부분 metadata(credit 절반, turnDurationMs
  없음) 1건, 응답 **후**(grace 내)에 최종 metadata(나머지 절반 + turnDurationMs)
  1건 — 총 2건을 방출한다. "첫 metadata 프레임에 credits>0이 잡히자마자 조기
  반환해 후속 프레임을 놓치는" 회귀(합산 누락)를 잡는 전용 변형이다 — 조기
  반환 신호가 turn_duration_ms 존재 여부여야 하는 이유가 이 변형이다.
- `"client_request"`: session/prompt 처리 중 id 있는 요청(`session/request_
  permission`) 1건을 클라이언트(러너)로 송신하고, 그 응답(-32601 기대)을 받으면
  `$ACP_STUB_CLIENT_REQ_MARKER` 경로에 응답 원문을 기록한 뒤 정상 완료한다
  (REQ-013b). 마커 경로가 없으면(env 미설정) 기록을 생략한다.
- `"acp_fails"`: `acp` 서브커맨드가 아무 것도 쓰지 않고 즉시 exit 1.
- `"empty"`: 핸드셰이크는 정상이나 session/update 텍스트 청크를 방출하지 않음
  (빈 응답 텍스트).
- `"hang"`: 어떤 요청에도 응답하지 않고 stdin만 읽으며 대기(타임아웃 유도 —
  테스트는 `run_kiro_acp(timeout=...)`을 짧게 주입해 스위트 지연을 막는다).
- `"die"`: session/prompt 요청을 받는 즉시(응답 없이) 비정상 종료.
- `"malformed_id_frame"`: initialize 요청에 id는 매칭하지만 `result`/`error`
  둘 다 없는 기형 응답 프레임을 보낸 뒤 더는 응답하지 않는다(동승 정리 —
  `acp_runner._wait_response`의 즉시-실패 가드 검증용, design spec §7).

스텁의 정상 응답 텍스트는 이 모듈의 `ANSWER_TEXT` 상수로 노출한다(테스트가 정확
일치를 단언할 수 있도록).
"""
import json
import stat
import sys
from pathlib import Path

_HANDSHAKE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "acp" / "handshake.json"

_VARIANTS = {"ok", "late_metadata", "multi_metadata", "no_metadata", "bad_metering",
             "client_request", "acp_fails", "empty", "hang", "die", "malformed_id_frame"}

ANSWER_TEXT = "stub kiro-cli 응답 텍스트"


def write_acp_stub(bin_dir: Path, *, variant: str = "ok", chat_ok: bool = True) -> Path:
    """`bin_dir/kiro-cli` 로 상태형 가짜 ACP 서버(+chat 서브커맨드)를 써낸다.

    반환값: 생성된 스크립트 경로. 셔뱅은 이 프로세스를 구동 중인 인터프리터
    (`sys.executable` — 보통 `.venv/bin/python`)를 절대경로로 박는다. 그래서
    호출부는 `PATH`(env)에 `bin_dir` **하나만** 있으면 된다(`/usr/bin` 등의
    시스템 python3 존재를 가정할 필요가 없다) — 그리고 그게 안전을 위해서도
    맞다: 이 머신에는 실 kiro-cli가 설치돼 있어서, 원 PATH에 이어붙이거나
    범위를 넓게 잡으면 스텁 탐색이 실패했을 때 실 바이너리가 대신 발견돼
    과금·최대 300초 대기 위험이 있다(tests/e2e/test_segment_cli.py의 기존
    PATH-완전-대체 관례와 같은 이유 — 다만 그쪽은 `/usr/bin:/bin`을 셔뱅용으로
    남겨둬야 했고, 여기는 그 필요 자체가 없다)."""
    if variant not in _VARIANTS:
        raise ValueError(f"알 수 없는 variant '{variant}' (가능: {sorted(_VARIANTS)})")
    handshake = json.loads(_HANDSHAKE_PATH.read_text(encoding="utf-8"))
    init_result = handshake["initialize"]["response"]["result"]
    metadata_example = handshake["metadata_example"]

    bin_dir.mkdir(parents=True, exist_ok=True)
    script_path = bin_dir / "kiro-cli"
    script_path.write_text(_render_source(variant, chat_ok, init_result, metadata_example),
                           encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _render_source(variant: str, chat_ok: bool, init_result: dict, metadata_example: dict) -> str:
    return f'''#!{sys.executable}
"""자동 생성된 ACP 스텁(tests/helpers/acp_stub.py) — 손으로 편집하지 마세요."""
import json
import os
import sys
import time

VARIANT = {variant!r}
CHAT_OK = {chat_ok!r}
INIT_RESULT = json.loads({json.dumps(json.dumps(init_result))})
METADATA_EXAMPLE = json.loads({json.dumps(json.dumps(metadata_example))})
ANSWER_TEXT = {ANSWER_TEXT!r}
CLIENT_REQ_MARKER = os.environ.get("ACP_STUB_CLIENT_REQ_MARKER", "")


def send(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()


def read_line():
    while True:
        line = sys.stdin.readline()
        if not line:
            return None
        line = line.strip()
        if line:
            return line


def main():
    if len(sys.argv) < 2:
        sys.exit(2)
    sub = sys.argv[1]

    if sub == "chat":
        if CHAT_OK:
            print("stub chat 응답")
            sys.exit(0)
        sys.exit(1)

    if sub != "acp":
        sys.exit(2)

    if VARIANT == "acp_fails":
        sys.exit(1)

    if VARIANT == "hang":
        # 어떤 요청에도 응답하지 않는다 — 부모가 timeout으로 terminate/kill.
        while read_line() is not None:
            pass
        return

    # ---- initialize ----
    line = read_line()
    if line is None:
        return
    req = json.loads(line)

    if VARIANT == "malformed_id_frame":
        # id는 매칭하지만 result/error 둘 다 없는 기형 프레임 — 즉시-실패
        # 가드(acp_runner._wait_response)를 검증한다. 이후로는 응답하지 않는다
        # (가드가 없다면 부모가 전체 타임아웃까지 대기하게 된다).
        send({{"jsonrpc": "2.0", "id": req["id"]}})
        while read_line() is not None:
            pass
        return

    send({{"jsonrpc": "2.0", "id": req["id"], "result": INIT_RESULT}})

    if VARIANT == "ok":
        # 비-JSON 로그 줄 + JSON이지만 object가 아닌 배열 줄 혼입 — 리더의
        # "무시하고 계속" 계약을 두 형태 모두 상시 검증한다(REQ-013).
        print("[stub-log] noise line — not JSON-RPC", flush=True)
        send([1, 2, "noise-array-frame-not-an-object"])

    # ---- session/new ----
    line = read_line()
    if line is None:
        return
    req = json.loads(line)
    session_id = "stub-session-1"
    send({{"jsonrpc": "2.0", "id": req["id"],
          "result": {{"sessionId": session_id, "modes": {{}}, "models": {{}}}}}})

    # ---- session/prompt ----
    line = read_line()
    if line is None:
        return
    req = json.loads(line)

    if VARIANT == "die":
        sys.exit(1)  # 응답 없이 즉시 비정상 종료(세션 중 크래시)

    if VARIANT == "client_request":
        send({{"jsonrpc": "2.0", "id": 9001, "method": "session/request_permission",
              "params": {{"sessionId": session_id}}}})
        resp_line = read_line()
        if resp_line is not None and CLIENT_REQ_MARKER:
            try:
                resp = json.loads(resp_line)
            except json.JSONDecodeError:
                resp = None
            if resp is not None and resp.get("id") == 9001:
                with open(CLIENT_REQ_MARKER, "w", encoding="utf-8") as f:
                    f.write(json.dumps(resp))

    text = "" if VARIANT == "empty" else ANSWER_TEXT

    def emit_update():
        if text:
            send({{"jsonrpc": "2.0", "method": "session/update",
                  "params": {{"sessionId": session_id,
                             "update": {{"sessionUpdate": "agent_message_chunk",
                                        "content": {{"type": "text", "text": text}}}}}}}})

    def emit_metadata():
        meta = dict(METADATA_EXAMPLE)
        meta["sessionId"] = session_id
        send({{"jsonrpc": "2.0", "method": "_kiro.dev/metadata", "params": meta}})

    def _total_credit():
        return sum(m["value"] for m in (METADATA_EXAMPLE.get("meteringUsage") or [])
                   if m.get("unit") == "credit")

    def emit_partial_metadata(value):
        meta = {{"sessionId": session_id,
                "meteringUsage": [{{"value": value, "unit": "credit", "unitPlural": "credits"}}]}}
        send({{"jsonrpc": "2.0", "method": "_kiro.dev/metadata", "params": meta}})

    def emit_final_metadata(value):
        meta = dict(METADATA_EXAMPLE)
        meta["sessionId"] = session_id
        meta["meteringUsage"] = [{{"value": value, "unit": "credit", "unitPlural": "credits"}}]
        send({{"jsonrpc": "2.0", "method": "_kiro.dev/metadata", "params": meta}})

    def emit_bad_metadata():
        # credit 엔트리 value가 수치가 아닌 문자열 — acp_runner의
        # "ACP metering value가 수치가 아님" 방어 경로(final-fix I1) 검증용.
        meta = {{"sessionId": session_id,
                "meteringUsage": [{{"value": "abc", "unit": "credit", "unitPlural": "credits"}}]}}
        send({{"jsonrpc": "2.0", "method": "_kiro.dev/metadata", "params": meta}})

    if VARIANT == "bad_metering":
        emit_update()
        emit_bad_metadata()
        send({{"jsonrpc": "2.0", "id": req["id"], "result": {{"stopReason": "end_turn"}}}})
    elif VARIANT == "late_metadata":
        emit_update()
        send({{"jsonrpc": "2.0", "id": req["id"], "result": {{"stopReason": "end_turn"}}}})
        time.sleep(0.3)
        emit_metadata()
    elif VARIANT == "multi_metadata":
        half = _total_credit() / 2
        emit_update()
        emit_partial_metadata(half)  # 응답 전, turnDurationMs 없음(아직 "최종"이 아님)
        send({{"jsonrpc": "2.0", "id": req["id"], "result": {{"stopReason": "end_turn"}}}})
        time.sleep(0.3)
        emit_final_metadata(_total_credit() - half)  # 응답 후, turnDurationMs 포함(최종)
    elif VARIANT == "no_metadata":
        # 텍스트는 정상 방출하되 _kiro.dev/metadata를 한 번도 보내지 않는다 —
        # metering 미수신 fail-fast 계약(REQ-013 확장) 검증용.
        emit_update()
        send({{"jsonrpc": "2.0", "id": req["id"], "result": {{"stopReason": "end_turn"}}}})
    else:
        emit_update()
        emit_metadata()
        send({{"jsonrpc": "2.0", "id": req["id"], "result": {{"stopReason": "end_turn"}}}})

    # 종료(EOF) 대기 — 부모가 turn 뒤 grace 드레인 후 terminate 보낸다.
    while read_line() is not None:
        pass


if __name__ == "__main__":
    main()
'''
