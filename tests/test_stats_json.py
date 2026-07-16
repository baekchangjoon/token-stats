"""REQ-016 — stats.json 계약."""
import json

from conftest import run


def test_req016_token_stats_emits_stats_json(repo, sut, tmp_path):
    prior = repo / "results" / "prior-e44fa24"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    data = json.loads(js.read_text())
    assert data["schema_version"] == 1
    assert data["tool"] == "token-stats"
    for view in ("A", "B", "C", "D"):
        assert "rendered" in data["views"][view]


def test_req016_stage_stats_emits_stats_json(repo, sut, tmp_path):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    data = json.loads(js.read_text())
    assert data["schema_version"] == 1
    assert data["tool"] == "stage-stats"


def test_req016_skipped_view_records_reason(repo, sut, tmp_path):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    run(["-m", "tokenstats.cli_token",
         "--ledger", str(repo / "results" / "run_ledger.jsonl"),
         "--runs", str(repo / "results" / "runs"),
         "--endpoints", str(repo / "results" / "endpoints.json"),
         "--sut", str(sut), "--profile", "rv3",
         "--out", str(out), "--json", str(js)], cwd=repo)
    data = json.loads(js.read_text())
    assert data["views"]["C"]["rendered"] is False
    assert data["views"]["C"]["skipped_reason"]


def test_req016_attribution_marks_heuristic_vs_measured(repo, sut, tmp_path):
    prior = repo / "results" / "prior-e44fa24"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    run(["-m", "tokenstats.cli_token",
         "--ledger", str(prior / "run_ledger.jsonl"),
         "--runs", str(prior / "runs"),
         "--endpoints", str(prior / "endpoints.json"),
         "--sut", str(sut), "--profile", "session1",
         "--out", str(out), "--json", str(js)], cwd=repo)
    data = json.loads(js.read_text())
    groups = data["views"]["A"]["groups"]
    attrs = {g["label"]: g["attribution"] for g in groups}
    assert attrs["batched (스테이지당 1스폰)"] == "measured"
    assert any(v == "heuristic" for k, v in attrs.items() if "flat" in k)
