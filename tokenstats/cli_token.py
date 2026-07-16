"""token-stats — 다중 뷰 토큰 사용량 통계.

뷰:
  A. 파이프라인 단계별 — 원장 서브에이전트 유닛 + 마커 휴리스틱 + script_driven
  B. 산출물 유형별 — 트랜스크립트의 Write/Edit를 경로 패턴으로 귀속
  C. 엔드포인트별 · SUT 코드 사이즈(w) 대비 — kn_estimator 정적 슬라이스 조인
  D. 외부 연동 유무별 — 스텁 산출 엔드포인트 vs 비산출 비교
"""
import argparse
import sys
from pathlib import Path

from tokenstats.core.endpoints import load_endpoints
from tokenstats.core.ledger import load_ledger
from tokenstats.core.profile import ProfileNotFound, builtin_names, load_profile
from tokenstats.views import _ep_attribution, a_stage, b_artifacts, c_endpoint, d_external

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
    ap.add_argument("--ledger", required=True, type=Path, help="run_ledger.jsonl")
    ap.add_argument("--runs", required=True, type=Path, help="run 디렉터리들의 부모")
    ap.add_argument("--endpoints", required=True, type=Path, help="endpoints.json")
    ap.add_argument("--sut", required=True, type=Path, help="SUT 소스 루트 (정적 슬라이스용)")
    ap.add_argument("--out", required=True, type=Path, help="리포트 md 출력 경로")
    ap.add_argument("--profile", default=None,
                    help=f"프로파일 이름({', '.join(builtin_names())}) 또는 TOML 경로")
    return ap.parse_args(argv)


def build_report(ledger: Path, runs: Path, endpoints: Path, sut: Path, profile) -> str:
    """리포트 문자열. IO는 여기서, 렌더는 각 뷰의 순수 함수가 한다."""
    rows = load_ledger(ledger)
    keys, eps = load_endpoints(endpoints)

    # per_ep는 뷰 C·D가 공유한다 — kn_estimator와 무관한 계산이므로 여기서 한 번만 낸다.
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=keys,
        run_ids=profile.view_groups.get("C", {}).get("run_ids", []))

    parts = list(_HEAD)
    parts += a_stage.render(rows, runs, profile)
    parts += b_artifacts.render(runs, profile)
    c_lines, c_data = c_endpoint.render(sut=sut, keys=keys, eps=eps,
                                        per_ep=per_ep, per_ep_out=per_ep_out)
    parts += c_lines + [""]
    parts += d_external.render(runs=runs, profile=profile, keys=keys, per_ep=per_ep,
                               ext_flag=(c_data or {}).get("ext_flag"))
    parts += _LIMITS
    return "\n".join(parts) + "\n"


def main(argv=None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    try:
        profile = load_profile(args.profile)
    except ProfileNotFound as e:
        print(str(e), file=sys.stderr)
        return 2
    report = build_report(ledger=args.ledger, runs=args.runs, endpoints=args.endpoints,
                          sut=args.sut, profile=profile)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report)
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
