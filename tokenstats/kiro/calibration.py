"""kiro 하이브리드 캘리브레이션 — ACP 세션 × kirocrew 원장 조인·분류·계산 코어
(kcal REQ-003~009).

구조(작업별 크레딧·비율)는 kirocrew 원장 실측, 절대 총액은 `--calibration-total`
(kiro-cli 직접 1회 실행의 footer 실측)로 눈금을 맞춘다 — 배경·근거는
`docs/superpowers/specs/2026-08-06-kiro-calibration-design.md`.

이 모듈은 CLI 배선(cli_kiro.py, Task 3)이 소비하는 4단계 파이프라인을 제공한다:
  1. 조인 — `join_explicit`(명시 세션) 또는 `auto_match`(자동 매칭).
     입력 `records`는 **호출자가 이미 `slot == 요청값 AND provider == "acp"`로
     필터링하고 ts 오름차순 정렬을 끝낸** 리스트여야 한다(REQ-003 C-18 — 크레딧
     오염 방지 책임은 필터 계층에 있다, 이 모듈은 재필터하지 않는다).
  2. 분류 — `classify_turns`(마커 우선, `[marker_sets]` rules 폴백, 지속형 상속).
  3. 집계·계산 — `build_view`(작업별 credits·비율·캘리브레이션 추정, attribution
     유도, 30% 신뢰도 경고).
  4. 렌더(리포트 절·stats.json 블록)는 Task 3에서 이 모듈에 추가된다.
"""
import dataclasses
from datetime import datetime, timezone

from tokenstats.core.kiro import _TOOL_MAP
from tokenstats.kiro import crew_view
from tokenstats.kiro.acp_sessions import AcpSessionError, SUBAGENT_TOOL, load_session

# unclassified 신뢰도 경고 임계 — unclassified credits 비중이 이 값을 **초과**하면
# 경고(30.0%는 경고 없음, 30.1%는 경고 — kcal REQ-008).
UNCLASSIFIED_WARN_THRESHOLD = 0.30

# unclassified 행 라벨 — 표·stats.json 모두 이 리터럴을 그대로 쓴다(REQ-008).
UNCLASSIFIED_LABEL = "unclassified"

# auto_match exit 2 진단 나열 상한 — 대규모 세션 디렉터리 방어(design §2).
_DIAG_LIMIT = 20


class CalibrationError(Exception):
    """조인/분류/계산 실패 — cli 계층이 exit 2 + 사유로 변환한다."""


@dataclasses.dataclass
class JoinedTurn:
    """조인된 한 턴 — 분류 전엔 stage="unclassified"/source=""(classify_turns가
    채운다), has_subagent은 조인 시점에 이미 확정된다(원문 도구명 정확 일치,
    캐논 매핑 이전)."""
    turn: object            # AcpTurn
    record: dict            # crew_ledger tokens 레코드 (provider=="acp" 전제)
    stage: str = UNCLASSIFIED_LABEL
    source: str = ""        # "marker" | "rules" | "" (unclassified)
    has_subagent: bool = False


# ---------------------------------------------------------------------- 조인

def join_explicit(session, records: list[dict]) -> list[JoinedTurn]:
    """명시 세션 조인(`--acp-session`) — 순서 1:1. 세션 Prompt 턴 수와 레코드
    수가 다르면 조인이 성립하지 않으므로 `CalibrationError`(kcal REQ-003)."""
    turns = session.turns
    if len(records) != len(turns):
        raise CalibrationError(
            f"조인 불성립 — 세션 '{session.session_id}' Prompt 턴 수"
            f"({len(turns)}) != 원장 레코드 수({len(records)}). "
            f"records가 slot+provider=='acp'로 필터됐는지 확인하십시오.")
    return [
        JoinedTurn(turn=t, record=r,
                  has_subagent=any(tc.name == SUBAGENT_TOOL for tc in t.tool_calls))
        for t, r in zip(turns, records)
    ]


def _parse_record_ts(value) -> datetime:
    """원장 레코드 ts(로컬 오프셋 ISO, 리뷰 반영으로 naive 거부)를 UTC aware
    datetime으로 정규화한다. `Z`와 명시 오프셋은 동치로 취급한다."""
    if not isinstance(value, str) or not value:
        raise CalibrationError(f"원장 레코드 ts가 유효한 문자열이 아닙니다: {value!r}")
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        d = datetime.fromisoformat(text)
    except ValueError as e:
        raise CalibrationError(f"원장 레코드 ts 파싱 실패: {value!r} ({e})") from e
    if d.tzinfo is None:
        raise CalibrationError(
            f"원장 레코드 ts에 타임존 오프셋이 없습니다(naive 거부): {value!r}")
    return d.astimezone(timezone.utc)


def _format_meta(meta) -> str:
    return (f"{meta.session_id} (created={meta.created_at.isoformat()}, "
            f"updated={meta.updated_at.isoformat()}, "
            f"reason={meta.session_created_reason!r}, title={meta.title!r})")


def _bounded_lines(items: list, total: int) -> str:
    shown = items[:_DIAG_LIMIT]
    lines = "\n".join(shown)
    if total > len(shown):
        lines += f"\n(외 {total - len(shown)}건 더, 총 {total}건)"
    return lines


def auto_match(metas, sessions_dir, records: list[dict]):
    """`--acp-session` 미지정 시 자동 매칭(kcal REQ-004).

    후보 = "Prompt 턴 수 == len(records)" AND "[meta.created_at,
    meta.updated_at] ∩ [min(ts), max(ts)] ≠ ∅(양 끝 포함)". 메타 시간창으로
    먼저 좁힌 뒤 통과한 후보만 `load_session`을 호출한다(대규모 디렉터리에서
    불필요한 jsonl 로드를 피한다 — 사전 필터). 채택 시 그 로드 결과(스냅샷)를
    그대로 반환해 재로드를 피한다(count-then-act 레이스 제거).

    반환: `(session, meta, diagnostics: dict)` — 유일 후보일 때만. 0건/2건+는
    `CalibrationError`(진단 상한 `_DIAG_LIMIT` + 총건수).
    `session_created_reason`은 배제 필터로 쓰지 않는다(ACP 유래 부모 세션도
    "subagent"로 기록되는 실측 — 나열 노출로 사용자 구분만 돕는다).
    """
    if not records:
        raise CalibrationError("자동 매칭 실패 — 원장 레코드가 비어 있습니다.")
    ts_values = [_parse_record_ts(r.get("ts")) for r in records]
    lo, hi = min(ts_values), max(ts_values)
    n_records = len(records)

    rejected: list[str] = []     # 0건일 때 사유별 나열
    passed: list[tuple] = []     # (session, meta, n_turns) — 2건+일 때 나열

    for meta in metas:
        if not (meta.created_at <= hi and meta.updated_at >= lo):
            rejected.append(f"- {_format_meta(meta)}: 시간 창 불겹침")
            continue
        try:
            session = load_session(sessions_dir, meta.session_id)
        except AcpSessionError as e:
            rejected.append(f"- {_format_meta(meta)}: 파손 ({e})")
            continue
        n_turns = len(session.turns)
        if n_turns != n_records:
            rejected.append(
                f"- {_format_meta(meta)}: 턴 수 불일치(세션 {n_turns} != "
                f"레코드 {n_records})")
            continue
        passed.append((session, meta, n_turns))

    if len(passed) == 1:
        session, meta, n_turns = passed[0]
        return session, meta, {"n_turns": n_turns, "n_candidates_checked": len(metas)}

    if not passed:
        raise CalibrationError(
            "자동 매칭 실패 — 통과 후보 0건. 검사한 세션과 각자의 탈락 사유:\n"
            + _bounded_lines(rejected, len(rejected)))

    passed_lines = [
        f"- {_format_meta(m)}: 턴 수 {n}" for _, m, n in passed]
    raise CalibrationError(
        "자동 매칭 실패 — 통과 후보 2건 이상(모호). 통과 후보:\n"
        + _bounded_lines(passed_lines, len(passed_lines)))


# ---------------------------------------------------------------------- 분류

def classify_turns(joined: list[JoinedTurn], marker_re, marker_set,
                   stage_schema) -> list[JoinedTurn]:
    """지속형 분류(kcal REQ-005) — 분류 이벤트(마커 또는 rules 매칭)가 구간을
    열고, 다음 이벤트 전까지 후속 턴이 같은 라벨·출처를 물려받는다. 첫 이벤트
    이전은 `unclassified`.

    우선순위 1: `marker_re`를 턴의 prompt_text + tool_calls[].command(등장
    순서로 이어붙인 텍스트)에서 탐색 — 첫 매칭의 그룹 1이 단계.
    우선순위 2: `marker_set`(`domain.MarkerSet` | None) 선언 순서 rules —
    `segment/rules.py::label_turns`의 sentinel 패턴(`calls = tool_calls or
    [("", "", "")]`)을 재사용해 0-tool_calls 턴에서도 위치 술어(after_turn)가
    평가되도록 보장한다. `tool_names`는 `core/kiro.py _TOOL_MAP` 캐논명으로
    매핑 후 비교. `path_*`는 write 계열 도구의 path만 대상(REQ-001 파서 계약이
    이미 비-write 도구의 path를 빈 문자열로 채우므로 여기서 재필터하지 않는다).
    `after_turn`은 AcpTurn.index(Prompt 1기준) — 캐논 시퀀스 인덱스가 아니다
    (의도적 이탈, profile-schema에 명시).

    최종 라벨은 `stage_schema.norm()`으로 별칭을 정규화한다(기존 마커 파싱
    관례와 통일 — alias 미선언이면 항등).

    `subagent_boundary`가 선언된 rule이 있으면 ACP 세션엔 그 개념이 없으므로
    (선언된 규칙만 조용히 무시가 아니라) `CalibrationError`로 정직 실패한다.
    """
    if marker_set is not None:
        boundary_stages = [r.stage for r in marker_set.rules if r.subagent_boundary]
        if boundary_stages:
            raise CalibrationError(
                "subagent_boundary는 ACP 캘리브레이션(acp_marker_set)에서 지원하지 "
                f"않습니다 — 선언된 규칙: {boundary_stages}")

    out: list[JoinedTurn] = []
    current_stage = UNCLASSIFIED_LABEL
    current_source = ""

    for jt in joined:
        turn = jt.turn
        text = "\n".join(
            [turn.prompt_text] + [tc.command for tc in turn.tool_calls if tc.command])
        m = marker_re.search(text)
        if m:
            current_stage = stage_schema.norm(m.group(1))
            current_source = "marker"
        else:
            matched_rule = None
            if marker_set is not None:
                calls = [(tc.command, tc.path, _TOOL_MAP.get(tc.name, tc.name))
                        for tc in turn.tool_calls] or [("", "", "")]
                for rule in marker_set.rules:
                    if any(rule.matches(cmd, path, tool_name=tn, turn_idx=turn.index)
                          for cmd, path, tn in calls):
                        matched_rule = rule
                        break
            if matched_rule is not None:
                current_stage = stage_schema.norm(matched_rule.stage)
                current_source = "rules"
            # else: 이 턴은 새 이벤트가 아니다 — current_stage/source 상속(지속형)

        out.append(dataclasses.replace(jt, stage=current_stage, source=current_source))
    return out


# ---------------------------------------------------------------------- 계산

def _round4(x: float) -> float:
    return round(x, 4)


def _new_bucket() -> dict:
    return {"n_turns": 0, "credits": 0.0, "has_subagent": False}


def build_view(joined: list[JoinedTurn], calibration_total, session_id, slot,
               counters: dict) -> dict:
    """작업(구간)별 credits·비율·캘리브레이션 추정 view 데이터(kcal REQ-007/009).

    `counters = {"n_skipped_lines", "n_unknown_kind", "n_skipped_meta"}`(호출자가
    AcpSession·list_sessions에서 이미 얻은 값을 그대로 전달). 레코드의 credits는
    무가공(bool·문자열 혼입 가능 — crew_ledger 계약)이므로
    `crew_view._num`으로 방어 coerce해 합산한다.

    반환 딕셔너리(리포트 절 렌더·stats.json 블록의 상위 집합 — 최종 직렬화
    부분집합 선택은 cli 계층/Task 3 책임):
      session_id, slot, n_turns, n_skipped_lines, n_unknown_kind, n_skipped_meta,
      attribution("measured"|"heuristic" — rules 이벤트가 하나라도 집계에
      기여하면 heuristic, 마커+unclassified만이면 measured. 상속 턴은 자신을
      연 이벤트의 출처를 그대로 물려받으므로 `any(jt.source == "rules")`로
      충분하다), estimate_basis("calibrated"), calibration_total(입력값 그대로
      또는 None), estimate_omitted_reason(전체 credits==0일 때만 문자열),
      stages(등장순 리스트, unclassified 제외), unclassified(단일 버킷),
      total(합계 버킷 — estimate는 calibration_total 그대로, 잔차 재배분 없음),
      warn_unclassified_share(bool — unclassified 비중 > 30%).

    estimate 존재 진리표(design §4): calibration_total None → 모든 버킷에
    "estimate" 키 없음. calibration_total 지정 + 전체 credits > 0 → 버킷별
    `total × (버킷 credits / 전체 credits)`(4자리), total.estimate은
    calibration_total 그대로. calibration_total 지정 + 전체 credits == 0 →
    "estimate" 키 없음 + estimate_omitted_reason.
    """
    buckets: dict = {}
    unclassified = _new_bucket()

    for jt in joined:
        credits = crew_view._num(jt.record, "credits")
        bucket = unclassified if jt.stage == UNCLASSIFIED_LABEL \
            else buckets.setdefault(jt.stage, _new_bucket())
        bucket["n_turns"] += 1
        bucket["credits"] += credits
        bucket["has_subagent"] = bucket["has_subagent"] or jt.has_subagent

    total_credits = sum(b["credits"] for b in buckets.values()) + unclassified["credits"]
    has_estimate = calibration_total is not None and total_credits > 0
    estimate_omitted_reason = None
    if calibration_total is not None and total_credits <= 0:
        estimate_omitted_reason = (
            "acp 레코드 credits 합계가 0이라 캘리브레이션 추정을 생략합니다.")

    def _finalize(stage_label: str, b: dict) -> dict:
        share = (b["credits"] / total_credits) if total_credits > 0 else 0.0
        entry = {
            "stage": stage_label,
            "n_turns": b["n_turns"],
            "credits": _round4(b["credits"]),
            "share": share,
            "has_subagent": b["has_subagent"],
        }
        if has_estimate:
            entry["estimate"] = _round4(calibration_total * share)
        return entry

    stages_view = [_finalize(stage, b) for stage, b in buckets.items()]
    unclassified_view = _finalize(UNCLASSIFIED_LABEL, unclassified)

    total_view = {
        "n_turns": len(joined),
        "credits": _round4(total_credits),
        "has_subagent": any(jt.has_subagent for jt in joined),
    }
    if has_estimate:
        total_view["estimate"] = calibration_total  # 입력값 그대로 — 반올림 잔차 각주

    attribution = "heuristic" if any(jt.source == "rules" for jt in joined) else "measured"
    warn_unclassified_share = (
        total_credits > 0
        and (unclassified["credits"] / total_credits) > UNCLASSIFIED_WARN_THRESHOLD)

    return {
        "session_id": session_id,
        "slot": slot,
        "n_turns": len(joined),
        "n_skipped_lines": counters.get("n_skipped_lines", 0),
        "n_unknown_kind": counters.get("n_unknown_kind", 0),
        "n_skipped_meta": counters.get("n_skipped_meta", 0),
        "attribution": attribution,
        "estimate_basis": "calibrated",
        "calibration_total": calibration_total,
        "estimate_omitted_reason": estimate_omitted_reason,
        "stages": stages_view,
        "unclassified": unclassified_view,
        "total": total_view,
        "warn_unclassified_share": warn_unclassified_share,
    }
