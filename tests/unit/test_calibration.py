"""kiro 하이브리드 캘리브레이션 — 조인·분류·계산 코어 단위 테스트
(kcal REQ-003~009 코어; E2E 마감은 Task 3 `tests/e2e/test_kiro_stats.py`).

수용기준 문면은 `docs/superpowers/requirements/2026-08-06-kiro-calibration-
requirements.md` REQ-003~007이 정본이다. auto_match 테스트는 `cal.load_session`을
monkeypatch해 실제 파일 I/O 없이 조인 로직만 검증한다(사전 필터 검증엔 이
monkeypatch 자체가 "호출되면 안 된다" 어서션의 수단이 된다).
"""
import dataclasses
from datetime import datetime, timedelta, timezone

import pytest

from tests.fixtures.acp_sessions import build as acp_build
from tokenstats.core import domain
from tokenstats.kiro import calibration as cal
from tokenstats.kiro.acp_sessions import (
    AcpSession, AcpSessionError, AcpToolCall, AcpTurn, SessionMeta, load_session,
)

UTC = timezone.utc


# ---------------------------------------------------------------------- 픽스처 헬퍼

def _turn(idx, prompt_text="", tool_calls=()):
    return AcpTurn(index=idx, prompt_text=prompt_text, tool_calls=list(tool_calls))


def _session(session_id, turns, created_at, updated_at, **counters):
    return AcpSession(session_id=session_id, created_at=created_at, updated_at=updated_at,
                      turns=list(turns), **counters)


def _meta(session_id, created_at, updated_at, title="t", reason="subagent"):
    return SessionMeta(session_id=session_id, created_at=created_at, updated_at=updated_at,
                       title=title, session_created_reason=reason)


def _record(slot="s1", provider="acp", credits=0.0, ts="2026-08-01T10:00:00+09:00"):
    return {"slot": slot, "provider": provider, "credits": credits, "ts": ts}


_T0 = datetime(2026, 8, 1, 10, 0, tzinfo=UTC)
_T1 = datetime(2026, 8, 1, 10, 30, tzinfo=UTC)


# =============================================================== join_explicit (REQ-003)

def test_kcal_req003_join_explicit_success():
    session = _session("s1", [_turn(1, "a"), _turn(2, "b"), _turn(3, "c")], _T0, _T1)
    records = [_record(credits=c) for c in (1.0, 2.0, 3.0)]

    joined = cal.join_explicit(session, records)

    assert len(joined) == 3
    assert [jt.turn.index for jt in joined] == [1, 2, 3]
    assert [jt.record["credits"] for jt in joined] == [1.0, 2.0, 3.0]
    assert all(jt.stage == "unclassified" and jt.source == "" for jt in joined)


def test_kcal_req003_join_explicit_count_mismatch_raises():
    session = _session("s1", [_turn(1), _turn(2), _turn(3)], _T0, _T1)
    records = [_record(), _record()]  # 2건 — 턴 수(3)와 불일치

    with pytest.raises(cal.CalibrationError, match="불일치|불성립"):
        cal.join_explicit(session, records)


def test_kcal_req003_join_explicit_requires_prefiltered_provider():
    """join_explicit은 records가 이미 slot+provider=='acp'로 필터됐다고 전제한다
    (REQ-003 C-18) — acp만 남긴 리스트는 턴 수와 맞아 조인되지만, claude_code가
    섞인 미필터 리스트를 그대로 넘기면 수 불일치로 실패해 필터 누락을 드러낸다."""
    session = _session("s1", [_turn(1), _turn(2)], _T0, _T1)
    acp_only = [_record(provider="acp", credits=1.0), _record(provider="acp", credits=2.0)]
    mixed = acp_only + [_record(provider="claude_code", credits=99.0)]

    joined = cal.join_explicit(session, acp_only)
    assert len(joined) == 2
    assert {jt.record["provider"] for jt in joined} == {"acp"}

    with pytest.raises(cal.CalibrationError):
        cal.join_explicit(session, mixed)


def test_kcal_req003_join_explicit_has_subagent_exact_match():
    """has_subagent은 캐논 매핑 이전 원문 도구명 'use_subagent' 정확 일치다."""
    turns = [
        _turn(1, tool_calls=[AcpToolCall(name="use_subagent")]),
        _turn(2, tool_calls=[AcpToolCall(name="shell", command="echo hi")]),
    ]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record(), _record()])
    assert joined[0].has_subagent is True
    assert joined[1].has_subagent is False


# =============================================================== auto_match (REQ-004)

def test_kcal_req004_auto_match_unique_candidate_with_noise(monkeypatch):
    """다턴수 세션·시간 밖 세션이 섞여도 유일 후보를 정확히 채택한다."""
    records = [_record(ts="2026-08-01T19:00:00+09:00", credits=1.0),
              _record(ts="2026-08-01T19:10:00+09:00", credits=2.0)]  # UTC 10:00~10:10

    good = _session("good", [_turn(1), _turn(2)],
                    created_at=_T0 - timedelta(minutes=5), updated_at=_T0 + timedelta(minutes=20))
    wrong_count = _session("wrong-count", [_turn(1), _turn(2), _turn(3)],
                           created_at=_T0 - timedelta(minutes=5), updated_at=_T0 + timedelta(minutes=20))
    out_of_window = _session("out-of-window", [_turn(1), _turn(2)],
                             created_at=_T0 + timedelta(hours=5), updated_at=_T0 + timedelta(hours=6))
    sessions_by_id = {"good": good, "wrong-count": wrong_count, "out-of-window": out_of_window}
    monkeypatch.setattr(cal, "load_session", lambda _dir, sid: sessions_by_id[sid])
    metas = [_meta(sid, s.created_at, s.updated_at) for sid, s in sessions_by_id.items()]

    session, meta, diag = cal.auto_match(metas, "unused", records)

    assert meta.session_id == "good"
    assert session.session_id == "good"
    assert diag["n_turns"] == 2


def test_kcal_req004_auto_match_zero_candidates_lists_reasons(monkeypatch):
    records = [_record(ts="2026-08-01T19:00:00+09:00"),
              _record(ts="2026-08-01T19:10:00+09:00")]
    wrong_count = _session("wrong-count", [_turn(1)],
                           created_at=_T0, updated_at=_T0 + timedelta(minutes=20))
    out_of_window = _session("out-of-window", [_turn(1), _turn(2)],
                             created_at=_T0 + timedelta(hours=5), updated_at=_T0 + timedelta(hours=6))
    sessions_by_id = {"wrong-count": wrong_count, "out-of-window": out_of_window}
    monkeypatch.setattr(cal, "load_session", lambda _dir, sid: sessions_by_id[sid])
    metas = [_meta(sid, s.created_at, s.updated_at) for sid, s in sessions_by_id.items()]

    with pytest.raises(cal.CalibrationError) as exc:
        cal.auto_match(metas, "unused", records)
    msg = str(exc.value)
    assert "wrong-count" in msg and "턴 수 불일치" in msg
    assert "out-of-window" in msg and "시간 창 불겹침" in msg


def test_kcal_req004_auto_match_multiple_candidates_lists_passed(monkeypatch):
    records = [_record(ts="2026-08-01T19:00:00+09:00"),
              _record(ts="2026-08-01T19:10:00+09:00")]
    a = _session("cand-a", [_turn(1), _turn(2)], created_at=_T0, updated_at=_T0 + timedelta(minutes=20))
    b = _session("cand-b", [_turn(1), _turn(2)], created_at=_T0, updated_at=_T0 + timedelta(minutes=20))
    sessions_by_id = {"cand-a": a, "cand-b": b}
    monkeypatch.setattr(cal, "load_session", lambda _dir, sid: sessions_by_id[sid])
    metas = [_meta(sid, s.created_at, s.updated_at) for sid, s in sessions_by_id.items()]

    with pytest.raises(cal.CalibrationError) as exc:
        cal.auto_match(metas, "unused", records)
    msg = str(exc.value)
    assert "cand-a" in msg and "cand-b" in msg
    assert "턴 수 2" in msg


def test_kcal_req004_auto_match_prefilters_before_loading_jsonl(monkeypatch):
    """시간창이 겹치지 않는 후보는 load_session을 아예 호출하지 않는다(사전
    필터) — 손상된 jsonl을 가진 후보라도 시간 밖이면 '시간 창 불겹침' 사유로
    거절되지, load_session이 던지는 파손 사유로 새지 않는다."""
    records = [_record(ts="2026-08-01T19:00:00+09:00"),
              _record(ts="2026-08-01T19:10:00+09:00")]
    out_of_window_meta = _meta("broken-but-out-of-window",
                               created_at=_T0 + timedelta(hours=5),
                               updated_at=_T0 + timedelta(hours=6))

    def _boom(_dir, _sid):
        raise AssertionError("out-of-window 후보에 대해 load_session이 호출되면 안 된다")

    monkeypatch.setattr(cal, "load_session", _boom)

    with pytest.raises(cal.CalibrationError) as exc:
        cal.auto_match([out_of_window_meta], "unused", records)
    assert "시간 창 불겹침" in str(exc.value)


def test_kcal_req004_auto_match_individual_corruption_skipped_not_fatal(monkeypatch):
    """후보 개별 손상(jsonl 파손)은 exit 2가 아니라 스킵+진단 나열이다(명시
    세션 입력과 다른 실패 계층 — 리뷰 반영)."""
    good = _session("good", [_turn(1), _turn(2)], created_at=_T0, updated_at=_T0 + timedelta(minutes=20))
    metas = [_meta("broken", created_at=_T0, updated_at=_T0 + timedelta(minutes=20)),
             _meta("good", created_at=_T0, updated_at=_T0 + timedelta(minutes=20))]
    records = [_record(ts="2026-08-01T19:00:00+09:00"),
              _record(ts="2026-08-01T19:10:00+09:00")]

    def _load(_dir, sid):
        if sid == "broken":
            raise AcpSessionError("세션 파일 없음")
        return good

    monkeypatch.setattr(cal, "load_session", _load)
    session, meta, diag = cal.auto_match(metas, "unused", records)
    assert session.session_id == "good"


def test_kcal_req004_auto_match_all_candidates_broken_zero_candidates(monkeypatch):
    """전 후보가 AcpSessionError로 파손된 경우도 0건 경로다 — exit 2 사유에
    '파손' 리터럴 + 각 세션 id가 나열된다(Task 2 품질 리뷰 반영: 커버리지 갭 —
    기존 zero_candidates 테스트는 턴 수 불일치/시간 불겹침만 섞였고, '전부
    파손'만인 경로는 미검증이었다). mock 예외 메시지에는 sid를 넣지 않는다 —
    넣으면 "broken-a"/"broken-b" 어서션이 예외 메시지 자체로도 충족돼(자기충족)
    나열이 프로덕션 `_format_meta`에서 실제로 나오는지를 검증하지 못한다(리뷰
    fix wave 반영: 실증됨 — _format_meta를 무력화해도 이 mock으로는 통과했다)."""
    metas = [_meta("broken-a", created_at=_T0, updated_at=_T0 + timedelta(minutes=20)),
             _meta("broken-b", created_at=_T0, updated_at=_T0 + timedelta(minutes=20))]
    records = [_record(ts="2026-08-01T19:00:00+09:00"),
              _record(ts="2026-08-01T19:10:00+09:00")]

    def _load(_dir, _sid):
        raise AcpSessionError("세션 파일 없음")

    monkeypatch.setattr(cal, "load_session", _load)

    with pytest.raises(cal.CalibrationError) as exc:
        cal.auto_match(metas, "unused", records)
    msg = str(exc.value)
    assert msg.count("파손") == 2
    assert "broken-a" in msg and "broken-b" in msg


def test_kcal_req004_auto_match_diagnostic_cap_at_20_plus_total(monkeypatch):
    n = 25
    records = [_record(ts="2026-08-01T19:00:00+09:00"), _record(ts="2026-08-01T19:10:00+09:00")]
    sessions_by_id = {}
    metas = []
    for i in range(n):
        sid = f"s{i}"
        s = _session(sid, [_turn(1)], created_at=_T0, updated_at=_T0 + timedelta(minutes=20))
        sessions_by_id[sid] = s
        metas.append(_meta(sid, s.created_at, s.updated_at))
    monkeypatch.setattr(cal, "load_session", lambda _dir, sid: sessions_by_id[sid])

    with pytest.raises(cal.CalibrationError) as exc:
        cal.auto_match(metas, "unused", records)
    msg = str(exc.value)
    assert msg.count("턴 수 불일치") == 20
    assert f"총 {n}건" in msg


# --------------------------------------------------- 시간 경계 단위 테스트 (REQ-004)

def test_kcal_req004_time_boundary_z_and_offset_are_equivalent_instants(monkeypatch):
    """'Z'와 명시 오프셋이 같은 순간을 가리키면 동치로 겹침 판정된다."""
    records = [_record(ts="2026-08-01T01:00:00Z"),         # == 01:00 UTC
              _record(ts="2026-08-01T10:00:00+09:00")]     # == 01:00 UTC (동일 순간)
    session = _session("s1", [_turn(1), _turn(2)],
                       created_at=datetime(2026, 8, 1, 0, 59, tzinfo=UTC),
                       updated_at=datetime(2026, 8, 1, 1, 1, tzinfo=UTC))
    meta = _meta("s1", session.created_at, session.updated_at)
    monkeypatch.setattr(cal, "load_session", lambda _d, _s: session)

    _, result_meta, _ = cal.auto_match([meta], "unused", records)
    assert result_meta.session_id == "s1"


def test_kcal_req004_time_boundary_inclusive_endpoints(monkeypatch):
    """세션 구간의 끝점이 레코드 구간의 시작점과 정확히 일치해도(양 끝 포함)
    겹침으로 판정된다."""
    records = [_record(ts="2026-08-01T10:00:00+00:00"),
              _record(ts="2026-08-01T10:10:00+00:00")]
    session = _session("s1", [_turn(1), _turn(2)],
                       created_at=datetime(2026, 8, 1, 9, 0, tzinfo=UTC),
                       updated_at=datetime(2026, 8, 1, 10, 0, tzinfo=UTC))  # == records의 min(ts)
    meta = _meta("s1", session.created_at, session.updated_at)
    monkeypatch.setattr(cal, "load_session", lambda _d, _s: session)

    _, result_meta, _ = cal.auto_match([meta], "unused", records)
    assert result_meta.session_id == "s1"


def test_kcal_req004_time_boundary_1us_outside_is_excluded(monkeypatch):
    """끝점에서 1마이크로초만 벗어나도 겹치지 않는다(정밀도 방어)."""
    records = [_record(ts="2026-08-01T10:00:00+00:00"),
              _record(ts="2026-08-01T10:10:00+00:00")]
    session = _session("s1", [_turn(1), _turn(2)],
                       created_at=datetime(2026, 8, 1, 9, 0, tzinfo=UTC),
                       updated_at=datetime(2026, 8, 1, 9, 59, 59, 999999, tzinfo=UTC))  # min(ts) - 1us
    meta = _meta("s1", session.created_at, session.updated_at)
    monkeypatch.setattr(cal, "load_session", lambda _d, _s: session)

    with pytest.raises(cal.CalibrationError) as exc:
        cal.auto_match([meta], "unused", records)
    assert "시간 창 불겹침" in str(exc.value)


def test_kcal_req004_time_naive_ts_rejected(monkeypatch):
    """원장 레코드 ts에 타임존 오프셋이 없으면(naive) 정직하게 실패한다."""
    records = [_record(ts="2026-08-01T10:00:00"), _record(ts="2026-08-01T10:10:00")]
    meta = _meta("s1", _T0, _T1)
    monkeypatch.setattr(cal, "load_session", lambda _d, _s: (_ for _ in ()).throw(
        AssertionError("naive ts는 시간 파싱 단계에서 먼저 실패해야 한다")))

    with pytest.raises(cal.CalibrationError, match="naive|타임존"):
        cal.auto_match([meta], "unused", records)


# =============================================================== classify_turns (REQ-005)

def test_kcal_req005_marker_persists_across_turns():
    """마커가 첫 턴에만 있어도 후속 턴이 라벨·출처를 상속한다(지속형)."""
    turns = [
        _turn(1, "STAGE_BEGIN plan GLOBAL 시작"),
        _turn(2, "계속 진행"),
        _turn(3, "마무리"),
    ]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record() for _ in turns])

    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, None, domain.DEFAULT_STAGE_SCHEMA)

    assert [jt.stage for jt in out] == ["plan", "plan", "plan"]
    assert [jt.source for jt in out] == ["marker", "marker", "marker"]


def test_kcal_req005_no_marker_stays_unclassified_before_first_event():
    turns = [_turn(1, "이벤트 없음"), _turn(2, "STAGE_BEGIN build GLOBAL")]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record() for _ in turns])

    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, None, domain.DEFAULT_STAGE_SCHEMA)

    assert out[0].stage == "unclassified" and out[0].source == ""
    assert out[1].stage == "build" and out[1].source == "marker"


def test_kcal_req005_rules_fallback_cmd_contains():
    """마커 없는 턴 + rules 셋(cmd_contains) — rules로 분류, 미매칭은 unclassified."""
    rule = domain.MarkerRule(stage="build", cmd_contains=("npm run build",))
    marker_set = domain.MarkerSet(rules=(rule,), order=("build",))

    turns = [
        _turn(1, "아무 지시", tool_calls=[AcpToolCall(name="shell", command="ls -la")]),
        _turn(2, "빌드", tool_calls=[AcpToolCall(name="shell", command="npm run build")]),
        _turn(3, "계속"),
    ]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record() for _ in turns])

    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, marker_set,
                             domain.DEFAULT_STAGE_SCHEMA)

    assert out[0].stage == "unclassified" and out[0].source == ""
    assert out[1].stage == "build" and out[1].source == "rules"
    assert out[2].stage == "build" and out[2].source == "rules"  # 지속형 상속


def test_kcal_req005_rules_tool_names_canon_mapping():
    """tool_names는 캐논 도구명(core/kiro.py _TOOL_MAP)으로 매핑 후 비교된다 —
    ACP 원문 이름(fs_write)이 아니라 Write로 선언해도 매칭된다."""
    write_rule = domain.MarkerRule(stage="write-stage", tool_names=("Write",))
    marker_set = domain.MarkerSet(rules=(write_rule,), order=("write-stage",))

    turns = [_turn(1, tool_calls=[AcpToolCall(name="fs_write", path="/a.md")])]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record()])

    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, marker_set,
                             domain.DEFAULT_STAGE_SCHEMA)
    assert out[0].stage == "write-stage" and out[0].source == "rules"


def test_kcal_req005_path_suffix_is_write_tool_only_negative_control(tmp_path):
    """path_suffix 규칙과 비-write 도구의 .md path 인자만 있는 턴은 비매칭이다
    (write 한정 음성 통제) — REQ-001 파서 계약상 비-write 도구의 path는 이미
    빈 문자열로 채워지므로, 실제 파서(load_session)를 거쳐 검증한다."""
    md_rule = domain.MarkerRule(stage="docs", path_suffix=(".md",))
    marker_set = domain.MarkerSet(rules=(md_rule,), order=("docs",))

    acp_build.write_session(
        tmp_path, "s1",
        [acp_build.turn("읽기만", [{"name": "fs_read", "path": "/r/readme.md"}])],
        created_at=_T0, updated_at=_T1)
    session = load_session(tmp_path, "s1")
    assert session.turns[0].tool_calls[0].path == ""  # REQ-001 계약: 비-write는 빈 문자열

    joined = cal.join_explicit(session, [_record()])
    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, marker_set,
                             domain.DEFAULT_STAGE_SCHEMA)
    assert out[0].stage == "unclassified" and out[0].source == ""


def test_kcal_req005_sentinel_ensures_after_turn_evaluated_on_zero_tool_calls():
    """0-tool_calls 턴에서도 after_turn 위치 술어가 평가된다(sentinel 패턴)."""
    rule = domain.MarkerRule(stage="post", after_turn=1)  # turn_idx == 2에서 매칭
    marker_set = domain.MarkerSet(rules=(rule,), order=("post",))

    turns = [_turn(1, "첫 턴"), _turn(2, "둘째 턴 — 도구 호출 없음")]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record() for _ in turns])

    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, marker_set,
                             domain.DEFAULT_STAGE_SCHEMA)
    assert out[0].stage == "unclassified"
    assert out[1].stage == "post" and out[1].source == "rules"


def test_kcal_req005_subagent_boundary_declared_raises():
    rule = domain.MarkerRule(stage="x", subagent_boundary=True)
    marker_set = domain.MarkerSet(rules=(rule,), order=("x",))
    session = _session("s1", [_turn(1)], _T0, _T1)
    joined = cal.join_explicit(session, [_record()])

    with pytest.raises(cal.CalibrationError, match="subagent_boundary"):
        cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, marker_set,
                           domain.DEFAULT_STAGE_SCHEMA)


def test_kcal_req005_stage_schema_norm_applied_to_marker_label():
    """마커로 캡처된 라벨도 stage_schema alias로 정규화된다(기존 마커 파싱
    관례와 통일)."""
    schema = domain.stage_schema_from_toml({
        "alias": {"design2": "designing"},
        "stages": [{"id": "designing"}],
    })
    session = _session("s1", [_turn(1, "STAGE_BEGIN design2 GLOBAL")], _T0, _T1)
    joined = cal.join_explicit(session, [_record()])

    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, None, schema)
    assert out[0].stage == "designing"


# =============================================================== build_view (REQ-007/008/009)

def _classified_two_stage_fixture(rules_contributed=False):
    """작업1(2턴, credits 2.0+3.0=5.0)+unclassified(1턴, credits 1.0) 픽스처."""
    turns = [_turn(1), _turn(2, "STAGE_BEGIN work GLOBAL"), _turn(3)]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record(credits=1.0), _record(credits=2.0),
                                         _record(credits=3.0)])
    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, None, domain.DEFAULT_STAGE_SCHEMA)
    if rules_contributed:
        out[1] = dataclasses.replace(out[1], source="rules")
        out[2] = dataclasses.replace(out[2], source="rules")
    return out


def test_kcal_req007_estimate_truth_table_row1_total_none():
    joined = _classified_two_stage_fixture()
    view = cal.build_view(joined, None, "s1", "slot1", {})
    assert view["calibration_total"] is None
    assert "estimate" not in view["total"]
    assert all("estimate" not in s for s in view["stages"])
    assert "estimate" not in view["unclassified"]
    assert view["estimate_omitted_reason"] is None


def test_kcal_req007_estimate_truth_table_row2_credits_positive():
    joined = _classified_two_stage_fixture()
    view = cal.build_view(joined, 90.0, "s1", "slot1", {})
    # 총 credits = 1(unclassified) + 2+3(work) = 6.0
    work = next(s for s in view["stages"] if s["stage"] == "work")
    assert work["credits"] == 5.0
    assert work["estimate"] == pytest.approx(90.0 * (5.0 / 6.0), abs=1e-9)
    assert view["unclassified"]["estimate"] == pytest.approx(90.0 * (1.0 / 6.0), abs=1e-9)
    assert view["total"]["estimate"] == 90.0  # 입력값 그대로


def test_kcal_req007_estimate_truth_table_row3_credits_zero():
    turns = [_turn(1), _turn(2)]
    session = _session("s1", turns, _T0, _T1)
    joined = cal.join_explicit(session, [_record(credits=0.0), _record(credits=0.0)])
    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, None, domain.DEFAULT_STAGE_SCHEMA)

    view = cal.build_view(out, 100.0, "s1", "slot1", {})
    assert "estimate" not in view["total"]
    assert "estimate" not in view["unclassified"]
    assert view["estimate_omitted_reason"]
    assert view["calibration_total"] == 100.0  # 입력값 자체는 여전히 노출


def test_kcal_req009_attribution_measured_when_marker_and_unclassified_only():
    joined = _classified_two_stage_fixture(rules_contributed=False)
    view = cal.build_view(joined, None, "s1", "slot1", {})
    assert view["attribution"] == "measured"


def test_kcal_req009_attribution_heuristic_when_rules_contributes():
    joined = _classified_two_stage_fixture(rules_contributed=True)
    view = cal.build_view(joined, None, "s1", "slot1", {})
    assert view["attribution"] == "heuristic"


def test_kcal_req008_unclassified_warn_30_percent_boundary():
    turns = [_turn(1), _turn(2, "STAGE_BEGIN work GLOBAL")]
    session = _session("s1", turns, _T0, _T1)

    joined_30 = cal.join_explicit(session, [_record(credits=30.0), _record(credits=70.0)])
    out_30 = cal.classify_turns(joined_30, domain.DEFAULT_MARKER_RE, None,
                                domain.DEFAULT_STAGE_SCHEMA)
    view_30 = cal.build_view(out_30, None, "s1", "slot1", {})
    assert view_30["warn_unclassified_share"] is False  # 30.0% — 경고 없음

    joined_301 = cal.join_explicit(session, [_record(credits=30.1), _record(credits=69.9)])
    out_301 = cal.classify_turns(joined_301, domain.DEFAULT_MARKER_RE, None,
                                 domain.DEFAULT_STAGE_SCHEMA)
    view_301 = cal.build_view(out_301, None, "s1", "slot1", {})
    assert view_301["warn_unclassified_share"] is True  # 30.1% — 경고


def test_kcal_req007_credits_coerce_bool_and_string():
    """레코드 credits가 bool·문자열로 혼입돼도 crew_view._num 방어 coerce로
    합산된다(bool은 0, 숫자 문자열은 변환)."""
    turns = [_turn(1), _turn(2)]
    session = _session("s1", turns, _T0, _T1)
    records = [{"slot": "s1", "provider": "acp", "credits": True, "ts": "x"},
              {"slot": "s1", "provider": "acp", "credits": "2.5", "ts": "y"}]
    joined = cal.join_explicit(session, records)
    out = cal.classify_turns(joined, domain.DEFAULT_MARKER_RE, None, domain.DEFAULT_STAGE_SCHEMA)
    view = cal.build_view(out, None, "s1", "slot1", {})
    assert view["total"]["credits"] == 2.5  # bool True -> 0, "2.5" -> 2.5


def test_kcal_req009_stats_json_block_shape_smoke():
    """REQ-009 stats.json 블록 필드 전부가 view에 존재한다(코어 스모크 —
    최종 직렬화·미활성 시 키 부재는 Task 3 E2E 담당)."""
    joined = _classified_two_stage_fixture()
    view = cal.build_view(joined, None, "s1", "slot1",
                          {"n_skipped_lines": 1, "n_unknown_kind": 2, "n_skipped_meta": 3})
    for key in ("attribution", "estimate_basis", "session_id", "slot", "n_turns",
               "n_skipped_lines", "n_unknown_kind", "n_skipped_meta",
               "calibration_total", "stages", "unclassified", "total"):
        assert key in view
    assert view["estimate_basis"] == "calibrated"
    assert view["n_skipped_lines"] == 1
    assert view["n_unknown_kind"] == 2
    assert view["n_skipped_meta"] == 3
