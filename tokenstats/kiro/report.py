"""kiro-stats 리포트 md — 표·수치·limits[]만. 인과 해석 산문 없음."""
from tokenstats.core.kiro_cost import cost_policy


def collect_limits(billing) -> list[dict]:
    """과금모드에 따른 한계(제약) 목록을 반환한다.

    각 한계는 {code, message} 형태로, 사용자가 해석할 수 있는 제약을 나열한다.

    Args:
        billing: 과금모드 정보 (mode 키 포함)

    Returns:
        list[dict]: 한계 목록 [{code, message}, ...]
    """
    p = cost_policy(billing)
    out = []
    if billing.get("mode") == "plan_credit":
        out.append({"code": "plan_credit_no_per_stage_credit",
                    "message": "크레딧은 per-run만 — 단계별 크레딧 분할 불가"})
    if billing.get("mode") == "bedrock_token":
        out.append({"code": "bedrock_region_surcharge_unmodeled",
                    "message": "cross-region 리전 서차지 미반영(근사)"})
    if billing.get("mode") == "unknown":
        out.append({"code": "billing_mode_unknown",
                    "message": "과금모드 판정 불가 — 비용 계산 생략"})
    return out


def build(stats: dict) -> str:
    """stats.json을 마크다운 리포트로 렌더링한다.

    표·수치·한계만 포함하며, 해석적 산문은 없다.

    Args:
        stats: stats_json.build()의 결과 딕셔너리

    Returns:
        str: 마크다운 문자열
    """
    L = [f"# Kiro 분석 리포트 (tool={stats['tool']})", "",
         f"- 과금모드: {stats['billing'].get('mode')}", ""]
    lv = stats["views"]["ledger"]
    L += ["## 원장 분석 (arm·role·stage·EP·char·credit)", "",
          "| arm | credit(중앙값) | shared_chars | variable_chars | output_chars |",
          "|---|---|---|---|---|"]
    for arm, d in lv.get("by_arm", {}).items():
        cm = d.get("credit_median")
        L.append(f"| {arm} | {cm if cm is not None else '—'} | {d['shared_chars']} "
                 f"| {d['variable_chars']} | {d['output_chars']} |")
    mv = stats["views"]["marker"]
    L += ["", "## 마커 분석 (단계·산출물유형)", "",
          f"- 파이프라인 run: {mv.get('n_runs', 0)}", "",
          "| 산출물유형 | 건수 | chars |", "|---|---|---|"]
    for kind, d in mv.get("artifact_types", {}).items():
        L.append(f"| {kind} | {d['count']} | {d['chars']} |")
    L += ["", "## 한계 (limits)", "", "| code | message |", "|---|---|"]
    for lim in stats.get("limits", []):
        L.append(f"| {lim['code']} | {lim['message']} |")
    if stats.get("warnings"):
        L += ["", "## warnings", ""] + [f"- {w}" for w in stats["warnings"]]
    return "\n".join(L) + "\n"
