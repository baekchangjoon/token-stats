"""뷰 A — 파이프라인 단계별 토큰·비용.

서브에이전트 암은 스테이지가 별도 유닛으로 분리되어 원장에서 실측 그대로 집계되고,
flat 계열은 단일 세션이라 도구 호출 마커로 구간을 휴리스틱 귀속한다.

표의 **수치**는 legacy `tools/token_stats.py`와 동일해야 한다(tests/test_golden.py의
표 수치 순서열 게이트). 정적 해석 산문은 P3에서 제거됐으므로 byte-identical은 더 이상
성립하지 않는다 — 계산되지 않는 결론을 이 모듈에 다시 넣지 않는다.
"""
import re
from collections import defaultdict
from pathlib import Path

from tokenstats.core.pricing import msg_cost, resolve_model
from tokenstats.core.profile import Profile
from tokenstats.core.stats import med
from tokenstats.core.transcript import load_sequence

STAGE_ORDER = ["legacy-exp-prestep", "legacy-exp-step1", "legacy-exp-step0", "legacy-exp-step2",
               "legacy-exp-step2b", "legacy-exp-step3", "legacy-exp-step4", "legacy-exp-step5"]
STAGE_ROLE = {"legacy-exp-prestep": "테스트 환경 구성(1회)", "legacy-exp-step1": "스택 탐지(1회)",
              "legacy-exp-step0": "dep-tree 확인", "legacy-exp-step2": "테스트 플랜",
              "legacy-exp-step2b": "VTC 변조 플랜", "legacy-exp-step3": "분석+SQL+스텁",
              "legacy-exp-step4": "테스트 코드 생성", "legacy-exp-step5": "정적 검증"}

# (판별 함수, 스테이지) — 메시지의 tool_use에서 탐지
FLAT_MARKERS = [
    (lambda cmd, path: "setup-test-env" in cmd, "legacy-exp-prestep"),
    (lambda cmd, path: "detect-dev-stack" in cmd, "legacy-exp-step1"),
    (lambda cmd, path: "dependency-tree" in cmd, "legacy-exp-step0"),
    (lambda cmd, path: "generate-test-plan" in cmd or "test-plan" in path, "legacy-exp-step2"),
    (lambda cmd, path: "generate-vtc" in cmd or "vtc" in path, "legacy-exp-step2b"),
    (lambda cmd, path: any(s in cmd for s in ("analyze-auth-flow", "detect-external-calls",
                                              "analyze-test-data")) or path.endswith(".sql")
                       or "/analyze-" in path or "external-calls" in path, "legacy-exp-step3"),
    (lambda cmd, path: bool(re.search(r"(Test\w*\.java|src/(test|integrationtest)/)", path)), "legacy-exp-step4"),
    (lambda cmd, path: "validate-test-code" in cmd, "legacy-exp-step5"),
]
TPL_MARKERS = [
    (lambda cmd, path: "spec-schema" in path or "spec-schema" in cmd, "스키마 학습"),
    (lambda cmd, path: ".legacy-exp/specs/" in path, "spec 작성"),
    (lambda cmd, path: "template-render" in cmd, "렌더 실행"),
]
TPL_ORDER = ["스키마 학습", "spec 작성", "렌더 실행"]

# 프로파일의 view_groups.A[].markers 문자열 → (마커표, 구간 순서)
MARKER_SETS = {
    "flat": (FLAT_MARKERS, STAGE_ORDER),
    "template": (TPL_MARKERS, TPL_ORDER),
}


def _segment_session(runs: Path, run_id: str, markers, initial="탐색/분석(마커 이전)"):
    """단일 세션 트랜스크립트를 마커 기반으로 구간 귀속. stage -> [cost, out_tokens]."""
    per = defaultdict(lambda: [0.0, 0])
    seq = load_sequence(Path(runs) / run_id / "transcript.jsonl", include_tool_results=False)
    if seq is None:
        return None
    # 1패스: 각 메시지의 마커 스테이지 탐지
    marked = []
    for entry in seq:
        stage = None
        for block in entry["blocks"]:
            if block.get("type") != "tool_use":
                continue
            inp = block.get("input", {})
            cmd = inp.get("command", "") or ""
            path = inp.get("file_path", "") or ""
            for pred, cand in markers:
                if pred(cmd, path):
                    stage = cand
                    break
            if stage:
                break
        marked.append(stage)
    # 2패스: 마커 없는 턴은 '다음 마커 구간'에 전방 귀속 (분석·추론은 산출물에 선행하므로
    # 각 구간이 자기 준비 턴을 포함하게 된다). 마지막 마커 이후 꼬리는 마지막 구간에.
    resolved, nxt = [None] * len(seq), None
    for i in range(len(seq) - 1, -1, -1):
        nxt = marked[i] or nxt
        resolved[i] = nxt
    last = initial
    for i in range(len(seq)):
        resolved[i] = resolved[i] or last
        last = resolved[i]
    for entry, stage in zip(seq, resolved):
        model = resolve_model(entry["model"])
        per[stage][0] += msg_cost(entry["usage"], model)
        per[stage][1] += entry["usage"].get("output_tokens", 0)
    return per


def _flat_stage_section(runs: Path, label, run_ids, markers, order_hint, attribution):
    per_runs = [p for p in (_segment_session(runs, r, markers) for r in run_ids) if p]
    if not per_runs:
        return [], None
    stages = [s for s in order_hint if any(s in p for p in per_runs)]
    extra = sorted({s for p in per_runs for s in p} - set(stages))
    out = [f"### {label} — 단일 세션의 구간 휴리스틱 귀속", "",
           "| 구간 | 비용 중앙값 | 비중 | output |", "|---|---|---|---|"]
    meds = {}
    for st in stages + extra:
        cs = [p[st][0] for p in per_runs if st in p]
        os_ = [p[st][1] for p in per_runs if st in p]
        meds[st] = (med(cs), med(os_))
    total = sum(v[0] for v in meds.values()) or 1
    stages_data = []
    for st, (c, o) in meds.items():
        name = st.replace("legacy-exp-", "")
        role = STAGE_ROLE.get(st, "")
        out.append(f"| {name}{(' — ' + role) if role else ''} | ${c:.2f} | {c/total:.0%} | {o/1000:.1f}K |")
        stages_data.append({"stage": st, "role": role, "cost_usd": c, "share": c / total,
                            "output_tokens": o})
    missing = [s.replace("legacy-exp-", "") for s in order_hint if s not in meds]
    out += ["", "> 주의: 단일 세션이라 유닛 분리가 없어, 도구 호출 마커(스킬 실행 명령·산출물"
                " write 경로)로 턴을 구간에 귀속한 **휴리스틱**이다. 마커 없는 턴(코드 읽기·추론)은"
                " 다음 마커 구간에 전방 귀속했다 — 각 구간이 자기 준비 턴을 포함한다."
            + (f" 마커가 잡히지 않아 인접 구간에 흡수된 단계: {', '.join(missing)}"
               " (이 세션은 해당 단계를 스킬 호출 없이 인라인/Bash로 수행)." if missing else ""), ""]
    group_data = {"label": label, "arm": None, "topology": "flat", "attribution": attribution,
                  "stages": stages_data, "total_usd": total}
    return out, group_data


def _attribution_sentence(profile: Profile) -> str:
    """서브에이전트/flat 귀속 방식 설명 문장 — 이 프로파일에 **실제로 있는** arm에서 도출한다.

    예전에는 "batched/per_endpoint/tiering"을 소스에 박아뒀는데, rv3 프로파일(서브에이전트
    암 0개)로 이 도구를 돌리면 그 arm들이 데이터셋에 아예 없는데도 "실측 그대로 집계됐다"고
    단언하는 거짓 문장이 나왔다 — 뷰 A 표는 전부 flat 마커-휴리스틱뿐인데도 (Finding 2).
    두 목록(subagent_arms/heuristic_groups) 중 하나가 비어도 참인 문장이 되도록 조건을 나눈다.
    """
    subagent_arms = [c.arm for c in profile.cells if c.topology == "subagent"]
    heuristic_groups = bool(profile.view_groups.get("A"))
    if subagent_arms and heuristic_groups:
        return (f"서브에이전트 암({'/'.join(subagent_arms)})은 스테이지가 별도 유닛"
                "(트랜스크립트 파일)으로 분리되어 **실측 그대로** 집계되고, flat 계열은"
                " 단일 세션이라 도구 호출 마커로 구간을 **휴리스틱 귀속**했다 (각 표 하단"
                " 주의 참조).")
    if subagent_arms:
        return (f"서브에이전트 암({'/'.join(subagent_arms)})은 스테이지가 별도 유닛"
                "(트랜스크립트 파일)으로 분리되어 **실측 그대로** 집계됐다 — 이 프로파일에는"
                " flat 계열 마커-휴리스틱 귀속 그룹이 없다.")
    if heuristic_groups:
        return ("이 프로파일에는 서브에이전트 암이 없어, flat 계열은 단일 세션이라 도구"
                " 호출 마커로 구간을 **휴리스틱 귀속**했다 (각 표 하단 주의 참조).")
    return "이 프로파일에는 뷰 A로 귀속할 서브에이전트 암도 flat 마커-휴리스틱 그룹도 없다."


def render(rows: list[dict], runs: Path, profile: Profile) -> tuple[list[str], dict]:
    out = [f"## A. 파이프라인 단계별 토큰·비용 (N={profile.n}, run 중앙값)", "",
           "**무엇을 보여주나**: 같은 일을 하는 파이프라인이라도 비용이 어느 단계에 몰리는지.",
           _attribution_sentence(profile), "",
           "**읽는 법**: '비중'이 그 run 총비용에서 해당 단계가 차지하는 몫. cache_read가"
           " 크면 '큰 컨텍스트를 여러 턴 물고 돈' 단계, output이 크면 '많이 써낸' 단계다.", ""]
    groups: list[dict] = []
    for cell in profile.cells:
        if cell.topology != "subagent":
            continue
        per_stage = defaultdict(lambda: defaultdict(list))
        for r in rows:
            if r["variant"] != cell.arm or r.get("n") != profile.n or r["role"] != "subagent":
                continue
            st = re.sub(r"#\d+$", "", r["unit"])
            if st not in STAGE_ORDER:
                continue
            per_stage[st][r["run_id"]].append(r)
        if not per_stage:
            continue
        out += [f"### {cell.label}", "",
                "| 단계 | 역할 | 비용 중앙값 | 비중 | output | cache_read | cache_write |",
                "|---|---|---|---|---|---|---|"]
        stage_med = {}
        for st in STAGE_ORDER:
            run_groups = per_stage.get(st)
            if not run_groups:
                continue
            costs = [sum(x["cost_usd"] for x in g) for g in run_groups.values()]
            outs = [sum(x["output_tokens"] for x in g) for g in run_groups.values()]
            crs = [sum(x["cache_read_tokens"] for x in g) for g in run_groups.values()]
            cws = [sum(x["cache_write_tokens"] for x in g) for g in run_groups.values()]
            stage_med[st] = (med(costs), med(outs), med(crs), med(cws))
        total = sum(v[0] for v in stage_med.values()) or 1
        stages_data = []
        for st, (c, o, cr, cw) in stage_med.items():
            out.append(f"| {st.replace('legacy-exp-','')} | {STAGE_ROLE[st]} | ${c:.2f} "
                       f"| {c/total:.0%} | {o/1000:.1f}K | {cr/1e6:.1f}M | {cw/1000:.0f}K |")
            stages_data.append({"stage": st, "role": STAGE_ROLE[st], "cost_usd": c,
                                "share": c / total, "output_tokens": o,
                                "cache_read_tokens": cr, "cache_write_tokens": cw})
        out.append("")
        groups.append({"label": cell.label, "arm": cell.arm, "topology": cell.topology,
                       "attribution": "measured", "stages": stages_data, "total_usd": total})
    for group in profile.view_groups.get("A", []):
        markers, order_hint = MARKER_SETS[group["markers"]]
        lines, group_data = _flat_stage_section(runs, group["label"], group["run_ids"],
                                                 markers, order_hint,
                                                 group.get("attribution", "heuristic"))
        out += lines
        if group_data is not None:
            groups.append(group_data)
    # script_driven 스테이지별 (오케스트레이터 無 대조)
    for cell in profile.cells:
        if cell.topology != "script_driven":
            continue
        sd = [r for r in rows if r["variant"] == cell.arm and r["role"] == "subagent"]
        if not sd:
            continue
        out += [f"### {cell.label}", "",
                "| 단계 | 비용 | output | cache_read |", "|---|---|---|---|"]
        stages_data = []
        for r in sorted(sd, key=lambda x: STAGE_ORDER.index(x["unit"])
                        if x["unit"] in STAGE_ORDER else 99):
            out.append(f"| {r['unit'].replace('legacy-exp-','')} | ${r['cost_usd']:.2f} "
                       f"| {r['output_tokens']/1000:.1f}K | {r['cache_read_tokens']/1e6:.1f}M |")
            stages_data.append({"stage": r["unit"], "cost_usd": r["cost_usd"],
                                "output_tokens": r["output_tokens"],
                                "cache_read_tokens": r["cache_read_tokens"]})
        out.append("")
        groups.append({"label": cell.label, "arm": cell.arm, "topology": cell.topology,
                       "attribution": "measured", "stages": stages_data,
                       "total_usd": sum(r["cost_usd"] for r in sd)})
    # '뷰 A 종합 해설' 블록은 여기 있었다. 계산값이 아니라 세션1 데이터를 사람이 읽고
    # 소스에 타이핑한 문자열이라, 어떤 데이터셋을 물리든 그대로 출력됐다 — batched도
    # per_endpoint도 없는 rv3 원장에서도 그 arm들의 수치를 단언했다. 도구는 수치·표만
    # 낸다. 원 해석은 docs/reports/2026-07-16-session1-token-stats-해설.md 로 이관했다.
    return out, {"rendered": True, "groups": groups}
