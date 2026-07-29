"""REQ-016 — stats.json 계약 (demo 데이터 승계, generalization REQ-024).

인벤토리 #4 승계. marker_sets 소비 계약(REQ-004b)도 demo 선언 기준으로 유지된다.
"""
import json
import re

from conftest import run

from tokenstats.stage.render import limits_text


def test_req016_token_stats_emits_stats_json(repo, sut, tmp_path):
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    data = json.loads(js.read_text())
    assert data["schema_version"] == 1
    assert data["tool"] == "token-stats"
    for view in ("A", "B", "C", "D"):
        assert "rendered" in data["views"][view]


def test_req016_stage_stats_emits_stats_json(repo, sut, tmp_path):
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo", "--reps", "1", "2",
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
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    run(["-m", "tokenstats.cli_token",
         "--ledger", str(demo / "run_ledger.jsonl"),
         "--runs", str(demo / "runs"),
         "--profile", "demo",
         "--out", str(out), "--json", str(js)], cwd=repo)
    data = json.loads(js.read_text())
    # --sut/--endpoints 미지정 → 뷰 C(SUT 코드 크기 w 조인 필요)는 사유와 함께 생략
    assert data["views"]["C"]["rendered"] is False
    assert data["views"]["C"]["skipped_reason"]


def test_req016_attribution_marks_heuristic_vs_measured(repo, sut, tmp_path):
    """team(subagent 토폴로지)은 실측, solo(view_groups.A 휴리스틱 구간)는 heuristic."""
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    run(["-m", "tokenstats.cli_token",
         "--ledger", str(demo / "run_ledger.jsonl"),
         "--runs", str(demo / "runs"),
         "--endpoints", str(demo / "endpoints.json"),
         "--sut", str(sut), "--profile", "demo",
         "--out", str(out), "--json", str(js)], cwd=repo)
    data = json.loads(js.read_text())
    groups = data["views"]["A"]["groups"]
    attrs = {g["label"]: g["attribution"] for g in groups}
    assert attrs["team"] == "measured"
    assert attrs["solo"] == "heuristic"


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


def test_m1_stage_stats_json_cross_pins_a_prime_against_golden(repo, sut, tmp_path):
    """A′(solo) plan 단계의 cost_usd/share가 stage-stats 골든 표 수치와 같다."""
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo", "--reps", "1", "2",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    golden_text = (GOLDEN / "stage-stats.demo.md").read_text()

    # A′ 표의 plan 행 — 첫 데이터 컬럼(solo)의 "$비용 (비중%)"만 뽑는다.
    m = re.search(r"\| plan \| 계획 \| \$([\d.]+) \((\d+)%\)", golden_text)
    assert m, "골든에서 A′ plan 행을 찾지 못했다"
    g_cost, g_share_pct = float(m.group(1)), int(m.group(2))

    data = json.loads(js.read_text())
    a_solo = next(c for c in data["views"]["A_prime"]["cells"] if c["label"] == "solo")
    stage = next(s for s in a_solo["stages"] if s["stage"] == "plan")
    assert round(stage["cost_usd"], 2) == g_cost
    assert round(stage["share"] * 100) == g_share_pct


def test_m1_token_stats_json_cross_pins_view_a_against_golden(repo, sut, tmp_path):
    """token-stats(demo) 뷰 A team/plan의 cost_usd/share/output_tokens가 골든 표
    수치와 같다."""
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    golden_text = (GOLDEN / "token-stats.demo.md").read_text()

    m = re.search(r"\| plan \| 계획 \| \$([\d.]+) \| (\d+)% "
                  r"\| ([\d.]+)K \| ([\d.]+)M \| (\d+)K \|", golden_text)
    assert m, "골든에서 뷰 A team의 plan 행을 찾지 못했다"
    g_cost, g_share_pct, g_out_k, g_cr_m, g_cw_k = (
        float(m.group(1)), int(m.group(2)), float(m.group(3)), float(m.group(4)),
        int(m.group(5)))

    data = json.loads(js.read_text())
    groups = data["views"]["A"]["groups"]
    team = next(g for g in groups if g["label"] == "team")
    stage = next(s for s in team["stages"] if s["stage"] == "plan")
    assert round(stage["cost_usd"], 2) == g_cost
    assert round(stage["share"] * 100) == g_share_pct
    assert round(stage["output_tokens"] / 1000, 1) == g_out_k
    assert round(stage["cache_read_tokens"] / 1e6, 1) == g_cr_m
    assert round(stage["cache_write_tokens"] / 1000) == g_cw_k


def test_m1_stage_stats_json_cross_pins_c_prime_against_golden():
    """C′(엔드포인트별 비용 vs 메소드 크기)의 render() md 출력과 _stats_views() JSON
    리프가 같은 입력에서 같은 수치를 낸다.

    demo 데이터셋은 실제 엔드포인트가 3개뿐이라 `len(ep_meds) < 4` 가드에 걸려
    C′가 항상 "표본 부족"으로 생략된다(views/c_endpoint.py의 elasticity 분기와
    동일한 구조적 한계 — tests/test_no_false_claims.py 참고). 그래서 이 계약만은
    render()/`_stats_views()`를 합성 4-EP 입력으로 직접 호출해 두 독립 순회가
    md/JSON에서 각각 계산한 w_m/비용/탄성 수치가 서로 어긋나지 않는지(자기
    교차고정) 검증한다 — golden 파일이 아니라 두 실제 프로덕션 함수를 서로
    맞세우는 방식으로 같은 회귀(한쪽 순회만 바뀌어 표류)를 잡는다.
    """
    from tokenstats.core.domain import StageDef, StageSchema
    from tokenstats.core.profile import Cell, Profile
    from tokenstats.stage.render import _stats_views, render

    keys = ["GET /x0", "GET /x1", "GET /x2", "GET /x3"]
    ws = [10, 20, 40, 80]
    costs = [2.0, 4.0, 8.0, 16.0]
    ms = {k: {"w_m_tokens": w} for k, w in zip(keys, ws)}

    stage_schema = StageSchema(stages=(StageDef(id="build", unit="build", role="구현"),))
    cell = Cell(label="solo", arm="solo", model="m", topology="direct",
               template_like=False, pack_based=False)
    profile = Profile(name="synthetic", cells=[cell], default_reps=[1], n=1,
                      run_id_template="{arm}-n{n}-r{rep}", stage_schema=stage_schema)
    reps = [1]
    data = {"solo": {1: {
        "stage": {"build": [sum(costs), 1000]},
        "art": {}, "reason": {},
        "ep": dict(zip(keys, costs)),
        "total": sum(costs),
        "recon": [],
    }}}

    md_text = render(data, reps, "v-synthetic", profile, ms)
    m = re.search(r"\| GET /x0 \| ([\d,]+) \| ([\d.]+)x \| \$([\d.]+) \| ([\d.]+)x \|", md_text)
    assert m, "합성 C′ 표에서 GET /x0 행을 찾지 못했다"
    md_wm, md_wm_ratio, md_cost, md_cost_ratio = (int(m.group(1).replace(",", "")),
                                                  float(m.group(2)), float(m.group(3)),
                                                  float(m.group(4)))
    m2 = re.search(r"log-log 탄성 α=([-\d.]+), r=([-\d.]+) \(n=(\d+)\)", md_text)
    assert m2, "합성 C′ 표에서 log-log 탄성 줄을 찾지 못했다"
    md_alpha, md_r, md_n = float(m2.group(1)), float(m2.group(2)), int(m2.group(3))

    stats = _stats_views(data, reps, profile.cells, ms, stage_schema)
    c_solo = stats["C_prime"]["cells"][0]
    assert c_solo["label"] == "solo"
    row = next(r for r in c_solo["rows"] if r["endpoint"] == "GET /x0")
    assert row["w_m_tokens"] == md_wm
    assert round(row["w_m_ratio"], 1) == md_wm_ratio
    assert round(row["cost_usd"], 2) == md_cost
    assert round(row["cost_ratio"], 2) == md_cost_ratio
    elasticity = c_solo["elasticity"]
    assert round(elasticity["alpha"], 2) == md_alpha
    assert round(elasticity["r"], 2) == md_r
    assert elasticity["n"] == md_n
