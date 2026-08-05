"""ACP(Agent Client Protocol) 러너 — `kiro-cli acp` JSON-RPC 클라이언트
(stdlib-only, kirocrew REQ-012/013/018). PoC-B v2 스크립트의 정리판.

`run_kiro_acp(prompt)`는 `kiro-cli acp`를 스폰해 `initialize` → `session/new`
→ `session/prompt` 왕복 1턴을 수행하고 `(응답 텍스트, usage 메타)`를 반환한다.
usage 메타는 `_kiro.dev/metadata` 알림(meteringUsage/turnDurationMs/
contextUsagePercentage)에서 뽑는다 — kiro-stats의 나머지 부분과 달리 이
값들은 stderr footer가 아니라 ACP 스트림에서 실측된다(design spec §배경 1).

**initialize 계약(실기기 확정값, `tests/fixtures/acp/handshake.json` 캡처
근거)**: `protocolVersion`은 공개 ACP 스펙(정수)과 달리 문자열
`"2025-08-22"`을 보낸다 — kiro-cli 2.16.1 실기기가 이 문자열로 INIT-OK를
반환함을 2026-08-05 PoC로 실측했다(캡처 절차: `tests/fixtures/acp/
capture_handshake.py`). `clientCapabilities`는 도구 서빙을 광고하지 않는다
(`fs.readTextFile/writeTextFile=false`, `terminal=false`).

**순서-비의존 계약**: meteringUsage 알림이 `session/prompt` 응답 이전/이후 중
어느 쪽에도 올 수 있으므로, 응답 수신 후에도 `grace`초 동안 pending 알림을
드레인한다. `turn_duration_ms`가 채워졌고(=턴을 마감하는 최종 metadata
프레임을 봤다는 신호) 큐가 비었으면 조기 반환한다(스위트 지연 방지) — credits
가 0으로 보고될 수도 있는 정상값이라 "credits > 0"을 조기 반환 신호로 쓰지
않는다(리뷰 반영: 여러 metadata 프레임이 올 때 첫 프레임만 보고 끊기는 결함
방지).

**metadata 미수신은 실패(REQ-013 확장, 리뷰 반영)**: 텍스트는 받았지만
`_kiro.dev/metadata` 알림을 한 번도 못 받으면(프로토콜 드리프트 등)
`credits=0.0`을 조용히 반환하지 않는다 — "측정 실패"를 "0원 확정"으로
둔갑시키는 것은 이 저장소가 경계하는 부류의 거짓 주장이다(CLAUDE.md "도구는
수치·표만 산출... 결론을 박아두면 다른 데이터셋에 물렸을 때 거짓이 된다").
이 경우 `RunnerFailed`로 올린다.

**클라이언트발 요청**: ACP는 양방향이라 에이전트가 `session/request_
permission` 등 id 있는 요청을 보낼 수 있다(라벨링 프롬프트는 도구 사용을
금지하지만 보장은 아니다). 즉시 JSON-RPC 오류(-32601 method not found)로
응답해 데드락을 막는다 — 전체 타임아웃이 최종 백스톱이다. 자동 응답 횟수에는
상한이 있다(폭주하는 피어에 대한 방어 — 응답 자체의 stdin write에는 데드라인을
걸 수 없으므로, 시도 횟수를 bounded하게 유지하는 것이 실질적 방어선이다).

실패 모드는 전부 `tokenstats.core.runner.RunnerFailed`로 통일한다(새 예외를
만들지 않는다 — 기존 러너 실패 계약과 동일하게 exit 3으로 수렴시키기 위해).
"""
import json
import queue
import shutil
import subprocess
import tempfile
import threading
import time

from tokenstats.core.runner import RunnerFailed

_EXE = "kiro-cli"
_PROTOCOL_VERSION = "2025-08-22"
_CLIENT_CAPABILITIES = {
    "fs": {"readTextFile": False, "writeTextFile": False},
    "terminal": False,
}

INITIALIZE_PARAMS = {
    "protocolVersion": _PROTOCOL_VERSION,
    "clientCapabilities": _CLIENT_CAPABILITIES,
}

_MAX_CLIENT_REQUESTS = 1000  # 폭주 피어 방지용 상한(정상 경로는 0~1건)


def run_kiro_acp(prompt: str, timeout: float = 300.0, grace: float = 2.0) -> tuple[str, dict]:
    """`kiro-cli acp` 1턴 왕복. 반환: `(텍스트, usage_meta)`.

    usage_meta = `{"credits": float, "turn_duration_ms": int|None,
    "context_usage_pct": float|None, "source": "acp_metering"}`.
    `timeout`은 스폰부터 프롬프트 응답까지 전 구간이 공유하는 단일 데드라인(초,
    단계별 개별 타임아웃이 아니라 전체 백스톱). `grace`는 응답 수신 후 후행
    metadata를 기다리는 유예(초). 실패는 전부 `RunnerFailed`.
    """
    exe = shutil.which(_EXE)
    if exe is None:
        raise RunnerFailed(f"'{_EXE}' 가 이 머신에 없습니다 (PATH에서 못 찾음)")

    tmp_cwd = tempfile.mkdtemp(prefix="acp-runner-")
    proc: subprocess.Popen | None = None
    reader: threading.Thread | None = None
    text_chunks: list[str] = []
    usage = {"credits": 0.0, "turn_duration_ms": None, "context_usage_pct": None}
    metadata_seen = False
    client_request_count = 0

    try:
        try:
            proc = subprocess.Popen(
                [exe, "acp"], cwd=tmp_cwd,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, bufsize=1,
            )
        except OSError as e:
            raise RunnerFailed(f"'{_EXE} acp' 스폰 실패(OS): {e}")
        if proc.stdin is None or proc.stdout is None:
            raise RunnerFailed(
                f"'{_EXE} acp' 프로세스에 stdin/stdout 파이프가 없음(예상 밖 Popen 상태)")
        # 위 가드로 non-None임이 확정된 스트림을 별도 지역 변수로 뽑아둔다 —
        # pyright의 Optional narrowing은 중첩 함수(클로저) 안의 `proc.stdin`
        # 참조까지는 전파되지 않으므로(클로저는 나중에 실행될 수 있어 narrowing이
        # 그 시점까지 안전하다고 보장할 수 없음), 클로저가 캡처하는 지역 변수
        # 쪽으로 non-Optional 타입을 확정해 넘긴다.
        proc_stdin = proc.stdin
        proc_stdout = proc.stdout

        q: "queue.Queue" = queue.Queue()

        def _read_loop():
            try:
                try:
                    for line in iter(proc_stdout.readline, ""):
                        s = line.strip()
                        if not s:
                            continue
                        try:
                            obj = json.loads(s)
                        except json.JSONDecodeError:
                            continue  # 비-JSON 로그 혼입 — 무시하고 계속(크래시 금지)
                        if not isinstance(obj, dict):
                            continue  # JSON이지만 object가 아님(배열/스칼라/null) — 동일 취급
                        q.put(obj)
                except (ValueError, OSError):
                    # 메인 스레드가 finally에서 proc.stdout.close()를 부르는 타이밍과
                    # 이 스레드의 readline()이 겹치면 "read of closed file"(ValueError)
                    # 이나 OSError가 날 수 있다 — 그냥 스레드 종료 신호로 취급하고
                    # stderr로 새는 트레이스백을 막는다(리더 스레드는 daemon이라
                    # 어차피 곧 죽는다).
                    pass
            finally:
                q.put(None)  # stdout EOF/프로세스 종료 신호(dict가 아니므로 데이터 프레임과 구분됨)

        reader = threading.Thread(target=_read_loop, daemon=True)
        reader.start()

        deadline = time.monotonic() + timeout

        def _send(method: str, params: dict, msg_id: int) -> None:
            msg = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params}
            try:
                proc_stdin.write(json.dumps(msg) + "\n")
                proc_stdin.flush()
            except (BrokenPipeError, OSError) as e:
                raise RunnerFailed(f"ACP 요청 전송 실패({method}): {e}")

        def _send_error(msg_id, code: int, message: str) -> None:
            err = {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
            try:
                proc_stdin.write(json.dumps(err) + "\n")
                proc_stdin.flush()
            except (BrokenPipeError, OSError):
                pass  # 파이프가 이미 죽었으면 무시 — 후속 대기가 타임아웃/EOF로 처리

        def _is_plain_number(value) -> bool:
            # bool은 int의 서브클래스라 isinstance(v, (int, float))만으로는
            # True/False가 새어 들어온다 — labeling_cost 등 하류 수치 필드로
            # bool이 흘러가는 타입 오염을 막는다.
            return isinstance(value, (int, float)) and not isinstance(value, bool)

        def _apply_side_effects(obj: dict) -> None:
            nonlocal metadata_seen
            method = obj.get("method")
            params = obj.get("params") or {}
            if method == "_kiro.dev/metadata":
                metadata_seen = True
                context_usage_pct = params.get("contextUsagePercentage")
                if _is_plain_number(context_usage_pct):
                    usage["context_usage_pct"] = context_usage_pct

                metering_usage = params.get("meteringUsage")
                if metering_usage is not None and not isinstance(metering_usage, list):
                    raise RunnerFailed(
                        "ACP metering 형식 이상 — meteringUsage가 list가 아님: "
                        f"{metering_usage!r}")
                for metering_entry in metering_usage or []:
                    if not isinstance(metering_entry, dict) or metering_entry.get("unit") != "credit":
                        continue
                    raw_credit_value = metering_entry.get("value")
                    try:
                        credit_value = (float(raw_credit_value)
                                        if raw_credit_value is not None else 0.0)
                    except (TypeError, ValueError):
                        raise RunnerFailed(
                            "ACP metering value가 수치가 아님 — "
                            f"{raw_credit_value!r}")
                    usage["credits"] += credit_value

                turn_duration_ms = params.get("turnDurationMs")
                if _is_plain_number(turn_duration_ms):
                    usage["turn_duration_ms"] = turn_duration_ms
            elif method == "session/update":
                update = params.get("update") or {}
                if update.get("sessionUpdate") == "agent_message_chunk":
                    content = update.get("content") or {}
                    if content.get("type") == "text" and content.get("text"):
                        text_chunks.append(content["text"])

        def _next_frame(phase: str) -> dict:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RunnerFailed(f"ACP 전체 타임아웃({timeout}s) 초과 — {phase} 단계에서 대기 중")
            try:
                obj = q.get(timeout=remaining)
            except queue.Empty:
                raise RunnerFailed(f"ACP 전체 타임아웃({timeout}s) 초과 — {phase} 단계에서 대기 중")
            if obj is None:
                rc = proc.poll()
                raise RunnerFailed(f"ACP 프로세스가 {phase} 단계에서 종료됨(rc={rc})")
            return obj

        def _handle_if_client_request(obj: dict) -> bool:
            nonlocal client_request_count
            if "method" in obj and obj.get("id") is not None:
                client_request_count += 1
                if client_request_count > _MAX_CLIENT_REQUESTS:
                    raise RunnerFailed(
                        f"ACP 피어가 클라이언트발 요청을 과도하게 보냄(>{_MAX_CLIENT_REQUESTS}건) "
                        "— 비정상 피어로 판단")
                _send_error(obj["id"], -32601, "Method not found")
                return True
            return False

        def _wait_response(target_id: int, phase: str) -> dict:
            # 동승 정리(kirocrew 증분 1, design spec §7) — 대상 id 프레임에
            # result/error 둘 다 없으면(기형 응답) 남은 전체 타임아웃을 다
            # 기다리지 않고 즉시 실패한다. 파손 모드는 어차피 chat 폴백으로
            # 흡수되므로 지연시간 개선일 뿐 실패 계약 자체는 바뀌지 않는다.
            while True:
                obj = _next_frame(phase)
                if _handle_if_client_request(obj):
                    continue
                if obj.get("id") == target_id:
                    if "result" not in obj and "error" not in obj:
                        raise RunnerFailed(
                            f"ACP {phase} 응답 프레임이 기형(id={target_id} 매칭이지만 "
                            f"result/error 둘 다 없음): {obj!r}")
                    if "error" in obj:
                        raise RunnerFailed(f"ACP {phase} 오류 응답: {obj['error']}")
                    result = obj["result"]
                    if not isinstance(result, dict):
                        raise RunnerFailed(f"ACP {phase} 응답의 result가 object가 아님: {result!r}")
                    return result
                _apply_side_effects(obj)

        _send("initialize", INITIALIZE_PARAMS, 1)
        _wait_response(1, "initialize")

        _send("session/new", {"cwd": tmp_cwd, "mcpServers": []}, 2)
        session_result = _wait_response(2, "session/new")
        session_id = session_result.get("sessionId")
        if not session_id:
            raise RunnerFailed("ACP session/new 응답에 sessionId 없음")

        _send("session/prompt",
             {"sessionId": session_id, "prompt": [{"type": "text", "text": prompt}]}, 3)
        prompt_result = _wait_response(3, "session/prompt")
        stop_reason = prompt_result.get("stopReason")
        if stop_reason is not None and stop_reason != "end_turn":
            raise RunnerFailed(f"ACP 턴이 비정상 종료(stopReason={stop_reason!r})")

        # 응답 후 grace초 유예 드레인 — 후행 metadata 대비(순서-비의존 계약).
        # turn_duration_ms가 채워졌고(최종 metadata 프레임 수신 신호) 큐가 비면
        # 조기 반환(스위트 지연 방지) — credits는 정상적으로 0일 수 있어 조기
        # 반환 신호로 쓰지 않는다(리뷰 반영, #2).
        grace_deadline = time.monotonic() + grace
        while True:
            if usage["turn_duration_ms"] is not None and q.empty():
                break
            remaining = grace_deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                obj = q.get(timeout=remaining)
            except queue.Empty:
                break
            if obj is None:
                break
            if _handle_if_client_request(obj):
                continue
            _apply_side_effects(obj)

        text = "".join(text_chunks).strip()
        if not text:
            raise RunnerFailed("ACP 세션이 빈 응답 텍스트를 반환했습니다")
        if not metadata_seen:
            # 사유 문구에 "metering"을 포함해 다른 실패(핸드셰이크 타임아웃 등)와
            # 구분 가능하게 한다 — Task 5는 이 사유를 stderr 폴백 공시에 실어
            # ACP 폴백 원인을 사람이 읽을 수 있게 노출한다.
            raise RunnerFailed(
                "ACP metering 미수신(_kiro.dev/metadata 알림을 한 번도 받지 못함) — "
                "credits를 실측하지 못했으므로 0으로 보고하지 않고 실패 처리")

        usage["source"] = "acp_metering"
        return text, usage
    finally:
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
        if reader is not None:
            reader.join(timeout=1.0)
        if proc is not None:
            try:
                if proc.stdout:
                    proc.stdout.close()
            except OSError:
                pass
        shutil.rmtree(tmp_cwd, ignore_errors=True)
