"""테스트 공용 픽스처.

핵심: token_stats는 ROOT(=파일 위치의 부모의 부모) 기준으로 results/ 를 읽는다.
세션1 데이터로 골든을 재현하려면 세션1 데이터가 results/ 자리에 있는 '가짜 루트'가
필요하다. 심링크로 만든다 — 169MB 데이터를 복사하지 않기 위해서다.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PY = str(REPO / ".venv" / "bin" / "python")
SUT = REPO / "legacy-sut"


@pytest.fixture(scope="session")
def repo() -> Path:
    return REPO


@pytest.fixture(scope="session")
def sut() -> Path:
    if not (SUT / "pom.xml").exists():
        pytest.skip("legacy-sut SUT 없음 — gitignore된 핀 전용 클론이다. "
                    "HANDOFF §2 참조하여 7e21b18을 클론하라.")
    return SUT


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.symlink_to(src)


@pytest.fixture
def session1_root(tmp_path: Path, sut: Path) -> Path:
    """세션1 데이터를 results/ 자리에 놓은 가짜 저장소 루트."""
    root = tmp_path / "root"
    prior = REPO / "results" / "prior-e44fa24"
    _link(prior / "run_ledger.jsonl", root / "results" / "run_ledger.jsonl")
    _link(prior / "endpoints.json", root / "results" / "endpoints.json")
    _link(prior / "runs", root / "results" / "runs")
    _link(sut, root / "legacy-sut")
    _link(REPO / "tools" / "kn_estimator", root / "tools" / "kn_estimator")
    shutil.copy(REPO / "tools" / "token_stats.py", root / "tools" / "token_stats.py")
    return root


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    """서브프로세스로 도구를 실행한다 (out-of-process 블랙박스)."""
    return subprocess.run([PY, *args], cwd=cwd, capture_output=True, text=True)
