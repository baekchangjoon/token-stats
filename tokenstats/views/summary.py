"""총계 요약 — 원장 run_total 행 기준 (REQ-040).

단일 세션/무구조 데이터의 최소 상품: "이 run(들)에 총 얼마 썼나". 비교 실험이
아니어도 의미가 있는 유일한 뷰다.

**불릿(산문)으로만 렌더한다** — 표(`|` 행)로 내면 골든 게이트(표 수치 순서열,
REQ-004)의 추출 대상에 새 수치가 끼어들어 기존 골든이 깨진다. 산문 수치는
게이트 대상이 아니다(요구사항 명세 "표 수치 순서열" 용어 정의 참고).
"""
from collections import defaultdict

from tokenstats.core.stats import med


def render(rows: list[dict]) -> tuple[list[str], dict]:
    out = ["## 총계 (원장 run_total 기준)", ""]
    totals = [r for r in rows if r.get("role") == "run_total"]
    if not totals:
        reason = "원장에 run_total 행이 없습니다 — run별 총계를 낼 수 없습니다"
        out += [f"- **생략** — {reason}", ""]
        return out, {"rendered": False, "skipped_reason": reason}
    by_variant = defaultdict(list)
    for r in totals:
        by_variant[r.get("variant", "?")].append(r)
    grand = sum(r.get("cost_usd", 0) for r in totals)
    out.append(f"- 전체: {len(totals)} run, 총 ${grand:.2f}")
    variants = []
    for variant in sorted(by_variant):
        costs = [r.get("cost_usd", 0) for r in by_variant[variant]]
        outs = [r.get("output_tokens", 0) for r in by_variant[variant]]
        out.append(f"- {variant}: {len(costs)} run, 총 ${sum(costs):.2f}, "
                   f"run 중앙값 ${med(costs):.2f}, output 중앙값 {med(outs)/1000:.1f}K")
        variants.append({"variant": variant, "runs": len(costs),
                         "total_usd": sum(costs), "median_usd": med(costs),
                         "median_output_tokens": med(outs)})
    out.append("")
    return out, {"rendered": True, "total_runs": len(totals), "total_usd": grand,
                 "variants": variants}
