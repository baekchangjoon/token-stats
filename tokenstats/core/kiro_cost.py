"""Kiro 과금모드별 비용 정책.

plan_credit: 토큰 없음 → 크레딧(per-run). USD 렌더 금지(정직 게이트).
bedrock_token: 토큰×단가 → per-turn USD. 단, cross-region 프로파일은 ~10% 서차지 가능.
unknown: 비용 계산 생략.
"""

# segmentation REQ-003: 대화별 model_info.context_window_tokens이 없을 때의
# 컨텍스트 창 폴백 상수(approx_view). Kiro plan_credit 모드 기본 창 크기(1M).
KIRO_CONTEXT_WINDOW = 1_000_000


def cost_policy(billing: dict) -> dict:
    mode = billing.get("mode")
    if mode == "plan_credit":
        return {"unit": "credit", "granularity": "per_run",
                "render_usd": False, "note": "크레딧 과금 — 토큰·USD 미측정"}
    if mode == "bedrock_token":
        return {"unit": "usd", "granularity": "per_turn", "render_usd": True,
                "note": "리전 서차지 미반영 근사"}
    return {"unit": "none", "granularity": None, "render_usd": False,
            "note": "과금모드 판정 불가"}
