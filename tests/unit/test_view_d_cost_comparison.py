"""REQ-016 — 뷰 D의 스텁 유무 비용 비교 분기.

골든(session1)은 이 분기를 구조적으로 보호하지 못한다 — session1의 뷰 D는
stub_eps가 항상 빈 집합이라(task-10-brief.md 트랩 경고 참고) `with_stub and wo_stub`
분기가 한 번도 안 탄다. cost_comparison 필드가 실제로 채워지는지는 합성
데이터로 직접 검증한다.
"""
import json

from tokenstats.core.profile import Profile
from tokenstats.views import d_external


def _write_manifest(runs, run_id, ep_with_stub):
    manifest_dir = runs / run_id / "snapshot" / "artifacts"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "manifest.json").write_text(json.dumps(
        {ep_with_stub: {"files": ["wiremock/stub.json"]}}))


def test_cost_comparison_populates_when_both_groups_non_empty(tmp_path):
    runs = tmp_path / "runs"
    _write_manifest(runs, "fake-n1-r1", "GET /a")
    profile = Profile(
        name="unit-test", cells=[], default_reps=[1], n=1,
        run_id_template="{arm}-n{n}-r{rep}",
        view_groups={"D": {"stub_manifest_runs": ["fake-n1-r1"]}})
    keys = ["GET /a", "GET /b"]
    per_ep = {"GET /a": {"r1": 10.0}, "GET /b": {"r1": 5.0}}

    lines, view_data = d_external.render(runs=runs, profile=profile, keys=keys,
                                         per_ep=per_ep, ext_flag=None)
    body = "\n".join(lines)

    assert "EP당 비용 중앙값" in body
    assert view_data["cost_comparison"] == {
        "with_stub_median_usd": 10.0, "without_stub_median_usd": 5.0, "ratio": 2.0}
    assert view_data["low_power_note"] is False
    assert view_data["stub_endpoints"] == ["GET /a"]
