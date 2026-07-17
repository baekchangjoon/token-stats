"""REQ-016 — stats.json 계약."""
import json
import re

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


# ── M1: stats.json 수치를 골든 md와 교차 고정 ──────────────────────────────
#
# render.py는 render()(md)와 _stats_views()(stats.json) 두 개의 독립된 순회로
# 같은 A′/B′/C′ 집계를 각자 계산한다. md 수치는 tests/test_golden.py가 고정하지만
# stats.json의 리프 수치는 아무 테스트도 고정하지 않았다 — 한쪽 순회만 바뀌어도
# stats.json이 소리 없이 표류할 수 있다는 뜻이다 (stats.json은 환각 가드의 근거
# 데이터라 이 표류가 특히 위험하다). 아래 테스트는 골든 md에서 직접 파싱한 숫자와
# stats.json의 리프 값을 표시 정밀도로 비교해 그 간극을 닫는다.

from pathlib import Path

GOLDEN = Path(__file__).parent / "golden"


def test_m1_stage_stats_json_cross_pins_c_prime_against_golden(repo, sut, tmp_path):
    """C′(flat/opus) 셀의 w_m/비용/탄성 리프 값이 stage-stats 골든 표 수치와 같다."""
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    golden_text = (GOLDEN / "stage-stats.rv3.md").read_text()

    # 골든의 "### flat/opus" C′ 절 첫 등장 = flat/opus 셀 (첫 데이터 컬럼/첫 섹션).
    m = re.search(r"\| GET /items/sync \| ([\d,]+) \| ([\d.]+)x \| \$([\d.]+) \| ([\d.]+)x \|",
                  golden_text)
    assert m, "골든에서 C′ flat/opus의 GET /items/sync 행을 찾지 못했다"
    g_wm, g_wm_ratio, g_cost, g_cost_ratio = (int(m.group(1).replace(",", "")),
                                              float(m.group(2)), float(m.group(3)),
                                              float(m.group(4)))
    m2 = re.search(r"log-log 탄성 α=([-\d.]+), r=([-\d.]+) \(n=(\d+)\)", golden_text)
    assert m2, "골든에서 C′ flat/opus의 log-log 탄성 줄을 찾지 못했다"
    g_alpha, g_r, g_n = float(m2.group(1)), float(m2.group(2)), int(m2.group(3))

    data = json.loads(js.read_text())
    c_flat_opus = data["views"]["C_prime"]["cells"][0]
    assert c_flat_opus["label"] == "flat/opus"
    row = next(r for r in c_flat_opus["rows"] if r["endpoint"] == "GET /items/sync")
    assert row["w_m_tokens"] == g_wm
    assert round(row["w_m_ratio"], 1) == g_wm_ratio
    assert round(row["cost_usd"], 2) == g_cost
    assert round(row["cost_ratio"], 2) == g_cost_ratio
    elasticity = c_flat_opus["elasticity"]
    assert round(elasticity["alpha"], 2) == g_alpha
    assert round(elasticity["r"], 2) == g_r
    assert elasticity["n"] == g_n


def test_m1_stage_stats_json_cross_pins_a_prime_against_golden(repo, sut, tmp_path):
    """A′(flat/opus) prestep 단계의 cost_usd/share가 stage-stats 골든 표 수치와 같다."""
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    golden_text = (GOLDEN / "stage-stats.rv3.md").read_text()

    # A′ 표의 prestep 행 — 첫 데이터 컬럼(flat/opus)의 "$비용 (비중%)"만 뽑는다.
    m = re.search(r"\| prestep \| 환경/스키마 파악 \| \$([\d.]+) \((\d+)%\)", golden_text)
    assert m, "골든에서 A′ prestep 행을 찾지 못했다"
    g_cost, g_share_pct = float(m.group(1)), int(m.group(2))

    data = json.loads(js.read_text())
    a_flat_opus = data["views"]["A_prime"]["cells"][0]
    assert a_flat_opus["label"] == "flat/opus"
    stage = next(s for s in a_flat_opus["stages"] if s["stage"] == "prestep")
    assert round(stage["cost_usd"], 2) == g_cost
    assert round(stage["share"] * 100) == g_share_pct


def test_m1_token_stats_json_cross_pins_view_a_against_golden(repo, sut, tmp_path):
    """token-stats(session1) 뷰 A batched/prestep의 cost_usd/share/output_tokens가

    골든 표 수치와 같다.
    """
    prior = repo / "results" / "prior-e44fa24"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    golden_text = (GOLDEN / "token-stats.session1.md").read_text()

    m = re.search(r"\| prestep \| 테스트 환경 구성\(1회\) \| \$([\d.]+) \| (\d+)% "
                  r"\| ([\d.]+)K \| ([\d.]+)M \| (\d+)K \|", golden_text)
    assert m, "골든에서 뷰 A batched의 prestep 행을 찾지 못했다"
    g_cost, g_share_pct, g_out_k, g_cr_m, g_cw_k = (
        float(m.group(1)), int(m.group(2)), float(m.group(3)), float(m.group(4)),
        int(m.group(5)))

    data = json.loads(js.read_text())
    groups = data["views"]["A"]["groups"]
    batched = next(g for g in groups if g["label"] == "batched (스테이지당 1스폰)")
    stage = next(s for s in batched["stages"] if s["stage"] == "legacy-exp-prestep")
    assert round(stage["cost_usd"], 2) == g_cost
    assert round(stage["share"] * 100) == g_share_pct
    assert round(stage["output_tokens"] / 1000, 1) == g_out_k
    assert round(stage["cache_read_tokens"] / 1e6, 1) == g_cr_m
    assert round(stage["cache_write_tokens"] / 1000) == g_cw_k
