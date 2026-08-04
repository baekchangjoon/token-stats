"""stage-stats — 단계 구분자 기반 토큰 통계."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from tokenstats.core.cli_paths import (apply_profile_paths, exit2_if_missing,
                                       exit2_if_outdir)
from tokenstats.core.version import tokenstats_version
from tokenstats.core.dataset import SelectionEmpty, check_selection, discover_arms
from tokenstats.core.endpoints import EndpointsFormatError, load_endpoints
from tokenstats.core.profile import Cell, Profile, ProfileError, builtin_names, load_profile
from tokenstats.segment.consume import BoundariesError
from tokenstats.stage.render import build_report, limits_text

_AUTODETECT_NOTE = (
    "> **--profile 미지정 — 자동탐지 모드.** `--runs`에 실재하는 arm·rep만으로 셀을 "
    "구성했습니다. 다음 판정은 데이터만으로 유도할 수 없어 **보류**합니다:\n"
    ">   - 프리번들(pack_based) 수행 정상 판정 — 대사(reconciliation)에서 "
    "'△ 프리번들 수행(정상)'을 내지 않습니다(항상 마커/증거 그대로 판정).\n"
    ">   - 미측정 셀 WARNING — 부재로부터 '측정 의도'를 추론하지 않으므로, "
    "실재하는 arm만 셀로 보이고 없는 arm은 아예 나타나지 않습니다.\n"
    ">   - 열 순서·표시 라벨 — 발견된 arm 이름 알파벳순으로 대체했습니다.\n"
    ">\n"
    "> 정확한 판정이 필요하면 `--profile`로 내장 프로파일"
    f"({', '.join(builtin_names())}) 또는 TOML 경로를 지정하십시오.\n\n"
)


def _autodetect_profile(runs: Path, reps: list[int]) -> Profile:
    """`--profile` 생략 시의 폴백. 실재하는 arm만 셀로 선언한다 — REQ-008.

    template_like/pack_based는 데이터로부터 유도할 수 없는 실험 설계자의 의도이므로
    항상 False로 둔다(§profile.py 모듈독스트링 참고) — 즉 대사(reconciliation)의
    '△ 프리번들 수행(정상)' 판정이 나오지 않는다. 이것도 보류 항목 중 하나다.
    """
    found = discover_arms(runs, reps)
    if not found:
        return Profile(name="(autodetect)", cells=[], default_reps=reps, n=0,
                       run_id_template="{arm}-n{n}-r{rep}")
    n_mode = Counter(c.most_common(1)[0][0] for c in found.values()).most_common(1)[0][0]
    cells = [Cell(label=arm, arm=arm, model="", topology="",
                  template_like=False, pack_based=False)
             for arm in sorted(found) if n_mode in found[arm]]
    return Profile(name="(autodetect)", cells=cells, default_reps=reps, n=n_mode,
                   run_id_template="{arm}-n{n}-r{rep}")


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="stage-stats",
        description="명시적 단계 구분자(마커) 기반 단계별 토큰 통계 + 마커-증거 대사")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    ap.add_argument("--runs", type=Path, default=None, help="run 디렉터리들의 부모")
    ap.add_argument("--endpoints", type=Path, default=None,
                    help="endpoints.json — 생략 시 EP 교차보정·C′ 뷰가 사유와 함께 생략")
    ap.add_argument("--sut", type=Path, default=None,
                    help="SUT 소스 루트 (method_sizes용) — 생략 시 C′ 뷰가 사유와 함께 생략")
    ap.add_argument("--out", type=Path, default=None, help="리포트 md 출력 경로")
    ap.add_argument("--json", type=Path, default=None, help="stats.json 출력 경로")
    ap.add_argument("--profile", default=None,
                    help=f"프로파일 이름({', '.join(builtin_names())}) 또는 TOML 경로")
    ap.add_argument("--reps", nargs="+", type=int, default=None,
                    help="프로파일 default_reps를 덮어쓴다")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    # usability REQ-013: [paths] 병합·필수 검증은 경로 존재 검사·autodetect 이전.
    autodetect_mode = args.profile is None
    profile = None
    if not autodetect_mode:
        try:
            profile = load_profile(args.profile)
        except ProfileError as e:
            print(str(e), file=sys.stderr)
            return 2
        apply_profile_paths(args, profile,
                            ["runs", "endpoints", "sut", "out", "json"])
    if exit2_if_missing(args, ["runs", "out"], "stage-stats"):
        return 2
    if exit2_if_outdir("stage-stats", ("--out", args.out), ("--json", args.json)):
        return 2
    # REQ-011: 입력 경로 부재·손상 → exit 2 + 어느 경로가 왜 실패했는지.
    for label, p in (("--runs", args.runs), ("--endpoints", args.endpoints),
                     ("--sut", args.sut)):
        if p is not None and not p.exists():
            print(f"{label} 경로가 없습니다: {p}", file=sys.stderr)
            return 2
    if not args.runs.is_dir():
        print(f"--runs 경로가 디렉터리가 아닙니다: {args.runs}", file=sys.stderr)
        return 2
    if args.endpoints:
        try:
            load_endpoints(args.endpoints)
        except json.JSONDecodeError as e:
            print(f"--endpoints JSON 파싱 실패: {args.endpoints} ({e})", file=sys.stderr)
            return 2
        except EndpointsFormatError as e:
            # usability REQ-023: 유효 JSON이지만 스키마가 다름 — 진단 + exit 2.
            print(str(e), file=sys.stderr)
            return 2

    if autodetect_mode:
        # REQ-008: --profile 없이도 동작해야 하지만, stage-stats는 어느 rep을 볼지
        # 알려줄 근거(프로파일의 default_reps)가 없다 — --reps로 명시받는다.
        if not args.reps:
            print("--profile 없이는 --reps가 필요합니다 "
                  "(자동탐지는 어느 rep을 볼지 판단할 근거가 없습니다).", file=sys.stderr)
            return 2
        profile = _autodetect_profile(args.runs, args.reps)
        reps = args.reps
    else:
        reps = args.reps or profile.default_reps
        try:
            check_selection(profile, args.runs, reps)
        except SelectionEmpty as e:
            print(e.diagnostic(), file=sys.stderr)
            return 2

    try:
        report, warnings, views = build_report(
            runs=args.runs, endpoints=args.endpoints, sut=args.sut,
            profile=profile, reps=reps)
    except BoundariesError as e:
        # segmentation REQ-016: boundaries.json 재검증 실패(변조·트랜스크립트
        # 교체·[stage_schema] 드리프트 등) — 보수적으로 exit 1.
        print(f"stage-stats: boundaries 재검증 실패 — {e}", file=sys.stderr)
        return 1
    # generalization REQ-005: 조용한 생략 금지 — 본문에 남긴 "생략" 사유를 stderr에도
    # 반향한다(3면 노출: 리포트·stderr·stats.json). autodetect 노트를 붙이기 *전에*
    # 스캔해야 노트 산문이 스킵 사유와 섞이지 않는다(cli_token.py와 같은 순서).
    # 굵게 표시된 "**생략**"만 매칭한다 — 대사(reconciliation) 표의 판정 문구
    # "⚠️ 마커만 — 작업 생략 의심"처럼 평문 "생략"이 데이터 행에도 등장하므로,
    # 느슨한 부분문자열 매칭은 그 행까지 스킵 사유로 오분류한다.
    skip_lines = [line.strip() for line in report.splitlines() if "**생략**" in line]
    if autodetect_mode:
        report = _AUTODETECT_NOTE + report
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report)
    print(f"written: {args.out}")
    if warnings:
        print("WARNING missing:", warnings, file=sys.stderr)
    if skip_lines:
        print("생략된 항목:", file=sys.stderr)
        for line in skip_lines:
            print(f"  {line}", file=sys.stderr)
    if args.json:
        stats = {
            "schema_version": 1,
            "tool": "stage-stats",
            "dataset": {"name": profile.name, "runs": str(args.runs),
                       "endpoints": str(args.endpoints), "sut": str(args.sut),
                       "profile": profile.name},
            "selection": {"arms": [c.arm for c in profile.cells], "reps": reps, "n": profile.n},
            "views": views,
            "warnings": [f"{label} rep{rep} 구분자 파싱 실패/미실행"
                        for label, rep in warnings] + skip_lines,
            "limits": limits_text(),
            # segmentation REQ-028: [segmentation] 미선언 시에도 항상 존재
            # ({"mode": "markers", "attribution": "measured"}).
            "segmentation": {"mode": profile.segmentation.mode,
                             "attribution": profile.segmentation.attribution},
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(stats, ensure_ascii=False, indent=2))
        print(f"written: {args.json}")
    if autodetect_mode:
        print("--profile 미지정 — 자동탐지 모드로 실행했습니다 (보류 판정 목록은 리포트 참고).",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
