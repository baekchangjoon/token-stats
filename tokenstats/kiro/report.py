"""kiro-stats 리포트 md — 표·수치·limits[]만. 인과 해석 산문 없음."""
from tokenstats.core import domain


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


def build(stats: dict, profile=None) -> str:
    """stats.json을 마크다운 리포트로 렌더링한다.

    표·수치·한계만 포함하며, 해석적 산문은 없다.

    Args:
        stats: stats_json.build()의 결과 딕셔너리
        profile: 단계 표 정렬에 쓸 프로파일(생략 시 도메인 기본값 — 등장순).
            generalization REQ-012.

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
          f"- 파이프라인 run: {mv.get('n_runs', 0)}"]
    L += _stage_table(mv.get("stages", {}), stats["billing"].get("mode"), profile=profile,
                      schema_mismatch=mv.get("schema_mismatch", False))
    L += ["", "| 산출물유형 | 건수 | chars |", "|---|---|---|"]
    for kind, d in mv.get("artifact_types", {}).items():
        L.append(f"| {kind} | {d['count']} | {d['chars']} |")
    L += ["", "## 한계 (limits)", "", "| code | message |", "|---|---|"]
    for lim in stats.get("limits", []):
        L.append(f"| {lim['code']} | {lim['message']} |")
    if stats.get("warnings"):
        L += ["", "## warnings", ""] + [f"- {w}" for w in stats["warnings"]]
    return "\n".join(L) + "\n"
