"""kiro-run 파이프라인 E2E(전체) — 크레딧 0(가짜 invoker + fixture SQLite)로 전 구간 검증.

Task 10에서 만든 비용 게이트(REQ-019) + 입력 검증(REQ-020) 일부를 유지하고, Task 11에서
E2E-1~11(REQ-014 파이프라인 관통 + 나머지 REQ의 E2E 수용기준)을 추가한다. 전부 가짜
invoker(`tests/fixtures/kiro_runner`) + fixture SQLite로 크레딧 0에서 돈다 — 실 kiro-cli
호출 없음.
"""
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

from tokenstats.runner.experiment import Experiment, Arm, load_experiment
from tokenstats.runner.kiro_runner import InvokerResult
from tokenstats.runner.orchestrator import run_experiment
from tokenstats.runner.ledger_writer import write_ledger, DEFAULT_LEDGER_NAME
from tokenstats.runner import linker as _linker_mod

from tests.fixtures.kiro_runner import make_fixture_db, fake_invoker

REPO = Path(__file__).resolve().parent.parent.parent
PY = sys.executable

_CANON_FIELDS = {
    "schema_version", "run_id", "variant", "role", "stage", "agent_name",
    "model_requested", "model_resolved", "endpoints", "endpoint_count",
    "ts_start_epoch", "ts_end_epoch", "context_shared_chars", "context_variable_chars",
    "output_chars", "credits_reported", "input_tokens", "output_tokens",
    "cache_read_tokens", "cache_write_tokens", "notes", "conversation_id", "credits",
}


def _run(args, tmp_path):
    return subprocess.run(
        [PY, "-m", "tokenstats.cli_kiro_run", *args],
        capture_output=True, text=True, cwd=tmp_path,
    )


def _make_valid_inputs(tmp_path):
    """비용 게이트까지 통과할 수 있는 최소 유효 입력(experiment/db/sut/endpoints).

    db는 (Task 10 원문의 `db.touch()` 대신) fixture SQLite로 만든다 — 파이프라인이 실제로
    링크 조회를 실행하는 테스트(E2E-8/E2E-25 등)에서 `conversations_v2` 테이블이 없으면
    조회 자체가 OperationalError로 셀 실패(cell_error)를 유발해 원장 행이 아예 안 생기기
    때문(REQ-020/025 E2E가 원장 내용을 검사하려면 유효한(빈) 테이블이 필요).
    """
    sut = tmp_path / "sut"
    sut.mkdir()
    db = tmp_path / "db.sqlite3"
    make_fixture_db(db)
    experiment = tmp_path / "experiment.toml"
    experiment.write_text(
        'name = "exp"\n'
        "est_credits_per_run = 0.05\n\n"
        "[[arms]]\n"
        'name = "flat"\n'
        'topology = "flat"\n'
    )
    endpoints = tmp_path / "endpoints.json"
    endpoints.write_text(json.dumps({
        "n8": [
            {"method": "GET", "path": "/users"},
            {"method": "GET", "path": "/orders"},
            {"method": "POST", "path": "/users"},
        ]
    }))
    return experiment, db, sut, endpoints


def _fast_linker():
    """link_conversation을 retries=1·무대기로 감싼다 — '못 찾음'류 테스트의 기본 대기
    (retries=5 x backoff 0.5s ≈ 2초)를 없애 테스트를 빠르게 유지한다."""
    class _FastLinker:
        @staticmethod
        def link_conversation(db_path, project_key, run_id):
            return _linker_mod.link_conversation(db_path, project_key, run_id,
                                                 retries=1, sleep=lambda s: None)
    return _FastLinker


# ══════════════════════════════════════════════════════════════════════════
# E2E-1 — 파이프라인 관통 (REQ-004, 008, 013, 014, 017, 022, 024, 025)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_pipeline_flat_consumed_by_analyzer(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0", "GET /e1", "GET /e2"], str(db), str(sut),
                            str(tmp_path / "work"), invoker=fake_invoker(db))
    assert bundle["rows"] and bundle["rows"][0]["conversation_id"] == "cid-flat-0-r0"
    assert bundle["rows"][0]["credits"] == 0.05
    # REQ-017/025: 3EP 슬라이스가 셀 하나의 endpoint_count에 그대로 반영된다.
    assert bundle["rows"][0]["endpoint_count"] == 3
    ledger = tmp_path / "kiro_run_ledger.jsonl"; write_ledger(bundle["rows"], ledger)
    # 서브프로젝트 1 kiro-stats가 이 원장+db를 분석 (exit 0)
    ep = tmp_path / "e.json"; ep.write_text(json.dumps({"n8": [{"method": "GET", "path": "/e0"}]}))
    out = tmp_path / "r.md"
    p = subprocess.run([sys.executable, "-m", "tokenstats.cli_kiro",
                        "--db", str(db), "--ledger", str(ledger), "--out", str(out),
                        "--endpoints", str(ep)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert out.exists()


# ══════════════════════════════════════════════════════════════════════════
# C1 회귀 — 러너의 정직한 output_chars=None을 서브프로젝트 1 분석기가 크래시 없이
# 소비한다(리뷰 Critical). subagent 행·링크 실패 행은 output_chars가 키는 있되 값이
# None(honesty gate) — 분석기 ledger_view.build가 `+= None`으로 TypeError를 내면 안 된다.
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_subagent_ledger_consumed_by_analyzer(tmp_path):
    # subagent_per_endpoint 암 → subagent 행은 output_chars=None(ledger_writer, 중복집계 방지).
    # 이 원장을 kiro-stats(서브프로젝트 1)가 그대로 소비할 수 있어야 한다(수정 전엔 exit!=0).
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("sub", "subagent_per_endpoint")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0", "GET /e1"], str(db), str(sut),
                            str(tmp_path / "work"), invoker=fake_invoker(db))
    subs = [r for r in bundle["rows"] if r["role"] == "subagent"]
    assert subs and all(s["output_chars"] is None for s in subs)   # C1 재현 전제조건
    ledger = tmp_path / "kiro_run_ledger.jsonl"; write_ledger(bundle["rows"], ledger)
    ep = tmp_path / "e.json"; ep.write_text(json.dumps({"n8": [{"method": "GET", "path": "/e0"}]}))
    out = tmp_path / "r.md"
    p = subprocess.run([sys.executable, "-m", "tokenstats.cli_kiro",
                        "--db", str(db), "--ledger", str(ledger), "--out", str(out),
                        "--endpoints", str(ep)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr   # 수정 전: TypeError로 non-zero
    assert out.exists()


def test_e2e_flat_partial_link_failure_consumed_by_analyzer(tmp_path):
    # flat 암 2회 실행 — rep0은 정상 링크, rep1은 fixture DB에 전혀 쓰지 않아 링크 실패
    # (REQ-011: conversation_id=None) → output_chars_from_conversation도 None을 반환.
    # None 행과 실측 int 행이 같은 arm에 혼재하는 조건을 재현한다.
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    linked_invoker = fake_invoker(db)

    def invoker(cmd, cwd, timeout_s):
        run_id = re.search(r"RUN_ID\s+([A-Za-z0-9_-]+)", cmd[2]).group(1)
        if run_id.endswith("r0"):
            return linked_invoker(cmd, cwd, timeout_s)
        # r1: 대화를 fixture SQLite에 write하지 않음 → 링크 실패
        return InvokerResult(f"RUN_ID {run_id}\n", " ▸ Credits: 0.05 • Time: 1s",
                             0, False)

    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=invoker, reps=2, linker=_fast_linker())
    rows = bundle["rows"]
    linked = [r for r in rows if r["conversation_id"] is not None]
    unlinked = [r for r in rows if r["conversation_id"] is None]
    assert len(linked) == 1 and len(unlinked) == 1
    assert unlinked[0]["output_chars"] is None       # C1 재현 전제조건
    assert linked[0]["output_chars"] is not None
    ledger = tmp_path / "kiro_run_ledger.jsonl"; write_ledger(rows, ledger)
    ep = tmp_path / "e.json"; ep.write_text(json.dumps({"n8": [{"method": "GET", "path": "/e0"}]}))
    out = tmp_path / "r.md"
    p = subprocess.run([sys.executable, "-m", "tokenstats.cli_kiro",
                        "--db", str(db), "--ledger", str(ledger), "--out", str(out),
                        "--endpoints", str(ep)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr   # 수정 전: TypeError로 non-zero
    assert out.exists()


# ══════════════════════════════════════════════════════════════════════════
# E2E-2 — 크레딧 캡처 (REQ-005)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_credits_captured(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=fake_invoker(db, credits="0.09"))
    assert bundle["rows"][0]["credits"] == 0.09


# ══════════════════════════════════════════════════════════════════════════
# E2E-3 — 크레딧 부재·손상 정직 (REQ-006)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_credits_absent_limit(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=fake_invoker(db, credits=None))
    row = bundle["rows"][0]
    assert row["credits"] is None
    assert "credit_capture_unavailable_headless" in row["notes"]
    assert any("credit_capture_unavailable_headless" in w for w in bundle["warnings"])


def test_e2e_credits_malformed_limit(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=fake_invoker(db, credits="N/A"))
    row = bundle["rows"][0]
    assert row["credits"] is None
    assert "credit_capture_unavailable_headless" in row["notes"]


# ══════════════════════════════════════════════════════════════════════════
# E2E-4 — subagent 원장 형태·값 (REQ-015)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_subagent_ledger(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    exp = Experiment("exp", [Arm("sub", "subagent_per_endpoint")], execution="sequential")
    sut = tmp_path / "sut"; sut.mkdir()
    bundle = run_experiment(exp, ["GET /e0", "GET /e1"], str(db), str(sut),
                            str(tmp_path / "work"), invoker=fake_invoker(db))
    orch = [r for r in bundle["rows"] if r["role"] == "orchestrator"]
    subs = [r for r in bundle["rows"] if r["role"] == "subagent"]
    assert len(orch) == 1 and orch[0]["credits"] == 0.05
    assert len(subs) == 2 and all(s["credits"] is None for s in subs)   # 중복집계 방지
    assert {s["endpoints"][0] for s in subs} == {"GET /e0", "GET /e1"}
    assert all(s["agent_name"] for s in subs)
    assert all(s["agent_name"] != orch[0]["agent_name"] for s in subs)


# ══════════════════════════════════════════════════════════════════════════
# E2E-5 — 링크 내용 매칭 + 실패 정직 (REQ-009, 011)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_link_content_match(tmp_path):
    # 같은 cwd(project_key)에 다른 run_id의 '디코이' 대화가 이미 있어도 오조인하지 않는다.
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    import os
    cwd_key = os.path.realpath(str(sut))
    con = sqlite3.connect(str(db))
    con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                (cwd_key, "cid-decoy", json.dumps({"run_marker": "RUN_ID flat-9-r9"}),
                 1, 1))
    con.commit(); con.close()
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=fake_invoker(db))
    assert bundle["rows"][0]["conversation_id"] == "cid-flat-0-r0"     # 디코이가 아님


def test_e2e_link_missing(tmp_path):
    # 대화를 fixture SQLite에 전혀 write하지 않는 invoker → 재시도 후 conversation_id=None.
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()

    def invoker(cmd, cwd, timeout_s):
        run_id = re.search(r"RUN_ID\s+([A-Za-z0-9_-]+)", cmd[2]).group(1)
        return InvokerResult(f"RUN_ID {run_id}\n", " ▸ Credits: 0.05 • Time: 1s",
                             0, False)

    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=invoker, linker=_fast_linker())
    row = bundle["rows"][0]
    assert row["conversation_id"] is None
    assert "link_missing" in row["notes"]
    assert any("link_missing" in w for w in bundle["warnings"])


# ══════════════════════════════════════════════════════════════════════════
# E2E-6 — flat 암 순도 (REQ-007)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_arm_purity(tmp_path):
    # flat 암인데도 stdout에 use_subagent가 등장 → used_subagent=True + arm_purity_violation.
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    inner = fake_invoker(db)

    def invoker(cmd, cwd, timeout_s):
        res = inner(cmd, cwd, timeout_s)
        return InvokerResult(res.stdout + "\nuse_subagent 로 위임했습니다\n", res.stderr,
                             res.returncode, res.timed_out)

    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=invoker)
    row = bundle["rows"][0]
    assert "arm_purity_violation" in row["notes"]
    assert any("arm_purity_violation" in w for w in bundle["warnings"])


# ══════════════════════════════════════════════════════════════════════════
# E2E-7 — 비용 게이트 (REQ-019) — Task 10 원문 유지 + belt-and-suspenders 원장 부재 단언 추가
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_cost_gate_blocks_without_yes(tmp_path):
    # 최소 유효 입력 준비(experiment/db/sut/endpoints) 생략 없이 실제 파일 생성 후,
    # --yes 없이 실 invoker 경로 요청 → exit 3 + 예상 크레딧 출력, kiro-cli 미호출
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints)], tmp_path)   # --dry-run 없음, --yes 없음
    assert p.returncode == 3 and "예상 크레딧" in p.stderr
    # 검토자 belt-and-suspenders: 게이트에 막히면 원장 파일 자체가 생성되지 않는다.
    assert not (tmp_path / DEFAULT_LEDGER_NAME).exists()


def test_e2e_dry_run_no_gate(tmp_path):
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 0, p.stderr
    assert "예상 크레딧" not in p.stderr            # 게이트 자체가 우회됨
    assert (tmp_path / DEFAULT_LEDGER_NAME).exists()


# ══════════════════════════════════════════════════════════════════════════
# E2E-8 — 원장 스키마 계약 + 기본 파일명 (REQ-013, 016)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_ledger_schema(tmp_path):
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 0, p.stderr
    ledger = tmp_path / DEFAULT_LEDGER_NAME
    assert ledger.exists()                          # 기본 출력명(REQ-016)
    rows = [json.loads(l) for l in ledger.read_text().splitlines() if l.strip()]
    assert rows
    for row in rows:
        assert set(row.keys()) == _CANON_FIELDS      # 서브프로젝트 1 정본 필드셋과 일치
        assert row["schema_version"] == 1


# ══════════════════════════════════════════════════════════════════════════
# E2E-9 — epoch 단위 ms 일관 (REQ-012)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_epoch_ms(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")
    clock = iter([1_780_000_000_123, 1_780_000_005_456])
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=fake_invoker(db), clock_ms=lambda: next(clock))
    row = bundle["rows"][0]
    assert row["ts_start_epoch"] == 1_780_000_000_123     # ms 그대로(÷1000 없음)
    assert row["ts_end_epoch"] == 1_780_000_005_456


# ══════════════════════════════════════════════════════════════════════════
# E2E-10 — 실패·타임아웃·입력 검증 (REQ-018, 020)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_failure_reported(tmp_path):
    # 한 셀은 비0 종료, 다른 셀은 정상 → 실패해도 조용히 누락 안 됨 + 후속 런 계속.
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    exp = Experiment("exp", [Arm("bad", "flat"), Arm("good", "flat")], execution="sequential")
    inner = fake_invoker(db)

    def invoker(cmd, cwd, timeout_s):
        res = inner(cmd, cwd, timeout_s)
        if "bad-" in cmd[2]:
            return res._replace(returncode=7)
        return res

    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=invoker)
    assert len(bundle["rows"]) == 2                     # 실패해도 두 런 모두 원장 행이 있다
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["reason"] == "exit:7"
    bad_row = next(r for r in bundle["rows"] if r["run_id"].startswith("bad-"))
    assert "nonzero_exit:7" in bad_row["notes"]
    good_row = next(r for r in bundle["rows"] if r["run_id"].startswith("good-"))
    assert good_row["conversation_id"] is not None      # 후속 런은 계속 진행됨


def test_e2e_timeout_reported(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    exp = Experiment("exp", [Arm("flat", "flat")], execution="sequential")

    def invoker(cmd, cwd, timeout_s):
        return InvokerResult("", "", 124, True)

    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=invoker, linker=_fast_linker())
    assert len(bundle["rows"]) == 1
    assert bundle["failures"][0]["reason"] == "timeout"
    assert "timeout" in bundle["rows"][0]["notes"]
    assert bundle["rows"][0]["conversation_id"] is None    # 측정 불가 지표는 null


def test_e2e_missing_sut_exit2(tmp_path):
    p = _run(["--experiment", "x.toml", "--db", "x.db", "--sut", "/nope",
              "--endpoints", "e.json"], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr


def test_e2e_corrupt_toml_exit2(tmp_path):
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    experiment.write_text("this is not [ valid toml =")
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints)], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr


def test_e2e_missing_endpoints_exit2(tmp_path):
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(tmp_path / "nope.json")], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr


def test_e2e_corrupt_endpoints_json_exit2(tmp_path):
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    endpoints.write_text("{not valid json")
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints)], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr


# ══════════════════════════════════════════════════════════════════════════
# REQ-021 — 콘솔 스크립트 kiro-run
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_console_script_help(tmp_path):
    binp = REPO / ".venv" / "bin" / "kiro-run"
    p = subprocess.run([str(binp), "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0 and "usage" in p.stdout.lower()


# ══════════════════════════════════════════════════════════════════════════
# REQ-025 — 엔드포인트 슬라이스 선택 (kiro-run CLI 배선)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_endpoint_slice_selected_via_cli(tmp_path):
    sut = tmp_path / "sut"; sut.mkdir()
    db = tmp_path / "db.sqlite3"; make_fixture_db(db)
    experiment = tmp_path / "experiment.toml"
    experiment.write_text('name = "exp"\nest_credits_per_run = 0.05\n\n'
                          '[[arms]]\nname = "flat"\ntopology = "flat"\n')
    endpoints = tmp_path / "endpoints.json"
    endpoints.write_text(json.dumps({
        "n8": [{"method": "GET", "path": f"/e{i}"} for i in range(8)],
        "n1": [{"method": "GET", "path": "/only"}],
    }))

    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 0, p.stderr
    rows = [json.loads(l) for l in (tmp_path / DEFAULT_LEDGER_NAME).read_text().splitlines()
            if l.strip()]
    assert rows[0]["endpoints"] == ["GET /e0", "GET /e1", "GET /e2"]   # 기본 n8 상위 3
    assert rows[0]["endpoint_count"] == 3

    out2 = tmp_path / "l2.jsonl"
    p2 = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
               "--endpoints", str(endpoints), "--n", "n1", "--dry-run", "--out", str(out2)],
              tmp_path)
    assert p2.returncode == 0, p2.stderr
    rows2 = [json.loads(l) for l in out2.read_text().splitlines() if l.strip()]
    assert rows2[0]["endpoints"] == ["GET /only"]      # 3 미만이면 있는 만큼만


# ══════════════════════════════════════════════════════════════════════════
# E2E-11 — 병렬 격리 (REQ-022 parallel, 024 사본, 026, 027)
# ══════════════════════════════════════════════════════════════════════════

def test_e2e_parallel_isolation(tmp_path):
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    (sut / "seed.txt").write_text("seed")     # 비-git SUT → isolate_sut은 디렉터리 복사
    work = tmp_path / "work"; work.mkdir()

    lock = threading.Lock()
    state = {"active": 0, "max_active": 0, "cwds": []}

    def invoker(cmd, cwd, timeout_s):
        run_id = re.search(r"RUN_ID\s+([A-Za-z0-9_-]+)", cmd[2]).group(1)
        with lock:
            state["active"] += 1
            state["max_active"] = max(state["max_active"], state["active"])
            state["cwds"].append(cwd)
        time.sleep(0.05)                        # 동시 실행 창을 넓혀 겹침을 관측 가능하게
        with lock:
            state["active"] -= 1
        # run_id="<arm>-<cell_index>-r<rep>" — cell_index에 비례한 고유 크기 산출물을
        # 이 cwd에 write해, 조인이 엉뚱한 셀의 산출물을 가져오면(교차오염) 크기가 어긋나게 한다.
        idx = int(run_id.split("-")[1])
        size = 50 * (idx + 1)
        hist = [{"user": {"content": {"Prompt": {"prompt": "go"}}},
                 "assistant": {"ToolUse": {"message_id": "m", "content": "c", "tool_uses": [
                     {"id": "w", "name": "fs_write", "orig_name": "fs_write",
                      "args": {"command": "create", "path": "out.txt", "file_text": "x" * size},
                      "orig_args": {}}]}},
                 "request_metadata": {"input_tokens": None, "output_tokens": None,
                     "cache_read_input_tokens": None, "cache_write_input_tokens": None,
                     "model_id": "auto"}}]
        value = json.dumps({"model_info": {"model_id": "auto", "rate_unit": "Credit"},
                            "history": hist, "run_marker": f"RUN_ID {run_id}"})
        with lock:                              # 전역 SQLite 동시 write 경합 회피(테스트 단순화)
            con = sqlite3.connect(str(db))
            con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                        (cwd, f"cid-{run_id}", value, 1000 + idx, 1000 + idx))
            con.commit(); con.close()
        return InvokerResult(f"RUN_ID {run_id}\n", " ▸ Credits: 0.01 • Time: 1s",
                             0, False)

    exp = Experiment("exp", [Arm(f"flat{i}", "flat") for i in range(4)],
                     execution="parallel", max_parallel=2)
    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(work), invoker=invoker)

    assert 1 < state["max_active"] <= 2                  # 동시 실행 있음 + 상한 2 준수(REQ-022)
    assert len(set(state["cwds"])) == 4                   # 4런 모두 서로 다른 cwd(REQ-024/026)
    assert len(bundle["rows"]) == 4
    for row in bundle["rows"]:
        idx = int(row["run_id"].split("-")[1])
        assert row["output_chars"] == 50 * (idx + 1)      # 교차오염 없음(REQ-026)

    # 모든 격리 사본이 종료(성공) 후 teardown됐는지(REQ-027)
    leftover = [p for p in work.iterdir() if p.name.startswith("kiro_run_iso_")]
    assert leftover == []


# ══════════════════════════════════════════════════════════════════════════
# generalization REQ-014 — experiment.toml [markers] → build_prompt 주입
# ══════════════════════════════════════════════════════════════════════════

def test_gen_req014_custom_markers_injected_into_prompt(tmp_path):
    """[markers] 커스텀 선언(name/stages) → experiment.toml을 실제 load_experiment로
    읽어(TOML 파싱 배선까지 관통) run_experiment에 넘기면, build_prompt를 거쳐
    kiro-cli에 먹이는 프롬프트에 커스텀 마커명·단계 목록이 그대로 주입된다.

    load_experiment를 우회해 Experiment/Markers를 직접 구성하지 않는다(코드 품질
    리뷰 지적 — 직접 구성하면 load_experiment가 raw.get("markers")를 Experiment에
    싣는 배선이 끊겨도 이 E2E는 계속 green으로 남는다)."""
    db = tmp_path / "data.sqlite3"; make_fixture_db(db)
    sut = tmp_path / "sut"; sut.mkdir()
    experiment_toml = tmp_path / "experiment.toml"
    experiment_toml.write_text(
        'name = "exp"\n[[arms]]\nname = "flat"\ntopology = "flat"\n'
        '[markers]\nname = "MYEXP_STAGE"\nstages = ["plan", "build", "verify"]\n')
    exp = load_experiment(experiment_toml)
    captured = {}
    inner = fake_invoker(db)

    def invoker(cmd, cwd, timeout_s):
        captured["prompt"] = cmd[2]
        return inner(cmd, cwd, timeout_s)

    bundle = run_experiment(exp, ["GET /e0"], str(db), str(sut), str(tmp_path / "work"),
                            invoker=invoker)
    assert bundle["rows"]                                    # 파이프라인 정상 관통
    assert "MYEXP_STAGE" in captured["prompt"]
    assert all(s in captured["prompt"] for s in ("plan", "build", "verify"))


def test_gen_req014_unknown_markers_key_exit2(tmp_path):
    """experiment.toml [markers]에 모르는 키(오타) → load_experiment 검증 오류 → exit 2."""
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    experiment.write_text(experiment.read_text() + '\n[markers]\nstagess = ["plan"]\n')  # 오타
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr


def test_gen_req014_markers_not_a_table_exit2(tmp_path):
    """experiment.toml [markers] 자리에 테이블이 아닌 값(`[[markers]]` 오타로 dict 리스트가
    되는 경우) → raw TypeError traceback이 아니라 exit 2(코드 품질 리뷰 Critical 발견)."""
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    experiment.write_text(experiment.read_text() + '\n[[markers]]\nname = "X"\n')
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr


def test_gen_req014_default_markers_stderr_notice(tmp_path):
    """[markers] 미선언(기본, stages=()) → 단계 마커 지시 생략 사실을 stderr에 공시한다
    (REQ-004b/005 '정직한 생략' 선례와 대칭 — 코드 품질 리뷰 지적)."""
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 0, p.stderr
    assert "[markers].stages 미선언" in p.stderr


def test_gen_req014_custom_markers_no_stderr_notice(tmp_path):
    """[markers].stages를 선언하면(음성통제) 생략 공시가 나오지 않는다."""
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    experiment.write_text(experiment.read_text() + '\n[markers]\nstages = ["plan"]\n')
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints), "--dry-run"], tmp_path)
    assert p.returncode == 0, p.stderr
    assert "[markers].stages 미선언" not in p.stderr
