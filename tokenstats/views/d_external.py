"""뷰 D — 외부 연동(스텁 산출) 유무별.

뷰 C에 의존하지 않는다. `per_ep`(kn_estimator 무관)로 스텁-유무 비교를 렌더하고,
kn_estimator가 있어야만 나오는 `ext_flag`는 **그 줄만** 생략한다 — ext_flag를
빈 값으로 두고 "0건/8"을 찍으면 조용한 왜곡이다.

출력 문자열은 legacy `tools/token_stats.py`와 byte-identical 해야 한다.
"""
import json
from pathlib import Path

from tokenstats.core.profile import Profile
from tokenstats.core.stats import med


def _stub_endpoints(runs: Path, run_ids: list[str]) -> set[str]:
    """산출물 manifest에서 WireMock 스텁을 낸 엔드포인트를 모은다."""
    stub_eps = set()
    for run_id in run_ids:
        manifest = Path(runs) / run_id / "snapshot/artifacts/manifest.json"
        if not manifest.exists():
            continue
        for key, value in json.loads(manifest.read_text()).items():
            if isinstance(value, dict) and any("wiremock" in f.lower() or "stub" in f.lower()
                                               for f in value.get("files", [])):
                stub_eps.add(key)
    return stub_eps


def render(runs: Path, profile: Profile, keys: list[str], per_ep, ext_flag,
          ext_flag_reason: str | None = None) -> tuple[list[str], dict]:
    """ext_flag가 None이면 external_call 줄만 생략한다.

    ext_flag_reason: 뷰 C가 왜 ext_flag를 못 냈는지(kn_estimator 부재 vs EP 귀속
    표본 0건 등). 안 주면 legacy 문구(kn_estimator 없음)로 폴백한다 — 두 원인을
    구분하지 않으면 kn_estimator가 멀쩡히 있는데도 "없다"고 잘못 말하게 된다.
    """
    stub_eps = _stub_endpoints(runs, profile.view_groups.get("D", {}).get("stub_manifest_runs", []))
    out = ["## D. 외부 연동(스텁 산출) 유무별", ""]
    if ext_flag is None:
        reason = ext_flag_reason or "kn_estimator 없음 — 이 항목의 대체 출처가 없다"
        out.append(f"- 정적 스캔 external_call 플래그: 생략 ({reason})")
        ext_flag_data = None
    else:
        ext_true = sum(1 for v in ext_flag.values() if v)
        out.append(f"- 정적 스캔 external_call 플래그: {ext_true}건 / {len(keys)}")
        ext_flag_data = {"true_count": ext_true, "total": len(keys)}
    out += [f"- 산출물에 WireMock 스텁이 포함된 엔드포인트: {len(stub_eps)}건"
            f" ({', '.join(sorted(stub_eps)) or '없음'})", ""]
    with_stub = [med(list(per_ep[k].values())) for k in per_ep if k in stub_eps and per_ep[k]]
    wo_stub = [med(list(per_ep[k].values())) for k in per_ep if k not in stub_eps and per_ep[k]]
    cost_comparison = None
    low_power_note = False
    if with_stub and wo_stub:
        cost_comparison = {"with_stub_median_usd": med(with_stub),
                           "without_stub_median_usd": med(wo_stub),
                           "ratio": med(with_stub) / med(wo_stub)}
        out.append(f"- EP당 비용 중앙값: 스텁 있음 ${med(with_stub):.2f} vs 없음 ${med(wo_stub):.2f}"
                   f" (배수 {med(with_stub)/med(wo_stub):.2f}x)")
    elif not with_stub:
        low_power_note = True
        out.append("- 이번 8개 표본에는 실제 외부 연동 스텁이 필요한 엔드포인트가 적어"
                   " 비교 검정력이 낮다 — 외부 연동이 많은 컨트롤러로 후속 표본 필요.")
    return out, {"rendered": True, "ext_flag": ext_flag_data,
                "stub_endpoints": sorted(stub_eps), "cost_comparison": cost_comparison,
                "low_power_note": low_power_note}
