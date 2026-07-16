"""뷰 B — 산출물 유형별 생성 토큰 (Write/Edit 도구 호출 귀속).

주 지표는 콘텐츠 환산 토큰(chars/4). 턴 usage 기반 귀속은 대형 tool input이 턴
output_tokens에 온전히 기록되지 않는 사례가 있어 참고 열로만 둔다.

출력 문자열은 legacy `tools/token_stats.py`와 byte-identical 해야 한다.
"""
import re
from collections import defaultdict
from pathlib import Path

from tokenstats.core.classify import Classifier
from tokenstats.core.pricing import PRICING
from tokenstats.core.profile import Profile
from tokenstats.core.stats import med
from tokenstats.core.transcript import iter_transcripts, load_sequence

# 이 규칙표는 token-stats 소유다 — stage-stats의 분류표와 catch-all이 달라 공유하지 않는다.
ART_PATTERNS = [
    ("SQL", re.compile(r"\.sql$")),
    ("Stub(WireMock)", re.compile(r"(wiremock|stub).*\.json$|/stubs?/.*\.json$", re.I)),
    ("TestCode", re.compile(r"(Test\w*\.java|src/(test|integrationtest)/.*\.java)$")),
    ("Spec(template)", re.compile(r"\.legacy-exp/specs/.*\.json$")),
    ("분석 산출물(.legacy-exp)", re.compile(r"\.legacy-exp/artifacts/")),
    ("환경(docker 등)", re.compile(r"(docker|Dockerfile|\.yml$|\.properties$)")),
    ("계측(diagnostics)", re.compile(r"diagnostics/")),
]
CLASSIFIER = Classifier(ART_PATTERNS, "기타")


def render(runs: Path, profile: Profile) -> tuple[list[str], dict]:
    out = ["## B. 산출물 유형별 생성 토큰 (Write/Edit 도구 호출 귀속)", "",
           "주 지표는 **콘텐츠 환산 토큰(chars/4)** — 산출물 자체에서 결정적으로 계산된다.",
           "턴 usage 기반 귀속은 대형 tool input이 턴 output_tokens에 온전히 기록되지 않는",
           "사례(49KB Write에 30토큰)가 관측되어 참고 열로만 둔다. write 없는 턴의",
           "output(추론·탐색·보고)은 usage 실측. write가 전무한 run(조기 실패)은 그룹에서 제외.", ""]
    groups: list[dict] = []
    for group in profile.view_groups.get("B", []):
        label, run_ids, model = group["label"], group["run_ids"], group["model"]
        per_run = []
        for run_id in run_ids:
            agg = defaultdict(lambda: [0, 0, 0])  # kind -> [calls, chars, out_tokens]
            reason_tokens = 0
            for tr in iter_transcripts(Path(runs) / run_id):
                seq = load_sequence(tr, include_tool_results=False) or []
                for entry in seq:
                    turn_out = entry["usage"].get("output_tokens", 0)
                    writes = []
                    for block in entry["blocks"]:
                        if block.get("type") == "tool_use" and block.get("name") in ("Write", "Edit"):
                            inp = block.get("input", {})
                            sz = len(inp.get("content") or inp.get("new_string") or "")
                            writes.append((CLASSIFIER.classify(inp.get("file_path", "")), sz))
                    if not writes:
                        reason_tokens += turn_out
                        continue
                    tot_sz = sum(s for _, s in writes) or 1
                    for kind, sz in writes:
                        agg[kind][0] += 1
                        agg[kind][1] += sz
                        agg[kind][2] += int(turn_out * sz / tot_sz)
            per_run.append((agg, reason_tokens))
        per_run = [pr for pr in per_run if pr[0]] or per_run  # write 전무 run 제외
        kinds = sorted({k for a, _ in per_run for k in a},
                       key=lambda k: -med([a[k][1] for a, _ in per_run if k in a]))
        p_out = PRICING[model][1] / 1e6
        rt = med([r for _, r in per_run])
        gen_map = {k: med([a[k][1] for a, _ in per_run if k in a]) / 4 for k in kinds}
        grand = sum(gen_map.values()) + rt or 1
        # denom은 grand와 달리 0을 1로 위장하지 않는다 — 아래 비율 열이 fabricated
        # 0%를 찍지 않도록 렌더 여부를 이걸로 가른다 (Finding 1).
        denom = sum(gen_map.values()) + rt
        out += [f"### {label}", "",
                "| 산출물 유형 | write 호출 | 콘텐츠 환산 토큰 (chars/4) | **비율** | 생성 비용 근사 | (참고) 턴 귀속 output |",
                "|---|---|---|---|---|---|"]
        gen_total = 0
        kinds_data = []
        for k in kinds:
            calls = med([a[k][0] for a, _ in per_run if k in a])
            toks_ref = med([a[k][2] for a, _ in per_run if k in a])
            gen = gen_map[k]
            gen_total += gen
            ratio = f"{gen/grand:.0%}" if denom else "—"
            out.append(f"| {k} | {calls:.0f} | {gen/1000:.1f}K | {ratio} "
                       f"| ${gen*p_out:.2f} | {toks_ref/1000:.1f}K |")
            kinds_data.append({"kind": k, "write_calls": calls, "content_tokens": gen,
                               "share": (gen / grand) if denom else None,
                               "cost_usd": gen * p_out, "ref_output_tokens": toks_ref})
        rt_ratio = f"**{rt/grand:.0%}**" if denom else "—"
        out.append(f"| **추론/탐색/보고 (write 없는 턴, usage 실측)** | — | {rt/1000:.1f}K "
                   f"| {rt_ratio} | ${rt*p_out:.2f} | — |")
        out.append("")
        # HANDOFF §3-2 개선 1호: write도 없고(gen_total=0) 추론 output도 없으면(rt=0)
        # 이 그룹은 비교할 산출물이 아예 없다는 뜻이라 비율 문장 자체가 무의미하다.
        # 조용히 0%를 찍으면 "측정된 0%"로 오독되므로, 문장을 생략하고 사유를 남긴다.
        summary_skipped_reason = None
        if denom:
            out.append(f"- 생성(write) 합계 ≈ {gen_total/1000:.0f}K vs 추론/탐색 "
                       f"{rt/1000:.0f}K — output의 {rt/denom:.0%}가 산출물이 아닌 "
                       f"오케스트레이션·추론에 쓰임")
        else:
            summary_skipped_reason = f"{label}: write도 추론 output도 0건이라 산출물/추론 비율을 계산할 수 없습니다."
            out.append(f"- **생략** — {summary_skipped_reason}")
        out.append("")
        groups.append({"label": label, "model": model, "kinds": kinds_data,
                       "reasoning": {"output_tokens": rt,
                                     "share": (rt / grand) if denom else None,
                                     "cost_usd": rt * p_out},
                       "total_content_tokens": gen_total,
                       "summary_skipped_reason": summary_skipped_reason})
    return out, {"rendered": True, "groups": groups}
