"""REQ-014 — 뷰 D는 뷰 C 없이도 부분 동작한다 (demo 데이터 승계, generalization REQ-024).

Task 8이 선택적 import 어댑터를 붙이기 전이라 CLI 전체 경로로는 아직 관측할 수 없다.
여기서는 뷰 D가 뷰 C의 산출물(ext_flag) 없이 렌더되는지를 직접 검증한다.
"""
import sys

from tokenstats.core.profile import load_profile
from tokenstats.views import _ep_attribution, d_external


def _demo(repo):
    return repo / "examples" / "demo"


def _per_ep(repo):
    keys, _ = _keys(repo)
    return _ep_attribution.per_endpoint_costs(
        runs=_demo(repo) / "runs", keys=keys,
        run_ids=load_profile("demo").view_groups["C"]["run_ids"])[0]


def _keys(repo):
    from tokenstats.core.endpoints import load_endpoints
    return load_endpoints(_demo(repo) / "endpoints.json")


def test_view_d_renders_without_kn_estimator(monkeypatch, repo):
    """ext_flag=None이면 external_call 줄만 생략하고 나머지는 정상 렌더한다."""
    monkeypatch.setitem(sys.modules, "scan", None)  # import 시 ImportError 유발
    keys, _ = _keys(repo)
    lines, _ = d_external.render(
        runs=_demo(repo) / "runs",
        profile=load_profile("demo"), keys=keys,
        per_ep=_per_ep(repo), ext_flag=None)
    body = "\n".join(lines)
    assert "## D. 외부 연동(스텁 산출) 유무별" in body
    # 스텁 비교 줄 자체는 렌더된다(demo는 view_groups.D 미선언 — 사유와 함께 생략)
    assert "WireMock 스텁이 포함된 엔드포인트" in body
    # external_call은 '0건'으로 조용히 왜곡하지 않고 사유와 함께 생략된다
    assert "생략" in body
    assert "external_call 플래그: 0건" not in body


def test_view_d_ext_flag_line_present_when_available(repo):
    """ext_flag가 주어지면 그 줄이 렌더된다 (골든과 동일한 형식)."""
    keys, _ = _keys(repo)
    lines, _ = d_external.render(
        runs=_demo(repo) / "runs",
        profile=load_profile("demo"), keys=keys,
        per_ep=_per_ep(repo), ext_flag={k: False for k in keys})
    assert f"- 정적 스캔 external_call 플래그: 0건 / {len(keys)}" in "\n".join(lines)
