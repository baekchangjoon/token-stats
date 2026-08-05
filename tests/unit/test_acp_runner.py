"""kirocrew REQ-012/013/018 — ACP 러너(`run_kiro_acp`) 정상 경로·가드 계약·
캡처 픽스처 정합. 전부 스텁 서버(`tests/helpers/acp_stub.py`) 대상 — 실
kiro-cli를 스폰하지 않는다(과금·시간 위험 없음).

**PATH 완전 대체·즉시 활성(안전 필수)**: 이 개발 머신에는 실 kiro-cli
2.16.1이 설치돼 있다. 스텁 스크립트의 셔뱅이 이 인터프리터 자신
(`sys.executable`)을 절대경로로 박으므로 PATH에 시스템 python3용 fallback
경로가 필요 없다 — 그래서 `bin_dir` **하나만** 남기고 원 PATH를 완전히
대체한다(이어붙이면 스텁 탐색이 실패했을 때 실 바이너리가 대신 발견돼 최대
300초 대기·실제 과금 위험). `acp_stub` 픽스처가 스텁을 쓰는 즉시 PATH를
활성화해 반환하므로(지연 활성화 콜러블이 아니다), 호출부가 활성화를 깜빡할
여지가 없다."""
import json
import os
import time
from pathlib import Path

import pytest

from tokenstats.core.acp_runner import INITIALIZE_PARAMS, run_kiro_acp
from tokenstats.core.runner import RunnerFailed

from tests.helpers.acp_stub import ANSWER_TEXT, write_acp_stub

HANDSHAKE_PATH = (Path(__file__).resolve().parent.parent / "fixtures" / "acp"
                  / "handshake.json")


@pytest.fixture
def handshake() -> dict:
    return json.loads(HANDSHAKE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def acp_stub(monkeypatch, tmp_path):
    """`write_acp_stub(variant=..., chat_ok=...)`를 즉시 쓰고 PATH를 `bin_dir`
    **단독**으로 대체해 반환한다 — 쓰기와 활성화가 한 호출로 묶여 있어 "스텁만
    쓰고 PATH 활성화를 빠뜨리는" 사고가 구조적으로 불가능하다."""
    bin_dir = tmp_path / "bin"

    def _write(*, variant: str = "ok", chat_ok: bool = True) -> Path:
        write_acp_stub(bin_dir, variant=variant, chat_ok=chat_ok)
        monkeypatch.setenv("PATH", str(bin_dir))
        return bin_dir

    return _write


def test_kc_req012_happy_path_collects_usage(acp_stub, handshake):
    """ok 스텁 → (텍스트, usage) — credits·duration이 handshake.json 값과 일치,
    source=="acp_metering". ok 스텁은 비-JSON 로그 줄도 섞어 방출하므로 이 테스트가
    "무시-계속"(REQ-013)도 상시 검증한다."""
    acp_stub(variant="ok")

    text, usage = run_kiro_acp("아무 프롬프트", timeout=10.0, grace=1.0)

    assert text == ANSWER_TEXT
    me = handshake["metadata_example"]
    assert usage["credits"] == pytest.approx(me["meteringUsage"][0]["value"])
    assert usage["turn_duration_ms"] == me["turnDurationMs"]
    assert usage["context_usage_pct"] == pytest.approx(me["contextUsagePercentage"])
    assert usage["source"] == "acp_metering"


def test_kc_req012_late_metadata_drained(acp_stub, handshake):
    """late_metadata 스텁(응답 뒤에 metadata 방출) → credits 여전히 수집(유예 드레인)."""
    acp_stub(variant="late_metadata")

    text, usage = run_kiro_acp("아무 프롬프트", timeout=10.0, grace=2.0)

    assert text == ANSWER_TEXT
    me = handshake["metadata_example"]
    assert usage["credits"] == pytest.approx(me["meteringUsage"][0]["value"])
    assert usage["source"] == "acp_metering"


def test_kc_req012_multi_metadata_frames_summed(acp_stub, handshake):
    """multi_metadata 스텁(응답 전 부분 metadata + 응답 후 최종 metadata, 총 2건) →
    credits가 두 프레임 합으로 집계된다 — "첫 프레임에서 credits>0을 보자마자 조기
    반환해 두 번째 프레임을 놓치는" 회귀 방지(조기 반환 신호는 turn_duration_ms
    존재 여부여야 한다)."""
    acp_stub(variant="multi_metadata")

    text, usage = run_kiro_acp("아무 프롬프트", timeout=10.0, grace=2.0)

    assert text == ANSWER_TEXT
    me = handshake["metadata_example"]
    total_credit = sum(m["value"] for m in me["meteringUsage"] if m["unit"] == "credit")
    assert usage["credits"] == pytest.approx(total_credit)
    assert usage["turn_duration_ms"] == me["turnDurationMs"]


def test_kc_req013a_no_metadata_raises(acp_stub):
    """no_metadata 스텁(텍스트는 정상, _kiro.dev/metadata 0건) → RunnerFailed +
    사유에 "metering"이 포함(다른 실패 사유와 구분 가능해야 함 — Task 5가 이
    사유를 stderr 폴백 공시에 실을 예정). "측정 실패를 0원 확정으로 둔갑시키지
    않는다"는 계약(self-review 발견, REQ-013 확장)의 직접 검증."""
    acp_stub(variant="no_metadata")

    with pytest.raises(RunnerFailed, match="metering"):
        run_kiro_acp("아무 프롬프트", timeout=5.0, grace=0.2)


def test_kc_req013a_bad_metering_raises(acp_stub):
    """bad_metering 스텁(credit 엔트리 value가 수치가 아닌 문자열) →
    `float()` 변환 실패가 트레이스백(예: ValueError)이 아니라 RunnerFailed로
    흡수됨(final-fix I1) + 사유에 "수치가 아님"이 포함."""
    acp_stub(variant="bad_metering")

    with pytest.raises(RunnerFailed, match="수치가 아님"):
        run_kiro_acp("아무 프롬프트", timeout=5.0, grace=0.2)


@pytest.mark.parametrize("variant", ["acp_fails", "empty", "die"])
def test_kc_req013a_failure_modes(acp_stub, variant):
    """acp_fails/empty/die 각 스텁 → RunnerFailed + 사유."""
    acp_stub(variant=variant)

    with pytest.raises(RunnerFailed):
        run_kiro_acp("아무 프롬프트", timeout=5.0, grace=0.2)


def test_kc_req013a_hang_times_out(acp_stub):
    """hang 스텁(무응답) → RunnerFailed(타임아웃). 스위트 지연 방지를 위해 timeout을
    짧게 주입한다."""
    acp_stub(variant="hang")

    t0 = time.monotonic()
    with pytest.raises(RunnerFailed, match="타임아웃"):
        run_kiro_acp("아무 프롬프트", timeout=1.5, grace=0.2)
    assert time.monotonic() - t0 < 10.0  # 실제로 짧게 실패했는지(300s 기다리지 않음)


def test_kc_req013a_missing_executable(tmp_path, monkeypatch):
    """PATH에 kiro-cli 자체가 없음 → RunnerFailed(스폰 이전 가드)."""
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    monkeypatch.setenv("PATH", str(empty_bin))

    with pytest.raises(RunnerFailed):
        run_kiro_acp("아무 프롬프트", timeout=2.0, grace=0.2)


def test_kc_req013b_client_request_rejected(acp_stub, tmp_path, monkeypatch):
    """client_request 스텁 → 스텁이 -32601 응답을 수신했음을 마커 파일로 확인 +
    턴 정상 완료."""
    marker = tmp_path / "client-req-marker.json"
    monkeypatch.setenv("ACP_STUB_CLIENT_REQ_MARKER", str(marker))
    acp_stub(variant="client_request")

    text, usage = run_kiro_acp("아무 프롬프트", timeout=10.0, grace=1.0)

    assert text == ANSWER_TEXT
    assert usage["source"] == "acp_metering"
    assert marker.exists(), "스텁이 클라이언트발 요청에 대한 응답을 못 받음"
    received = json.loads(marker.read_text())
    assert received["id"] == 9001
    assert received["error"]["code"] == -32601


def test_wait_response_malformed_id_frame_fails_immediately(acp_stub):
    """동승 정리(kirocrew 증분 1, design spec §7) — 대상 id 프레임에 result/error
    둘 다 없으면(기형 응답) `_wait_response`가 남은 타임아웃을 다 기다리지 않고
    즉시 RunnerFailed로 실패한다. REQ 미부여(지연시간 개선, "외부 관측 행위
    불변"인 narrow edge — 최종 결과는 여전히 RunnerFailed→chat 폴백). timeout을
    넉넉히 크게(10s) 줘도 훨씬 빠르게(<3s) 실패해야 가드가 실제로 즉시-실패
    경로를 탔음을 증명한다(가드가 없다면 hang과 동일하게 10s까지 대기했을 것)."""
    acp_stub(variant="malformed_id_frame")

    t0 = time.monotonic()
    with pytest.raises(RunnerFailed, match="기형"):
        run_kiro_acp("아무 프롬프트", timeout=10.0, grace=0.2)
    assert time.monotonic() - t0 < 3.0


def test_kc_req018_fixture_meta_and_code_match(handshake):
    """handshake.json에 captured_at/kiro_cli_version 존재 + acp_runner가 보내는
    initialize 파라미터(protocolVersion·clientCapabilities)가 픽스처 캡처 요청과
    일치(주의: 이 게이트는 스냅샷 회귀용 — 업스트림 드리프트는 못 잡는다)."""
    assert handshake["captured_at"]
    assert handshake["kiro_cli_version"]
    assert handshake["metadata_captured_at"]

    captured_params = handshake["initialize"]["request"]["params"]
    assert INITIALIZE_PARAMS == captured_params
