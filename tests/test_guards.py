"""REQ-005/008/009/010/011 — 가드와 종료코드."""
from conftest import run


def test_req005_token_stats_survives_rv3(repo, sut, tmp_path):
    """REQ-005: rv3 데이터에서 ZeroDivisionError로 죽지 않는다 (HANDOFF §3-2 개선 1호)."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "ZeroDivisionError" not in p.stderr
    assert "ValueError" not in p.stderr
    text = out.read_text()
    assert "## A." in text, "rv3에도 flat/flat_template이 있으므로 뷰 A는 렌더된다"
    # rv3엔 per_endpoint arm이 없다 → 뷰 C·D 생략 + 사유
    assert "생략" in text


def test_req010_skip_reasons_in_body_and_stderr(repo, sut, tmp_path):
    """REQ-010: 조용한 생략 금지 — 사유가 본문과 stderr 양쪽에."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(out)], cwd=repo)
    assert "생략" in out.read_text()
    assert "생략" in p.stderr or "skip" in p.stderr.lower()


def test_req009_profile_mismatch_exits_2_with_runid_diagnostic(repo, sut, tmp_path):
    """REQ-009: rv3 데이터 + session1 프로파일 → exit 2 + run_id 수준 진단."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 2
    assert not out.exists(), "리포트를 만들면 안 된다"
    assert "batched-n8-r1" in p.stderr, "기대한 run_id를 보여야 한다"
    assert "flat-n8-r41" in p.stderr, "실재하는 run_id를 보여야 한다"
    # arm 교집합은 실제로 2건({flat, flat_template})이므로 거짓 진단 금지
    assert "arm 교집합" not in p.stderr


def test_req009_stage_stats_also_exits_2(repo, sut, tmp_path):
    """REQ-009: 종료코드 규약은 두 CLI 공통이다."""
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2


def test_req011_exit_code_matrix_missing_path(repo, sut, tmp_path):
    """REQ-011: 입력 경로 부재 → exit 2 + 어느 경로가 왜 실패했는지."""
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(tmp_path / "nope"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2
    assert "nope" in p.stderr


def test_req008_autodetect_without_profile(repo, sut, tmp_path):
    """REQ-008: --profile 없이도 동작하고 보류된 판정을 밝힌다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--reps", "41",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "보류" in text, "의미론이 필요한 판정을 보류했음을 밝혀야 한다"
    # 자동탐지는 존재하는 셀만 렌더 → sonnet 열이 없다
    assert "flat/sonnet" not in text
