"""tokenstats-ledger — Claude Code 트랜스크립트에서 run 원장(run_ledger.jsonl) 생성.

token-stats의 `--ledger` 입력을 하네스 없이 만든다 (REQ-037). 사용자는
runs/<run_id>/transcript.jsonl 레이아웃만 준비하면 된다 — 회계 규칙(dedup,
유닛 분리, 비용 계산)은 이 도구가 안다. 스키마 계약: docs/ledger-contract.md.

종료코드: 0 = 생성 완료 / 2 = 입력 문제(경로 부재, run_id 파싱 실패, 중복 run_id).
"""
import argparse
import json
import sys
from pathlib import Path

from tokenstats.core.ledger_gen import LedgerGenError, generate_rows, parse_run_id
from tokenstats.core.cli_paths import exit2_if_outdir
from tokenstats.core.version import tokenstats_version
from tokenstats.core.profile import ProfileError, builtin_names, load_profile


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="tokenstats-ledger",
        description="Claude Code 세션 트랜스크립트에서 run_ledger.jsonl을 생성한다")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--runs", type=Path,
                     help="run 디렉터리들의 부모 — transcript.jsonl이 있는 모든 run을 처리")
    src.add_argument("--run", type=Path, help="run 디렉터리 하나만 처리")
    ap.add_argument("--out", required=True, type=Path, help="원장 jsonl 출력 경로 (append)")
    ap.add_argument("--run-id-template", default="{arm}-n{n}-r{rep}",
                    help="run 디렉터리 이름에서 arm/n/rep를 역파싱할 템플릿 (기본: %(default)s)")
    ap.add_argument("--arm", default=None, help="템플릿 파싱 대신 직접 지정 (--run 전용)")
    ap.add_argument("--n", type=int, default=None, help="직접 지정 (--run 전용)")
    ap.add_argument("--rep", type=int, default=None, help="직접 지정 (--run 전용)")
    ap.add_argument("--profile", default=None,
                    help=f"가격표([pricing])를 읽을 프로파일 — 이름({', '.join(builtin_names())}) "
                         "또는 TOML 경로. 생략 시 기본 가격표")
    ap.add_argument("--replace", action="store_true",
                    help="원장에 같은 run_id 행이 이미 있으면 교체 (기본: 중복 거부)")
    return ap.parse_args(argv)


def _collect_run_dirs(args) -> list[Path]:
    def has_source(d: Path) -> bool:
        return (d / "transcript.jsonl").exists() or bool(list(d.glob(f"{d.name}_*.json")))

    if args.run:
        if not args.run.is_dir() or not has_source(args.run):
            raise LedgerGenError(
                f"--run 에 transcript.jsonl 도 스테이지 결과 json 도 없습니다: {args.run}")
        return [args.run]
    if not args.runs.is_dir():
        raise LedgerGenError(f"--runs 경로가 디렉터리가 아닙니다: {args.runs}")
    dirs = sorted(d for d in args.runs.iterdir() if d.is_dir() and has_source(d))
    if not dirs:
        raise LedgerGenError(
            f"--runs 아래에 트랜스크립트/스테이지 결과를 가진 run 디렉터리가 없습니다: {args.runs}")
    return dirs


def main(argv=None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    if exit2_if_outdir("tokenstats-ledger", ("--out", args.out)):
        return 2
    pricing = None
    if args.profile:
        try:
            pricing = load_profile(args.profile).pricing
        except ProfileError as e:
            print(str(e), file=sys.stderr)
            return 2
    if (args.arm or args.n is not None or args.rep is not None) and not args.run:
        print("--arm/--n/--rep 직접 지정은 --run 모드 전용입니다.", file=sys.stderr)
        return 2

    try:
        run_dirs = _collect_run_dirs(args)
        all_rows, new_ids = [], []
        for d in run_dirs:
            run_id = d.name
            # usability REQ-017: transcript 와 스테이지 결과가 공존하면 transcript 를
            # 우선해 세그먼트 분해가 사라진다 — 조용히 넘기지 않고 알린다(동작 불변).
            if (d / "transcript.jsonl").exists() and list(d.glob(f"{run_id}_*.json")):
                print(f"주의: {run_id}: transcript.jsonl 과 스테이지 결과 json 이 "
                      "공존합니다 — 트랜스크립트를 우선하므로 재생성 원장은 "
                      "main/total 구조가 되고 스테이지 파일의 세그먼트 분해는 "
                      "반영되지 않습니다.", file=sys.stderr)
            if args.run and args.arm is not None:
                if args.n is None or args.rep is None:
                    raise LedgerGenError("--arm 을 직접 지정하면 --n/--rep 도 함께 지정해야 합니다.")
                ident = {"arm": args.arm, "n": args.n, "rep": args.rep}
            else:
                ident = parse_run_id(run_id, args.run_id_template)
            kwargs = {"pricing": pricing} if pricing else {}
            all_rows += generate_rows(d, run_id, ident["arm"], ident["n"], ident["rep"],
                                      **kwargs)
            new_ids.append(run_id)
    except LedgerGenError as e:
        print(str(e), file=sys.stderr)
        return 2

    existing = []
    if args.out.exists():
        existing = [json.loads(line) for line in args.out.read_text().splitlines()
                    if line.strip()]
        dup = sorted({r["run_id"] for r in existing} & set(new_ids))
        if dup and not args.replace:
            print(f"원장에 이미 있는 run_id 입니다: {', '.join(dup)} — "
                  "교체하려면 --replace 를 지정하십시오.", file=sys.stderr)
            return 2
        if dup:
            existing = [r for r in existing if r["run_id"] not in set(new_ids)]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w") as fh:
        for r in existing + all_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"written: {args.out} (run {len(new_ids)}건, 행 {len(all_rows)}건 추가)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
