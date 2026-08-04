from tokenstats.kiro import stats_json, report


def test_stats_json_envelope_and_plan_has_no_cost_usd():
    """REQ-013: 봉투 필드 + plan 뷰에 cost_usd 키 부재."""
    s = stats_json.build(dataset={"db": "d", "ledger": "l"},
                         billing={"mode": "plan_credit"},
                         ledger_v={"rendered": True, "by_arm": {}},
                         marker_v={"rendered": True, "stages": {}, "artifact_types": {}},
                         warnings=[], limits=[{"code": "x", "message": "y"}])
    assert s["schema_version"] == 1 and s["tool"] == "kiro-stats"
    assert "db" in s["dataset"] and s["billing"]["mode"] == "plan_credit"
    assert "ledger" in s["views"] and "marker" in s["views"]
    import json
    assert "cost_usd" not in json.dumps(s)          # plan 봉투에 cost_usd 부재


def test_report_md_has_no_free_prose():
    """REQ-014: 표·limits만, 자유 서술 문단 없음."""
    s = stats_json.build(dataset={"db": "d", "ledger": "l"},
                         billing={"mode": "plan_credit"},
                         ledger_v={"rendered": True, "by_arm": {}},
                         marker_v={"rendered": True, "stages": {}, "artifact_types": {}},
                         warnings=[], limits=[{"code": "plan_credit_no_per_stage",
                                               "message": "단계별 크레딧 분할 불가"}])
    md = report.build(s)
    # 표(|)·헤더(#)·리스트(-)·코드펜스가 아닌 연속 2문장 산문 라인이 없어야
    prose = [ln for ln in md.splitlines()
             if ln.strip() and not ln.lstrip().startswith(("|", "#", "-", "`", ">"))
             and ln.count(".") >= 2]
    assert prose == [], f"자유 서술 발견: {prose}"


def test_collect_limits_plan_and_unknown():
    lp = report.collect_limits({"mode": "plan_credit"})
    assert any(x["code"] for x in lp)
    lu = report.collect_limits({"mode": "unknown"})
    assert any("unknown" in x["code"] or "판정" in x["message"] for x in lu)


def test_req001_out_of_schema_stage_order():
    """generalization REQ-012: profile.stage_schema 선언 순서 우선, 체계 밖 단계는
    뒤에(등장순). "step3"이 "weird_stage"보다 나중에 딕셔너리에 들어가도(등장순으로는
    weird_stage가 앞) 스키마 선언 순서(step3 먼저)가 이긴다는 것을 증명한다."""
    from tokenstats.core.domain import StageDef, StageSchema
    from tokenstats.core.profile import Profile
    from tokenstats.kiro.report import _stage_table
    schema = StageSchema(stages=(StageDef(id="step3", unit="step3"),
                                 StageDef(id="other", unit="other")))
    profile = Profile(name="t", cells=[], default_reps=[], n=1,
                      run_id_template="{arm}", stage_schema=schema)
    lines = _stage_table({"weird_stage": {}, "step3": {}}, "plan_credit", profile=profile)
    assert lines.index("| step3 |") < lines.index("| weird_stage |")


def test_stage_table_no_profile_falls_back_to_appearance_order():
    """generalization REQ-006: profile 생략(빈 기본 스키마) → 등장순으로 렌더."""
    from tokenstats.kiro.report import _stage_table
    lines = _stage_table({"build": {}, "plan": {}}, "plan_credit")
    assert lines.index("| build |") < lines.index("| plan |")


def test_seg_req016_report_renders_llm_label_when_segmentation_llm():
    """segmentation REQ-016 잔여(kiro 측 `llm` 라벨 병기) — stats_json.build에
    segmentation={"mode": "llm", "attribution": "llm"}을 명시로 넘기면(cli_kiro.py가
    profile.segmentation.mode == "llm"일 때 하는 것과 동일 계산) 봉투에 그대로
    실리고, report.build의 머리말 줄이 그 값을 렌더한다."""
    s = stats_json.build(dataset={"db": "d", "ledger": "l"},
                         billing={"mode": "plan_credit"},
                         ledger_v={"rendered": True, "by_arm": {}},
                         marker_v={"rendered": True, "stages": {}, "artifact_types": {}},
                         warnings=[], limits=[],
                         segmentation={"mode": "llm", "attribution": "llm"})
    assert s["segmentation"] == {"mode": "llm", "attribution": "llm"}
    md = report.build(s)
    assert "세그먼테이션: mode=llm (라벨: llm)" in md


def test_seg_req028_stats_json_segmentation_defaults_when_omitted():
    """segmentation REQ-028 — segmentation 인자를 아예 안 주면(기존 호출부처럼)
    stats.json에 기본값이 항상 채워진다."""
    s = stats_json.build(dataset={"db": "d", "ledger": "l"},
                         billing={"mode": "plan_credit"},
                         ledger_v={"rendered": True, "by_arm": {}},
                         marker_v={"rendered": True, "stages": {}, "artifact_types": {}},
                         warnings=[], limits=[])
    assert s["segmentation"] == {"mode": "markers", "attribution": "measured"}
    assert "세그먼테이션: mode=markers (라벨: measured)" in report.build(s)


def test_stage_table_schema_mismatch_uses_honest_reason_not_no_markers():
    """generalization REQ-026: stages가 비었을 때 schema_mismatch=True면 "마커
    3개 이상 ... 없습니다"라는 거짓 사유 대신 스키마-데이터 불일치 사유를 낸다."""
    from tokenstats.kiro.report import _stage_table
    mismatch = _stage_table({}, "plan_credit", schema_mismatch=True)
    text = "\n".join(mismatch)
    assert "마커 3개 이상인 파이프라인 대화가 없습니다" not in text
    assert "[stage_schema]" in text and "맞지 않습니다" in text

    genuine = _stage_table({}, "plan_credit", schema_mismatch=False)
    assert "마커 3개 이상인 파이프라인 대화가 없습니다" in "\n".join(genuine)
