"""kiro-stats 리포트 md — 표·수치·limits[]만. 인과 해석 산문 없음."""
from tokenstats.core import domain
from tokenstats.kiro import calibration, crew_view


def collect_limits(billing) -> list[dict]:
    """과금모드에 따른 한계(제약) 목록을 반환한다.

    각 한계는 {code, message} 형태로, 사용자가 해석할 수 있는 제약을 나열한다.

    Args:
        billing: 과금모드 정보 (mode 키 포함)

    Returns:
        list[dict]: 한계 목록 [{code, message}, ...]
    """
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


def _stage_table(stages: dict, mode, profile=None, schema_mismatch=False) -> list[str]:
    """단계 구조 표 — usability REQ-001~004.

    행 순서는 profile.stage_schema 선언 순서(profile 생략 시 도메인 기본값 — 빈
    스키마) 우선, 체계 밖 단계(또는 스키마 미선언)는 등장순(generalization
    REQ-006/012). 수치 열은 bedrock_token 모드에서만 만든다 — 다른 모드는 열
    헤더 자체가 생성되지 않아 정직 게이트(REQ-003)가 문자열 수준에서 성립한다.

    schema_mismatch=True(generalization REQ-026)면 stages가 비어도 "마커가
    없다"는 거짓 사유 대신, 선언된 [stage_schema]와 데이터 마커가 안 맞아서
    걸러졌다는 사실을 그대로 알린다 — 마커 자체는 존재한다.
    """
    if not stages:
        if schema_mismatch:
            return ["", "- 단계 표 생략 — 선언된 [stage_schema]와 데이터의 마커가 "
                        "맞지 않습니다(마커 자체는 존재 — schema_stage_mismatch)"]
        return ["", "- 단계 표 생략 — 마커 3개 이상인 파이프라인 대화가 없습니다"]
    schema_ids = (profile.stage_schema if profile is not None
                 else domain.DEFAULT_STAGE_SCHEMA).ids
    ordered = [s for s in schema_ids if s in stages] + \
              [s for s in stages if s not in schema_ids]
    if mode == "bedrock_token":
        lines = ["", "| 단계 | cost_usd | out_tokens |", "|---|---|---|"]
        lines += [f"| {s} | {stages[s].get('cost_usd')} | {stages[s].get('out_tokens')} |"
                  for s in ordered]
        return lines
    return ["", "| 단계 |", "|---|"] + [f"| {s} |" for s in ordered]


def _approx_rows(stages: dict, unattributed, total, profile=None) -> list[str]:
    """approx 표 행 — 정렬은 _stage_table과 동일(선언 순 우선·등장순 폴백),
    unattributed·total 행은 항상 마지막(segmentation REQ-008)."""
    schema_ids = (profile.stage_schema if profile is not None
                 else domain.DEFAULT_STAGE_SCHEMA).ids
    ordered = [s for s in schema_ids if s in stages] + \
              [s for s in stages if s not in schema_ids]

    def _row(label, r):
        return (f"| {label} | {r['approx_context_tokens_delta']} | "
                f"{r['response_size_sum']} | {r['n_turns']} | {r['n_context_shrink']} |")

    lines = [_row(s, stages[s]) for s in ordered]
    if unattributed:
        lines.append(_row("unattributed", unattributed))
    lines.append(_row("total", total))
    return lines


def _approx_section(approx, profile=None) -> list[str]:
    """근사 토큰(plan 모드) 절 — segmentation REQ-003~009.

    approx가 None이면(bedrock-only, REQ-006) 절 자체를 만들지 않는다. rendered
    False면 사유 한 줄만(REQ-008 3면 노출 중 리포트 면). 달러 기호는 절대 쓰지
    않는다(정직 게이트 — plan 리포트 전체 무-$ 불변식과 합치).
    """
    if approx is None:
        return []
    L = ["", "## 근사 토큰(plan 모드 — approx)", ""]
    if not approx.get("rendered"):
        L.append(f"- 근사 토큰 절 생략 — {approx.get('reason', '')}")
        return L
    ws = approx["assumptions"]["window_sources"]
    L += ["- 근사(측정 아님) — context_usage_percentage·response_size 기반 계산치입니다",
          f"- 창 소스: model_info {ws.get('model_info', 0)}건, "
          f"fallback_constant {ws.get('fallback_constant', 0)}건",
          "- 달러 환산 불가 — 크레딧은 stderr footer만 확인하십시오",
          "", "| 단계 | Δctx(근사) | response_size 합 | 턴 | shrink |",
          "|---|---|---|---|---|"]
    L += _approx_rows(approx.get("stages", {}), approx.get("unattributed"),
                      approx["total"], profile=profile)
    return L


def build(stats: dict, profile=None, kiro_calibration=None) -> str:
    """stats.json을 마크다운 리포트로 렌더링한다.

    표·수치·한계만 포함하며, 해석적 산문은 없다.

    Args:
        stats: stats_json.build()의 결과 딕셔너리
        profile: 단계 표 정렬에 쓸 프로파일(생략 시 도메인 기본값 — 등장순).
            generalization REQ-012.
        kiro_calibration: `calibration.build_view()`의 전체 반환값(kcal
            REQ-008) — `stats["kiro_calibration"]`(REQ-009 트리밍 블록)과는
            별개로, 렌더 전용 필드(has_subagent/warn_unclassified_share/
            estimate_omitted_reason)까지 그대로 쓴다. None이면 절 자체를
            렌더하지 않는다(하위호환 byte 동일, kcal REQ-011).

    Returns:
        str: 마크다운 문자열
    """
    seg = stats.get("segmentation") or {"mode": "markers", "attribution": "measured"}
    L = [f"# Kiro 분석 리포트 (tool={stats['tool']})", "",
         f"- 과금모드: {stats['billing'].get('mode')}",
         f"- 세그먼테이션: mode={seg.get('mode')} (라벨: {seg.get('attribution')})", ""]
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
          f"- 파이프라인 run: {mv.get('n_runs', 0)}"]
    L += _stage_table(mv.get("stages", {}), stats["billing"].get("mode"), profile=profile,
                      schema_mismatch=mv.get("schema_mismatch", False))
    L += ["", "| 산출물유형 | 건수 | chars |", "|---|---|---|"]
    for kind, d in mv.get("artifact_types", {}).items():
        L.append(f"| {kind} | {d['count']} | {d['chars']} |")
    skipped = mv.get("skipped") or []
    if skipped:
        # segmentation REQ-016: mode=llm에서 boundaries 대상이 아니었던 대화 —
        # cli_kiro.py의 stderr 1줄 + stats.json(mv 그대로 반영)과 함께 3면 노출.
        L += [""] + [f"- **생략** — {s['conversation_id']}: {s['reason']}" for s in skipped]
    L += _approx_section(stats.get("approx"), profile=profile)
    if stats.get("kirocrew") is not None:
        # kirocrew REQ-009: 절 위치 — 근사 토큰 절 뒤·한계 절 앞.
        L += crew_view.render(stats["kirocrew"])
    if kiro_calibration is not None:
        # kcal REQ-008: 절 위치 — kirocrew 절 뒤·한계 절 앞.
        stage_schema = (profile.stage_schema if profile is not None
                        else domain.DEFAULT_STAGE_SCHEMA)
        L += calibration.render(kiro_calibration, stage_schema=stage_schema)
    L += ["", "## 한계 (limits)", "", "| code | message |", "|---|---|"]
    for lim in stats.get("limits", []):
        L.append(f"| {lim['code']} | {lim['message']} |")
    if stats.get("warnings"):
        L += ["", "## warnings", ""] + [f"- {w}" for w in stats["warnings"]]
    return "\n".join(L) + "\n"
