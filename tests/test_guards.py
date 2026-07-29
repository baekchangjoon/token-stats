"""REQ-005/008/009/010/011 — 가드와 종료코드 (demo 데이터 + mismatch 픽스처 승계).

인벤토리 #1 승계(generalization REQ-020/024). 10계약 전부 데이터만 demo/mismatch로
교체하고 관계 단언(ZeroDivision 생존·생략 사유 3면 노출·exit 코드·run_id 진단)은
그대로 유지한다.
"""
from pathlib import Path

from conftest import run

MISMATCH = Path(__file__).parent / "fixtures" / "mismatch.toml"


def test_req005_token_stats_survives_zero_division(repo, sut, tmp_path):
    """REQ-005: demo 데이터에서 ZeroDivisionError로 죽지 않는다 (HANDOFF §3-2 개선 1호)."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "ZeroDivisionError" not in p.stderr
    assert "ValueError" not in p.stderr
    text = out.read_text()
    assert "## A." in text, "demo에도 solo/team 셀이 있으므로 뷰 A는 렌더된다"
    # demo view_groups.D는 stub_manifest_runs 미선언 → 뷰 D 일부 생략 + 사유
    assert "생략" in text
    # Finding 4 회귀: 생략 사유가 중첩 괄호로 감싸이면 안 된다 (e2e 경로)
    assert "))" not in text, "생략 사유가 중첩 괄호로 감싸이면 안 된다"


def test_req010_skip_reasons_in_body_stderr_and_json(repo, sut, tmp_path):
    """REQ-010: 조용한 생략 금지 — 사유가 본문·stderr·stats.json 3면에 전부."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    js = tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "생략" in out.read_text()
    assert "생략" in p.stderr or "skip" in p.stderr.lower()
    assert "생략" in js.read_text() or "skip" in js.read_text().lower()


def test_req009_profile_mismatch_exits_2_with_runid_diagnostic(repo, sut, tmp_path):
    """REQ-009: demo 데이터 + mismatch 프로파일 → exit 2 + run_id 수준 진단."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", str(MISMATCH),
             "--out", str(out)], cwd=repo)
    assert p.returncode == 2
    assert not out.exists(), "리포트를 만들면 안 된다"
    assert "solo-n8-r41" in p.stderr, "기대한 run_id를 보여야 한다"
    assert "solo-n3-r1" in p.stderr, "실재하는 run_id를 보여야 한다"
    # arm은 실제로 겹치므로({solo}) 힌트가 나오되, "arm 교집합"이라는 거짓 진단 문구는 없다
    assert "arm 교집합" not in p.stderr
    assert "solo" in p.stderr and "겹치나" in p.stderr


def test_req009_stage_stats_also_exits_2(repo, sut, tmp_path):
    """REQ-009: 종료코드 규약은 두 CLI 공통이다."""
    demo = repo / "examples" / "demo"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", str(MISMATCH),
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2


def test_req011_exit_code_matrix_missing_path(repo, sut, tmp_path):
    """REQ-011: 입력 경로 부재 → exit 2 + 어느 경로가 왜 실패했는지."""
    demo = repo / "examples" / "demo"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(tmp_path / "nope"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2
    assert "nope" in p.stderr


def test_req011_exit_code_matrix_corrupt_endpoints_json(repo, sut, tmp_path):
    """REQ-011: --endpoints가 손상된 JSON이면 exit 2 (raw traceback 금지) — 두 CLI 공통."""
    demo = repo / "examples" / "demo"
    bad_endpoints = tmp_path / "bad_endpoints.json"
    bad_endpoints.write_text("not json{{{")

    p_stage = run(["-m", "tokenstats.cli_stage",
                  "--runs", str(demo / "runs"),
                  "--endpoints", str(bad_endpoints),
                  "--sut", str(sut), "--profile", "demo", "--reps", "1",
                  "--out", str(tmp_path / "stage.md")], cwd=repo)
    assert p_stage.returncode == 2
    assert "Traceback" not in p_stage.stderr
    assert "--endpoints" in p_stage.stderr and str(bad_endpoints) in p_stage.stderr

    p_token = run(["-m", "tokenstats.cli_token",
                  "--ledger", str(demo / "run_ledger.jsonl"),
                  "--runs", str(demo / "runs"),
                  "--endpoints", str(bad_endpoints),
                  "--sut", str(sut), "--profile", "demo",
                  "--out", str(tmp_path / "token.md")], cwd=repo)
    assert p_token.returncode == 2
    assert "Traceback" not in p_token.stderr
    assert "--endpoints" in p_token.stderr and str(bad_endpoints) in p_token.stderr


def test_req011_exit_code_matrix_corrupt_ledger_jsonl(repo, sut, tmp_path):
    """REQ-011: --ledger가 손상된 JSONL이면 exit 2 (raw traceback 금지) — cli_token 전용 인자."""
    demo = repo / "examples" / "demo"
    bad_ledger = tmp_path / "bad_ledger.jsonl"
    bad_ledger.write_text("not jsonl{{{")

    p = run(["-m", "tokenstats.cli_token",
            "--ledger", str(bad_ledger),
            "--runs", str(demo / "runs"),
            "--endpoints", str(demo / "endpoints.json"),
            "--sut", str(sut), "--profile", "demo",
            "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert "--ledger" in p.stderr and str(bad_ledger) in p.stderr


def test_req011_exit_code_matrix_runs_not_a_directory(repo, sut, tmp_path):
    """REQ-011: --runs가 디렉터리가 아니라 파일이면 exit 2 (NotADirectoryError 금지) — 두 CLI 공통."""
    demo = repo / "examples" / "demo"
    not_a_dir = tmp_path / "not_a_dir"
    not_a_dir.write_text("")

    p_stage = run(["-m", "tokenstats.cli_stage",
                  "--runs", str(not_a_dir),
                  "--endpoints", str(demo / "endpoints.json"),
                  "--sut", str(sut), "--profile", "demo", "--reps", "1",
                  "--out", str(tmp_path / "stage.md")], cwd=repo)
    assert p_stage.returncode == 2
    assert "Traceback" not in p_stage.stderr
    assert "--runs" in p_stage.stderr and str(not_a_dir) in p_stage.stderr

    p_token = run(["-m", "tokenstats.cli_token",
                  "--ledger", str(demo / "run_ledger.jsonl"),
                  "--runs", str(not_a_dir),
                  "--endpoints", str(demo / "endpoints.json"),
                  "--sut", str(sut), "--profile", "demo",
                  "--out", str(tmp_path / "token.md")], cwd=repo)
    assert p_token.returncode == 2
    assert "Traceback" not in p_token.stderr
    assert "--runs" in p_token.stderr and str(not_a_dir) in p_token.stderr


def test_req008_autodetect_without_profile(repo, sut, tmp_path):
    """REQ-008: --profile 없이도 동작하고 보류된 판정을 밝힌다."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--reps", "1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "보류" in text, "의미론이 필요한 판정을 보류했음을 밝혀야 한다"
    # 자동탐지는 존재하는 셀만 렌더 → 프로파일에 없는 임의 조합(예: solo/opus)이 없다
    assert "solo/opus" not in text


def test_req008_autodetect_without_profile_token_stats(repo, sut, tmp_path):
    """REQ-008: token-stats도 --profile 없이 동작하고 보류된 판정을 밝힌다 (Finding 3 — 지금까지 수동 확인만 있었다)."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut),
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "Traceback" not in p.stderr
    text = out.read_text()
    assert "보류" in text, "의미론이 필요한 판정을 보류했음을 밝혀야 한다"
