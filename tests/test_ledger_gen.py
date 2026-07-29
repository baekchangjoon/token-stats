"""REQ-037 — tokenstats-ledger: 트랜스크립트 → run 원장 생성 (demo 데이터 승계).

인벤토리 #9 승계(generalization REQ-024). parity 정본을 demo run으로 교체한다 —
`examples/demo/run_ledger.jsonl`은 `examples/demo/generate.py`가
`tokenstats.core.ledger_gen.generate_rows`를 직접 import 호출해 만든 산출물이므로
(수기 원장이 아니다), "이 run 디렉터리에서 재생성한 행이 커밋된 원장과 전 필드
일치해야 한다"는 계약이 demo에서도 그대로 성립한다 — 이제 "harness"가 아니라
"generate.py가 실제로 그렇게 만들었다"는 재현성 증명이다.

script_driven 모드(트랜스크립트 없이 `{run_id}_<stage>.json` 결과만 있는 run)는
demo 데이터셋에 예시가 없다 — demo의 세 run은 전부 transcript 기반이다. 그 분기
(`_script_mode_rows`)는 여전히 프로덕션 코드에 살아 있으므로, 합성 최소 픽스처로
구조적 계약(행 수·run_total 합산·필드 존재)을 계속 검증한다.
"""
import json
from pathlib import Path

import pytest

from conftest import run
from tokenstats.core.ledger_gen import LedgerGenError, generate_rows, parse_run_id
from tokenstats.core.numbers import extract_table_numbers

DEMO = Path(__file__).resolve().parent.parent / "examples" / "demo"

_FIELDS = ["run_id", "variant", "role", "unit", "model_resolved", "input_tokens",
           "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd",
           "msg_count", "ts_first", "ts_last", "first_msg_cache_read", "n", "rep"]


def _committed(run_id):
    return [json.loads(l) for l in (DEMO / "run_ledger.jsonl").read_text().splitlines()
            if f'"{run_id}"' in l]


def test_req037_transcript_mode_parity_with_generate_py(repo):
    """team-n3-r1(서브에이전트 3개, transcript 모드): generate.py 산출 원장과 전 필드 일치."""
    com = _committed("team-n3-r1")
    gen = generate_rows(DEMO / "runs" / "team-n3-r1", "team-n3-r1", "team", 3, 1)
    assert len(gen) == len(com) == 5
    for c, g in zip(com, gen):
        for f in _FIELDS:
            assert g.get(f) == c.get(f), f"{c['unit']}.{f}"
        if c["role"] == "run_total":
            assert g["unknown_attribution_ratio"] == c["unknown_attribution_ratio"]


def test_req037_solo_transcript_only_run_parity(repo):
    """solo-n3-r1(서브에이전트 없음, 단일 세션): orchestrator + run_total 2행 일치."""
    com = _committed("solo-n3-r1")
    gen = generate_rows(DEMO / "runs" / "solo-n3-r1", "solo-n3-r1", "solo", 3, 1)
    assert len(gen) == len(com) == 2
    for c, g in zip(com, gen):
        for f in _FIELDS:
            assert g.get(f) == c.get(f), f"{c['unit']}.{f}"


def test_req037_script_mode_structural_contract(tmp_path):
    """script_driven(트랜스크립트 없이 스테이지 결과 json): 합성 최소 픽스처로 구조 검증.

    demo 데이터셋엔 이 모드의 실례가 없다 — `_script_mode_rows` 분기(트랜스크립트
    부재 + `{run_id}_*.json` 존재)는 여전히 프로덕션 코드에 있으므로 합성 픽스처로
    "행 수 = 스테이지 수 + run_total, run_total.cost_usd = 스테이지 합산"이라는
    관계를 계속 지킨다.
    """
    run_dir = tmp_path / "script_driven-n1-r1"
    run_dir.mkdir()
    for stage, cost in (("step1", 0.5), ("step2", 0.3)):
        (run_dir / f"script_driven-n1-r1_{stage}.json").write_text(json.dumps({
            "model": "sonnet", "total_cost_usd": cost,
            "usage": {"input_tokens": 100, "output_tokens": 50,
                     "cache_read_input_tokens": 10, "cache_creation_input_tokens": 5},
        }))
    rows = generate_rows(run_dir, "script_driven-n1-r1", "script_driven", 1, 1)
    assert len(rows) == 3, "스테이지 2개 + run_total"
    stage_rows = [r for r in rows if r["role"] == "subagent"]
    total_row = next(r for r in rows if r["role"] == "run_total")
    assert {r["unit"] for r in stage_rows} == {"step1", "step2"}
    assert abs(total_row["cost_usd"] - 0.8) < 1e-6
    assert total_row["msg_count"] == 2
    assert total_row["unknown_attribution_ratio"] == 0.0


def test_req037_roundtrip_reproduces_golden_numbers(repo, sut, tmp_path):
    """재생성 원장으로 돌린 token-stats가 골든 표 수치 순서열을 그대로 재현한다."""
    ledger = tmp_path / "regen.jsonl"
    p = run(["-m", "tokenstats.cli_ledger",
             "--runs", str(DEMO / "runs"), "--out", str(ledger)], cwd=repo)
    assert p.returncode == 0, p.stderr
    out = tmp_path / "r.md"
    p2 = run(["-m", "tokenstats.cli_token",
              "--ledger", str(ledger), "--runs", str(DEMO / "runs"),
              "--endpoints", str(DEMO / "endpoints.json"),
              "--sut", str(sut), "--profile", "demo", "--out", str(out)], cwd=repo)
    assert p2.returncode == 0, p2.stderr
    golden = extract_table_numbers(
        (repo / "tests" / "golden" / "token-stats.demo.md").read_text())
    assert extract_table_numbers(out.read_text()) == golden


def test_req037_duplicate_run_id_refused_then_replaced(repo, tmp_path):
    ledger = tmp_path / "l.jsonl"
    args = ["-m", "tokenstats.cli_ledger",
            "--run", str(DEMO / "runs" / "team-n3-r1"), "--out", str(ledger)]
    assert run(args, cwd=repo).returncode == 0
    p = run(args, cwd=repo)
    assert p.returncode == 2
    assert "team-n3-r1" in p.stderr and "--replace" in p.stderr
    assert run(args + ["--replace"], cwd=repo).returncode == 0
    rows = [json.loads(l) for l in ledger.read_text().splitlines()]
    assert len(rows) == 5, "교체 후에도 run 하나 분량만 있어야 한다 (중복 누적 금지)"


def test_req037_unparseable_run_id_exits_2(repo, tmp_path):
    bad = tmp_path / "weird-name"
    bad.mkdir()
    (bad / "transcript.jsonl").write_text("")
    p = run(["-m", "tokenstats.cli_ledger", "--run", str(bad),
             "--out", str(tmp_path / "l.jsonl")], cwd=repo)
    assert p.returncode == 2
    assert "run_id" in p.stderr and "--arm" in p.stderr, "직접 지정 안내가 나와야 한다"


def test_req037_explicit_arm_n_rep_bypasses_template(repo, tmp_path):
    src = DEMO / "runs" / "team-n3-r1"
    renamed = tmp_path / "my-custom-run"
    renamed.symlink_to(src)
    ledger = tmp_path / "l.jsonl"
    p = run(["-m", "tokenstats.cli_ledger", "--run", str(renamed), "--out", str(ledger),
             "--arm", "team", "--n", "3", "--rep", "1"], cwd=repo)
    assert p.returncode == 0, p.stderr
    rows = [json.loads(l) for l in ledger.read_text().splitlines()]
    assert rows[0]["run_id"] == "my-custom-run" and rows[0]["variant"] == "team"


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
