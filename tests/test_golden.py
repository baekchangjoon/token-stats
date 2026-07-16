"""REQ-003 / REQ-004 — 행위 보존 게이트 (P1: 신규 CLI 진입점).

이 테스트는 리팩토링의 안전그물이다. 커밋본 md를 정답지로 삼아, 도구 출력이
1바이트라도 달라지면 즉시 실패한다.
"""
from pathlib import Path

from conftest import kn_estimator_env, run

GOLDEN = Path(__file__).parent / "golden"


def test_req004_token_stats_cli_byte_identical(repo, sut, tmp_path):
    """REQ-004 (P1): 신규 CLI가 세션1 골든을 byte-identical 재현."""
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "token-stats.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "session1",
             "--out", str(out)], cwd=repo, env=kn_estimator_env())
    assert p.returncode == 0, p.stderr
    assert out.read_bytes() == (GOLDEN / "token-stats.session1.md").read_bytes()


def test_req003_stage_stats_cli_byte_identical(repo, sut, tmp_path):
    """REQ-003 (P1): 신규 CLI가 같은 골든을 여전히 byte-identical 재현."""
    out = tmp_path / "stage-stats.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "rv3",
             "--reps", "41", "42", "43",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert out.read_bytes() == (GOLDEN / "stage-stats.rv3.md").read_bytes()


def test_req001_stage_stats_runs_outside_repo(repo, sut, tmp_path):
    """REQ-001: 저장소 루트 가정 없이 임의 경로로 동작."""
    out = tmp_path / "deep" / "nested" / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "rv3", "--reps", "41",
             "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert out.exists()


def test_req002_stage_stats_needs_no_ledger(repo, sut, tmp_path):
    """REQ-002: 원장 없이도 동작한다 (stage_stats는 원장을 읽지 않는다)."""
    runs = tmp_path / "runs"
    runs.symlink_to(repo / "results" / "runs")
    # 원장 파일이 없는 디렉터리다 — --ledger 인자 자체가 존재하지 않아야 한다
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(runs),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(tmp_path / "r.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "r.md").read_bytes() == (GOLDEN / "stage-stats.rv3.md").read_bytes()


def test_req027_reps_override(repo, sut, tmp_path):
    """REQ-027: --reps가 프로파일 default_reps를 덮어쓴다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    # rep 41 단독이면 legacy가 "1회차 단일 측정" 취지 문구를 낸다
    assert "v2 — rep [41] 중앙값" in out.read_text()
