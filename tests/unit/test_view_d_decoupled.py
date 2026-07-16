"""REQ-014 — 뷰 D는 뷰 C 없이도 부분 동작한다.

Task 8이 선택적 import 어댑터를 붙이기 전이라 CLI 전체 경로로는 아직 관측할 수 없다.
여기서는 뷰 D가 뷰 C의 산출물(ext_flag) 없이 렌더되는지를 직접 검증한다.
"""
import sys

from tokenstats.core.profile import load_profile
from tokenstats.views import _ep_attribution, d_external


def _per_ep(repo):
    keys, _ = _keys(repo)
    return _ep_attribution.per_endpoint_costs(
        runs=repo / "results" / "prior-e44fa24" / "runs", keys=keys,
        run_ids=load_profile("session1").view_groups["C"]["run_ids"])[0]


def _keys(repo):
    from tokenstats.core.endpoints import load_endpoints
    return load_endpoints(repo / "results" / "prior-e44fa24" / "endpoints.json")


def test_view_d_renders_without_kn_estimator(monkeypatch, repo):
    """ext_flag=None이면 external_call 줄만 생략하고 나머지는 정상 렌더한다."""
    monkeypatch.setitem(sys.modules, "scan", None)  # import 시 ImportError 유발
    keys, _ = _keys(repo)
    lines = d_external.render(
        runs=repo / "results" / "prior-e44fa24" / "runs",
        profile=load_profile("session1"), keys=keys,
        per_ep=_per_ep(repo), ext_flag=None)
    body = "\n".join(lines)
    assert "## D. 외부 연동(스텁 산출) 유무별" in body
    # 스텁 비교(per_ep 기반)는 살아 있어야 한다
    assert "WireMock 스텁이 포함된 엔드포인트" in body
    # external_call은 '0건'으로 조용히 왜곡하지 않고 사유와 함께 생략된다
    assert "생략" in body
    assert "external_call 플래그: 0건" not in body


def test_view_d_ext_flag_line_present_when_available(repo):
    """ext_flag가 주어지면 그 줄이 렌더된다 (골든과 동일한 형식)."""
    keys, _ = _keys(repo)
    lines = d_external.render(
        runs=repo / "results" / "prior-e44fa24" / "runs",
        profile=load_profile("session1"), keys=keys,
        per_ep=_per_ep(repo), ext_flag={k: False for k in keys})
    assert "- 정적 스캔 external_call 플래그: 0건 / 8" in "\n".join(lines)


def test_view_d_skip_reason_does_not_double_wrap_parentheses(repo):
    """Finding 4 회귀 테스트: c_endpoint가 넘기는 사유 문자열이 자체 괄호를 갖고 있어도
    d_external의 래핑 괄호와 겹쳐 '((...))'가 되면 안 된다.

    실제 재현 경로는 rv3(EP 귀속 표본 0건) — c_endpoint.render가 이 문자열을 낸다.
    """
    keys, _ = _keys(repo)
    reason_with_own_dash = "EP 귀속 표본 0건 — per_endpoint 토폴로지 arm이 이 데이터셋에 없습니다"
    lines = d_external.render(
        runs=repo / "results" / "prior-e44fa24" / "runs",
        profile=load_profile("session1"), keys=keys,
        per_ep=_per_ep(repo), ext_flag=None, ext_flag_reason=reason_with_own_dash)
    body = "\n".join(lines)
    assert "((" not in body and "))" not in body
    assert f"생략 ({reason_with_own_dash})" in body
