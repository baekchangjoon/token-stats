"""token-stats — 다중 뷰 토큰 사용량 통계.

뷰:
  A. 파이프라인 단계별 — 원장 서브에이전트 유닛 + 마커 휴리스틱 + script_driven
  B. 산출물 유형별 — 트랜스크립트의 Write/Edit를 경로 패턴으로 귀속
  C. 엔드포인트별 · SUT 코드 사이즈(w) 대비 — kn_estimator 정적 슬라이스 조인
  D. 외부 연동 유무별 — 스텁 산출 엔드포인트 vs 비산출 비교
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from tokenstats.core.cli_paths import (apply_profile_paths, exit2_if_missing,
                                       exit2_if_outdir)
from tokenstats.core.version import tokenstats_version
from tokenstats.core.dataset import SelectionEmpty, autodetect, check_selection
from tokenstats.core.endpoints import EndpointsFormatError, load_endpoints
from tokenstats.core.ledger import load_ledger
from tokenstats.core.profile import Cell, Profile, ProfileError, builtin_names, load_profile
from tokenstats.views import (_ep_attribution, a_stage, b_artifacts, c_endpoint,
                              d_external, summary)

_AUTODETECT_NOTE = (
    "> **--profile 미지정 — 자동탐지 모드.** `--ledger`/`--runs`에 실재하는 variant만으로 "
    "셀을 구성했습니다. 다음 판정은 데이터만으로 유도할 수 없어 **보류**합니다:\n"
    ">   - 어느 arm이 pack_based(프리번들)인지 — 대사 판정을 내지 않습니다.\n"
    ">   - 미측정 셀 WARNING — 없는 arm은 아예 나타나지 않습니다(측정 의도를 추론하지 않음).\n"
    ">   - 열 순서·표시 라벨 — 발견된 variant 이름 알파벳순으로 대체했습니다.\n"
    ">   - 뷰 A의 flat 계열 마커-휴리스틱 그룹, 뷰 B의 산출물 그룹, 뷰 C/D의 run 선택 — "
    "프로파일 TOML의 `view_groups` 선언이 있어야만 구성할 수 있어 전부 생략됩니다.\n"
    ">\n"
    "> 정확한 판정이 필요하면 `--profile`로 내장 프로파일"
    f"({', '.join(builtin_names())}) 또는 TOML 경로를 지정하십시오.\n\n"
)

_EMPTY_CELLS_NOTE = (
    "> **프로파일에 [[cells]] 선언이 없습니다** — 셀 기반 뷰는 빈 표가 됩니다. "
    "[paths] 전용 프로파일이라면 의도된 상태이지만, 실 분석에는 [[cells]] 선언이 "
    "필요합니다.\n\n")


def _autodetect_profile(runs: Path, ledger: Path) -> Profile:
    """`--profile` 생략 시의 폴백. ledger에 실재하는 variant만 셀로 선언한다 — REQ-008.

    stage-stats(`cli_stage._autodetect_profile`)와 달리 token-stats는 `--reps` 인자가
    없다(REQ-027 스코프 밖 — 619b5a7). 대신 `--ledger`가 항상 필수이므로 거기서
    variant·rep·role을 직접 얻는다.
    """
    info = autodetect(runs, ledger)
    variants = info.get("variants", [])
    if not variants:
        return Profile(name="(autodetect)", cells=[], default_reps=info.get("reps", []),
                       n=0, run_id_template="{arm}-n{n}-r{rep}")
    rows = load_ledger(ledger)
    n_counts = Counter(r["n"] for r in rows if "n" in r)
    n_val = n_counts.most_common(1)[0][0] if n_counts else 8
    subagent_arms = {r["variant"] for r in rows if r.get("role") == "subagent"}
    cells = [Cell(label=arm, arm=arm, model="",
                  topology="subagent" if arm in subagent_arms else "direct",
                  template_like=False, pack_based=False)
             for arm in sorted(variants)]
    return Profile(name="(autodetect)", cells=cells, default_reps=info.get("reps", []),
                   n=n_val, run_id_template="{arm}-n{n}-r{rep}", view_groups={})


_HEAD = ["# 토큰 사용량 다중 뷰 통계", "",
         "> 원천: `run_ledger.jsonl`(유닛별 실측) + run별 메인/서브에이전트 트랜스크립트"
         "(도구 호출 단위) + kn-estimator 정적 슬라이스. 산출 스크립트: `tools/token_stats.py`.",
         "> 토큰 귀속의 한계: cache_read(입력)는 턴 공유 컨텍스트라 산출물 유형별 분리가"
         " 불가능 — §B는 output 토큰만 귀속한다. 콘텐츠 크기 비례 분배는 근사다.", ""]

_LIMITS = ["", "## 한계", "",
           "- §B의 output 귀속은 '그 턴에 write한 파일' 기준 — Bash heredoc으로 쓴 파일은"
           " '기타/추론'으로 새며, Edit의 old_string 재작성분은 콘텐츠 크기에 포함되지 않는다.",
           "- §C의 EP 귀속은 per_endpoint 토폴로지에서만 정확하다 (flat은 세션 공유라 불가).",
           "- 스테이지 귀속과 산출물 귀속은 서로 다른 절단면이다 — step3 비용에는 SQL 저작"
           " 외에 분석 read가 포함된다.",
           "- 표본 n=3, 단일 SUT. 절대값보다 비중·순위가 유효하다."]


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="token-stats",
        description="실험 산출물에서 다중 뷰 토큰 사용량 통계를 추출한다")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    ap.add_argument("--ledger", type=Path, default=None, help="run_ledger.jsonl")
    ap.add_argument("--runs", type=Path, default=None, help="run 디렉터리들의 부모")
    ap.add_argument("--endpoints", type=Path, default=None,
                    help="endpoints.json — 생략 시 EP 귀속 뷰(C·D 일부)가 사유와 함께 생략")
    ap.add_argument("--sut", type=Path, default=None,
                    help="SUT 소스 루트 (정적 슬라이스용) — 생략 시 뷰 C가 사유와 함께 생략")
    ap.add_argument("--out", type=Path, default=None, help="리포트 md 출력 경로")
    ap.add_argument("--json", type=Path, default=None, help="stats.json 출력 경로")
    ap.add_argument("--profile", default=None,
                    help=f"프로파일 이름({', '.join(builtin_names())}) 또는 TOML 경로")
    return ap.parse_args(argv)


def build_report(ledger: Path, runs: Path, endpoints: Path, sut: Path, profile) -> tuple[str, dict]:
    """(리포트 문자열, views 딕셔너리). IO는 여기서, 렌더는 각 뷰의 순수 함수가 한다."""
    rows = load_ledger(ledger)
    # --endpoints 생략 시 EP 귀속 자체가 불가 — 의존 뷰는 사유와 함께 생략된다(REQ-038).
    keys, eps = load_endpoints(endpoints) if endpoints else ([], [])

    # per_ep는 뷰 C·D가 공유한다 — kn_estimator와 무관한 계산이므로 여기서 한 번만 낸다.
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=keys,
        run_ids=profile.view_groups.get("C", {}).get("run_ids", []),
        pricing=profile.pricing, ep_ref=profile.ep_ref)

    parts = list(_HEAD)
    s_lines, s_data = summary.render(rows)
    parts += s_lines
    a_lines, a_data = a_stage.render(rows, runs, profile)
    parts += a_lines
    b_lines, b_data = b_artifacts.render(runs, profile)
    parts += b_lines
    c_lines, c_data = c_endpoint.render(sut=sut, keys=keys, eps=eps,
                                        per_ep=per_ep, per_ep_out=per_ep_out)
    parts += c_lines + [""]
    d_lines, d_data = d_external.render(runs=runs, profile=profile, keys=keys, per_ep=per_ep,
                                        ext_flag=c_data.get("ext_flag"),
                                        ext_flag_reason=c_data.get("skipped_reason"))
    parts += d_lines
    parts += _LIMITS
    report = "\n".join(parts) + "\n"
    views = {"summary": s_data, "A": a_data, "B": b_data, "C": c_data, "D": d_data}
    return report, views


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
                            ["ledger", "runs", "endpoints", "sut", "out", "json"])
    if exit2_if_missing(args, ["ledger", "runs", "out"], "token-stats"):
        return 2
    if exit2_if_outdir("token-stats", ("--out", args.out), ("--json", args.json)):
        return 2

    # REQ-011: 입력 경로 부재·손상 → exit 2 + 어느 경로가 왜 실패했는지.
    for label, p in (("--ledger", args.ledger), ("--runs", args.runs),
                     ("--endpoints", args.endpoints), ("--sut", args.sut)):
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
    try:
        rows = load_ledger(args.ledger)
    except json.JSONDecodeError as e:
        print(f"--ledger JSONL 파싱 실패: {args.ledger} ({e})", file=sys.stderr)
        return 2
    if not rows:
        # usability REQ-026: 빈 원장은 '정상처럼 보이는' 부분 리포트 대신 정직한 실패.
        print(f"--ledger 원장 행이 0건입니다: {args.ledger} — tokenstats-ledger 로 "
              "원장을 생성했는지 확인하십시오.", file=sys.stderr)
        return 2

    if autodetect_mode:
        profile = _autodetect_profile(args.runs, args.ledger)
    else:
        try:
            check_selection(profile, args.runs, profile.default_reps)
        except SelectionEmpty as e:
            print(e.diagnostic(), file=sys.stderr)
            return 2

    report, views = build_report(ledger=args.ledger, runs=args.runs, endpoints=args.endpoints,
                                 sut=args.sut, profile=profile)
    # REQ-010: 조용한 생략 금지 — 본문에 남긴 "생략" 사유를 stderr에도 반향한다.
    # _AUTODETECT_NOTE를 리포트에 붙이기 *전에* 뽑아야 한다 — 그 노트 자체에
    # "…전부 생략됩니다" 문구가 있어, 붙인 뒤에 스캔하면 마크다운으로 장식된 노트
    # 조각이 진짜 스킵 사유와 섞여 stats.json warnings/stderr로 새어 나간다.
    skip_lines = [line.strip() for line in report.splitlines() if "생략" in line]
    if autodetect_mode:
        report = _AUTODETECT_NOTE + report
    elif not profile.cells:
        # usability REQ-011: 명시 프로파일인데 셀 0건 — 조용한 빈 리포트 금지.
        report = _EMPTY_CELLS_NOTE + report
        print("프로파일에 [[cells]] 선언이 없습니다 — 셀 기반 뷰는 빈 표입니다.",
              file=sys.stderr)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report)
    print(f"written: {args.out}")
    if skip_lines:
        print("생략된 항목:", file=sys.stderr)
        for line in skip_lines:
            print(f"  {line}", file=sys.stderr)
    if args.json:
        stats = {
            "schema_version": 1,
            "tool": "token-stats",
            "dataset": {"name": profile.name, "ledger": str(args.ledger),
                       "runs": str(args.runs), "profile": profile.name},
            "selection": {"arms": [c.arm for c in profile.cells],
                         "reps": profile.default_reps, "n": profile.n},
            "views": views,
            "warnings": skip_lines,
            "limits": [line[2:] for line in _LIMITS if line.startswith("- ")],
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
