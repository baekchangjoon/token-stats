"""kiro-stats — Kiro CLI 대화 + run_ledger 분석.

원장(run_ledger.jsonl)과 Kiro SQLite(conversations_v2)를 conversation_id로
조인하고, 대표 대화의 과금모드를 판정한 뒤 원장뷰·마커뷰 두 분석기를 돌려
리포트 md와 stats.json을 낸다. `--endpoints` 없이도 동작하되(REQ-012) 그
사실을 limits에 명시적으로 남긴다 — 조용한 생략 금지.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from tokenstats.core.ledger import load_ledger
from tokenstats.core import kiro
from tokenstats.kiro import ledger_join, ledger_view, marker_view, report, stats_json


def _parse(argv):
    ap = argparse.ArgumentParser(prog="kiro-stats",
                                 description="Kiro CLI 대화+원장 단계/과금/산출물 분석")
    ap.add_argument("--db", required=True, type=Path, help="Kiro SQLite (conversations_v2)")
    ap.add_argument("--ledger", required=True, type=Path, help="run_ledger.jsonl")
    ap.add_argument("--out", required=True, type=Path, help="리포트 md 출력 경로")
    ap.add_argument("--json", type=Path, default=None, help="stats.json 출력 경로")
    ap.add_argument("--endpoints", type=Path, default=None,
                    help="endpoints.json (생략 시 EP 교차보정 비활성 — limits에 표기)")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse(argv if argv is not None else sys.argv[1:])
    # REQ-015: 입력 경로 부재 → exit 2 + 어느 경로가 왜 실패했는지.
    for label, p in (("--db", args.db), ("--ledger", args.ledger)):
        if not p.exists():
            print(f"{label} 경로가 없습니다: {p}", file=sys.stderr)
            return 2
    # REQ-015: --endpoints는 생략(None)이면 REQ-012 한계 표기로 진행하지만, 값이
    # 주어졌는데 그 경로가 없으면 조용히 무시하지 않고 exit 2(--db/--ledger와 동일 취급).
    if args.endpoints is not None and not args.endpoints.exists():
        print(f"--endpoints 경로가 없습니다: {args.endpoints}", file=sys.stderr)
        return 2
    try:
        rows = load_ledger(args.ledger)
        units, warnings = ledger_join.join(rows, args.db)
    except ledger_join.JoinError as e:
        print(f"조인 실패: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"--ledger JSONL 파싱 실패: {args.ledger} ({e})", file=sys.stderr)
        return 2
    except sqlite3.Error as e:
        print(f"--db SQLite 손상/형식 아님: {args.db} ({e})", file=sys.stderr)
        return 2

    # REQ-015(전체 불일치): 조인된 대화가 0건이면 분석할 것이 없다 — exit 2.
    # (부분 불일치는 join()이 이미 warnings에 남기고 나머지로 계속한다.)
    if not any(u["conversation"] for u in units):
        print("조인된 대화 0건: 모든 conversation_id가 SQLite에 없습니다", file=sys.stderr)
        return 2

    # 대표 대화로 billing 판정 (조인된 첫 conversation) — REQ-016: 없으면 unknown.
    conv0 = next((u["conversation"] for u in units if u["conversation"]), None)
    billing = kiro.detect_billing(conv0) if conv0 else {"mode": "unknown"}

    ep_keys = []
    if args.endpoints is not None:
        try:
            ep_data = json.loads(args.endpoints.read_text())
        except json.JSONDecodeError as e:
            print(f"--endpoints JSON 파싱 실패: {args.endpoints} ({e})", file=sys.stderr)
            return 2
        ep_keys = [f"{e['method']} {e['path']}" for e in ep_data.get("n8", [])]

    convs = [u["conversation"] for u in units if u["conversation"]]
    lv = ledger_view.build(units, billing)
    mv = marker_view.build(convs, billing, ep_keys)

    limits = report.collect_limits(billing)
    if args.endpoints is None:
        # REQ-012: --endpoints 미제공 시 EP 교차보정이 비활성임을 조용히 생략하지 않는다.
        limits.append({"code": "ep_cross_correction_disabled",
                       "message": "--endpoints 미제공 — EP 교차보정 비활성"})

    stats = stats_json.build(dataset={"db": str(args.db), "ledger": str(args.ledger)},
                             billing=billing, ledger_v=lv, marker_v=mv,
                             warnings=warnings, limits=limits)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report.build(stats))
    print(f"written: {args.out}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(stats, ensure_ascii=False, indent=2))
        print(f"written: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
