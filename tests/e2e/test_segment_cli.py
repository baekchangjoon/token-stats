"""segmentation REQ-020/021 — 러너 공유 모듈·플랫폼 매칭."""
import pytest

from tokenstats.core import runner as runner_mod
from tokenstats.core.runner import RUNNERS, RunnerFailed, run_runner


def test_seg_req020_kiro_runner_command_shape():
    cmd = RUNNERS["kiro"]("hello")
    assert cmd == ["kiro-cli", "chat", "hello", "--no-interactive"]


def test_seg_req020_narrate_shim_reexports():
    from tokenstats.narrate.runner import RUNNERS as legacy
    assert legacy is RUNNERS


def test_seg_req020_oserror_maps_to_runner_failed(monkeypatch):
    """리뷰 G-I3: ARG_MAX 초과(Errno 7) 등 OS 호출 실패도 RunnerFailed로 매핑돼야
    exit 3(러너 실패)로 이어진다 — 크래시로 새면 exit 1/트레이스백과 뒤섞인다."""
    monkeypatch.setattr(runner_mod.shutil, "which", lambda _cmd: "/usr/bin/claude")

    def _raise_oserror(*_args, **_kwargs):
        raise OSError(7, "Argument list too long")

    monkeypatch.setattr(runner_mod.subprocess, "run", _raise_oserror)

    with pytest.raises(RunnerFailed, match="Argument list too long"):
        run_runner("claude", "x" * 10)
