"""REQ-016 — stats.json 계약."""
import json

from conftest import run

from tokenstats.stage.render import limits_text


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
    # Finding 2 — cli_stage.py의 "limits" 필드가 render.py와 같은 소스
    # (limits_text())에서 나오는지 실제 CLI 배선까지 검증한다. render.py
    # 단위 테스트(test_stage_limits.py)만으로는 cli_stage.py의 배선이
    # 어긋나도 잡히지 않는다.
    assert data["limits"] == limits_text()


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
