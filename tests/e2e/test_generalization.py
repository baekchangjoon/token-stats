"""generalization REQ 게이트·결정성 E2E. REQ 정의는
docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md."""
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")


def test_gen_req017_deterministic_fixtures(tmp_path):
    """generalization REQ-017: generate.py 재실행 = 커밋본과 byte 동일."""
    p = subprocess.run([PY, str(REPO / "examples" / "demo" / "generate.py"),
                        "--out", str(tmp_path)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    committed = REPO / "examples" / "demo"
    for f in sorted(tmp_path.rglob("*")):
        if f.is_file():
            rel = f.relative_to(tmp_path)
            assert (committed / rel).read_bytes() == f.read_bytes(), rel
