"""REQ-037 — tokenstats-ledger: 트랜스크립트 → run 원장 생성.

parity 정본은 커밋된 세션1 원장(하네스 산출)이다: 같은 run 디렉터리에서 생성한
행이 하네스 행과 일치해야 하고, 재생성 원장으로 돌린 token-stats가 골든 수치를
그대로 재현해야 한다("사용자는 하네스 없이도 같은 통계를 얻는다"의 증명).
"""
import json
from pathlib import Path

import pytest

from conftest import run
from tokenstats.core.ledger_gen import LedgerGenError, generate_rows, parse_run_id
from tokenstats.core.numbers import extract_table_numbers

SESSION1 = Path(__file__).resolve().parent.parent / "results" / "prior-e44fa24"

_FIELDS = ["run_id", "variant", "role", "unit", "model_resolved", "input_tokens",
           "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd",
           "msg_count", "ts_first", "ts_last", "first_msg_cache_read", "n", "rep"]


def _committed(run_id):
    return [json.loads(l) for l in (SESSION1 / "run_ledger.jsonl").read_text().splitlines()
            if f'"{run_id}"' in l]


def test_req037_transcript_mode_parity_with_harness():
    """batched-n1-r1(서브에이전트 8개 + result.json): 하네스 행과 전 필드 일치."""
    com = _committed("batched-n1-r1")
    gen = generate_rows(SESSION1 / "runs" / "batched-n1-r1", "batched-n1-r1", "batched", 1, 1)
    assert len(gen) == len(com) == 10
    for c, g in zip(com, gen):
        for f in _FIELDS:
            assert g.get(f) == c.get(f), f"{c['unit']}.{f}"
        if c["role"] == "run_total":
            assert g["unknown_attribution_ratio"] == c["unknown_attribution_ratio"]


def test_req037_script_mode_parity_with_harness():
    """script_driven(트랜스크립트 없이 스테이지 결과 json): 유닛 행 전 필드 일치.

    run_total.cost_usd만 예외 — 하네스는 합산값을 반올림하지 않았고 생성기는
    6자리로 반올림한다(의도된 정리). 값 자체는 1e-6 내 동일.
    """
    com = _committed("script_driven-n8-r1")
    gen = generate_rows(SESSION1 / "runs" / "script_driven-n8-r1",
                        "script_driven-n8-r1", "script_driven", 8, 1)
    assert len(gen) == len(com) == 9
    for c, g in zip(com, gen):
        for f in _FIELDS:
            if c["role"] == "run_total" and f == "cost_usd":
                assert abs(g[f] - c[f]) < 1e-6
            else:
                assert g.get(f) == c.get(f), f"{c['unit']}.{f}"


def test_req037_roundtrip_reproduces_golden_numbers(repo, sut, tmp_path):
    """재생성 원장으로 돌린 token-stats가 골든 표 수치 순서열을 그대로 재현한다."""
    ledger = tmp_path / "regen.jsonl"
    p = run(["-m", "tokenstats.cli_ledger",
             "--runs", str(SESSION1 / "runs"), "--out", str(ledger)], cwd=repo)
    assert p.returncode == 0, p.stderr
    out = tmp_path / "r.md"
    p2 = run(["-m", "tokenstats.cli_token",
              "--ledger", str(ledger), "--runs", str(SESSION1 / "runs"),
              "--endpoints", str(SESSION1 / "endpoints.json"),
              "--sut", str(sut), "--profile", "session1", "--out", str(out)], cwd=repo)
    assert p2.returncode == 0, p2.stderr
    golden = extract_table_numbers(
        (repo / "tests" / "golden" / "token-stats.session1.md").read_text())
    assert extract_table_numbers(out.read_text()) == golden


def test_req037_duplicate_run_id_refused_then_replaced(repo, tmp_path):
    ledger = tmp_path / "l.jsonl"
    args = ["-m", "tokenstats.cli_ledger",
            "--run", str(SESSION1 / "runs" / "batched-n1-r1"), "--out", str(ledger)]
    assert run(args, cwd=repo).returncode == 0
    p = run(args, cwd=repo)
    assert p.returncode == 2
    assert "batched-n1-r1" in p.stderr and "--replace" in p.stderr
    assert run(args + ["--replace"], cwd=repo).returncode == 0
    rows = [json.loads(l) for l in ledger.read_text().splitlines()]
    assert len(rows) == 10, "교체 후에도 run 하나 분량만 있어야 한다 (중복 누적 금지)"


def test_req037_unparseable_run_id_exits_2(repo, tmp_path):
    bad = tmp_path / "weird-name"
    bad.mkdir()
    (bad / "transcript.jsonl").write_text("")
    p = run(["-m", "tokenstats.cli_ledger", "--run", str(bad),
             "--out", str(tmp_path / "l.jsonl")], cwd=repo)
    assert p.returncode == 2
    assert "run_id" in p.stderr and "--arm" in p.stderr, "직접 지정 안내가 나와야 한다"


def test_req037_explicit_arm_n_rep_bypasses_template(repo, tmp_path):
    src = SESSION1 / "runs" / "batched-n1-r1"
    renamed = tmp_path / "my-custom-run"
    renamed.symlink_to(src)
    ledger = tmp_path / "l.jsonl"
    p = run(["-m", "tokenstats.cli_ledger", "--run", str(renamed), "--out", str(ledger),
             "--arm", "batched", "--n", "1", "--rep", "1"], cwd=repo)
    assert p.returncode == 0, p.stderr
    rows = [json.loads(l) for l in ledger.read_text().splitlines()]
    assert rows[0]["run_id"] == "my-custom-run" and rows[0]["variant"] == "batched"


def test_unknown_meta_marks_unknown_attribution(tmp_path):
    d = tmp_path / "arm-n1-r1"
    (d / "transcript" / "subagents").mkdir(parents=True)
    line = json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                       "message": {"id": "m1", "model": "claude-opus-4-8",
                                   "usage": {"output_tokens": 5}}})
    (d / "transcript.jsonl").write_text(line + "\n")
    (d / "transcript" / "subagents" / "agent-x.jsonl").write_text(
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:01:00Z",
                    "message": {"id": "m2", "model": "claude-sonnet-5",
                                "usage": {"output_tokens": 7}}}) + "\n")
    rows = generate_rows(d, "arm-n1-r1", "arm", 1, 1)
    sub = next(r for r in rows if r["role"] == "subagent")
    assert sub["unit"].startswith("unknown-agent-x")
    assert rows[-1]["unknown_attribution_ratio"] == 1.0


def test_parse_run_id_roundtrip():
    assert parse_run_id("flat-n8-r41", "{arm}-n{n}-r{rep}") == \
        {"arm": "flat", "n": 8, "rep": 41}
    assert parse_run_id("flat_template-n1-r99", "{arm}-n{n}-r{rep}") == \
        {"arm": "flat_template", "n": 1, "rep": 99}
    with pytest.raises(LedgerGenError):
        parse_run_id("no-pattern", "{arm}-n{n}-r{rep}")
