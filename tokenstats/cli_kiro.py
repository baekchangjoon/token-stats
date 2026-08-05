"""kiro-stats — Kiro CLI 대화 + run_ledger 분석.

원장(run_ledger.jsonl)과 Kiro SQLite(conversations_v2)를 conversation_id로
조인하고, 물리 대화를 conversation_id로 dedup(중첩 서브에이전트 이중 계수 방지)한
뒤 각 대화의 과금모드를 판정해 원장뷰·마커뷰 두 분석기를 돌려 리포트 md와
stats.json을 낸다. 과금모드가 이질(mixed)이면 신뢰 불가한 USD를 렌더하지 않고
mixed_billing_modes로 공시한다. `--endpoints` 없이도 동작하되(REQ-012) 그
사실을 limits에 명시적으로 남긴다 — 조용한 생략 금지.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from tokenstats.core.cli_paths import (apply_profile_paths, exit2_if_missing,
                                       exit2_if_outdir)
from tokenstats.core.endpoints import EndpointsFormatError, load_endpoints
from tokenstats.core.version import tokenstats_version
from tokenstats.core.ledger import load_ledger
from tokenstats.core.profile import ProfileError, load_profile
from tokenstats.core import domain, kiro
from tokenstats.kiro import (approx_view, crew_ledger, crew_view, ledger_join,
                             ledger_view, marker_view, report, stats_json)
from tokenstats.segment.consume import BoundariesError


def _parse(argv):
    ap = argparse.ArgumentParser(prog="kiro-stats",
                                 description="Kiro CLI 대화+원장 단계/과금/산출물 분석")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    ap.add_argument("--db", type=Path, default=None, help="Kiro SQLite (conversations_v2)")
    ap.add_argument("--ledger", type=Path, default=None, help="run_ledger.jsonl")
    ap.add_argument("--out", type=Path, default=None, help="리포트 md 출력 경로")
    ap.add_argument("--json", type=Path, default=None, help="stats.json 출력 경로")
    ap.add_argument("--endpoints", type=Path, default=None,
                    help="endpoints.json (생략 시 EP 교차보정 비활성 — limits에 표기)")
    ap.add_argument("--profile", default=None,
                    help="프로파일 TOML — [paths] 해석뿐 아니라 [markers]/[stage_schema]/"
                         "[classify] 도메인 섹션도 적용한다 (generalization REQ-012, "
                         "usability REQ-015 대체)")
    ap.add_argument("--kirocrew-usage", type=Path, default=None,
                    help="kirocrew 사용량 로그 디렉터리(<data_home>/usage/tokens) — "
                         "생략 시 KIROCREW_HOME(또는 ~/.kiro/crew) 자동 탐지를 시도한다"
                         " (kirocrew REQ-003~008)")
    ap.add_argument("--no-kirocrew", action="store_true",
                    help="kiro-stats의 kirocrew 사용량 로그를 끈다 — 자동 탐지와"
                         " 프로파일 [paths] 명시 지정 둘 다 억제"
                         "(결과는 소스 부재와 동일). --kirocrew-usage와 동시 지정은"
                         " exit 2 모순 처리, 프로파일 [paths] kirocrew_usage 대비는"
                         " CLI가 이긴다(억제 적용). tokenstats-segment의 ACP 라벨링"
                         "(실제 크레딧 소비)에는 영향을 주지 않는다 — 그쪽 옵트아웃은"
                         " 미대상 (kirocrew REQ-020)")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _parse(argv if argv is not None else sys.argv[1:])
    # kirocrew REQ-020: 모순검사는 apply_profile_paths(프로파일 병합) 이전, 인자
    # 파싱 직후에 수행해야 한다 — 병합 후에는 args.kirocrew_usage가 CLI 명시
    # 유래인지 프로파일 유래인지 구분할 수 없어 K-15(CLI 승)가 잘못 exit 2로
    # 떨어진다(design "구현 순서 제약" 반영).
    if args.no_kirocrew and args.kirocrew_usage is not None:
        print("--no-kirocrew와 --kirocrew-usage는 동시에 지정할 수 없습니다"
              "(자동 탐지 억제와 명시 지정이 모순)", file=sys.stderr)
        return 2
    # generalization REQ-012가 usability REQ-015("[paths] 해석 용도만")를 대체한다 —
    # --profile 이 주어지면 [paths] 뿐 아니라 [markers]/[stage_schema]/[classify]도
    # marker_view/report에 전달돼 적용된다. [paths]만 있는 프로파일은 그 섹션들이
    # 도메인 기본값이라 회귀가 없다.
    profile = None
    if args.profile is not None:
        try:
            profile = load_profile(args.profile)
        except ProfileError as e:
            print(str(e), file=sys.stderr)
            return 2
        path_keys = ["db", "ledger", "endpoints", "out", "json"]
        # kirocrew REQ-020: --no-kirocrew면 프로파일 [paths] kirocrew_usage를
        # 아예 병합 대상에서 뺀다(CLI 승 — 억제 적용, 프로파일 키 무시).
        if not args.no_kirocrew:
            path_keys.append("kirocrew_usage")
        apply_profile_paths(args, profile, path_keys)
    if exit2_if_missing(args, ["db", "ledger", "out"], "kiro-stats"):
        return 2
    if exit2_if_outdir("kiro-stats", ("--out", args.out), ("--json", args.json)):
        return 2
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

    # kirocrew REQ-003~008: 사용량 로그 소스 선택 — 명시(CLI/[paths]) > 자동 탐지
    # > 부재. 명시가 env 파생 기본을 항상 이긴다(REQ-006).
    # kirocrew REQ-020: --no-kirocrew는 명시/자동 탐지 분기를 통째로 건너뛰고
    # kirocrew_block = None을 고정한다(부재와 동일 경로) — 위에서 이미 모순검사를
    # 통과했고 프로파일 [paths] kirocrew_usage도 병합 대상에서 뺐으므로, 여기
    # 도달 시점엔 args.no_kirocrew만 보면 된다.
    kirocrew_block = None
    if not args.no_kirocrew:
        kc_dir = args.kirocrew_usage
        if kc_dir is not None:
            if not kc_dir.is_dir():           # 부재 + 파일 경로 모두 exit 2 (리뷰 반영)
                print(f"--kirocrew-usage 경로가 디렉터리가 아닙니다: {kc_dir}", file=sys.stderr)
                return 2
            try:
                recs, nl, ns = crew_ledger.load_records(kc_dir)
            except OSError as e:
                # 리뷰 반영: is_dir()는 통과해도 열거(iterdir) 단계에서 권한 등으로
                # 실패할 수 있다 — REQ-005와 동일하게 raw traceback 대신 exit 2 진단.
                print(f"--kirocrew-usage 경로를 읽을 수 없습니다: {kc_dir} ({e})", file=sys.stderr)
                return 2
            kirocrew_block = crew_view.build(recs, nl, ns, kc_dir.resolve(),
                                             auto_detected=False)   # 레코드 0이어도 빈 블록
        else:
            auto_dir = crew_ledger.default_usage_dir()
            if auto_dir.is_dir():
                recs, nl, ns = [], 0, 0         # except 경로에서도 바인딩 보장(pyright)
                try:
                    recs, nl, ns = crew_ledger.load_records(auto_dir)
                except OSError:
                    # 자동 탐지는 kirocrew 미사용자에게 무해해야 한다(REQ-007) —
                    # 권한 등으로 열거가 실패해도 명시 경로처럼 exit 2로 막지 않고
                    # 조용히 미발동(부재와 동일 취급)한다.
                    recs = []
                if recs:                       # 유효 레코드 ≥1 게이트 (REQ-006)
                    kirocrew_block = crew_view.build(recs, nl, ns, auto_dir.resolve(),
                                                     auto_detected=True)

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

    # C1: marker_view는 물리 트랜스크립트를 분석하므로 각 대화를 한 번만 봐야 한다.
    # 중첩 서브에이전트(role=subagent)가 오케스트레이터와 conversation_id를 공유하면
    # join이 같은 물리 대화를 두 유닛(오케스트레이터·서브에이전트)에 붙인다. 그대로
    # marker에 넘기면 같은 트랜스크립트를 두 번 재파싱해 n_runs·산출물 count/chars가
    # 2배가 되므로, join이 보관한 conversation_id로 물리 대화를 dedup한다.
    # (ledger_view는 units를 그대로 받아 두 원장 행을 유지 — per-role count는 올바르다.)
    seen_cids = set()
    convs = []
    for u in units:
        conv = u["conversation"]
        if conv is None:
            continue
        cid = u.get("conversation_id")
        if cid in seen_cids:
            continue
        seen_cids.add(cid)
        # segmentation REQ-016: mode=llm 소비(marker_view.build)가 대화별
        # conversation_id를 boundaries.json의 target.id와 비교해야 한다 — 기존
        # load_all_conversations()의 "_conversation_id" 키 관례를 여기서도 붙여
        # 소비처가 conv 하나만으로 판별할 수 있게 한다.
        conv["_conversation_id"] = cid
        convs.append(conv)

    # I1: 조인된 각 물리 대화의 과금모드를 개별 판정한다. 전체 불일치 게이트(위)를
    # 통과했으므로 convs는 비어 있지 않다 — 대표 대화 하나로 전역 적용하던 방식은
    # 원장이 plan+bedrock을 혼합하면 (a) plan 대화에 거짓 $0을 접거나 (b) bedrock
    # 비용을 경고 없이 누락한다. 모드가 이질(mixed)이면 신뢰 불가한 USD/토큰 렌더를
    # 강제로 끄고(정직 게이트) mixed_billing_modes 한계+경고로 공시한다.
    per_conv_billing = [kiro.detect_billing(c) for c in convs]
    modes = sorted({b["mode"] for b in per_conv_billing})
    if len(modes) > 1:
        billing = {"mode": "mixed", "modes": modes, "inferred": True,
                   "cost_basis": "mixed"}
    else:
        billing = per_conv_billing[0]

    ep_keys = []
    if args.endpoints is not None:
        try:
            ep_keys, _ = load_endpoints(args.endpoints)
        except json.JSONDecodeError as e:
            print(f"--endpoints JSON 파싱 실패: {args.endpoints} ({e})", file=sys.stderr)
            return 2
        except EndpointsFormatError as e:
            # usability REQ-023: 유효 JSON이지만 스키마가 다름 — 진단 + exit 2.
            print(str(e), file=sys.stderr)
            return 2

    lv = ledger_view.build(units, billing)
    try:
        mv = marker_view.build(convs, billing, ep_keys, profile=profile)
    except BoundariesError as e:
        # segmentation REQ-016: boundaries.json 재검증 실패(변조·트랜스크립트
        # 교체·[stage_schema] 드리프트 등) — 보수적으로 exit 1.
        print(f"kiro-stats: boundaries 재검증 실패 — {e}", file=sys.stderr)
        return 1
    if mv.get("skipped"):
        # segmentation REQ-016: mode=llm에서 boundaries 대상이 아닌 대화가 있었다는
        # 사실을 3면(리포트·stderr·stats.json) 중 stderr 면에 반향한다 — 리포트 본문
        # 렌더는 report.build, stats.json 반영은 mv를 그대로 stats.json에 담는
        # stats_json.build가 맡는다.
        print(f"생략된 대화 {len(mv['skipped'])}건 — 리포트/stats.json 참고", file=sys.stderr)

    limits = report.collect_limits(billing)
    if len(modes) > 1:
        # 혼합 과금 — cost_policy(mixed)가 render_usd=False라 USD/토큰은 이미 억제된다.
        limits.append({"code": "mixed_billing_modes",
                       "message": f"혼합 과금모드 {modes} — USD/토큰 렌더 억제(정직 게이트)"})
        warnings.append(f"혼합 과금모드 감지: {modes} — 신뢰 불가한 USD를 렌더하지 않음")
    if args.endpoints is None:
        # REQ-012: --endpoints 미제공 시 EP 교차보정이 비활성임을 조용히 생략하지 않는다.
        limits.append({"code": "ep_cross_correction_disabled",
                       "message": "--endpoints 미제공 — EP 교차보정 비활성"})
    # segmentation REQ-006/008: plan 대화(실측 토큰 전무)가 하나라도 있으면 approx
    # 층을 계산한다. bedrock-only 데이터셋에서는 이 게이트를 아예 통과하지 않아
    # stats.json에 "approx" 키 자체가 생기지 않는다(정직 게이트 — 근거 없는 자리
    # 표시자 금지). 판정 술어는 approx_view.is_plan_like로 build() 내부 필터와
    # 공유한다(fix round 1, Important 2 — 중복 제거).
    av = None
    if any(approx_view.is_plan_like(c) for c in convs):
        try:
            av = approx_view.build(convs, profile=profile, ep_keys=ep_keys)
        except BoundariesError as e:
            # segmentation REQ-007/016: approx 층도 mode=llm이면 boundaries.json을
            # 재검증한다(marker_view와 동일 계약) — 실패는 보수적으로 exit 1.
            print(f"kiro-stats: boundaries 재검증 실패 — {e}", file=sys.stderr)
            return 1
        if not av.get("rendered"):
            print(f"근사 토큰 생략: {av['reason']}", file=sys.stderr)

    if mv.get("n_runs", 0) == 0 and mv.get("schema_mismatch"):
        # generalization REQ-026: 필터 후 파이프라인 run이 0인데 필터 전에는 마커
        # 임계(≥3)를 충족한 대화가 있었다 — "마커가 없다"가 아니라 선언된
        # [stage_schema]와 데이터 마커가 안 맞아서 걸러진 것이다. 조용한 드롭
        # 금지 — 사실대로 공시한다.
        limits.append({"code": "schema_stage_mismatch",
                       "message": "선언된 [stage_schema]와 데이터의 마커가 맞지 않아 "
                                  "걸러졌습니다 — 마커 자체는 존재합니다"})

    # segmentation REQ-028: profile 미지정(또는 [segmentation] 미선언)이면 도메인
    # 기본값(markers/measured) — stats_json.build의 기본 인자와 동일한 계산을
    # 여기서도 명시해 리포트 헤더(report.build)와 stats.json이 같은 값을 본다.
    seg = profile.segmentation if profile is not None else domain.Segmentation()
    segmentation = {"mode": seg.mode, "attribution": seg.attribution}
    stats = stats_json.build(dataset={"db": str(args.db), "ledger": str(args.ledger)},
                             billing=billing, ledger_v=lv, marker_v=mv,
                             warnings=warnings, limits=limits, approx=av,
                             segmentation=segmentation, kirocrew=kirocrew_block)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report.build(stats, profile=profile))
    print(f"written: {args.out}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(stats, ensure_ascii=False, indent=2))
        print(f"written: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
