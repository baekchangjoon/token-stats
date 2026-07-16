"""Finding 3 (task-11 리뷰 라운드 1) — views/c_endpoint.py의 'N run 중앙값' 헤더는

EP별 run_id 합집합이 아니라 EP당 기여 run 수의 최댓값이어야 한다. 합집합을 쓰면
서로 다른 EP가 서로 다른 단일 run에서만 값을 얻어도(E1←r1, E2←r3) median은 여전히
EP당 1개 run짜리인데 헤더가 "2 run 중앙값"으로 과대 계상한다.
"""
from tokenstats.views import c_endpoint


def _fake_build_slices(sut, eps):
    return [{"endpoint": {"method": ep["method"], "path": ep["path"]},
             "w_tokens": 1000 * (i + 1), "external_call": False}
            for i, ep in enumerate(eps)]


def test_contributing_runs_uses_per_key_max_not_union(monkeypatch, tmp_path):
    """E1은 r1에서만, E2는 r3에서만 값을 얻는다 — union 크기는 2지만, 각 median은
    실제로 단일 run에서 나왔으므로 헤더는 '1 run 중앙값'이어야 한다."""
    monkeypatch.setattr(c_endpoint, "load_build_slices", lambda: (_fake_build_slices, None))
    eps = [{"method": "GET", "path": "/a"}, {"method": "GET", "path": "/b"}]
    keys = ["GET /a", "GET /b"]
    per_ep = {"GET /a": {"r1": 1.0}, "GET /b": {"r3": 2.0}}
    per_ep_out = {"GET /a": {"r1": 100}, "GET /b": {"r3": 200}}

    lines, _data = c_endpoint.render(sut=tmp_path, keys=keys, eps=eps,
                                     per_ep=per_ep, per_ep_out=per_ep_out)
    body = "\n".join(lines)
    assert "1 run 중앙값" in body
    assert "2 run 중앙값" not in body


def test_contributing_runs_reflects_actual_multi_run_median(monkeypatch, tmp_path):
    """한 EP가 실제로 여러 run에서 값을 얻으면(E1←r1,r2), 그 run 수가 헤더에 반영된다."""
    monkeypatch.setattr(c_endpoint, "load_build_slices", lambda: (_fake_build_slices, None))
    eps = [{"method": "GET", "path": "/a"}, {"method": "GET", "path": "/b"}]
    keys = ["GET /a", "GET /b"]
    per_ep = {"GET /a": {"r1": 1.0, "r2": 1.5}, "GET /b": {"r3": 2.0}}
    per_ep_out = {"GET /a": {"r1": 100, "r2": 150}, "GET /b": {"r3": 200}}

    lines, _data = c_endpoint.render(sut=tmp_path, keys=keys, eps=eps,
                                     per_ep=per_ep, per_ep_out=per_ep_out)
    body = "\n".join(lines)
    assert "2 run 중앙값" in body
