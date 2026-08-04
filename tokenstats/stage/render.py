"""집계·렌더.

출력 문자열은 legacy `tools/stage_stats.py`와 byte-identical 해야 한다.
문구·서식·순서를 바꾸지 않는다.
"""
from collections import defaultdict
from pathlib import Path

from tokenstats.core.elasticity import loglog
from tokenstats.core.endpoints import load_endpoints
from tokenstats.core.profile import Profile
from tokenstats.core.stats import med
from tokenstats.stage.parse import parse_run_ex
from tokenstats.stage.reconcile import reconcile
from tokenstats.stage.sizes import method_sizes

# render()의 "## 한계" 절과 cli_stage.py의 stats.json "limits"가 문구를 각자
# 하드코딩하다 어긋난 사고(Finding 4) — 이 상수 하나가 두 소비처의 유일한 출처다.
# 한 항목(2번)은 byte-identical 보존을 위해 표시상 2줄로 감겨 있다 — limits_text()가
# 그 줄바꿈을 다시 합쳐 완전한 문장으로 되돌린다.
_LIMITS = ["## 한계", "",
           "- 마커는 지시 준수 의존 — 대사 뷰가 준수·수행을 교차 검증하고, 마커<3 run은 무효.",
           "- 루프 배치 턴(스킬 N회를 Bash 1호출로)은 EP별 분리 불가 → '(batch)'로 묶여 C′",
           "  표본에서 제외. flat의 효율 일부가 이 배치에서 나온다는 것 자체가 관찰 결과다.",
           "- 마커-증거 대사에서 '증거'는 정적 산출물 기준 — 산출물 없이 머리로만 수행한 설계"
           " 단계는 '마커만'으로 보일 수 있어 산출물 요구가 있는 단계(step2b 등)에서만 강한 신호다.",
           "- w_m은 정적 추출 — 리플렉션·동적 디스패치 호출은 누락 가능."]


def limits_text() -> list[str]:
    """`_LIMITS`의 표시용 md 줄을 완전한 문장 목록으로 되돌린다 (stats.json "limits"용)."""
    items: list[str] = []
    for line in _LIMITS:
        if line.startswith("- "):
            items.append(line[2:])
        elif line.startswith("  ") and items:
            items[-1] += " " + line.strip()
    return items


def aggregate(runs: Path, profile: Profile, reps, ep_keys):
    """(data, skip_lines). skip_lines는 mode=llm에서 boundaries 대상이 아닌
    run마다 하나씩(segmentation REQ-016) — markers/rules 모드는 항상 빈 리스트라
    호출부가 조건 없이 이어붙여도 그 두 모드의 기존 산출은 byte-identical이다."""
    data = {}
    skip_lines = []
    for cell in profile.cells:
        for rep in reps:
            run_id = profile.run_id(cell, rep)
            turns, skip_reason = parse_run_ex(runs, run_id, ep_keys, profile)
            if skip_reason is not None:
                skip_lines.append(f"- **생략** — {run_id}: {skip_reason}")
            if turns is None:
                continue
            st_cost = defaultdict(lambda: [0.0, 0])
            art = defaultdict(lambda: [0, 0])
            reason = defaultdict(int)
            ep_cost = defaultdict(float)
            for stage, target, cost, out_t, writes in turns:
                st_cost[stage][0] += cost
                st_cost[stage][1] += out_t
                if target not in ("GLOBAL", "(batch)"):
                    ep_cost[target] += cost
                if writes:
                    for kind, sz, _ in writes:
                        art[kind][0] += 1
                        art[kind][1] += sz
                else:
                    reason[stage] += out_t
            data.setdefault(cell.label, {})[rep] = {
                "stage": st_cost, "art": art, "reason": reason, "ep": ep_cost,
                "total": sum(v[0] for v in st_cost.values()),
                "recon": reconcile(runs, run_id, cell, profile)}
    return data, skip_lines


def render(data, reps, version_note, profile: Profile, ms,
           ms_reason=None):
    cells = profile.cells
    schema = profile.stage_schema
    stage_role = schema.role_map
    all_stages = schema.ids + ["초기(마커 이전)"]
    # 측정 대상·마커 이름은 프로파일에서 유도한다 — 예전엔 "flat / flat+template ×
    # opus / sonnet, N=8"이 상수라 다른 데이터셋에 물리면 거짓 문장이 됐다(REQ-015류).
    L = ["# 단계 구분자 기반 토큰 통계 (뷰 A′/B′/C′ + 대사)", "",
         f"> {version_note}",
         f"> 측정: 프로파일 '{profile.name}' 선언 셀 {len(cells)}개, N={profile.n}."
         " 오케스트레이터가 단계 시작마다",
         f"> `{profile.marker_name} <단계> <대상>`을 실행 — command 텍스트와 **tool_result",
         "> stdout(루프 echo)** 양쪽에서 결정적으로 회수한다. 저작 턴은 write 파일 슬러그로",
         "> 엔드포인트를 교차 보정.",
         "> 생성: `stage-stats` CLI (`tokenstats/cli_stage.py`).", "",
         f"- 세그먼테이션: mode={profile.segmentation.mode} "
         f"(라벨: {profile.segmentation.attribution})", ""]

    # A′
    L += ["## A′. 단계별 비용 — 4셀 비교", ""]
    if not schema.stages:
        L += [f"> **생략** — {_STAGE_SCHEMA_REASON}", ""]
    else:
        L += ["셀 값은 `비용 (그 run 총비용 대비 비중)`. "
              + ("**1회차(rep4) 단일 측정 — 3회 완료 후 중앙값으로 갱신 예정.**"
                 if len(reps) == 1 else f"{len(reps)}회 중앙값."), "",
              "| 단계 | 역할 | " + " | ".join(c.label for c in cells) + " |",
              "|" + "---|" * (len(cells) + 2)]
        for st in all_stages:
            row, any_val = [], False
            for cell in cells:
                label = cell.label
                cs = [data[label][r]["stage"][st][0] for r in reps
                      if label in data and r in data[label] and st in data[label][r]["stage"]]
                tot = med([data[label][r]["total"] for r in reps
                           if label in data and r in data[label]])
                if cs:
                    any_val = True
                    c = med(cs)
                    row.append(f"${c:.2f} ({c/tot:.0%})" if tot else f"${c:.2f}")
                else:
                    row.append("—")
            if any_val:
                L.append(f"| {st} | {stage_role.get(st, '')} | " + " | ".join(row) + " |")
        tot_row = []
        for cell in cells:
            label = cell.label
            ts = [data[label][r]["total"] for r in reps if label in data and r in data[label]]
            tot_row.append(f"**${med(ts):.2f}**" if ts else "—")
        L += ["| **합계** | | " + " | ".join(tot_row) + " |", ""]

    # 대사
    L += ["## 대사(Reconciliation): 마커 vs 실행·산출물 증거", ""]
    if not schema.stages:
        L += [f"> **생략** — {_STAGE_SCHEMA_REASON}", ""]
    else:
        L += ["마커는 '단계를 시작했다는 선언'일 뿐이므로, 스킬 실행 횟수와 산출물 존재로 실제",
              "수행 여부를 교차 검증한다. **⚠️는 마커는 찍었으나 작업 증거가 없는 단계** —",
              "게이트(커버리지·컴파일)가 잡지 못하는 조용한 생략의 탐지기다.", ""]
        for cell in cells:
            label = cell.label
            if label not in data:
                continue
            rep0 = reps[0]
            if rep0 not in data[label] or not data[label][rep0]["recon"]:
                continue
            L += [f"### {label} (rep{rep0})", "",
                  "| 단계 | 마커 | 스킬 실행 | 산출물 증거 | 판정 |", "|---|---|---|---|---|"]
            for st, mk, sk, ar, verdict in data[label][rep0]["recon"]:
                L.append(f"| {st} | {mk} | {sk} | {ar} | {verdict} |")
            L.append("")

    # B′
    L += ["## B′. 산출물 유형별 + 추론/탐색의 단계 귀속", "",
          "산출물 행 = 콘텐츠 환산 토큰(chars/4). '추론/탐색 @ 단계' 행 = write 없는 턴의",
          "output 실측을 그 턴이 속한 단계로 귀속 — 기존 뷰 B의 단일 '추론/탐색 79%' 행이",
          "어느 단계의 추론이었는지로 분해된다.", ""]
    for cell in cells:
        label = cell.label
        if label not in data:
            continue
        L += [f"### {label}", "", "| 항목 | 토큰 | 비율 |", "|---|---|---|"]
        arts = sorted({k for r in reps if r in data[label] for k in data[label][r]["art"]},
                      key=lambda k: -med([data[label][r]["art"][k][1] for r in reps
                                          if r in data[label] and k in data[label][r]["art"]]))
        gen_map = {k: med([data[label][r]["art"][k][1] for r in reps
                           if r in data[label] and k in data[label][r]["art"]]) / 4 for k in arts}
        reason_map = {st: med([data[label][r]["reason"].get(st, 0) for r in reps
                               if r in data[label]]) for st in all_stages}
        reason_map = {k: v for k, v in reason_map.items() if v > 100}
        grand = sum(gen_map.values()) + sum(reason_map.values()) or 1
        for k in arts:
            L.append(f"| 생성: {k} | {gen_map[k]/1000:.1f}K | {gen_map[k]/grand:.0%} |")
        for st in all_stages:
            if st in reason_map:
                L.append(f"| 추론/탐색 @ {st} ({stage_role.get(st, '')}) "
                         f"| {reason_map[st]/1000:.1f}K | {reason_map[st]/grand:.0%} |")
        L.append("")

    # C′
    keys = list(ms)
    L += ["## C′. 엔드포인트별 비용 vs 메소드 크기", ""]
    if not ms:
        L += [f"> **생략** — {ms_reason or _C_PRIME_NO_INPUT}", ""]
        L += _LIMITS
        return "\n".join(L) + "\n"
    L += ["w_m = 핸들러 메소드 + 호출되는 서비스 메소드 본문 크기(bytes/4) — 파일 단위",
          "슬라이스보다 좁은 '실제 로직' 척도. 비용은 마커 `<대상>` + write 슬러그로 귀속된",
          "엔드포인트 단위 합계 (루프 배치 턴은 EP 미분리라 제외 — 하단 한계 참조).", ""]
    wm_min = min(v["w_m_tokens"] for v in ms.values()) or 1
    for cell in cells:
        label = cell.label
        if label not in data:
            continue
        ep_meds = {}
        for key in keys:
            cs = [data[label][r]["ep"].get(key, 0) for r in reps if r in data[label]]
            cs = [c for c in cs if c > 0]
            if cs:
                ep_meds[key] = med(cs)
        if len(ep_meds) < 4:
            L += [f"### {label}", "", f"(EP 귀속 표본 부족: {len(ep_meds)}건 — 루프 배치 비중이 큼)", ""]
            continue
        c_min = min(ep_meds.values()) or 1
        L += [f"### {label}", "",
              "| Endpoint | w_m | w_m 배수 | 귀속 비용 | 비용 배수 |", "|---|---|---|---|---|"]
        for key in keys:
            if key not in ep_meds:
                continue
            wm, c = ms[key]["w_m_tokens"], ep_meds[key]
            L.append(f"| {key} | {wm:,} | {wm/wm_min:.1f}x | ${c:.2f} | {c/c_min:.2f}x |")
        pairs = [(ms[k]["w_m_tokens"], v) for k, v in ep_meds.items()]
        beta, r, n = loglog(pairs)
        L += ["", f"- log-log 탄성 α={beta:.2f}, r={r:.2f} (n={n})", ""]

    L += _LIMITS
    return "\n".join(L) + "\n"


_CELL_NOT_MEASURED = "선언된 셀이나 runs/원장에 데이터가 없습니다 (측정 의도는 있었으나 미측정)."
_C_PRIME_NO_INPUT = ("--sut/--endpoints 미지정 — 메소드 크기 w_m 을 잴 수 없습니다. "
                     "A′/대사/B′에는 필요하지 않은 입력입니다")
# generalization REQ-005: [stage_schema] 미선언(빈 기본) → 스키마 의존 뷰(A′/대사)를
# 정직한 사유와 함께 생략한다. B′는 "초기(마커 이전)" 버킷만으로도 의미가 있어
# (마커 이전/이후 구분 없이도 산출물 유형별 집계는 성립) 이 생략 대상이 아니다.
_STAGE_SCHEMA_REASON = "단계 체계 미선언 — 프로파일 [stage_schema] 필요"


def _stats_views(data, reps, cells, ms, schema, ms_reason=None) -> dict:
    """A′/B′/대사/C′를 stats.json용 dict로 낸다 (REQ-016).

    render()와 같은 `data`/`ms`를 입력받아 같은 값을 계산하지만, 문자열 서식이
    아니라 리프 수치를 그대로 담는다 — render()의 표 렌더 로직은 건드리지 않고
    (골든 byte-identical 보존), 이 함수는 별도로 같은 순회를 한 번 더 한다.

    프로파일이 선언했지만 데이터가 없는 셀(rv3의 sonnet 5셀 등)은 `rendered: False` +
    `skipped_reason`으로 남긴다 — 그냥 건너뛰면 `warnings`에만 흔적이 남고 `cells`
    목록에서는 조용히 사라져, C_prime이 표본 부족을 표시하는 방식과 어긋난다
    (Finding 3). md의 A′ 표는 이 경우를 "—" 열로 이미 보여주고 있었다.
    """
    stage_role = schema.role_map
    all_stages = schema.ids + ["초기(마커 이전)"]
    # generalization REQ-005: [stage_schema] 미선언(빈 기본) → A_prime/reconciliation
    # 자체를 사유와 함께 생략한다 (C_prime의 `if not ms:` 최상위 생략과 같은 패턴).
    schema_declared = bool(schema.stages)

    a_cells = []
    for cell in cells:
        label = cell.label
        if label not in data:
            a_cells.append({"label": label, "arm": cell.arm, "rendered": False,
                            "skipped_reason": _CELL_NOT_MEASURED})
            continue
        tot = med([data[label][r]["total"] for r in reps if r in data[label]])
        stages_out = []
        for st in all_stages:
            cs = [data[label][r]["stage"][st][0] for r in reps
                  if r in data[label] and st in data[label][r]["stage"]]
            if not cs:
                continue
            c = med(cs)
            stages_out.append({"stage": st, "role": stage_role.get(st, ""), "cost_usd": c,
                               "share": (c / tot) if tot else None})
        a_cells.append({"label": label, "arm": cell.arm, "rendered": True,
                        "stages": stages_out, "total_usd": tot})

    recon_cells = []
    for cell in cells:
        label = cell.label
        if label not in data:
            recon_cells.append({"label": label, "rendered": False,
                                "skipped_reason": _CELL_NOT_MEASURED})
            continue
        rep0 = reps[0]
        if rep0 not in data[label] or not data[label][rep0]["recon"]:
            continue
        rows = [{"stage": st, "marker": mk, "skill_exec": sk, "artifact_evidence": ar,
                 "verdict": verdict} for st, mk, sk, ar, verdict in data[label][rep0]["recon"]]
        recon_cells.append({"label": label, "rendered": True, "rep": rep0, "rows": rows})

    b_cells = []
    for cell in cells:
        label = cell.label
        if label not in data:
            b_cells.append({"label": label, "rendered": False,
                            "skipped_reason": _CELL_NOT_MEASURED})
            continue
        arts = sorted({k for r in reps if r in data[label] for k in data[label][r]["art"]},
                      key=lambda k: -med([data[label][r]["art"][k][1] for r in reps
                                          if r in data[label] and k in data[label][r]["art"]]))
        gen_map = {k: med([data[label][r]["art"][k][1] for r in reps
                           if r in data[label] and k in data[label][r]["art"]]) / 4 for k in arts}
        reason_map = {st: med([data[label][r]["reason"].get(st, 0) for r in reps
                               if r in data[label]]) for st in all_stages}
        reason_map = {k: v for k, v in reason_map.items() if v > 100}
        grand = sum(gen_map.values()) + sum(reason_map.values()) or 1
        kinds = [{"kind": k, "content_tokens": gen_map[k], "share": gen_map[k] / grand}
                 for k in arts]
        reasoning = [{"stage": st, "role": stage_role.get(st, ""), "output_tokens": reason_map[st],
                     "share": reason_map[st] / grand} for st in all_stages if st in reason_map]
        b_cells.append({"label": label, "rendered": True, "kinds": kinds, "reasoning": reasoning})

    a_prime_view = ({"rendered": True, "cells": a_cells} if schema_declared
                    else {"rendered": False, "skipped_reason": _STAGE_SCHEMA_REASON})
    recon_view = ({"rendered": True, "cells": recon_cells} if schema_declared
                  else {"rendered": False, "skipped_reason": _STAGE_SCHEMA_REASON})

    keys = list(ms)
    if not ms:
        return {
            "A_prime": a_prime_view,
            "reconciliation": recon_view,
            "B_prime": {"rendered": True, "cells": b_cells},
            "C_prime": {"rendered": False,
                        "skipped_reason": ms_reason or _C_PRIME_NO_INPUT},
        }
    wm_min = min(v["w_m_tokens"] for v in ms.values()) or 1
    c_cells = []
    for cell in cells:
        label = cell.label
        if label not in data:
            c_cells.append({"label": label, "rendered": False,
                            "skipped_reason": _CELL_NOT_MEASURED})
            continue
        ep_meds = {}
        for key in keys:
            costs = [data[label][r]["ep"].get(key, 0) for r in reps if r in data[label]]
            costs = [c for c in costs if c > 0]
            if costs:
                ep_meds[key] = med(costs)
        if len(ep_meds) < 4:
            c_cells.append({"label": label, "rendered": False,
                            "skipped_reason": f"EP 귀속 표본 부족: {len(ep_meds)}건 "
                                              "(루프 배치 비중이 큼)"})
            continue
        c_min = min(ep_meds.values()) or 1
        rows = []
        for key in keys:
            if key not in ep_meds:
                continue
            wm, cost = ms[key]["w_m_tokens"], ep_meds[key]
            rows.append({"endpoint": key, "w_m_tokens": wm, "w_m_ratio": wm / wm_min,
                        "cost_usd": cost, "cost_ratio": cost / c_min})
        pairs = [(ms[k]["w_m_tokens"], v) for k, v in ep_meds.items()]
        beta, r, n = loglog(pairs)
        c_cells.append({"label": label, "rendered": True, "rows": rows,
                        "elasticity": {"alpha": beta, "r": r, "n": n}})

    return {
        "A_prime": a_prime_view,
        "reconciliation": recon_view,
        "B_prime": {"rendered": True, "cells": b_cells},
        "C_prime": {"rendered": True, "cells": c_cells},
    }


def build_report(runs: Path, endpoints: Path, sut: Path, profile: Profile, reps):
    """(리포트 문자열, missing 목록, stats.json용 views 딕셔너리).

    endpoints/sut가 None이면(REQ-038) EP 교차보정 없이 집계하고 C′는 사유와 함께
    생략한다 — A′/대사/B′는 그 입력이 필요 없다.
    """
    ep_keys = load_endpoints(endpoints)[0] if endpoints else []
    data, skip_lines = aggregate(runs, profile, reps, ep_keys)
    missing = [(c.label, r) for c in profile.cells for r in reps
               if c.label not in data or r not in data.get(c.label, {})]
    note = ("**v1 — 1회차(rep4) 단일 측정. 중앙값 아님 — 3회 완료 후 갱신 예정.**"
            if reps == [4] else f"v2 — rep {reps} 중앙값.")
    if missing:
        note += f" (구분자 파싱 실패/미실행: {missing})"
    ms_reason = None
    try:
        ms = method_sizes(sut, endpoints) if (sut and endpoints) else {}
    except KeyError as e:
        # 원인은 SUT가 아니라 endpoints.json — C′가 요구하는 file/handler 필드
        # 누락. SUT 탓으로 오진단하지 않는다 (품질 리뷰 I2).
        ms = {}
        ms_reason = f"endpoints.json 항목에 C′ 필수 필드가 없습니다: {e}"
    except (FileNotFoundError, NotADirectoryError) as e:
        # usability REQ-024: 불완전 SUT — 크래시 대신 C′만 사유와 함께 생략.
        ms = {}
        ms_reason = f"SUT 불완전 — 메소드 크기 스캔 실패: {type(e).__name__}: {e}"
    views = _stats_views(data, reps, profile.cells, ms, profile.stage_schema, ms_reason)
    report = render(data, reps, note, profile, ms, ms_reason)
    if skip_lines:
        # segmentation REQ-016: mode=llm에서 boundaries 대상이 아닌 run이 있었다는
        # 사실을 리포트 본문에도 남긴다 — cli_stage.py의 기존 "**생략**" 줄 스캔이
        # 이 새 절을 그대로 집어가 stderr·stats.json warnings로 반향한다(3면 노출).
        # markers/rules 모드는 skip_lines가 항상 비어 있어 이 분기를 타지 않으므로
        # 그 모드들의 골든 출력은 byte-identical로 보존된다.
        report += "\n## 생략된 run\n\n" + "\n".join(skip_lines) + "\n"
    return report, missing, views
