"""kiro-stats CLI E2E(블랙박스) — 설치된 콘솔 스크립트/모듈을 서브프로세스로 구동.

REQ-011(임의 경로 동작), REQ-012(--endpoints 부재 표기), REQ-015(정직한 실패),
REQ-016(unknown 모드 비용 생략), REQ-017(설치된 콘솔 스크립트)을 검증한다.
음성 통제(test_e2e_plan_no_usd_no_token_cols)가 정직성 게이트의 최종 관문이다.
"""
import json
import os
import subprocess
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.fixtures.acp_sessions import build as acp_build
from tests.fixtures.kiro import build
from tests.fixtures.kirocrew import build as kcbuild

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")
GOLDEN = REPO / "tests" / "golden"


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


# ── kirocrew REQ-001·003~010: 소스 선택 매트릭스 + E2E ────────────────────

def _min_fixture(tmp_path, prefix="k"):
    """--db/--ledger/--out 최소 유효 픽스처(공통 전제) — (db, led, out, js) 반환."""
    conv = build.plan_conv()
    db, led, out, js = (tmp_path/f"{prefix}_k.sqlite3", tmp_path/f"{prefix}_l.jsonl",
                        tmp_path/f"{prefix}_r.md", tmp_path/f"{prefix}_r.json")
    build.build_sqlite(db, [(f"/p/{prefix}/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    return db, led, out, js


def test_kc_req003_explicit_dir_renders_section(tmp_path):
    """명시 경로+유효 레코드 → 절 존재 + exit 0 (게이팅만 — 내용은 req009)."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r3")
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [kcbuild.token_record()]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "## kirocrew 사용량 로그 (measured)" in out.read_text()
    assert "kirocrew" in json.loads(js.read_text())


def test_kc_req004_explicit_empty_dir_renders_empty_section(tmp_path):
    """명시 경로 존재·레코드 0 → n_records=0 절 렌더 + exit 0."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r4")
    kc_dir = tmp_path / "kc-empty"
    kc_dir.mkdir()
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "n_records: 0" in out.read_text()
    stats = json.loads(js.read_text())
    assert stats["kirocrew"]["n_records"] == 0
    assert stats["kirocrew"]["auto_detected"] is False


def test_kc_req005_explicit_missing_dir_exit2(tmp_path):
    """명시 경로 부재 → exit 2 + 사유."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="r5")
    missing = tmp_path / "does-not-exist"
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--kirocrew-usage", str(missing)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert str(missing) in p.stderr

    # 파일 경로(디렉터리 아님)도 exit 2 — NotADirectoryError 크래시가 아니라 진단.
    a_file = tmp_path / "a-file.txt"
    a_file.write_text("이것은 디렉터리가 아니다")
    p2 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(a_file)], cwd=tmp_path)
    assert p2.returncode == 2
    assert "Traceback" not in p2.stderr
    assert str(a_file) in p2.stderr


@pytest.mark.skipif(os.getuid() == 0, reason="root는 chmod 0o000를 무시(REQ-001 배경 동일 사유)")
def test_kc_req005_explicit_permission_denied_exit2(tmp_path):
    """리뷰 반영: is_dir()는 통과해도 열거(iterdir) 단계에서 권한으로 실패할 수
    있다 — raw PermissionError traceback이 아니라 exit 2 + 사유(REQ-005와
    동일 규약)."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="r5p")
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "2026-08-01.jsonl").write_text("{}\n")
    os.chmod(locked, 0o000)
    try:
        p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
                  "--kirocrew-usage", str(locked)], cwd=tmp_path)
        assert p.returncode == 2
        assert "Traceback" not in p.stderr
        assert str(locked) in p.stderr
    finally:
        os.chmod(locked, 0o755)


@pytest.mark.skipif(os.getuid() == 0, reason="root는 chmod 0o000를 무시(REQ-001 배경 동일 사유)")
def test_kc_req006_autodetect_permission_denied_no_crash(tmp_path, monkeypatch):
    """자동 탐지는 kirocrew 미사용자에게 무해해야 한다(REQ-007 취지) — 기본
    위치가 존재하지만 열거 권한이 없으면 exit 2로 막지 않고 조용히 미발동."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r6p")
    home = tmp_path / "home_locked"
    kc = home / "usage" / "tokens"
    kc.mkdir(parents=True)
    (kc / "2026-08-01.jsonl").write_text("{}\n")
    os.chmod(kc, 0o000)
    monkeypatch.setenv("KIROCREW_HOME", str(home))
    try:
        p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
                 cwd=tmp_path)
        assert p.returncode == 0, p.stderr
        assert "Traceback" not in p.stderr
        assert "kirocrew" not in json.loads(js.read_text())
    finally:
        os.chmod(kc, 0o755)


def test_kc_req006_autodetect_and_precedence(tmp_path, monkeypatch):
    """KIROCREW_HOME→유효 픽스처 + 미선언 → 자동 사용 + auto_detected true +
    머리말 공시. 명시 A + env B(둘 다 유효) → A 사용·auto_detected false.
    기본 위치 빈 샤드만 → 미발동."""
    db, led, _, _ = _min_fixture(tmp_path, prefix="r6")

    # (a) KIROCREW_HOME → 유효 픽스처 + 미선언 → 자동 사용.
    home_a = tmp_path / "home_a"
    kc_a = home_a / "usage" / "tokens"
    kcbuild.write_shards(kc_a, {"2026-08-01": [kcbuild.token_record()]})
    monkeypatch.setenv("KIROCREW_HOME", str(home_a))
    out_a, js_a = tmp_path/"a.md", tmp_path/"a.json"
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out_a), "--json", str(js_a)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert f"자동 탐지: {kc_a.resolve()}" in out_a.read_text()
    stats_a = json.loads(js_a.read_text())
    assert stats_a["kirocrew"]["auto_detected"] is True

    # (b) 명시 A + env B(둘 다 유효) → 명시가 env 파생 기본을 항상 이긴다.
    explicit_dir = tmp_path / "explicit"
    kcbuild.write_shards(explicit_dir, {"2026-08-01": [kcbuild.token_record(credits=0.5)]})
    home_b = tmp_path / "home_b"
    kc_b = home_b / "usage" / "tokens"
    kcbuild.write_shards(kc_b, {"2026-08-01": [kcbuild.token_record(credits=0.9)]})
    monkeypatch.setenv("KIROCREW_HOME", str(home_b))
    out_b, js_b = tmp_path/"b.md", tmp_path/"b.json"
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out_b), "--json", str(js_b),
              "--kirocrew-usage", str(explicit_dir)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    stats_b = json.loads(js_b.read_text())
    assert stats_b["kirocrew"]["auto_detected"] is False
    assert stats_b["kirocrew"]["source_dir"] == str(explicit_dir.resolve())

    # (c) 기본 위치에 빈 샤드만(유효 레코드 0 — 전부 파싱 불가 줄) → 미발동.
    home_c = tmp_path / "home_c"
    kc_c = home_c / "usage" / "tokens"
    kc_c.mkdir(parents=True)
    (kc_c / "2026-08-01.jsonl").write_text("not-json\n")
    monkeypatch.setenv("KIROCREW_HOME", str(home_c))
    out_c, js_c = tmp_path/"c.md", tmp_path/"c.json"
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out_c), "--json", str(js_c)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "kirocrew" not in json.loads(js_c.read_text())
    assert "kirocrew 사용량 로그" not in out_c.read_text()


def test_kc_req007_absent_byte_identical(tmp_path):
    """미선언+부재(autouse 격리) → 리포트·JSON이 kirocrew 도입 전과 동일:
    stats.json에 kirocrew 키 없음 + 기존 골든 테스트 green이 이를 잠근다."""
    build.reset_rng()
    conv = build.bedrock_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert p.stderr == "", "kirocrew 미도입 시 stderr도 byte 동일(빈 문자열)이어야 한다"
    golden = (GOLDEN / "kiro-stats.demo.md").read_text()
    assert out.read_text() == golden, "kirocrew 미선언·부재 시 기존 골든과 byte 동일해야 한다"
    assert "kirocrew" not in json.loads(js.read_text())


def test_kc_req008_paths_key_and_cli_precedence(tmp_path):
    """[paths] kirocrew_usage 상대경로 → TOML 기준 해석; CLI 동시 지정 시 CLI 승."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r8")

    prof_dir = tmp_path / "profdir"
    prof_dir.mkdir()
    rel_kc = prof_dir / "rel-kc"        # TOML과 같은 디렉터리 — 상대경로로 선언
    kcbuild.write_shards(rel_kc, {"2026-08-01": [kcbuild.token_record()]})
    prof_path = prof_dir / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcprof"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [paths]
        kirocrew_usage = "rel-kc"
        """))

    # (a) CLI 인자 없이 — [paths] 상대경로가 TOML 위치 기준으로 해석된다.
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--profile", str(prof_path)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    stats = json.loads(js.read_text())
    assert stats["kirocrew"]["source_dir"] == str(rel_kc.resolve())

    # (b) CLI 인자와 [paths] 동시 지정 — CLI가 이긴다.
    cli_kc = tmp_path / "cli-kc"
    kcbuild.write_shards(cli_kc, {"2026-08-01": [kcbuild.token_record(credits=0.7)]})
    out2, js2 = tmp_path/"r8b.md", tmp_path/"r8b.json"
    p2 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out2), "--json", str(js2),
               "--profile", str(prof_path), "--kirocrew-usage", str(cli_kc)], cwd=tmp_path)
    assert p2.returncode == 0, p2.stderr
    stats2 = json.loads(js2.read_text())
    assert stats2["kirocrew"]["source_dir"] == str(cli_kc.resolve())


def test_kc_req001_e2e_mixed_shards_counters_propagate(tmp_path):
    """혼입 샤드(깨진 줄+깨진 심링크) 명시 → exit 0 + 카운터가 리포트·JSON에 전파."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r1")
    kc_dir = tmp_path / "kc-mixed"
    kc_dir.mkdir()
    ok = json.dumps(kcbuild.token_record(credits=0.1))
    other = json.dumps({"_type": "meta", "x": 1})            # 유효 비-tokens — 무카운트
    (kc_dir / "2026-08-01.jsonl").write_text(
        "\n".join([ok, "not-json", other, json.dumps([1, 2])]) + "\n")
    (kc_dir / "notes.jsonl").write_text(ok + "\n")            # 비날짜 — 무시·무카운트
    (kc_dir / "2026-08-02.jsonl").symlink_to(kc_dir / "missing-target.jsonl")  # 깨진 심링크
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    stats = json.loads(js.read_text())
    kc = stats["kirocrew"]
    assert kc["n_records"] == 1
    assert kc["n_skipped_lines"] == 2       # "not-json" + 비-dict([1,2])
    assert kc["n_skipped_shards"] == 1      # 깨진 심링크 샤드
    md = out.read_text()
    assert "n_records: 1" in md and "n_skipped_lines: 2" in md and "n_skipped_shards: 1" in md


def test_kc_req009_req010_e2e_worked_example(tmp_path):
    """워크드 예시 픽스처 → 리포트 구성 요소 전부(개별 assert 라벨) + JSON 스키마
    정확 일치 + 절 위치(근사 토큰 뒤·한계 앞) + 음성 통제: stats.json 직렬화
    문자열에 "labeling_cost"/"acp_metering"/"acp_attempted"(kirocrew REQ-021)
    부재(현재 구조상 유입 경로가 없어 항진에 가깝지만, 향후 파이프라인 통합 시
    회귀 신호로 존치 — 리뷰 판정)."""
    # plan_conv를 써서 approx 절이 함께 렌더되게 한다 — 절 위치(근사 뒤·한계 앞) 검증용.
    build.reset_rng()
    conv = build.plan_conv(context_usage=[1.1, 1.2, 1.3])
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])

    kc_dir = tmp_path / "kc-worked"
    records = [
        kcbuild.token_record(slot="s2", provider="acp", credits=0.03, context_used=100,
                             context_window=200000, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s2", provider="acp", credits=0.04, context_used=250,
                             context_window=200000, ts="2026-08-01T11:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="claude_code", input=10, output=5,
                             cost=0.01, ts="2026-08-01T12:00:00+09:00"),
    ]
    kcbuild.write_shards(kc_dir, {"2026-08-01": records})

    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr

    md = out.read_text()
    stats = json.loads(js.read_text())
    raw = js.read_text()

    # ── stats.json 스키마·수치(REQ-010) ──
    kc = stats["kirocrew"]
    assert kc["attribution"] == "measured", "attribution"
    assert kc["cost_basis"] == "provider_reported", "cost_basis"
    assert kc["source_dir"] == str(kc_dir.resolve()), "source_dir 절대경로"
    assert kc["auto_detected"] is False, "auto_detected"
    assert kc["total"] == {"turns": 3, "credits": 0.07, "input": 10, "output": 5,
                           "cache_read": 0, "cache_create": 0, "cost_usd": 0.01}, "total"
    assert kc["slots"][0]["slot"] == "s2", "top slot"
    assert kc["slots"][0]["peak_context_used"] == 250, "peak_context_used"

    # ── 리포트 구성 요소(REQ-009, 개별 assert 라벨) ──
    assert "## kirocrew 사용량 로그 (measured)" in md, "절 제목"
    assert "provider 보고값" in md, "cost 정직 라벨"
    assert "원장 분석" not in md.split("## kirocrew")[1], "기존 절과의 혼동 방지"
    assert "| 2026-08-01 | acp |" in md, "일별×provider 행"
    assert "| 2026-08-01 | claude_code |" in md, "일별×provider 행(claude_code)"
    assert "n_records: 3" in md, "카운터 공시"
    assert "| s2 |" in md, "slot 표"

    # ── 절 위치: 근사 토큰 절 뒤·한계 절 앞 ──
    idx_approx = md.index("## 근사 토큰")
    idx_kc = md.index("## kirocrew 사용량 로그")
    idx_limits = md.index("## 한계 (limits)")
    assert idx_approx < idx_kc < idx_limits, "절 순서: 근사 토큰 < kirocrew < 한계"

    # ── 음성 통제: 향후 파이프라인 통합 회귀 신호(현재는 유입 경로 없음) ──
    assert "labeling_cost" not in raw, "labeling_cost 미유입"
    assert "acp_metering" not in raw, "acp_metering 미유입"
    assert "acp_attempted" not in raw, "acp_attempted 미유입 (kirocrew REQ-021)"


# ── kirocrew REQ-020 (증분 1): --no-kirocrew 자동 탐지 억제 ────────────────

def test_kc_req020_no_kirocrew_suppresses_autodetect(tmp_path, monkeypatch):
    """K-13: 기본 위치에 유효 레코드가 있어도 --no-kirocrew면 자동 탐지가
    발동하지 않는다 — 리포트·JSON에 kirocrew 없음, exit 0."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r20a")
    home = tmp_path / "home_no_kc"
    kc = home / "usage" / "tokens"
    kcbuild.write_shards(kc, {"2026-08-01": [kcbuild.token_record()]})
    monkeypatch.setenv("KIROCREW_HOME", str(home))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--no-kirocrew"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "kirocrew" not in json.loads(js.read_text())
    assert "kirocrew 사용량 로그" not in out.read_text()


def test_kc_req020_no_kirocrew_and_explicit_dir_exit2(tmp_path):
    """K-14: --no-kirocrew와 --kirocrew-usage 동시 지정 → 모순 exit 2."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="r20b")
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [kcbuild.token_record()]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--no-kirocrew", "--kirocrew-usage", str(kc_dir)], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr
    assert "--no-kirocrew" in p.stderr and "--kirocrew-usage" in p.stderr


def test_kc_req020_no_kirocrew_beats_profile_paths(tmp_path):
    """K-15: 프로파일 [paths] kirocrew_usage + CLI --no-kirocrew → CLI 승
    (억제 적용, 프로파일 키 무시) — exit 0 + kirocrew 없음."""
    db, led, out, js = _min_fixture(tmp_path, prefix="r20c")
    prof_dir = tmp_path / "profdir20"
    prof_dir.mkdir()
    rel_kc = prof_dir / "rel-kc"
    kcbuild.write_shards(rel_kc, {"2026-08-01": [kcbuild.token_record()]})
    prof_path = prof_dir / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcprof20"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [paths]
        kirocrew_usage = "rel-kc"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--profile", str(prof_path), "--no-kirocrew"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "kirocrew" not in json.loads(js.read_text())
    assert "kirocrew 사용량 로그" not in out.read_text()


def test_kc_req019_docs_mention_new_contracts():
    """REQ-019(+ 증분 1 K-19 확장, REQ-021): 문서-동작 일치 — 각 문서에 신 계약
    핵심 문자열이 존재한다(지어낸 문자열이 아니라 실제로 갱신된 산문을 대조 —
    개별 assert 라벨). K-19: guide §11의 --no-kirocrew/acp_attempted/최악
    대기/재캡처 주기 문자열 존재 + 구 stderr 문구("라벨링 비용 실측 없음")
    부재 + profile-schema.md의 --no-kirocrew 상호작용 문구 존재."""
    profile_schema = (REPO / "docs" / "profile-schema.md").read_text()
    stats_contract = (REPO / "docs" / "stats-json-contract.md").read_text()
    guide = (REPO / "docs" / "guide.md").read_text()
    readme = (REPO / "README.md").read_text()
    kiro_stats_skill = (REPO / ".claude" / "skills" / "kiro-stats" / "SKILL.md").read_text()
    instrument_skill = (REPO / ".claude" / "skills" / "token-stats-instrument" /
                        "SKILL.md").read_text()

    # docs/profile-schema.md — [paths] kiro-stats 소유 키 목록에 kirocrew_usage
    # + --no-kirocrew 상호작용 문구(REQ-020, K-19 확장).
    assert "kirocrew_usage" in profile_schema, "profile-schema.md: kirocrew_usage 키"
    assert "no-kirocrew" in profile_schema, "profile-schema.md: --no-kirocrew 상호작용 문구"

    # docs/stats-json-contract.md — kirocrew 블록 스키마 + dataset.ledger와 무관한
    # 교차 참조 + labeling_cost는 boundaries.json 전용이라는 음성 명시.
    assert "`kirocrew`" in stats_contract, "stats-json-contract.md: kirocrew 블록 절"
    assert "dataset.ledger" in stats_contract.split("### `kirocrew`")[1].split(
        "### attribution")[0], "stats-json-contract.md: dataset.ledger 무관 교차 참조"
    kc_section = stats_contract.split("### `kirocrew`")[1].split("### attribution")[0]
    assert "labeling_cost" in kc_section and "boundaries.json" in kc_section, \
        "stats-json-contract.md: labeling_cost는 boundaries 전용 음성 명시"

    # docs/guide.md — 사용량 로그 절: 데이터 출처(ACP 경유 전제)·자동 탐지·
    # ACP 라벨링·폴백·labeling_cost·재캡처 러너북 참조.
    assert "kirocrew 사용량 로그" in guide, "guide.md: 사용량 로그 절 제목"
    guide_section = guide.split("## 11. kirocrew 사용량 로그")[1]
    assert "자동 탐지" in guide_section, "guide.md: 자동 탐지"
    assert "labeling_cost" in guide_section, "guide.md: labeling_cost"
    assert "acp_metering" in guide_section, "guide.md: acp_metering"
    assert "chat 폴백" in guide_section, "guide.md: chat 폴백"
    assert "capture_handshake.py" in guide_section, "guide.md: 재캡처 러너북 참조"
    # K-19(REQ-021 문서 게이트 확장) — --no-kirocrew·acp_attempted·최악 대기·
    # 재캡처 주기 문자열 + 구 stderr 문구("라벨링 비용 실측 없음") 부재.
    assert "no-kirocrew" in guide_section, "guide.md: --no-kirocrew"
    assert "acp_attempted" in guide_section, "guide.md: acp_attempted"
    assert "600" in guide_section, "guide.md: ACP 경로 최악 대기(~600초)"
    assert "분기" in guide_section, "guide.md: 재캡처 주기(분기 1회)"
    assert "라벨링 비용 실측 없음" not in guide, "guide.md: 구 stderr 문구 부재(REQ-021 개정)"

    # README.md — kirocrew 연동 1~2줄.
    assert "kirocrew" in readme, "README.md: kirocrew 언급"

    # SKILL.md 2종 — 관련 절.
    assert "kirocrew" in kiro_stats_skill, "kiro-stats SKILL.md: kirocrew 절"
    assert "kirocrew" in instrument_skill, "token-stats-instrument SKILL.md: kirocrew 절"


# ── kiro 하이브리드 캘리브레이션 (kcal REQ-001 E2E·003~012) ─────────────────

_T0 = datetime(2026, 8, 1, 0, 0, tzinfo=timezone.utc)
_T1 = datetime(2026, 8, 1, 1, 0, tzinfo=timezone.utc)


def test_kcal_req001_e2e_counters_propagate(tmp_path):
    """kcal REQ-001 E2E(C-9): 깨진 줄·미지 kind가 섞인 명시 세션(자동 매칭이
    아닌 명시 경로는 정상본)도 exit 0 + 카운터가 리포트·stats.json에 전파된다."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal1")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(
        sess_dir, "sess1",
        [acp_build.turn("첫 턴"), acp_build.turn("둘째 턴"), acp_build.turn("셋째 턴")],
        created_at=_T0, updated_at=_T1, broken_lines=2, unknown_kinds=1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=3.0, ts="2026-08-01T10:20:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    kc = json.loads(js.read_text())["kiro_calibration"]
    assert kc["n_skipped_lines"] == 2 and kc["n_unknown_kind"] == 1
    assert "n_skipped_lines=2" in md and "n_unknown_kind=1" in md and "n_skipped_meta=0" in md


def test_kcal_req003_explicit_join_success_and_mixed_provider(tmp_path):
    """kcal REQ-003: 명시 조인 성공(C-1 전제) + 같은 슬롯 acp/claude_code 혼재
    (C-18)여도 acp만 조인돼 크레딧이 오염되지 않는다."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal3a")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("첫 턴"), acp_build.turn("둘째 턴"), acp_build.turn("셋째 턴"),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=3.0, ts="2026-08-01T10:20:00+09:00"),
        kcbuild.token_record(slot="s1", provider="claude_code", credits=99.0,
                             ts="2026-08-01T10:05:00+09:00"),
        kcbuild.token_record(slot="s1", provider="claude_code", credits=99.0,
                             ts="2026-08-01T10:15:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    kc = json.loads(js.read_text())["kiro_calibration"]
    assert kc["total"]["credits"] == 6.0, "claude_code 99×2가 섞이지 않음"
    assert kc["n_turns"] == 3
    assert "## kiro 하이브리드 캘리브레이션" in out.read_text()


def test_kcal_req003_explicit_missing_session_and_count_mismatch_exit2(tmp_path):
    """kcal REQ-003(C-3): 명시 세션 부재 및 턴 수·레코드 수 불일치 각각 exit 2."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="kcal3b")
    sess_dir = tmp_path / "acp"
    sess_dir.mkdir()
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "nope", "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 2
    assert "Traceback" not in p.stderr

    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("1"), acp_build.turn("2"), acp_build.turn("3"),
    ], created_at=_T0, updated_at=_T1)   # 3턴이지만 원장은 1레코드 — 수 불일치
    p2 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
               "--acp-session", "sess1", "--slot", "s1"], cwd=tmp_path)
    assert p2.returncode == 2
    assert "Traceback" not in p2.stderr


def test_kcal_req004_auto_match_unique_candidate(tmp_path):
    """kcal REQ-004(C-4): 다턴수 세션이 섞여도 유일 후보를 정확히 채택하고
    리포트에 세션 id를 공시한다."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal4a")
    sess_dir = tmp_path / "acp"
    win_created = datetime(2026, 8, 1, 0, 55, tzinfo=timezone.utc)
    win_updated = datetime(2026, 8, 1, 1, 5, tzinfo=timezone.utc)
    acp_build.write_session(sess_dir, "good", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=win_created, updated_at=win_updated)
    acp_build.write_session(sess_dir, "wrong-count", [
        acp_build.turn("1"), acp_build.turn("2"), acp_build.turn("3"),
    ], created_at=win_created, updated_at=win_updated)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:05:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    kc = json.loads(js.read_text())["kiro_calibration"]
    assert kc["session_id"] == "good"
    assert "good" in out.read_text()


def test_kcal_req004_auto_match_zero_and_multiple_candidates_exit2(tmp_path):
    """kcal REQ-004(C-5): 후보 0건·2건+ 각각 exit 2 + 후보/사유 나열."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="kcal4b")
    sess_dir = tmp_path / "acp"
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:05:00+09:00"),
    ]})
    out_of_window = datetime(2026, 8, 1, 5, 0, tzinfo=timezone.utc)
    acp_build.write_session(sess_dir, "far", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=out_of_window, updated_at=out_of_window)
    p0 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
               "--slot", "s1"], cwd=tmp_path)
    assert p0.returncode == 2 and "Traceback" not in p0.stderr

    win_created = datetime(2026, 8, 1, 0, 55, tzinfo=timezone.utc)
    win_updated = datetime(2026, 8, 1, 1, 10, tzinfo=timezone.utc)
    acp_build.write_session(sess_dir, "cand-a", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=win_created, updated_at=win_updated)
    acp_build.write_session(sess_dir, "cand-b", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=win_created, updated_at=win_updated)
    p1 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
               "--slot", "s1"], cwd=tmp_path)
    assert p1.returncode == 2 and "Traceback" not in p1.stderr
    assert "cand-a" in p1.stderr and "cand-b" in p1.stderr


def test_kcal_req004_meta_corruption_skipped_not_fatal(tmp_path):
    """kcal REQ-004(C-13): 파손된 메타 세션이 섞여도 정상 유일 후보를 채택하고
    n_skipped_meta로 공시한다."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal4c")
    sess_dir = tmp_path / "acp"
    win_created = datetime(2026, 8, 1, 0, 55, tzinfo=timezone.utc)
    win_updated = datetime(2026, 8, 1, 1, 5, tzinfo=timezone.utc)
    acp_build.write_session(sess_dir, "good", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=win_created, updated_at=win_updated)
    acp_build.write_session(sess_dir, "broken", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=win_created, updated_at=win_updated, break_meta=True)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:05:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    kc = json.loads(js.read_text())["kiro_calibration"]
    assert kc["session_id"] == "good"
    assert kc["n_skipped_meta"] == 1


def test_kcal_req005_marker_persistence(tmp_path):
    """kcal REQ-005(C-14): 마커가 첫 턴에만 있어도 후속 턴이 라벨·출처(measured)를
    상속한다 — unclassified로 새지 않는다."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal5a")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("STAGE_BEGIN plan GLOBAL 시작"),
        acp_build.turn("계속"),
        acp_build.turn("마무리"),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=3.0, ts="2026-08-01T10:20:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    kc = json.loads(js.read_text())["kiro_calibration"]
    assert kc["attribution"] == "measured"
    plan = next(s for s in kc["stages"] if s["stage"] == "plan")
    assert plan["n_turns"] == 3 and plan["credits"] == 6.0
    assert kc["unclassified"]["n_turns"] == 0


def test_kcal_req005_rules_fallback_and_tool_names_canon(tmp_path):
    """kcal REQ-005(C-6): 마커 없는 턴 + [marker_sets] rules(tool_names 캐논
    매핑) 폴백 — 지속형 상속 + attribution=heuristic."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal5b")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("아무 지시", [{"name": "shell", "command": "ls -la"}]),
        acp_build.turn("빌드", [{"name": "fs_write", "command": "", "path": "/w/a.md"}]),
        acp_build.turn("계속"),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=3.0, ts="2026-08-01T10:20:00+09:00"),
    ]})
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcalprof5b"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [marker_sets.acpset]
        rules = [
          {stage = "write-stage", tool_names = ["Write"]}
        ]

        [segmentation]
        acp_marker_set = "acpset"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1", "--profile", str(prof_path)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    kc = json.loads(js.read_text())["kiro_calibration"]
    assert kc["attribution"] == "heuristic"
    write_stage = next(s for s in kc["stages"] if s["stage"] == "write-stage")
    assert write_stage["n_turns"] == 2   # 지속형 상속(빌드+계속)
    assert kc["unclassified"]["n_turns"] == 1   # 첫 턴


def test_kcal_req005_subagent_boundary_declared_exit2(tmp_path):
    """kcal REQ-005: acp_marker_set 규칙에 subagent_boundary가 선언되면(ACP
    세션엔 그 개념이 없다) 정직하게 exit 2로 실패한다."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="kcal5c")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [acp_build.turn("1")],
                            created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
    ]})
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcalprof5c"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [marker_sets.acpset]
        rules = [ {stage = "x", subagent_boundary = true} ]

        [segmentation]
        acp_marker_set = "acpset"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1", "--profile", str(prof_path)],
             cwd=tmp_path)
    assert p.returncode == 2
    assert "subagent_boundary" in p.stderr


def test_kcal_req006_e2e_undefined_acp_marker_set_exit2(tmp_path):
    """kcal REQ-006 E2E: [segmentation] acp_marker_set이 [marker_sets]에 없는
    이름을 가리키면 exit 2(--acp-sessions 활성 여부와 무관 — 선언 시점 검증)."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="kcal6")
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcalprof6"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [segmentation]
        acp_marker_set = "nope"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--profile", str(prof_path)], cwd=tmp_path)
    assert p.returncode == 2
    assert "acp_marker_set" in p.stderr


def test_kcal_req007_calibration_calc_truth_table(tmp_path):
    """kcal REQ-007: estimate 진리표 3행(C-1/C-2/C-11) + total 유한 양수 검증
    (C-19: 0·음수·NaN·Infinity 각각 exit 2)."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal7a")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("STAGE_BEGIN plan GLOBAL"),
        acp_build.turn("STAGE_BEGIN build GLOBAL", [{"name": "fs_write", "path": "/a.md"}]),
        acp_build.turn("계속"),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=3.0, ts="2026-08-01T10:20:00+09:00"),
    ]})
    base_args = ["--db", str(db), "--ledger", str(led),
                 "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
                 "--acp-session", "sess1", "--slot", "s1"]

    # 행1(C-2): total 미지정 — 추정 열·estimate 키 전부 부재.
    p1 = _run([*base_args, "--out", str(out), "--json", str(js)], cwd=tmp_path)
    assert p1.returncode == 0, p1.stderr
    kc1 = json.loads(js.read_text())["kiro_calibration"]
    assert all("estimate" not in s for s in kc1["stages"])
    assert "estimate" not in kc1["total"]
    assert "kiro-cli 추정(calibrated)" not in out.read_text()

    # 행2(C-1): total 지정 + credits>0 — 손계산 정확 일치.
    out2, js2 = tmp_path / "kcal7_2.md", tmp_path / "kcal7_2.json"
    p2 = _run([*base_args, "--out", str(out2), "--json", str(js2),
               "--calibration-total", "60"], cwd=tmp_path)
    assert p2.returncode == 0, p2.stderr
    kc2 = json.loads(js2.read_text())["kiro_calibration"]
    plan = next(s for s in kc2["stages"] if s["stage"] == "plan")
    build_s = next(s for s in kc2["stages"] if s["stage"] == "build")
    assert plan["credits"] == 1.0 and plan["estimate"] == pytest.approx(10.0)
    assert build_s["credits"] == 5.0 and build_s["estimate"] == pytest.approx(50.0)
    assert kc2["total"]["estimate"] == 60.0   # 입력값 그대로

    # 행3(C-11): total 지정 + 전체 credits==0 — 추정 생략 + 사유, exit 0.
    kc_dir0 = tmp_path / "kc0"
    kcbuild.write_shards(kc_dir0, {"2026-08-01": [
        kcbuild.token_record(slot="s0", provider="acp", credits=0.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s0", provider="acp", credits=0.0, ts="2026-08-01T10:10:00+09:00"),
        kcbuild.token_record(slot="s0", provider="acp", credits=0.0, ts="2026-08-01T10:20:00+09:00"),
    ]})
    out3, js3 = tmp_path / "kcal7_3.md", tmp_path / "kcal7_3.json"
    p3 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out3), "--json", str(js3),
               "--kirocrew-usage", str(kc_dir0), "--acp-sessions", str(sess_dir),
               "--acp-session", "sess1", "--slot", "s0", "--calibration-total", "60"],
              cwd=tmp_path)
    assert p3.returncode == 0, p3.stderr
    kc3 = json.loads(js3.read_text())["kiro_calibration"]
    assert "estimate" not in kc3["total"]
    assert "estimate" not in kc3["unclassified"]

    # C-19: total ∈ {0,-1,nan,inf} — 각각 exit 2.
    for bad in ("0", "-1", "nan", "inf"):
        pb = _run([*base_args, "--out", str(out), "--json", str(js),
                   "--calibration-total", bad], cwd=tmp_path)
        assert pb.returncode == 2, f"{bad} 이 exit 2가 아님: {pb.stderr}"


def test_kcal_req008_render_honesty_subagent_and_stage_schema(tmp_path):
    """kcal REQ-008: 정직 문구(C-12)·서브에이전트 표기(C-15)·30% 초과 경고
    (C-16 양성)·[stage_schema] 역할 라벨 적용(C-17) + 절 위치(kirocrew 뒤·
    한계 앞)."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal8")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("아직 미분류"),
        acp_build.turn("STAGE_BEGIN work GLOBAL", [{"name": "use_subagent"}]),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=30.1, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=69.9, ts="2026-08-01T10:10:00+09:00"),
    ]})
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcalprof8"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [stage_schema]
        [[stage_schema.stages]]
        id = "work"
        role = "작업 역할"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1", "--profile", str(prof_path)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    md = out.read_text()

    assert "calibrated" in md and "실측 아님" in md, "C-12: 정직 문구"
    assert "credits(measured)" in md, "C-12: 열 라벨"
    assert "⚠ 서브에이전트 포함" in md, "C-15: 서브에이전트 표기"
    assert "unclassified 비중이 높아" in md, "C-16(양성): 30% 초과 경고"
    assert "작업 역할" in md, "C-17: [stage_schema] role 라벨 적용"
    assert "unclassified" in md, "unclassified 리터럴 행"

    idx_kc = md.index("## kirocrew 사용량 로그")
    idx_cal = md.index("## kiro 하이브리드 캘리브레이션")
    idx_limits = md.index("## 한계 (limits)")
    assert idx_kc < idx_cal < idx_limits, "절 위치: kirocrew < kiro 캘리브레이션 < 한계"


def test_kcal_req008_stage_schema_orders_declared_before_extra_labels(tmp_path):
    """kcal REQ-008(C-17 뒤 배치 절반): [stage_schema]가 "work"만 선언한
    상태에서, 스키마 밖 라벨("extra")이 먼저 등장하고 스키마 라벨("work")이
    나중에 등장해도(등장순이 뒤바뀐 픽스처) 렌더 표에서는 스키마 선언 순이
    이겨 work 행이 extra 행보다 앞선다 — 위 테스트(역할 라벨 적용)와 달리
    "뒤 배치" 자체(등장순이 아니라 스키마 순)를 등장순 역전 픽스처로 검증한다
    (리뷰 fix wave 반영: 기존 테스트는 스키마 라벨이 먼저 등장해 뒤 배치가
    실질 미검증이었다)."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="kcal8c")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("STAGE_BEGIN extra GLOBAL"),   # 스키마 밖 — 등장순 1번째
        acp_build.turn("STAGE_BEGIN work GLOBAL"),     # 스키마 선언 — 등장순 2번째
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
    ]})
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcalprof8c"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [stage_schema]
        [[stage_schema.stages]]
        id = "work"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1", "--profile", str(prof_path)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    cal_section = md.split("## kiro 하이브리드 캘리브레이션")[1]
    assert "| work |" in cal_section and "| extra |" in cal_section
    assert cal_section.index("| work |") < cal_section.index("| extra |"), (
        "스키마 선언 단계(work)가 스키마 밖 라벨(extra)보다 앞서야 한다"
        "(등장순은 extra가 먼저지만 스키마 순이 이긴다)")


def test_kcal_req008_unclassified_30pct_boundary_no_warning(tmp_path):
    """kcal REQ-008(C-16 음성 통제): unclassified 비중이 정확히 30%면 경고가
    없다(30.1%부터 경고 — 위 테스트가 양성 통제)."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal8b")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("아직 미분류"),
        acp_build.turn("STAGE_BEGIN work GLOBAL"),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=30.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=70.0, ts="2026-08-01T10:10:00+09:00"),
    ]})
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "unclassified 비중이 높아" not in out.read_text()


def test_kcal_req009_stats_json_schema_and_attribution(tmp_path):
    """kcal REQ-009: 블록 스키마 전체 키 존재 + attribution=heuristic(rules
    기여) + 렌더 보조 필드(estimate_omitted_reason/warn_unclassified_share/
    has_subagent) 미유입(초과 필드는 직렬화에서 제외)."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal9")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [
        acp_build.turn("아무 지시", [{"name": "shell", "command": "npm run build"}]),
    ], created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=5.0, ts="2026-08-01T10:00:00+09:00"),
    ]})
    prof_path = tmp_path / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcalprof9"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [marker_sets.acpset]
        rules = [ {stage = "build", cmd_contains = ["npm run build"]} ]

        [segmentation]
        acp_marker_set = "acpset"
        """))
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
              "--acp-session", "sess1", "--slot", "s1", "--profile", str(prof_path)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    kc = json.loads(js.read_text())["kiro_calibration"]
    for key in ("attribution", "estimate_basis", "session_id", "slot", "n_turns",
               "n_skipped_lines", "n_unknown_kind", "n_skipped_meta",
               "calibration_total", "stages", "unclassified", "total"):
        assert key in kc, key
    assert kc["attribution"] == "heuristic"
    assert kc["estimate_basis"] == "calibrated"
    for extra in ("estimate_omitted_reason", "warn_unclassified_share"):
        assert extra not in kc, f"{extra} 는 렌더 보조 필드 — stats.json에서 제외돼야 함"
    assert all("has_subagent" not in s for s in kc["stages"])
    assert "has_subagent" not in kc["unclassified"] and "has_subagent" not in kc["total"]
    assert kc["stages"][0]["share"] == 1.0   # share는 원시 비율(0~1) — 표만 정수%


def test_kcal_req010_dependency_and_semantic_checks_exit2(tmp_path):
    """kcal REQ-010(C-8): ①~⑥ 6종 위반 각 개별 exit 2 + 사유(⑤는 슬롯 목록)."""
    db, led, out, _ = _min_fixture(tmp_path, prefix="kcal10")
    sess_dir = tmp_path / "acp"
    acp_build.write_session(sess_dir, "sess1", [acp_build.turn("1")],
                            created_at=_T0, updated_at=_T1)
    kc_dir = tmp_path / "kc"
    kcbuild.write_shards(kc_dir, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
    ]})

    # ① --no-kirocrew × CLI --acp-sessions 모순.
    p1 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--no-kirocrew", "--acp-sessions", str(sess_dir)], cwd=tmp_path)
    assert p1.returncode == 2 and "Traceback" not in p1.stderr
    assert "--no-kirocrew" in p1.stderr and "--acp-sessions" in p1.stderr

    # ② acp_sessions 소스 없이 --slot 지정.
    p2 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--slot", "s1"], cwd=tmp_path)
    assert p2.returncode == 2 and "Traceback" not in p2.stderr

    # ③ --acp-sessions 지정 + --slot 미지정.
    p3 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir)],
              cwd=tmp_path)
    assert p3.returncode == 2 and "Traceback" not in p3.stderr

    # ④ kirocrew 소스 부재(자동 탐지도 없음 — conftest autouse KIROCREW_HOME 격리).
    p4 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--acp-sessions", str(sess_dir), "--slot", "s1"], cwd=tmp_path)
    assert p4.returncode == 2 and "Traceback" not in p4.stderr
    assert "kirocrew" in p4.stderr

    # ⑤ 슬롯 부재 — 원장 슬롯 목록 노출.
    p5 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(kc_dir), "--acp-sessions", str(sess_dir),
               "--slot", "no-such-slot"], cwd=tmp_path)
    assert p5.returncode == 2 and "Traceback" not in p5.stderr
    assert "s1" in p5.stderr

    # ⑥ --acp-sessions 경로 부재.
    p6 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out),
               "--kirocrew-usage", str(kc_dir),
               "--acp-sessions", str(tmp_path / "does-not-exist"), "--slot", "s1"],
              cwd=tmp_path)
    assert p6.returncode == 2 and "Traceback" not in p6.stderr


def test_kcal_req011_byte_identical(tmp_path):
    """kcal REQ-011: 신규 옵션 전부 미지정 시 기존 골든과 byte 동일 + stderr
    빈 문자열 + stats.json에 kiro_calibration 키 부재(test_kc_req007 방식)."""
    build.reset_rng()
    conv = build.bedrock_conv()
    db, led, out, js = (tmp_path/"k.sqlite3", tmp_path/"l.jsonl",
                        tmp_path/"r.md", tmp_path/"r.json")
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js)],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert p.stderr == "", "신규 옵션 미지정 시 stderr도 byte 동일(빈 문자열)이어야 한다"
    golden = (GOLDEN / "kiro-stats.demo.md").read_text()
    assert out.read_text() == golden, "신규 옵션 미지정 시 기존 골든과 byte 동일해야 한다"
    assert "kiro_calibration" not in json.loads(js.read_text())


def test_kcal_req012_paths_key_and_no_kirocrew_merge_exclusion(tmp_path):
    """kcal REQ-012: [paths] acp_sessions 상대경로 해석 + --no-kirocrew가
    kirocrew_usage와 동일하게 acp_sessions도 병합 제외한다."""
    db, led, out, js = _min_fixture(tmp_path, prefix="kcal12")
    prof_dir = tmp_path / "profdir12"
    prof_dir.mkdir()
    rel_acp = prof_dir / "rel-acp"
    rel_kc = prof_dir / "rel-kc"
    acp_build.write_session(rel_acp, "sess1", [acp_build.turn("1"), acp_build.turn("2")],
                            created_at=_T0, updated_at=_T1)
    kcbuild.write_shards(rel_kc, {"2026-08-01": [
        kcbuild.token_record(slot="s1", provider="acp", credits=1.0, ts="2026-08-01T10:00:00+09:00"),
        kcbuild.token_record(slot="s1", provider="acp", credits=2.0, ts="2026-08-01T10:10:00+09:00"),
    ]})
    prof_path = prof_dir / "p.toml"
    prof_path.write_text(textwrap.dedent("""\
        name = "kcal12prof"
        default_reps = [1]
        n = 1
        run_id_template = "{arm}-n{n}-r{rep}"

        [paths]
        kirocrew_usage = "rel-kc"
        acp_sessions = "rel-acp"
        """))

    # (a) [paths] 상대경로가 TOML 기준으로 해석돼 활성화된다(CLI는 --acp-session/
    # --slot만 보탠다).
    p = _run(["--db", str(db), "--ledger", str(led), "--out", str(out), "--json", str(js),
              "--profile", str(prof_path), "--acp-session", "sess1", "--slot", "s1"],
             cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    stats = json.loads(js.read_text())
    assert stats["kiro_calibration"]["session_id"] == "sess1"

    # (b) --no-kirocrew + [paths] acp_sessions → 병합 제외(침묵 억제), exit 0.
    out2, js2 = tmp_path / "kcal12b.md", tmp_path / "kcal12b.json"
    p2 = _run(["--db", str(db), "--ledger", str(led), "--out", str(out2), "--json", str(js2),
               "--profile", str(prof_path), "--no-kirocrew"], cwd=tmp_path)
    assert p2.returncode == 0, p2.stderr
    stats2 = json.loads(js2.read_text())
    assert "kiro_calibration" not in stats2 and "kirocrew" not in stats2


# ---------------------------------------------------------- 문서 게이트 (Task 4)

DOCS = REPO / "docs"


def test_kcal_req013_docs_methodology():
    """kcal REQ-013: 해설서(docs/kiro-calibration-methodology.md)가 존재하고
    수용기준의 핵심 문자열(calibrated·실측 아님·서브에이전트·30%·프레임 보존·
    GetUsageLimits)을 포함한다."""
    path = DOCS / "kiro-calibration-methodology.md"
    assert path.exists(), f"{path} 가 없습니다"
    text = path.read_text()
    for needle in ("calibrated", "실측 아님", "서브에이전트", "30%",
                   "프레임 보존", "GetUsageLimits"):
        assert needle in text, f"methodology 문서에 '{needle}' 문자열이 없습니다"
    # 실증 수치 인용(design §배경 4/5/6) — 재조사 불요 수치가 문서에도 보존돼야 한다.
    for needle in ("0.3111", "1.3713", "0.7100", "0.3182"):
        assert needle in text, f"methodology 문서에 실증 수치 '{needle}'이 없습니다"


def test_kcal_req014_docs_tutorial():
    """kcal REQ-014: 초급 튜토리얼(docs/kiro-calibration-tutorial.md)이
    전제 절(README 참조)·명령 블록·FAQ 절을 갖춘 자기완결 문서다."""
    path = DOCS / "kiro-calibration-tutorial.md"
    assert path.exists(), f"{path} 가 없습니다"
    text = path.read_text()
    assert "README.md" in text, "튜토리얼에 token-stats 설치 안내(README.md 참조)가 없습니다"
    assert "kiro-cli whoami" in text, "튜토리얼에 kiro-cli 로그인 확인 명령이 없습니다"
    assert "kirocrew" in text
    assert "FAQ" in text, "튜토리얼에 FAQ 절이 없습니다"
    assert "```" in text, "튜토리얼에 복붙 가능한 명령 블록이 없습니다"
    # 실제 CLI 옵션명 그대로(cli_kiro.py 정본) — 복붙 가능성 게이트.
    for opt in ("--acp-sessions", "--acp-session", "--slot", "--calibration-total"):
        assert opt in text, f"튜토리얼 명령 예시에 실제 옵션 '{opt}'이 없습니다"
    assert "Credits:" in text, "튜토리얼에 kiro-cli footer의 Credits: 읽는 법이 없습니다"


def test_kcal_req015_docs_contracts():
    """kcal REQ-015: guide.md §12·profile-schema.md·stats-json-contract.md·
    README.md의 계약 동기화 + 기존 attribution 4종 표 불변."""
    guide = (DOCS / "guide.md").read_text()
    assert "## 12." in guide, "guide.md에 신규 §12 절이 없습니다"
    assert "kiro-calibration-methodology.md" in guide
    assert "kiro-calibration-tutorial.md" in guide

    profile_schema = (DOCS / "profile-schema.md").read_text()
    assert "acp_sessions" in profile_schema
    assert "acp_marker_set" in profile_schema
    # after_turn의 ACP 의미(Prompt 인덱스) 차이가 profile-schema에 명시돼야 한다.
    assert "Prompt" in profile_schema

    contract = (DOCS / "stats-json-contract.md").read_text()
    assert "kiro_calibration" in contract
    assert "estimate_basis" in contract
    assert "calibrated" in contract
    # 기존 attribution 4종 표는 불변 — 4개 값 어휘가 그대로 남아 있어야 한다.
    assert "### attribution 값 어휘 (4종)" in contract
    for value in ("`measured`", "`heuristic`", "`approx`", "`llm`"):
        assert value in contract, f"attribution 4종 표에서 {value}가 사라졌습니다"

    readme = (REPO / "README.md").read_text()
    assert "kiro-calibration-methodology.md" in readme or "kiro 하이브리드 캘리브레이션" in readme
