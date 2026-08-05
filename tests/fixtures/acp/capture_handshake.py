"""ACP 핸드셰이크 캡처 러너북 (REQ-018) — 실기기 kiro-cli 대상 initialize·session/new
왕복을 캡처해 `handshake.json`으로 커밋한다. 스텁 서버(`tests/helpers/acp_stub.py`)와
단위 테스트(`tests/unit/test_acp_runner.py::test_kc_req018_*`)가 이 값을 재생·대조한다.

실행: `.venv/bin/python tests/fixtures/acp/capture_handshake.py`
전제: 이 머신에 `kiro-cli`가 PATH에 있고 로그인돼 있어야 한다(대화형 인증 불필요 —
기존 로그인 세션을 그대로 쓴다. runner.py와 동일한 인증 정책).

**프롬프트 없음 = 과금 0 이라는 주장에 대한 정직 고지(리뷰 반영):** 이 스크립트는
`session/prompt`를 보내지 않는다(initialize·session/new만 왕복). 이것이 "과금이
발생하지 않는다"는 뜻은 **프로토콜 의미론(과금은 턴 단위 meteringUsage 알림으로
보고되고, 여기서는 턴을 시작하지 않음)에 근거한 추론이며, 실측으로 보장된 사실이
아니다** — kirocrew·kiro-cli 백엔드가 핸드셰이크 자체에 비용을 매기지 않는다는
것을 이 스크립트가 직접 검증하지는 않는다. 확인이 필요하면 캡처 실행 전후로 계정
사용량 조회 API(GetUsageLimits)를 별도로 조회해 크레딧 잔액 변화가 없는지
대조하는 것이 유일한 실측 방법이다 — 이 저장소는 그 API 클라이언트를 범위에 넣지
않는다(design spec §비목표: GetUsageLimits 계정 API 차분은 이번 범위 제외).
필요하면 `kiro-cli` 자체의 사용량 조회 명령(있다면) 또는 웹 콘솔에서 캡처 전후
잔액을 수동 대조하라 — 이 단계는 선택이며 이 스크립트는 수행하지 않는다.

**재캡처(드리프트 대비)**: kiro-cli 업그레이드 후 acp_runner 테스트가 실패하면
이 스크립트를 다시 실행해 `handshake.json`을 갱신하고, 변경 사유를 커밋 메시지에
남긴다. 정기 CI가 아니라 수동 러너북이다(REQ-018 — CI에 실기기 kiro-cli가 없다).
"""
import json
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

from tokenstats.core.acp_runner import INITIALIZE_PARAMS

_EXE = "kiro-cli"
_HANDSHAKE_TIMEOUT_S = 20.0

# 2026-08-05 PoC 실측값(design spec §2 인용) — 이 머신의 실제 캡처 응답에는
# meteringUsage가 포함되지 않으므로(프롬프트를 보내지 않아 턴이 없음) 대표
# metadata 프레임 예시는 별도 상수로 병기한다. 캡처 시점(metadata_captured_at)은
# initialize/session_new 캡처 시점(captured_at)과 분리 기록한다(리뷰 반영 — 이
# 값들은 서로 다른 실행에서 관측됐다).
_METADATA_EXAMPLE = {
    "contextUsagePercentage": 3.5739998817443848,
    "meteringUsage": [
        {"value": 0.02880384444444444, "unit": "credit", "unitPlural": "credits"},
    ],
    "turnDurationMs": 2700,
}
_METADATA_CAPTURED_AT = "2026-08-05"

OUT_PATH = Path(__file__).resolve().parent / "handshake.json"


class _CaptureFailed(Exception):
    """캡처 왕복 자체가 실패했을 때(로그인 만료 등) — 값을 지어내지 않고 STOP."""


def _reader_loop(proc: subprocess.Popen, q: "queue.Queue") -> None:
    try:
        for line in iter(proc.stdout.readline, ""):
            s = line.strip()
            if not s:
                continue
            try:
                q.put(json.loads(s))
            except json.JSONDecodeError:
                continue  # 비-JSON 로그 혼입 — 무시하고 계속(acp_runner와 동일 정책)
    finally:
        q.put(None)


def _capture() -> dict:
    exe = shutil.which(_EXE)
    if exe is None:
        raise _CaptureFailed(f"'{_EXE}' 가 PATH에 없습니다 — 설치·로그인 확인 필요")

    try:
        version_proc = subprocess.run([exe, "--version"], capture_output=True, text=True,
                                      timeout=10)
    except subprocess.TimeoutExpired:
        raise _CaptureFailed(f"'{_EXE} --version' 타임아웃(10s)")
    if version_proc.returncode != 0 or not version_proc.stdout.strip():
        raise _CaptureFailed(f"'{_EXE} --version' 실패(rc={version_proc.returncode}): "
                             f"{version_proc.stderr[:400]}")
    kiro_cli_version = version_proc.stdout.strip()

    tmp_cwd = tempfile.mkdtemp(prefix="acp-capture-")
    proc = None
    reader = None
    try:
        proc = subprocess.Popen([exe, "acp"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, bufsize=1)
        q: "queue.Queue" = queue.Queue()
        reader = threading.Thread(target=_reader_loop, args=(proc, q), daemon=True)
        reader.start()

        def send(method: str, params: dict, msg_id: int) -> dict:
            msg = {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params}
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
            return msg

        def recv(msg_id: int, phase: str) -> dict:
            deadline = time.monotonic() + _HANDSHAKE_TIMEOUT_S
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise _CaptureFailed(f"{phase} 응답 타임아웃({_HANDSHAKE_TIMEOUT_S}s) "
                                        "— 로그인 만료·네트워크 문제 가능성")
                try:
                    obj = q.get(timeout=remaining)
                except queue.Empty:
                    raise _CaptureFailed(f"{phase} 응답 타임아웃({_HANDSHAKE_TIMEOUT_S}s)")
                if obj is None:
                    rc = proc.poll()
                    raise _CaptureFailed(f"{phase} 단계에서 kiro-cli acp 가 종료됨(rc={rc}) "
                                        "— 로그인 만료 등 확인 필요")
                if "method" in obj and obj.get("id") is not None:
                    continue  # 클라이언트발 요청 — 캡처 목적에선 무응답으로 무시
                if obj.get("id") == msg_id:
                    if "error" in obj:
                        raise _CaptureFailed(f"{phase} 오류 응답: {obj['error']}")
                    return obj
                continue  # 알림 등 — 무시하고 대기 계속

        init_req = send("initialize", INITIALIZE_PARAMS, 1)
        init_resp = recv(1, "initialize")

        session_req = send("session/new", {"cwd": tmp_cwd, "mcpServers": []}, 2)
        session_req["params"]["cwd"] = "<tmpdir>"  # 로컬 임시 경로 마스킹(캡처마다 값이 바뀌어 diff 노이즈가 되는 것을 방지)
        session_resp = recv(2, "session/new")
        # session/new 응답은 handshake.json에 전문을 커밋하지 않는다 — 실 응답에는
        # 이 계정에 설정된 agent/mode 로스터 전체(이름·설명 등)가 담기는데 REQ-018은
        # initialize 파라미터 일치만 요구하고(테스트도 그것만 단언한다), 스텁도
        # session/new 응답을 별도 고정값으로 하드코딩해 재생한다(tests/helpers/
        # acp_stub.py) — 그 목록을 커밋할 이유가 없다. sessionId 키 존재 여부만
        # 확인해 왕복 자체가 성공했음을 남긴다.
        if not isinstance(session_resp.get("result"), dict) or "sessionId" not in session_resp["result"]:
            raise _CaptureFailed(f"session/new 응답에 sessionId 없음: {session_resp}")
        session_resp_summary = {
            "jsonrpc": session_resp.get("jsonrpc"), "id": session_resp.get("id"),
            "result": {"sessionId_present": True},
        }

        return {
            "captured_at": date.today().isoformat(),
            "kiro_cli_version": kiro_cli_version,
            "initialize": {"request": init_req, "response": init_resp},
            "session_new": {"request": session_req, "response": session_resp_summary},
            "metadata_example": _METADATA_EXAMPLE,
            "metadata_captured_at": _METADATA_CAPTURED_AT,
        }
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        pass
        if reader is not None:
            reader.join(timeout=1.0)
        shutil.rmtree(tmp_cwd, ignore_errors=True)


def main() -> int:
    try:
        handshake = _capture()
    except _CaptureFailed as e:
        print(f"BLOCKED: 캡처 실패 — {e}", file=sys.stderr)
        print("값을 지어내지 않습니다. 로그인 상태(kiro-cli whoami 등)를 확인하고 "
              "재시도하세요.", file=sys.stderr)
        return 1
    OUT_PATH.write_text(json.dumps(handshake, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(f"OK: {OUT_PATH} 갱신 (kiro_cli_version={handshake['kiro_cli_version']}, "
          f"captured_at={handshake['captured_at']})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
