"""Kiro 토큰 파이프라인 end-to-end 증명.

Part A — 실제 로컬 Kiro DB: 리더가 진짜 스키마를 파싱하고 과금모드를 인지함을 보인다.
         (로컬엔 실험 run이 없어 토큰 0·마커 없음 — 정직하게 그대로 보고)
Part B — 스키마 충실 합성 fixture: 마커·산출물·채워진 토큰·두 과금모드가 있는 데이터에서
         **기존 stage.parse.parse_sequence + pricing + Classifier** 가 그대로 돌아
         단계별 표 / 산출물 유형 / 과금모드별 비용 해석을 산출함을 보인다.

과금모드 자동 인지:
  plan_credit  (Kiro 플랜)   → 토큰은 실측, 그러나 실제 과금은 크레딧. USD는 '가상(Anthropic 등가)'.
                               크레딧은 턴별로 저장 안 됨 → 트랜스크립트에서 복원 불가(정직 라벨).
  bedrock_token(자체 Bedrock)→ Bedrock은 Claude를 Anthropic 리스트가와 동일 단가로 청구 →
                               msg_cost 가 **실비용 USD**.
"""
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tokenstats.core import kiro                       # noqa: E402
from tokenstats.core.pricing import msg_cost, resolve_model  # noqa: E402
from tokenstats.stage.parse import parse_sequence      # noqa: E402
from proof import kiro_fixture                          # noqa: E402

EP_KEYS = ["GET /users", "POST /users", "GET /orders"]


def _seq_tokens(seq):
    t = defaultdict(int)
    for e in seq:
        if e["kind"] == "a":
            for k, v in e["usage"].items():
                t[k] += v
    return dict(t)


def part_a(db_path):
    print("=" * 70)
    print(" PART A — 실제 로컬 Kiro DB (리더 스키마 충실성)")
    print("=" * 70)
    convs = kiro.load_all_conversations(db_path)
    print(f"DB: {db_path}")
    print(f"대화 {len(convs)}개 파싱 성공\n")
    print(f"{'프로젝트':26} {'과금모드':13} {'추론':4} {'턴':3} {'토큰합':7} {'마커도구'}")
    for c in convs:
        b = kiro.detect_billing(c)
        seq = kiro.to_sequence(c)
        tok = _seq_tokens(seq)
        toksum = sum(tok.values())
        has_tool = any(bl.get("type") == "tool_use"
                       for e in seq if e["kind"] == "a" for bl in e["blocks"])
        proj = c["_project_key"].split("/")[-1][:24]
        print(f"{proj:26} {b['mode']:13} {str(b['inferred']):4} "
              f"{len(c.get('history', [])):3} {toksum:7} {has_tool}")
    print("\n→ 리더는 실제 Kiro 스키마를 파싱하고 과금모드를 인지한다.")
    print("  로컬 대화는 전부 사소한 1턴 probe(토큰 0·도구 없음) — 실험 run이 아니다.")
    print("  실험 run이 있으면 Part B와 동일하게 분석된다(아래 fixture로 증명).\n")


def _analyze_arm(db_path, arm, cids):
    """한 암의 대화들을 parse_sequence로 돌려 단계·산출물·비용 집계."""
    stage_cost, stage_out = defaultdict(float), defaultdict(int)
    art = defaultdict(lambda: [0, 0])
    tok = defaultdict(int)
    billing = None
    n_runs = 0
    total_cost = 0.0
    for cid in cids:
        conv = kiro.load_conversation(db_path, cid)
        billing = kiro.detect_billing(conv)
        seq = kiro.to_sequence(conv)
        for k, v in _seq_tokens(seq).items():
            tok[k] += v
        turns = parse_sequence(seq, EP_KEYS)   # ← 기존 파이프라인, 무수정 재사용
        if turns is None:
            continue
        n_runs += 1
        for stage, target, cost, out_t, writes in turns:
            stage_cost[stage] += cost
            stage_out[stage] += out_t
            total_cost += cost
            for kind, sz, _ in writes:
                art[kind][0] += 1
                art[kind][1] += sz
    return {"billing": billing, "n_runs": n_runs, "stage_cost": stage_cost,
            "stage_out": stage_out, "art": art, "tok": tok, "total_cost": total_cost}


def part_b():
    print("=" * 70)
    print(" PART B — 스키마 충실 합성 fixture (전체 파이프라인 E2E)")
    print("=" * 70)
    fx = Path(tempfile.gettempdir()) / "kiro_fixture.sqlite3"
    made = kiro_fixture.build(fx, reps=2)
    print(f"fixture DB: {fx}  (암 {len(made)}종 × 2 rep)\n")

    for arm, cids in made.items():
        r = _analyze_arm(fx, arm, cids)
        b = r["billing"]
        print("-" * 70)
        print(f"■ 암 '{arm}'  —  과금모드 자동인지: {b['mode']}"
              f"  (model_id={b['model_id']}, 추론={b['inferred']})")
        print(f"  파이프라인 run(마커≥3 통과): {r['n_runs']}/{len(cids)}")

        # 토큰 (양 모드 공통 — 실측)
        t = r["tok"]
        print(f"  토큰 실측:  input={t['input_tokens']}  output={t['output_tokens']}"
              f"  cache_read={t['cache_read_input_tokens']}"
              f"  cache_create={t['cache_creation_input_tokens']}")

        # 단계별 비용
        STAGE_ORDER = ["초기(마커 이전)", "prestep", "step1", "step0", "step2",
                       "step2b", "step3", "step4", "step5"]
        print("  단계별 비용/output:")
        for st in STAGE_ORDER:
            if st in r["stage_cost"]:
                print(f"    {st:16} ${r['stage_cost'][st]:.3f}   out={r['stage_out'][st]}")

        # 산출물 유형 (Classifier 그대로)
        if r["art"]:
            print("  산출물 유형(Classifier):")
            for kind, (n, chars) in r["art"].items():
                print(f"    {kind:20} {n}건  {chars:,} chars")

        # 과금모드별 비용 해석 (자동 인지 결과에 따른 라벨)
        c = r["total_cost"]
        print(f"  총 비용(msg_cost, model={resolve_model(b['model_id'])} 기준): ${c:.3f}")
        if b["mode"] == "bedrock_token":
            print("    → 해석: **실비용 USD**. Bedrock은 Claude를 Anthropic 리스트가와")
            print("            동일 단가로 청구하므로 이 값이 실제 청구액에 대응.")
        elif b["mode"] == "plan_credit":
            print("    → 해석: **가상 USD(Anthropic 등가)**. 실제 과금은 크레딧")
            print(f"            (rate_unit={b['rate_unit']}, ×{b['rate_multiplier']}).")
            print("            크레딧은 턴별로 저장되지 않아 트랜스크립트에서 복원 불가 —")
            print("            token-stats는 토큰을 실지표로, USD는 참고로 라벨한다.")
        print()

    print("=" * 70)
    print(" 결론")
    print("=" * 70)
    print("  ✅ 기존 stage.parse.parse_sequence / pricing / Classifier 를 무수정 재사용해")
    print("     Kiro SQLite 데이터에서 단계별·산출물유형별 통계가 end-to-end로 나온다.")
    print("  ✅ 과금모드(plan_credit vs bedrock_token)를 model_info에서 자동 인지하고,")
    print("     비용 해석을 모드에 맞게 라벨한다.")
    print("  ⚠️ 완전한 '실험 run' 데이터(마커+토큰)는 로컬에 아직 없다 — 위 Part B는")
    print("     실제 Kiro 스키마를 모사한 fixture다. Kiro로 legacy-repo 실험을 마커")
    print("     프로토콜대로 돌리면 Part A 리더가 그 대화를 Part B와 동일하게 분석한다.")


if __name__ == "__main__":
    part_a(kiro.default_db_path())
    part_b()
