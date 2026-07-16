"""stage-stats — 단계 구분자 기반 토큰 통계."""
import argparse
import sys
from pathlib import Path

from tokenstats.core.profile import ProfileNotFound, builtin_names, load_profile
from tokenstats.stage.render import build_report


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="stage-stats",
        description="명시적 단계 구분자(LEGACY_STAGE_BEGIN) 기반 단계별 토큰 통계 + 마커-증거 대사")
    ap.add_argument("--runs", required=True, type=Path, help="run 디렉터리들의 부모")
    ap.add_argument("--endpoints", required=True, type=Path, help="endpoints.json")
    ap.add_argument("--sut", required=True, type=Path, help="SUT 소스 루트 (method_sizes용)")
    ap.add_argument("--out", required=True, type=Path, help="리포트 md 출력 경로")
    ap.add_argument("--json", type=Path, default=None, help="stats.json 출력 경로")
    ap.add_argument("--profile", default=None,
                    help=f"프로파일 이름({', '.join(builtin_names())}) 또는 TOML 경로")
    ap.add_argument("--reps", nargs="+", type=int, default=None,
                    help="프로파일 default_reps를 덮어쓴다")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    try:
        profile = load_profile(args.profile)
    except ProfileNotFound as e:
        print(str(e), file=sys.stderr)
        return 2
    reps = args.reps or profile.default_reps
    report, warnings = build_report(
        runs=args.runs, endpoints=args.endpoints, sut=args.sut,
        profile=profile, reps=reps)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report)
    print(f"written: {args.out}")
    if warnings:
        print("WARNING missing:", warnings, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
