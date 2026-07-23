"""REQ-040 — 총계 요약 뷰: 원장 run_total 기준, 불릿 렌더(골든 게이트 무영향)."""
import json

from conftest import run
from tokenstats.views import summary


def test_summary_totals_and_medians():
    rows = [
        {"role": "run_total", "variant": "a", "cost_usd": 10.0, "output_tokens": 1000},
        {"role": "run_total", "variant": "a", "cost_usd": 20.0, "output_tokens": 3000},
        {"role": "orchestrator", "variant": "a", "cost_usd": 999.0},  # 집계 제외
        {"role": "run_total", "variant": "b", "cost_usd": 5.0, "output_tokens": 500},
    ]
    lines, data = summary.render(rows)
    body = "\n".join(lines)
    assert "- 전체: 3 run, 총 $35.00" in body
    assert "- a: 2 run, 총 $30.00, run 중앙값 $15.00" in body
    assert data["rendered"] is True and data["total_usd"] == 35.0
    assert not any(l.startswith("|") for l in lines), \
        "표 행이면 골든의 표 수치 순서열에 끼어든다 — 불릿만 허용"


def test_summary_without_run_total_is_skipped_with_reason():
    lines, data = summary.render([{"role": "orchestrator", "variant": "a"}])
    assert data["rendered"] is False and data["skipped_reason"]
    assert "생략" in "\n".join(lines)


def test_req040_e2e_summary_in_report_and_stats_json(repo, sut, tmp_path):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "prior-e44fa24" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "prior-e44fa24" / "runs"),
             "--endpoints", str(repo / "results" / "prior-e44fa24" / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "## 총계 (원장 run_total 기준)" in out.read_text()
    s = json.loads(js.read_text())["views"]["summary"]
    assert s["rendered"] is True and s["total_runs"] > 0 and s["total_usd"] > 0
    # 골든 무영향은 test_golden.py::test_req004가 별도로 계속 지킨다
