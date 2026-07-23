"""원장 분석기: run_ledger 유닛을 arm·role·stage·EP·char·크레딧으로 집계.

산출물 '유형'(SQL/TestCode)은 원장에 필드가 없다 — marker_view 전용.
크레딧은 plan_credit 모드에서만 의미(billing).
"""
from collections import defaultdict

from tokenstats.core.stats import med


def build(units, billing) -> dict:
    """원장 유닛 집계.

    입력: units — join 결과 (ledger_row + {"conversation": ...})
    출력: {"rendered": True, "by_arm": {variant: {credit_median, roles, stages, endpoints, chars}}}

    크레딧이 None인 행은 중앙값 계산에서 제외.
    """
    by_arm = defaultdict(
        lambda: {
            "credits": [],
            "roles": defaultdict(int),
            "stages": defaultdict(int),
            "endpoints": set(),
            "shared_chars": 0,
            "variable_chars": 0,
            "output_chars": 0,
        }
    )

    for u in units:
        a = by_arm[u.get("variant", "?")]
        # 크레딧: None이 아닌 값만 수집
        if u.get("credits") is not None:
            a["credits"].append(u["credits"])
        # 역할: 카운트
        a["roles"][u.get("role", "?")] += 1
        # 스테이지: 있으면 카운트
        if u.get("stage"):
            a["stages"][u["stage"]] += 1
        # 엔드포인트: 집합으로 수집
        for ep in u.get("endpoints") or []:
            a["endpoints"].add(ep)
        # 문자수: 합산. 러너의 정직 게이트(REQ-008)상 이 필드들은 키는 항상 있되
        # 값이 None일 수 있다(subagent 행, 링크 실패 행, 측정 불가) — `or 0`으로
        # None-safe하게 가드한다(크레딧 합산과 동일 패턴, 위 참고).
        a["shared_chars"] += u.get("context_shared_chars") or 0
        a["variable_chars"] += u.get("context_variable_chars") or 0
        a["output_chars"] += u.get("output_chars") or 0

    out = {}
    for arm, d in by_arm.items():
        out[arm] = {
            "credit_median": med(d["credits"]) if d["credits"] else None,
            "roles": dict(d["roles"]),
            "stages": dict(d["stages"]),
            "endpoints": sorted(d["endpoints"]),
            "shared_chars": d["shared_chars"],
            "variable_chars": d["variable_chars"],
            "output_chars": d["output_chars"],
        }

    return {"rendered": True, "by_arm": out}
