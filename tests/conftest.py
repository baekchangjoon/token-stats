"""테스트 공용 픽스처.

두 도구 모두 데이터 경로를 CLI 인자로 받는다(REQ-001). 그래서 '가짜 저장소 루트'가
필요 없다 — 테스트는 실제 경로를 인자로 넘긴다. (legacy token_stats.py가 ROOT 기준으로
results/를 읽던 시절에 필요했던 session1_root 심링크 픽스처는 제거됐다.)

`sut` 픽스처는 gitignore된 핀 전용 외부 클론이 아니라 저장소에 커밋된 합성
SUT(`examples/demo/sut`, generalization REQ-016)를 가리킨다 — 별도 클론 없이
상시 실행된다(스킵 없음).
"""
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PY = str(REPO / ".venv" / "bin" / "python")
SUT = REPO / "examples" / "demo" / "sut"


@pytest.fixture(autouse=True)
def _isolate_kirocrew_home(monkeypatch, tmp_path):
    """kirocrew REQ-011 — 개발 머신·CI의 실존 ~/.kiro/crew가 어떤 테스트에도
    영향을 못 주도록 KIROCREW_HOME을 존재하지 않는 tmp 하위 경로로 고정한다.
    함수 스코프 monkeypatch라 테스트별 자동 복원된다(누수 없음). 개별 테스트는
    자기 monkeypatch.setenv/delenv로 덮어쓴다(REQ-002의 delenv 케이스 포함)."""
    monkeypatch.setenv("KIROCREW_HOME", str(tmp_path / "no-kirocrew-here"))


@pytest.fixture(scope="session")
def repo() -> Path:
    return REPO


@pytest.fixture(scope="session")
def sut() -> Path:
    return SUT


def run(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    """서브프로세스로 도구를 실행한다 (out-of-process 블랙박스).

    env를 주면 그 값으로 os.environ을 덮어써 실행한다.
    """
    return subprocess.run([PY, *args], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, **env} if env else None)
