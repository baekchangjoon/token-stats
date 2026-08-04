"""뷰 A — 파이프라인 단계별 토큰·비용.

서브에이전트 암은 스테이지가 별도 유닛으로 분리되어 원장에서 실측 그대로 집계되고,
flat 계열은 단일 세션이라 도구 호출 마커로 구간을 휴리스틱 귀속한다.

표의 **수치**는 골든(tests/golden/)의 표 수치 순서열 게이트로 고정한다. 정적 해석
산문은 여기 없다 — 계산되지 않는 결론을 이 모듈에 넣지 않는다.
"""
import re
from collections import defaultdict
from pathlib import Path

from tokenstats.core.profile import Profile
from tokenstats.core.stats import med
from tokenstats.core.transcript import load_sequence

# 단계 순서·역할 라벨·마커셋(구간 귀속 규칙)의 정본은 core/domain.py의 기본값과
# 프로파일 TOML([stage_schema]/[marker_sets])이다 — 이 모듈은 profile에서 받아 쓴다
# (범용화 ②). 기본값은 빈 스키마/빈 마커셋이다 — [stage_schema] 미선언이면 서브에이전트
# 단계 표가, [marker_sets] 미선언이면 마커셋 귀속이 각각 사유와 함께 생략된다.
_STAGE_SCHEMA_REASON = "단계 체계 미선언 — 프로파일 [stage_schema] 필요"

# 한 턴에 tool_use 블록이 없을 때(a 턴이라도 도구 호출이 비었거나 r 턴)도 경계
# 술어(after_turn/subagent_boundary) 평가를 위해 빈 호출 1건을 넣는다 — 재대입
# 리터럴 대신 이름 있는 상수로 의도를 명시.
_NO_CALLS = (("", "", ""),)


def _segment_session(runs: Path, run_id: str, rules, pricing,
                     initial="탐색/분석(마커 이전)"):
    """단일 세션 트랜스크립트를 마커 기반으로 구간 귀속. stage -> [cost, out_tokens].

    segmentation REQ-001: 시퀀스를 include_tool_results=True(캐논)로 로드해 턴
    번호가 stage CLI 경로와 같은 물리적 턴을 가리키게 한다. r 엔트리는 집계에서
    제외한다(기존 행위 불변 — 골든 잠금)."""
    per = defaultdict(lambda: [0.0, 0])
    seq = load_sequence(Path(runs) / run_id / "transcript.jsonl", include_tool_results=True)
    if seq is None:
        return None
    marked = []
    for turn_idx, entry in enumerate(seq, start=1):
        # 매 턴 최소 1회 규칙 평가 — tool_use 없는 a 턴·r 턴에서도 경계 술어
        # (after_turn/subagent_boundary)가 평가돼야 한다. Task 4 label_turns와
        # 동일 패턴(안 그러면 경계 턴이 r 턴일 때 조용히 미매칭 — 리뷰 F-I1).
        stage = None
        calls = _NO_CALLS
        if entry["kind"] == "a":
            tool_calls = [(b.get("input", {}).get("command", "") or "",
                           b.get("input", {}).get("file_path", "") or "",
                           b.get("name", "") or "")
                          for b in entry["blocks"] if b.get("type") == "tool_use"]
            calls = tool_calls or calls
        # 규칙 선언 순서가 우선순위다(블록 순서 아님) — segmentation REQ-014의
        # 평가 알고리즘("규칙을 선언 순서로 평가, 첫 매칭 승")과 통일(의도적).
        for rule in rules:
            if any(rule.matches(cmd, path, tool_name=tool, turn_idx=turn_idx)
                   for cmd, path, tool in calls):
                stage = rule.stage
                break
        marked.append(stage)
    resolved, nxt = [None] * len(seq), None
    for i in range(len(seq) - 1, -1, -1):
        nxt = marked[i] or nxt
        resolved[i] = nxt
    last = initial
    for i in range(len(seq)):
        resolved[i] = resolved[i] or last
        last = resolved[i]
    for entry, stage in zip(seq, resolved):
        if entry["kind"] != "a":
            continue
        model = pricing.resolve(entry["model"])
        per[stage][0] += pricing.msg_cost(entry["usage"], model)
        per[stage][1] += entry["usage"].get("output_tokens", 0)
    return per


def _flat_stage_section(runs: Path, label, run_ids, rules, order_hint, attribution,
                        pricing, display_map, role_map):
    per_runs = [p for p in (_segment_session(runs, r, rules, pricing) for r in run_ids) if p]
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
        name = display_map.get(st, st)
        role = role_map.get(st, "")
        out.append(f"| {name}{(' — ' + role) if role else ''} | ${c:.2f} | {c/total:.0%} | {o/1000:.1f}K |")
        stages_data.append({"stage": st, "role": role, "cost_usd": c, "share": c / total,
                            "output_tokens": o})
    missing = [display_map.get(s, s) for s in order_hint if s not in meds]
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
    schema = profile.stage_schema
    stage_order = schema.units             # 원장 유닛 이름 순서 — [stage_schema] 선언 순
    unit_role = schema.unit_role_map
    display = schema.unit_display_map
    groups: list[dict] = []
    for cell in profile.cells:
        if cell.topology != "subagent":
            continue
        matched = [r for r in rows if r["variant"] == cell.arm and r.get("n") == profile.n
                  and r["role"] == "subagent"]
        if not matched:
            continue
        if not schema.stages:
            # generalization REQ-005: [stage_schema] 미선언 → 이 데이터가 있어도
            # 단계 표를 정직한 사유와 함께 생략한다(조용한 빈 표 대신).
            out += [f"### {cell.label}", "", f"- **생략** — {_STAGE_SCHEMA_REASON}", ""]
            groups.append({"label": cell.label, "arm": cell.arm, "topology": cell.topology,
                           "rendered": False, "skipped_reason": _STAGE_SCHEMA_REASON})
            continue
        per_stage = defaultdict(lambda: defaultdict(list))
        for r in matched:
            st = re.sub(r"#\d+$", "", r["unit"])
            if st not in stage_order:
                continue
            per_stage[st][r["run_id"]].append(r)
        if not per_stage:
            continue
        out += [f"### {cell.label}", "",
                "| 단계 | 역할 | 비용 중앙값 | 비중 | output | cache_read | cache_write |",
                "|---|---|---|---|---|---|---|"]
        stage_med = {}
        for st in stage_order:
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
            out.append(f"| {display.get(st, st)} | {unit_role.get(st, '')} | ${c:.2f} "
                       f"| {c/total:.0%} | {o/1000:.1f}K | {cr/1e6:.1f}M | {cw/1000:.0f}K |")
            stages_data.append({"stage": st, "role": unit_role.get(st, ""), "cost_usd": c,
                                "share": c / total, "output_tokens": o,
                                "cache_read_tokens": cr, "cache_write_tokens": cw})
        out.append("")
        groups.append({"label": cell.label, "arm": cell.arm, "topology": cell.topology,
                       "attribution": "measured", "stages": stages_data, "total_usd": total})
    for group in profile.view_groups.get("A", []):
        marker_set = profile.marker_sets.get(group["markers"])
        if marker_set is None:
            reason = (f"{group['label']}: 마커셋 '{group['markers']}' 이 정의되지 않았습니다 "
                      f"(사용 가능: {', '.join(sorted(profile.marker_sets))})")
            out += [f"### {group['label']}", "", f"- **생략** — {reason}", ""]
            groups.append({"label": group["label"], "rendered": False,
                           "skipped_reason": reason})
            continue
        lines, group_data = _flat_stage_section(runs, group["label"], group["run_ids"],
                                                 marker_set.rules, list(marker_set.order),
                                                 group.get("attribution", "heuristic"),
                                                 profile.pricing, display, unit_role)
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
        for r in sorted(sd, key=lambda x: stage_order.index(x["unit"])
                        if x["unit"] in stage_order else 99):
            out.append(f"| {display.get(r['unit'], r['unit'])} "
                       f"| ${r['cost_usd']:.2f} "
                       f"| {r['output_tokens']/1000:.1f}K | {r['cache_read_tokens']/1e6:.1f}M |")
            stages_data.append({"stage": r["unit"], "cost_usd": r["cost_usd"],
                                "output_tokens": r["output_tokens"],
                                "cache_read_tokens": r["cache_read_tokens"]})
        out.append("")
        groups.append({"label": cell.label, "arm": cell.arm, "topology": cell.topology,
                       "attribution": "measured", "stages": stages_data,
                       "total_usd": sum(r["cost_usd"] for r in sd)})
    # '뷰 A 종합 해설' 블록은 여기 있었다. 계산값이 아니라 특정 실험 데이터셋을 사람이
    # 읽고 소스에 타이핑한 문자열이라, 어떤 데이터셋을 물리든 그대로 출력됐다 —
    # 그 문자열이 가정한 토폴로지(batched/per_endpoint)가 없는 다른 원장에서도 그
    # arm들의 수치를 그대로 단언했다. 도구는 수치·표만 낸다(REQ-015/025) — 해석
    # 산문은 도구 밖 문서가 담당한다.
    return out, {"rendered": True, "groups": groups}
