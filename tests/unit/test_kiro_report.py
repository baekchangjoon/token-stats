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
