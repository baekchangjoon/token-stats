"""tokenstats-segment — LLM으로 세션을 단계 구간(boundaries.json)으로 라벨링한다.

Claude Code 트랜스크립트(`--runs`+`--run-id`) 또는 Kiro 대화(`--db`+
`--conversation-id`) 중 하나를 캐논 시퀀스로 읽어(core/transcript.py,
core/kiro.py), 프로파일의 `[stage_schema]` 선언 어휘로 LLM 러너(core/runner.py)
에게 구간 분할을 시킨다(segment/labeler.py `build_prompt`). LLM 출력은 기계
검증 가드(`verify` — REQ-018, 보수적 실패)를 통과해야만 boundaries.json으로
쓰인다 — 다음 소비 단계(Task 8, `mode="llm"`)는 이 파일을 그대로 신뢰한다.

**비용 분리(REQ-023)**: 이 라벨링 실행 자체가 LLM 러너를 호출하므로 토큰/크레딧이
든다. 그 비용은 측정 대상(원 실험) 비용과 무관하며 합산되지 않는다 — stderr에
매번 명시하고, boundaries.json의 러너·생성 시각 메타로 분석 셀렉션에서 식별·
제외할 수 있게 한다.

**kiro ACP 디폴트 + chat 폴백 + labeling_cost(kirocrew REQ-014~017)**: 러너가
`kiro`이면 먼저 ACP(`core/acp_runner.py::run_kiro_acp`)로 시도한다 — 성공하면
credits 등 실측 usage를 boundaries.json의 `labeling_cost`로 pass-through하고
실측 비용을 별도 stderr 줄로 병기한다. ACP가 실패하면(RunnerFailed) stderr에
사유를 공시하고 기존 `kiro-cli chat` 폴백으로 내려간다(그 재실패는 기존
exit 3 계약이 그대로 잡는다). `labeling_cost` 키는 항상 존재한다.

**이중 과금 회계(kirocrew REQ-021, 증분 1)**: `labeling_cost`에 항상
`acp_attempted` bool을 싣는다 — kiro 러너는 애초에 ACP를 시도하므로 초기값이
`True`, kiro 외 러너는 `False`다. ACP가 턴을 과금한 **뒤** 실패해 chat 폴백이
두 번째 과금 턴을 돌리는 경우가 있으므로(ACP metering 미수신 등), 폴백
경로에서도 `acp_attempted`는 초기값(`True`)을 유지해 "ACP 턴이 이미 과금됐을
수 있음"을 기계 판독 가능하게 보존한다 — ACP 성공 시에는 pass-through dict에
`acp_attempted: True`를 추가한다.

종료코드: 0 성공 / 1 가드 위반(REQ-018) / 2 설정 오류(입력 쌍·프로파일) /
3 러너 실패. 가드 위반(프롬프트·모델 문제)과 러너 실패(환경 문제)를 구분해야
대응이 갈린다 — narrate와 동일 관례.
"""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from tokenstats.core.acp_runner import run_kiro_acp
from tokenstats.core.cli_paths import exit2_if_outdir
from tokenstats.core.kiro import load_conversation, to_sequence
from tokenstats.core.profile import ProfileError, builtin_names, load_profile
from tokenstats.core.runner import RUNNERS, RunnerFailed, run_runner
from tokenstats.core.transcript import load_sequence
from tokenstats.core.version import tokenstats_version
from tokenstats.segment.labeler import GuardViolation, build_prompt, parse_output, verify

_COST_NOTICE = ("주의: 이 라벨링 실행의 비용(토큰/크레딧)은 측정 대상 비용과 무관하며 "
               "합산되지 않습니다.")


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="tokenstats-segment",
        description="LLM으로 세션을 [stage_schema] 단계 구간으로 라벨링해 boundaries.json을 만든다")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    ap.add_argument("--runs", type=Path, default=None,
                    help="Claude Code run 디렉터리들의 부모 (--run-id와 짝)")
    ap.add_argument("--run-id", default=None, help="라벨링할 run 디렉터리 이름 (--runs와 짝)")
    ap.add_argument("--db", type=Path, default=None,
                    help="Kiro SQLite 경로 (--conversation-id와 짝)")
    ap.add_argument("--conversation-id", default=None,
                    help="라벨링할 Kiro 대화 id (--db와 짝)")
    ap.add_argument("--profile", required=True,
                    help=f"[stage_schema] 선언 프로파일 — 이름({', '.join(builtin_names())}) "
                         "또는 TOML 경로")
    ap.add_argument("--out", required=True, type=Path, help="boundaries.json 출력 경로")
    ap.add_argument("--runner", default=None, choices=sorted(RUNNERS),
                    help="비대화형 LLM 서브프로세스 (기본: 플랫폼 매칭 — CC→claude, Kiro→kiro)")
    return ap.parse_args(argv if argv is not None else sys.argv[1:])


def _resolve_input(args):
    """입력 쌍 검증 → (platform, target_id) 또는 (None, 사유).

    --runs/--db 중 하나만 줄 수 있다(둘 다 주면 어느 플랫폼인지 모호 — 짝인
    --run-id/--conversation-id 가 각각 채워졌는지와 무관하게 즉시 거부).
    """
    if args.runs is not None and args.db is not None:
        return None, ("--runs 와 --db 를 동시에 줄 수 없습니다 — CC(--runs+--run-id) "
                      "또는 Kiro(--db+--conversation-id) 중 한 입력만 지정하십시오")
    if args.runs is not None:
        if args.run_id is None:
            return None, "--runs 를 주려면 --run-id 도 함께 줘야 합니다"
        return "cc", args.run_id
    if args.db is not None:
        if args.conversation_id is None:
            return None, "--db 를 주려면 --conversation-id 도 함께 줘야 합니다"
        return "kiro", args.conversation_id
    return None, ("입력이 없습니다 — --runs 와 --run-id 를 함께(CC), 또는 --db 와 "
                  "--conversation-id 를 함께(Kiro) 주십시오")


def main(argv=None) -> int:
    args = _parse_args(argv)

    if exit2_if_outdir("tokenstats-segment", ("--out", args.out)):
        return 2

    platform, resolved = _resolve_input(args)
    if platform is None:
        print(f"tokenstats-segment: {resolved}", file=sys.stderr)
        return 2

    try:
        profile = load_profile(args.profile)
    except ProfileError as e:
        print(f"tokenstats-segment: 프로파일 로드 실패 — {e}", file=sys.stderr)
        return 2
    schema = profile.stage_schema
    if not schema.ids:
        print("tokenstats-segment: 단계 어휘 미선언 — 프로파일 [stage_schema] 필요",
             file=sys.stderr)
        return 2

    if platform == "cc":
        transcript_path = args.runs / args.run_id / "transcript.jsonl"
        seq = load_sequence(transcript_path, include_tool_results=True)
        if seq is None:
            print(f"tokenstats-segment: transcript.jsonl 이 없습니다: {transcript_path}",
                 file=sys.stderr)
            return 2
    else:
        # I-1: sqlite3.connect()는 존재하지 않는 경로도 조용히 (빈) 파일로
        # 만들어 연다 — 뒤이은 쿼리에서야 OperationalError로 터지므로, 그 전에
        # 경로 존재를 먼저 확인해 0바이트 파일 생성 자체를 막는다.
        if not args.db.exists():
            print(f"tokenstats-segment: --db 경로가 없습니다: {args.db}", file=sys.stderr)
            return 2
        try:
            conv = load_conversation(args.db, args.conversation_id)
        except sqlite3.Error as e:
            # 손상된 DB(스키마 없음·파일 손상 등) — sqlite3 원본 트레이스백 대신
            # 사유를 담아 exit 2로 정직하게 실패한다.
            print(f"tokenstats-segment: --db 를 읽을 수 없습니다 ({args.db}) — {e}",
                 file=sys.stderr)
            return 2
        if conv is None:
            print(f"tokenstats-segment: conversation-id '{args.conversation_id}' 를 "
                 f"{args.db} 에서 찾을 수 없습니다", file=sys.stderr)
            return 2
        seq = to_sequence(conv)

    runner = args.runner or ("claude" if platform == "cc" else "kiro")

    print(_COST_NOTICE, file=sys.stderr)

    # kirocrew REQ-014~017: kiro 러너는 ACP(run_kiro_acp) 경로를 먼저 시도한다
    # — 성공하면 usage 메타(credits 등)를 labeling_cost로 pass-through하고
    # 실측 비용을 별도 stderr 줄로 병기한다(REQ-017). ACP가 RunnerFailed로
    # 실패하면(핸드셰이크 불가·metering 미수신 등) 기존 kiro-cli chat 폴백으로
    # 내려간다(REQ-015) — 그 재실패는 기존 exit 3 계약(K-10)이 그대로 잡는다.
    # kirocrew REQ-021(증분 1): acp_attempted는 kiro 러너면 True로 시작한다 —
    # ACP가 턴을 과금한 뒤 실패해 chat 폴백이 두 번째 과금 턴을 돌릴 수 있으므로,
    # 폴백 경로에서도 이 값을 False로 되돌리지 않고 그대로 유지해 "ACP 턴이 이미
    # 과금됐을 수 있음"을 보존한다. kiro 외 러너는 애초에 ACP를 시도하지 않으므로
    # False다.
    prompt = build_prompt(seq, schema)
    labeling_cost = {"source": "unavailable", "acp_attempted": runner == "kiro"}
    try:
        if runner == "kiro":
            try:
                stdout, usage = run_kiro_acp(prompt)
                # credits/turn_duration_ms/context_usage_pct/source pass-through
                # + acp_attempted=True(REQ-021 — ACP가 실제로 성공했다는 확정값).
                labeling_cost = dict(usage)
                labeling_cost["acp_attempted"] = True
                print(f"라벨링 실측 비용: {usage['credits']} credits — 측정 대상 비용과 무관",
                     file=sys.stderr)
            except RunnerFailed as e:
                print(f"kiro ACP 불가({e}) — kiro-cli chat 폴백, "
                     "라벨링 비용 실측 불가(ACP 턴이 이미 과금됐을 수 있음)",
                     file=sys.stderr)
                stdout = run_runner(runner, prompt)   # 재실패는 바깥 except가 잡는다
        else:
            stdout = run_runner(runner, prompt)
    except RunnerFailed as e:
        print(f"tokenstats-segment: 러너 실패 — {e}", file=sys.stderr)
        return 3

    try:
        segments = parse_output(stdout)
    except GuardViolation as e:
        print(f"tokenstats-segment: 가드 위반 — {e}", file=sys.stderr)
        return 1

    violations = verify(segments, seq, schema.ids)
    if violations:
        print("tokenstats-segment: 가드 위반 — 라벨링 결과를 신뢰할 수 없습니다:",
             file=sys.stderr)
        for v in violations:
            print(f"  {v}", file=sys.stderr)
        return 1

    boundaries = {
        "target": {"platform": platform, "id": resolved, "n_turns": len(seq)},
        "profile": profile.name,
        "runner": runner,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "segments": segments,
        "labeling_cost": labeling_cost,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(boundaries, ensure_ascii=False, indent=2))
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
