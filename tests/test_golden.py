"""REQ-003 / REQ-004 — 행위 보존 게이트 (P0: 현행 진입점).

이 테스트는 리팩토링의 안전그물이다. 커밋본 md를 정답지로 삼아, 도구 출력이
1바이트라도 달라지면 즉시 실패한다.
"""
from pathlib import Path

from conftest import run

GOLDEN = Path(__file__).parent / "golden"


def test_req003_stage_stats_rv3_byte_identical(repo, sut):
    """REQ-003 (P0): stage_stats가 rv3 데이터로 커밋본을 byte-identical 재현."""
    out = repo / "results" / "stage-stats.md"
    before = out.read_bytes()
    try:
        p = run(["tools/stage_stats.py", "41", "42", "43"], cwd=repo)
        assert p.returncode == 0, p.stderr
        assert out.read_bytes() == (GOLDEN / "stage-stats.rv3.md").read_bytes()
    finally:
        out.write_bytes(before)


def test_req004_token_stats_session1_byte_identical(session1_root):
    """REQ-004 (P0): token_stats가 세션1 데이터로 커밋본을 byte-identical 재현."""
    p = run(["tools/token_stats.py"], cwd=session1_root)
    assert p.returncode == 0, p.stderr
    produced = session1_root / "results" / "token-stats.md"
    assert produced.read_bytes() == (GOLDEN / "token-stats.session1.md").read_bytes()
