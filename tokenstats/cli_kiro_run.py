"""kiro-run — 실험 러너 CLI. --dry-run(가짜 invoker, 크레딧 0) / 실런(--yes 비용 게이트)."""
import argparse

from tokenstats.core.cli_paths import exit2_if_outdir
from tokenstats.core.version import tokenstats_version
import json
import sys
from pathlib import Path

from tokenstats.runner.experiment import load_experiment, ExperimentError
from tokenstats.runner.endpoints import select_endpoints
from tokenstats.runner.orchestrator import run_experiment
from tokenstats.runner.kiro_runner import default_invoker, InvokerResult
from tokenstats.runner.ledger_writer import write_ledger, DEFAULT_LEDGER_NAME


def _fake_invoker(cmd, cwd, timeout_s):
    """--dry-run: 마커+크레딧 없이 최소 응답(크레딧 0, 실제 호출 없음)."""
    run_id = next((a.split()[-1] for a in [cmd[2]] if "RUN_ID" in a), "dry")
    return InvokerResult(f"RUN_ID {run_id}\ndry-run\n", "", 0, False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kiro-run")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    ap.add_argument("--experiment", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--sut", required=True)
    ap.add_argument("--endpoints", required=True)
    ap.add_argument("--n", default="n8")
    ap.add_argument("--out")
    ap.add_argument("--work-root", default=None)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args(argv)
    if exit2_if_outdir("kiro-run", ("--out", args.out)):
        return 2

    # 입력 검증 (REQ-020)
    for label, path in [("--sut", args.sut), ("--db", args.db),
                        ("--experiment", args.experiment), ("--endpoints", args.endpoints)]:
        if not Path(path).exists():
            print(f"{label} 경로 없음: {path}", file=sys.stderr); return 2
    try:
        exp = load_experiment(args.experiment)
        endpoints = select_endpoints(args.endpoints, key=args.n)
    except (ExperimentError, json.JSONDecodeError, KeyError) as e:
        print(f"설정/엔드포인트 로드 실패: {e}", file=sys.stderr); return 2

    # 정직한 생략 공시(generalization REQ-004b/005 선례와 대칭, 코드 품질 리뷰):
    # [markers].stages 미선언이면 prompt_builder가 단계 지시 절을 조용히 생략하므로,
    # 그 사실을 stderr에 남겨 "마커가 왜 안 찍혔는지" 원인에서 먼 증상만 보는 것을 막는다.
    if not exp.markers.stages:
        print("[markers].stages 미선언 — 프롬프트에서 단계 마커 지시를 생략합니다.",
              file=sys.stderr)

    n_runs = len(exp.arms) * args.reps
    # 비용 게이트 (REQ-019) — 실런만
    if not args.dry_run:
        est = n_runs * exp.est_credits_per_run
        print(f"실 kiro-cli 실런: {n_runs} 런(암 {len(exp.arms)}×rep {args.reps}). "
              f"예상 크레딧 {est*0.5:.2f}~{est*1.5:.2f} (±50%).", file=sys.stderr)
        if not args.yes:
            print("실행하려면 --yes 를 주십시오. (미확인 게이트)", file=sys.stderr)
            return 3

    invoker = _fake_invoker if args.dry_run else default_invoker
    work_root = args.work_root or str(Path(args.sut).parent / ".kiro_run_work")
    Path(work_root).mkdir(exist_ok=True)
    bundle = run_experiment(exp, endpoints, args.db, args.sut, work_root, invoker=invoker,
                            reps=args.reps)
    out = Path(args.out) if args.out else Path.cwd() / DEFAULT_LEDGER_NAME
    write_ledger(bundle["rows"], out)
    print(f"written: {out}", file=sys.stderr)
    n_fail = len(bundle["failures"])
    rate = (n_fail / n_runs) if n_runs else 0.0
    print(f"runs: {n_runs}  failures: {n_fail} ({rate:.0%})  "
          f"warnings: {len(bundle['warnings'])}", file=sys.stderr)   # 실패율(REQ-018, 리뷰 I10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
