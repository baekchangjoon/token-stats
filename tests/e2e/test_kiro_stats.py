"""kiro-stats CLI E2E(블랙박스) — 설치된 콘솔 스크립트/모듈을 서브프로세스로 구동.

REQ-011(임의 경로 동작), REQ-012(--endpoints 부재 표기), REQ-015(정직한 실패),
REQ-016(unknown 모드 비용 생략), REQ-017(설치된 콘솔 스크립트)을 검증한다.
음성 통제(test_e2e_plan_no_usd_no_token_cols)가 정직성 게이트의 최종 관문이다.
"""
import json
import subprocess
import textwrap
from pathlib import Path

from tests.fixtures.kiro import build

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")


def _run(args, cwd):
    return subprocess.run([PY, "-m", "tokenstats.cli_kiro", *args],
                          cwd=cwd, capture_output=True, text=True)


def test_e2e_plan_no_usd_no_token_cols(tmp_path):
    """REQ-006 음성통제: plan 리포트·JSON에 cost_usd/토큰 열 부재."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"],
                                              credits=0.4)])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    body = out.read_text() + js.read_text()
    assert "cost_usd" not in body and "$" not in out.read_text()
    assert '"input_tokens": 0' not in js.read_text()


def test_e2e_cli_runs_arbitrary_paths(tmp_path):
    """REQ-011: 저장소 밖 임의 경로."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0 and out.exists()


def test_e2e_missing_ledger_exit2(tmp_path):
    """REQ-015: 입력 부재 → exit 2 + 진단."""
    p = _run(["--db", str(tmp_path/"none.sqlite3"), "--ledger", str(tmp_path/"none.jsonl"),
              "--out", str(tmp_path/"r.md")], cwd=tmp_path)
    assert p.returncode == 2 and ("none" in p.stderr)


def test_e2e_unknown_mode_skips_cost_exit0(tmp_path):
    """REQ-016: unknown 모드 → 비용 생략 + limits 사유, exit 0."""
    conv = build.unknown_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/x/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0
    limits = json.loads(js.read_text())["limits"]
    assert any("unknown" in x["code"] for x in limits)


def test_e2e_no_endpoints_noted(tmp_path):
    """REQ-012: --endpoints 부재 시 limits에 ep_cross_correction_disabled."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
         cwd=tmp_path)
    codes = [x["code"] for x in json.loads(js.read_text())["limits"]]
    assert "ep_cross_correction_disabled" in codes


def test_e2e_console_script_help(tmp_path):
    """REQ-017: 설치된 콘솔 스크립트가 저장소 밖에서 동작."""
    binp = REPO / ".venv" / "bin" / "kiro-stats"
    p = subprocess.run([str(binp), "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 0 and "usage" in p.stdout.lower()


def test_e2e_corrupt_db_exit2(tmp_path):
    """REQ-015(손상 입력): 비-SQLite 파일을 --db로 주면 raw 트레이스백 없이 exit 2."""
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    db.write_text("이것은 SQLite 파일이 아니다")
    build.build_ledger(led, [build.ledger_row(conversation_id="whatever")])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(db) in p.stderr


def test_e2e_corrupt_endpoints_exit2(tmp_path):
    """REQ-015(손상 입력): 손상 JSON을 --endpoints로 주면 raw 트레이스백 없이 exit 2."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    ep = tmp_path/"endpoints.json"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    ep.write_text("{이것은 유효한 JSON이 아니다")
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--endpoints", str(ep)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(ep) in p.stderr


def test_e2e_missing_endpoints_exit2(tmp_path):
    """REQ-015(--endpoints 부재): 지정됐지만 존재하지 않는 경로는 조용히 무시하지 않고 exit 2."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    ep = tmp_path/"none-endpoints.json"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--endpoints", str(ep)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(ep) in p.stderr


def test_e2e_nested_subagent_shared_conv_not_double_counted(tmp_path):
    """C1/REQ-010(중첩): role=subagent 원장 행이 오케스트레이터와 conversation_id를
    공유하면 join이 같은 물리 대화를 두 유닛에 붙인다. marker에 넘기기 전 대화를
    conversation_id로 dedup하지 않으면 같은 트랜스크립트를 두 번 재파싱해 n_runs·
    산출물 count/chars가 2배가 된다(중첩 서브에이전트 유닛은 트랜스크립트 내부의
    use_subagent 블록으로 해소돼야지 두 번째 run으로 재파싱되면 안 된다)."""
    orch = build.bedrock_conv()          # ≥3 마커 + fs_write 산출물(SQL 1 + TestCode 1)
    cid = orch["conversation_id"]
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/nested/rep1", orch)])
    build.build_ledger(led, [
        build.ledger_row(role="orchestrator", conversation_id=cid),
        build.ledger_row(role="subagent", conversation_id=cid)])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    marker = json.loads(js.read_text())["views"]["marker"]
    assert marker["n_runs"] == 1, marker
    total = sum(d["count"] for d in marker["artifact_types"].values())
    assert total == 2, marker["artifact_types"]        # 이중 계수면 4
    # ledger_view는 두 원장 행을 유지 — orchestrator/subagent 역할 카운트가 온전.
    roles = json.loads(js.read_text())["views"]["ledger"]["by_arm"]["flat_opus"]["roles"]
    assert roles.get("orchestrator") == 1 and roles.get("subagent") == 1, roles


def _mixed_report(tmp_path, order):
    """혼합 과금(plan+bedrock) 원장을 order 순으로 조인해 CLI를 돌리고 (md, json) 반환."""
    plan = build.plan_conv()
    bed = build.bedrock_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/plan/rep1", plan), ("/p/bed/rep1", bed)])
    rows_by_conv = {"plan": build.ledger_row(conversation_id=plan["conversation_id"]),
                    "bed": build.ledger_row(conversation_id=bed["conversation_id"])}
    build.build_ledger(led, [rows_by_conv[k] for k in order])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    return out.read_text(), js.read_text()


def test_e2e_mixed_billing_suppresses_usd_and_discloses(tmp_path):
    """I1: plan+bedrock 혼합 원장이면 신뢰 불가한 USD를 렌더하지 않고(정직 게이트)
    mixed_billing_modes 한계+경고를 공시한다. 두 정렬(plan-first/bedrock-first) 모두."""
    for order in (["plan", "bed"], ["bed", "plan"]):
        md, jsraw = _mixed_report(tmp_path, order)
        stats = json.loads(jsraw)
        # 거짓 $0 누출 금지: md·json 어디에도 USD/토큰 수치가 없어야.
        assert "cost_usd" not in md and "cost_usd" not in jsraw, order
        assert "$" not in md, order
        assert "| 단계 |" in md, order   # usability REQ-003(b): 혼합 모드도 구조는 렌더
        assert '"input_tokens"' not in jsraw, order
        # 정직한 공시: mixed 한계 + 경고.
        codes = [x["code"] for x in stats["limits"]]
        assert "mixed_billing_modes" in codes, (order, codes)
        assert any("혼합" in w or "mixed" in w.lower() for w in stats["warnings"]), order


def test_e2e_total_join_miss_exit2(tmp_path):
    """REQ-015(전체 불일치): 원장의 conversation_id가 전부 SQLite에 없으면 exit 2."""
    conv = build.plan_conv()
    db, led, out = tmp_path/"k.sqlite3", tmp_path/"l.jsonl", tmp_path/"r.md"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id="존재하지-않는-대화-id")])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert "0건" in p.stderr


# ── segmentation REQ-003~009/026: Kiro approx(근사 토큰) 층 ──────────────────

def _single_run(tmp_path, conv, prefix="s"):
    """대화 하나를 조인해 kiro-stats --json 실행 → stats dict 반환."""
    db, led, out, js = (tmp_path/f"{prefix}_k.sqlite3", tmp_path/f"{prefix}_l.jsonl",
                        tmp_path/f"{prefix}_r.md", tmp_path/f"{prefix}_r.json")
    build.build_sqlite(db, [(f"/p/{prefix}/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    return json.loads(js.read_text()), out.read_text(), p.stderr


def _scan_keys(obj):
    """dict/list를 재귀 순회하며 모든 dict 키를 모은다(views 서브트리 오염 검증용)."""
    keys = set()
    if isinstance(obj, dict):
        keys |= set(obj.keys())
        for v in obj.values():
            keys |= _scan_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            keys |= _scan_keys(v)
    return keys


def test_seg_req003_req004_window_source_and_delta_math(tmp_path):
    """plan_conv(context_usage=[1.1, 1.2, 1.3]) 1개로 kiro-stats --json 실행.
    W=1_000_000(model_info) → ctx=[11000,12000,13000], Δ=[11000,1000,1000].
    단언: approx.total.approx_context_tokens_delta == 13000,
    assumptions.window_sources == {"model_info": 1, "fallback_constant": 0}."""
    conv = build.plan_conv(context_usage=[1.1, 1.2, 1.3])
    stats, _, _ = _single_run(tmp_path, conv, prefix="wm")
    approx = stats["approx"]
    assert approx["rendered"] is True
    assert approx["total"]["approx_context_tokens_delta"] == 13000
    assert approx["assumptions"]["window_sources"] == {"model_info": 1, "fallback_constant": 0}


def test_seg_req004_negative_delta_shrink(tmp_path):
    """context_usage=[2.0, 1.0, 1.5] → Δ=[20000, -10000, +5000].
    단언: total.approx_context_tokens_delta == 25000, total.n_context_shrink == 1."""
    conv = build.plan_conv(context_usage=[2.0, 1.0, 1.5])
    stats, _, _ = _single_run(tmp_path, conv, prefix="sh")
    total = stats["approx"]["total"]
    assert total["approx_context_tokens_delta"] == 25000
    assert total["n_context_shrink"] == 1


def test_seg_req005_response_size_raw_sum_no_token_conversion(tmp_path):
    """단언: approx.total.response_size_sum == 픽스처 합(40+50+60=150, 3턴 절단 시),
    JSON 전체에 response_size의 토큰 환산 파생 키("*_tokens" 형태) 없음."""
    conv = build.plan_conv(context_usage=[1.1, 1.2, 1.3])
    stats, _, _ = _single_run(tmp_path, conv, prefix="rs")
    approx = stats["approx"]
    assert approx["total"]["response_size_sum"] == 150
    # response_size에서 파생된 토큰 환산 키가 없다 — 각 ROW는 정확히 4개 키만 갖는다.
    expected_row_keys = {"approx_context_tokens_delta", "response_size_sum",
                         "n_turns", "n_context_shrink"}
    for row in list(approx["stages"].values()) + [approx["total"]]:
        assert set(row.keys()) == expected_row_keys, row


def test_seg_req006_bedrock_only_no_approx_block(tmp_path):
    """bedrock_conv만 → stats.json에 "approx" 키 자체가 없음 + 리포트에 근사 절 없음."""
    conv = build.bedrock_conv()
    stats, md, _ = _single_run(tmp_path, conv, prefix="bo")
    assert "approx" not in stats
    assert "근사 토큰" not in md


def test_seg_req006_debug_filled_conv_excluded_from_approx(tmp_path):
    """음성 대조(fix round 1, Important 1): with_null_tokens=False로 만든
    plan_conv는 model_info.rate_unit="Credit"(billing mode는 plan_credit)이고
    context_usage_percentage도 있지만, 스파이크의 결함(REQ-003/006 배경 —
    실측 토큰이 가짜로 채워짐)을 재현한 음성 픽스처다. REQ-006의 approx 적용
    범위는 billing mode가 아니라 턴별 usage_or_none(실측 유무)로 판정하므로,
    이 대화는 cup이 있어도 approx에서 완전히 배제돼야 한다 — 단독 데이터셋으로
    kiro-stats를 실행하면 approx의 근거가 될 대화가 하나도 남지 않아 stats.json에
    "approx" 키 자체가 생기지 않는다(게이트가 build 호출조차 막는다)."""
    conv = build.plan_conv(with_null_tokens=False, context_usage=[1.1, 1.2])
    stats, md, _ = _single_run(tmp_path, conv, prefix="df")
    assert "approx" not in stats
    assert "근사 토큰" not in md


def test_seg_req006_mixed_dataset_no_cross_contamination(tmp_path):
    """bedrock 1 + plan 1 혼재(S-17): measured 층 수치는 bedrock-only 실행과 동일,
    approx 층 수치는 plan-only 실행과 동일 — 상호 혼입 0.

    measured 층 비교는 billing-mode에 무관한 구조 수치(n_runs·artifact_types)로
    한다 — cost_usd는 mixed billing 게이트(REQ-006과 무관한 기존 회귀)로 어차피
    렌더되지 않으므로 비교 대상에서 뺀다. bedrock_conv/plan_conv는 같은
    _STAGE_PLAN을 공유하므로 산출물 집계가 가산적으로 두 배가 된다."""
    plan, bed = build.plan_conv(), build.bedrock_conv()
    plan_only, _, _ = _single_run(tmp_path, plan, prefix="p")
    bed_only, _, _ = _single_run(tmp_path, bed, prefix="b")

    db, led, out, js = (tmp_path/"mix_k.sqlite3", tmp_path/"mix_l.jsonl",
                        tmp_path/"mix_r.md", tmp_path/"mix_r.json")
    build.build_sqlite(db, [("/p/mp/rep1", plan), ("/p/mb/rep1", bed)])
    build.build_ledger(led, [build.ledger_row(conversation_id=plan["conversation_id"]),
                             build.ledger_row(conversation_id=bed["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    mixed = json.loads(js.read_text())

    # approx 층: mixed는 bedrock 대화를 완전히 배제하므로 plan-only와 정확히 동일.
    assert mixed["approx"] == plan_only["approx"]

    # measured 층: bedrock의 구조적 측정치(n_runs·artifact_types)가 mixed에서
    # 훼손/혼입되지 않고 가산적으로 보존됨을 확인한다.
    mm, bm, pm = (mixed["views"]["marker"], bed_only["views"]["marker"],
                 plan_only["views"]["marker"])
    assert mm["n_runs"] == bm["n_runs"] + pm["n_runs"]
    for kind, d in bm["artifact_types"].items():
        assert mm["artifact_types"][kind]["count"] == 2 * d["count"]
        assert mm["artifact_types"][kind]["chars"] == 2 * d["chars"]


def test_seg_req008_render_and_omission_3faces(tmp_path):
    """(a) plan: 리포트에 근사 토큰 절 + 절 안 "$" 0건 + 라벨·창 소스 문구.
    (b) cup 전부 부재 plan(직접 조립한 conv): exit 0 + 리포트·stderr·JSON 3면 사유."""
    # (a) 정상 렌더
    conv = build.plan_conv()
    stats, md, _ = _single_run(tmp_path, conv, prefix="ra")
    assert "## 근사 토큰" in md
    assert "$" not in md
    assert "model_info" in md and "창 소스" in md
    approx = stats["approx"]
    assert approx["rendered"] is True

    # (b) cup 필드 전무 — 직접 조립(post-hoc으로 근거 필드 제거)한 plan 대화.
    bare = build.plan_conv()
    for h in bare["history"]:
        h["request_metadata"].pop("context_usage_percentage", None)
        h["request_metadata"].pop("response_size", None)
    db, led, out, js = (tmp_path/"rb_k.sqlite3", tmp_path/"rb_l.jsonl",
                        tmp_path/"rb_r.md", tmp_path/"rb_r.json")
    build.build_sqlite(db, [("/p/rb/rep1", bare)])
    build.build_ledger(led, [build.ledger_row(conversation_id=bare["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "근사 토큰 생략" in p.stderr
    bare_md = out.read_text()
    assert "근사 토큰 절 생략" in bare_md
    bare_stats = json.loads(js.read_text())
    assert bare_stats["approx"]["rendered"] is False
    assert bare_stats["approx"]["reason"]


def test_seg_req009_json_separation_and_attribution(tmp_path):
    """단언: 최상위 approx 블록, approx["attribution"] == "approx",
    views.marker/views.ledger 서브트리에 approx_* 키 0건."""
    conv = build.plan_conv()
    stats, _, _ = _single_run(tmp_path, conv, prefix="sep")
    assert "approx" in stats
    assert stats["approx"]["attribution"] == "approx"
    views_keys = _scan_keys(stats["views"])
    assert not any(k.startswith("approx_") or k == "approx" for k in views_keys), views_keys


def test_seg_req007_stage_rows_follow_markers_and_unattributed(tmp_path):
    """plan_conv는 마커 echo 포함 → markers 경계 기준 단계 행(plan/build/verify)
    생성 + 마커 이전 턴의 approx가 unattributed 행에 합산됨(S-16 기본 경로)."""
    conv = build.plan_conv(context_usage=[1.1, 1.2, 1.3, 1.4])
    # 마커 이전(사전) 턴 하나를 history 맨 앞에 수동 삽입 — 마커 없는 assistant 턴.
    pre_rm = build._rm("plan_credit", "auto", None, None, None, None)
    pre_rm["context_usage_percentage"] = 0.5
    pre_rm["response_size"] = 5
    conv["history"].insert(0, {
        "user": build._user_prompt("사전 턴"),
        "assistant": build._assistant_response(build._uuid(), "마커 없는 사전 응답"),
        "request_metadata": pre_rm,
    })
    stats, _, _ = _single_run(tmp_path, conv, prefix="unatt")
    approx = stats["approx"]
    assert approx["rendered"] is True
    assert set(approx["stages"]) == {"plan", "build", "verify"}
    assert approx["unattributed"]["n_turns"] == 1
    assert approx["unattributed"]["response_size_sum"] == 5


def test_seg_req007_approx_stage_rows_follow_llm_boundaries(tmp_path):
    """segmentation REQ-007/016: approx 층도 mode="llm"이면 boundaries.json 구간
    기준으로 단계 행을 집계한다. plan_conv()의 캐논 시퀀스는 9턴이고 STAGE_BEGIN
    마커 echo로 plan/build/build/verify 4단계가 실려 있지만, boundaries가 그와
    무관한 라벨(alpha=턴1-4, beta=턴5-9)을 지정하면 approx.stages는 boundaries
    라벨(alpha/beta)만 보여야 한다 — markers 폴백이 아니라 실제 llm 배선이
    이겼음을 마커가 있는 상태에서도 확인한다."""
    conv = build.plan_conv()
    cid = conv["conversation_id"]
    boundaries_doc = {
        "target": {"platform": "kiro", "id": cid, "n_turns": 9},
        "profile": "llmapprox", "runner": "manual",
        "generated_at": "2026-01-01T00:00:00Z",
        "segments": [
            {"stage": "alpha", "start_turn": 1, "end_turn": 4,
             "evidence_quote": "STAGE_BEGIN plan GLOBAL"},
            {"stage": "beta", "start_turn": 5, "end_turn": 9,
             "evidence_quote": "파이프라인 완료."},
        ],
    }
    boundaries_path = tmp_path / "b.json"
    boundaries_path.write_text(json.dumps(boundaries_doc, ensure_ascii=False))

    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent(f"""\
        name = "llmapprox"
        default_reps = [1]
        n = 1
        run_id_template = "{{arm}}-n{{n}}-r{{rep}}"

        [stage_schema]

        [[stage_schema.stages]]
        id = "alpha"
        role = "a"

        [[stage_schema.stages]]
        id = "beta"
        role = "b"

        [segmentation]
        mode = "llm"
        boundaries = "{boundaries_path}"
        """))

    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/llm/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=cid)])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js), "--profile", str(prof_path)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr

    stats = json.loads(js.read_text())
    approx = stats["approx"]
    assert approx["rendered"] is True
    # boundaries 라벨(alpha/beta)만 있고 마커 라벨(plan/build/verify)은 새어들지 않음
    assert set(approx["stages"]) == {"alpha", "beta"}
    assert "unattributed" not in approx  # boundaries가 9턴 전 구간을 덮음
    # a-턴 5개(canon idx 1,3,5,7,9) 중 1,3 → alpha / 5,7,9 → beta
    assert approx["stages"]["alpha"]["n_turns"] == 2
    assert approx["stages"]["beta"]["n_turns"] == 3


def test_seg_req007_approx_stage_rows_follow_rules(tmp_path):
    """segmentation REQ-007/014: mode="rules"에서도 approx 층 단계 행은
    [marker_sets] 규칙 기준으로 집계된다 — 마커 기반 3분할(plan/build/verify)이
    아니라 규칙이 만든 라벨(alpha_r/beta_r)을 따른다(리뷰 지적: rules×approx
    조합이 그동안 미테스트였음)."""
    conv = build.plan_conv()
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "rulesapprox"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [marker_sets.ms]
        rules = [
          {stage = "alpha_r", cmd_contains = ["STAGE_BEGIN plan"]},
          {stage = "beta_r", cmd_contains = ["STAGE_BEGIN verify"]}
        ]

        [segmentation]
        mode = "rules"
        marker_set = "ms"
        """))

    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/rl/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--json", str(js), "--profile", str(prof_path)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr

    stats = json.loads(js.read_text())
    approx = stats["approx"]
    assert approx["rendered"] is True
    assert set(approx["stages"]) == {"alpha_r", "beta_r"}
    # a-턴 5개 중 idx1(plan 매칭)~idx5(무매칭, 전방귀속) → alpha_r 3개,
    # idx7(verify 매칭)~idx9(무매칭, 전방귀속) → beta_r 2개
    assert approx["stages"]["alpha_r"]["n_turns"] == 3
    assert approx["stages"]["beta_r"]["n_turns"] == 2
