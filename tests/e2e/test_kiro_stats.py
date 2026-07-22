"""kiro-stats CLI E2E(블랙박스) — 설치된 콘솔 스크립트/모듈을 서브프로세스로 구동.

REQ-011(임의 경로 동작), REQ-012(--endpoints 부재 표기), REQ-015(정직한 실패),
REQ-016(unknown 모드 비용 생략), REQ-017(설치된 콘솔 스크립트)을 검증한다.
음성 통제(test_e2e_plan_no_usd_no_token_cols)가 정직성 게이트의 최종 관문이다.
"""
import json
import subprocess
from pathlib import Path

from tests.fixtures.kiro import build

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")


def _run(args, cwd):
    return subprocess.run([PY, "-m", "tokenstats.cli_kiro", *args],
                          cwd=cwd, capture_output=True, text=True)


def test_e2e_plan_no_usd_no_token_cols(tmp_path):
    """REQ-006 음성통제: plan 리포트·JSON에 cost_usd/토큰 열 부재."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"],
                                              credits=0.4)])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    body = out.read_text() + js.read_text()
    assert "cost_usd" not in body and "$" not in out.read_text()
    assert '"input_tokens": 0' not in js.read_text()


def test_e2e_cli_runs_arbitrary_paths(tmp_path):
    """REQ-011: 저장소 밖 임의 경로."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0 and out.exists()


def test_e2e_missing_ledger_exit2(tmp_path):
    """REQ-015: 입력 부재 → exit 2 + 진단."""
    p = _run(["--db", str(tmp_path/"none.sqlite3"), "--ledger", str(tmp_path/"none.jsonl"),
              "--out", str(tmp_path/"r.md")], cwd=tmp_path)
    assert p.returncode == 2 and ("none" in p.stderr)


def test_e2e_unknown_mode_skips_cost_exit0(tmp_path):
    """REQ-016: unknown 모드 → 비용 생략 + limits 사유, exit 0."""
    conv = build.unknown_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/x/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0
    limits = json.loads(js.read_text())["limits"]
    assert any("unknown" in x["code"] for x in limits)


def test_e2e_no_endpoints_noted(tmp_path):
    """REQ-012: --endpoints 부재 시 limits에 ep_cross_correction_disabled."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
         cwd=tmp_path)
    codes = [x["code"] for x in json.loads(js.read_text())["limits"]]
    assert "ep_cross_correction_disabled" in codes


def test_e2e_console_script_help(tmp_path):
    """REQ-017: 설치된 콘솔 스크립트가 저장소 밖에서 동작."""
    binp = REPO / ".venv" / "bin" / "kiro-stats"
    p = subprocess.run([str(binp), "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0 and "usage" in p.stdout.lower()


def test_e2e_corrupt_db_exit2(tmp_path):
    """REQ-015(손상 입력): 비-SQLite 파일을 --db로 주면 raw 트레이스백 없이 exit 2."""
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    db.write_text("이것은 SQLite 파일이 아니다")
    build.build_ledger(led, [build.ledger_row(conversation_id="whatever")])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(db) in p.stderr


def test_e2e_corrupt_endpoints_exit2(tmp_path):
    """REQ-015(손상 입력): 손상 JSON을 --endpoints로 주면 raw 트레이스백 없이 exit 2."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    ep = tmp_path/"endpoints.json"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    ep.write_text("{이것은 유효한 JSON이 아니다")
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--endpoints", str(ep)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(ep) in p.stderr


def test_e2e_missing_endpoints_exit2(tmp_path):
    """REQ-015(--endpoints 부재): 지정됐지만 존재하지 않는 경로는 조용히 무시하지 않고 exit 2."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    ep = tmp_path/"none-endpoints.json"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--endpoints", str(ep)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(ep) in p.stderr


def test_e2e_total_join_miss_exit2(tmp_path):
    """REQ-015(전체 불일치): 원장의 conversation_id가 전부 SQLite에 없으면 exit 2."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id="존재하지-않는-대화-id")])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert "0건" in p.stderr
