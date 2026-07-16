"""테스트 공용 픽스처.

두 도구 모두 데이터 경로를 CLI 인자로 받는다(REQ-001). 그래서 '가짜 저장소 루트'가
필요 없다 — 테스트는 실제 경로를 인자로 넘긴다. (legacy token_stats.py가 ROOT 기준으로
results/를 읽던 시절에 필요했던 session1_root 심링크 픽스처는 제거됐다.)
"""
import os
import subprocess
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


def run(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    """서브프로세스로 도구를 실행한다 (out-of-process 블랙박스).

    env를 주면 그 값으로 os.environ을 덮어써 실행한다 (예: kn_estimator를
    PYTHONPATH로 공급하는 경우).
    """
    return subprocess.run([PY, *args], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, **env} if env else None)


def kn_estimator_env() -> dict:
    """kn_estimator를 import 가능하게 하는 환경.

    kn_estimator는 optional 의존이다 — 프로덕션 코드는 그냥 `import scan`만 하고,
    모듈을 찾게 해주는 일은 설치 환경의 몫이다(REQ-012: tokenstats/ 안에
    sys.path.insert 0건). 아직 패키지로 vendoring되기 전이라 테스트가
    PYTHONPATH로 공급한다 — Task 8에서 vendored 모듈로 대체된다.
    """
    return {"PYTHONPATH": str(REPO / "tools" / "kn_estimator")}
