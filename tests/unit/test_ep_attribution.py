"""REQ-014 — per_ep 계산은 kn_estimator와 무관해야 한다."""
import sys

from tokenstats.views import _ep_attribution


def test_per_endpoint_costs_does_not_import_scan(monkeypatch, repo):
    """kn_estimator를 import 불가로 막아도 per_ep 계산은 동작한다."""
    monkeypatch.setitem(sys.modules, "scan", None)   # import 시 ImportError 유발
    prior = repo / "results" / "prior-e44fa24"
    keys = [f"GET /e{i}" for i in range(1, 9)]
    # r1/r2의 meta description은 'step0 E5 …' 형식이라 legacy의 앵커된 re.match에
    # 걸리지 않는다 — E# 귀속이 실제로 나오는 run은 r3뿐이다.
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=prior / "runs", keys=keys,
        run_ids=["per_endpoint-n8-r1", "per_endpoint-n8-r2", "per_endpoint-n8-r3"])
    assert per_ep, "E# meta에서 EP별 비용이 나와야 한다"
    assert per_ep_out, "E# meta에서 EP별 output 토큰이 나와야 한다"
    assert all(c > 0 for runs_ in per_ep.values() for c in runs_.values())


def test_per_endpoint_costs_skips_missing_run(repo):
    """서브에이전트 디렉터리가 없는 run_id는 조용히 건너뛴다 (legacy 동작)."""
    prior = repo / "results" / "prior-e44fa24"
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=prior / "runs", keys=["GET /a"] * 8, run_ids=["does-not-exist"])
    assert not per_ep and not per_ep_out
