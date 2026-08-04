"""tokenstats-narrate — stats.json에서 해설 산문을 생성한다 (옵셔널, REQ-017).

도구(stage-stats/token-stats)는 수치만 낸다(report.md + stats.json). 이 CLI는
그 stats.json을 읽어 LLM으로 해설 산문을 쓰는 3번째 층이다. 서술기가 죽어도
(exit 3) 이미 존재하는 report.md/stats.json은 건드리지 않는다(REQ-019) — 이
파일은 stats.json을 읽기만 하고, 자기 출력(`--out`)은 별도 경로다.

종료코드: 0 통과 / 1 가드 위반(REQ-018, 인용 수치가 stats.json에 없음) /
2 입력 문제(stats.json 부재·손상·schema_version 불일치) / 3 러너 실패.
가드 위반과 러너 실패를 구분하는 이유: 전자는 프롬프트·모델 문제, 후자는
환경 문제라 대응이 완전히 다르다.
"""
import argparse
import json
import sys
from pathlib import Path

from tokenstats.core.cli_paths import exit2_if_outdir
from tokenstats.core.version import tokenstats_version
from tokenstats.core.runner import RUNNERS, RunnerFailed, run_runner
from tokenstats.narrate.verify import verify

PROMPT = """다음은 토큰 사용량 통계 도구가 산출한 기계 판독용 JSON이다.
이것을 읽고 한국어 해설 마크다운을 써라.

규칙 (엄수):
- **JSON에 문자 그대로 있는 수치만 인용한다.** 없는 숫자를 지어내면 자동 검증에서
  반려된다. JSON에 적힌 정밀도를 반올림해도 되지만(예: 5.4321 -> $5.43), 반대로
  JSON에 없는 숫자를 **계산해서 새로 만들지 마라** — 예를 들어 share가 0.41이라고
  "나머지는 59%"라고 쓰면 안 된다(100-41=59는 JSON에 없는 숫자다). 그런 여백을
  언급하려면 숫자 없이 서술하라(예: "나머지 몫은 이 데이터에 없다").
- **반올림은 정밀도를 줄이는 방향으로만** 한다(5.4321 -> 5.43은 됨). "약 40%"처럼
  값을 더 뭉뚱그려 실제와 다른 숫자로 바꿔 쓰지 마라 — share가 0.41이면 반드시
  "41%"(또는 "0.41")라고 쓴다. 표준 반올림(0.415 -> 42%처럼 반내림하지 않는 반올림)
  을 따른다.
- attribution이 "heuristic"인 그룹은 '추정'임을 밝히고 "measured"와 뒤섞지 마라.
- attribution이 "approx"인 수치는 근사치다 — '근사'임을 명시하고 $로 환산해 서술하지 마라.
- attribution이 "llm"인 구간은 LLM이 추정한 경계다 — 'LLM 추정'임을 명시하고 measured와 뒤섞지 마라.
- rendered=false인 뷰는 그 사유를 언급하되 없는 데이터로 결론을 내지 마라.
- 수치의 나열이 아니라 **왜 그런가**의 해석을 써라.

JSON:
```json
{stats}
```
"""


def _parse_args(argv):
    ap = argparse.ArgumentParser(
        prog="tokenstats-narrate",
        description="stats.json을 읽어 LLM 해설 산문을 쓴다 (옵셔널, 환각 가드 포함)")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
    ap.add_argument("--json", required=True, type=Path, help="도구가 낸 stats.json")
    ap.add_argument("--out", required=True, type=Path, help="해설 산문 출력 경로")
    ap.add_argument("--runner", default="claude", choices=sorted(RUNNERS),
                    help="비대화형 LLM 서브프로세스 (기본: claude)")
    ap.add_argument("--no-verify", action="store_true",
                    help="환각 가드를 끈다 (권장하지 않음 — REQ-018 무력화)")
    return ap.parse_args(argv if argv is not None else sys.argv[1:])


def main(argv=None) -> int:
    args = _parse_args(argv)

    if exit2_if_outdir("tokenstats-narrate", ("--out", args.out)):
        return 2
    if not args.json.exists():
        print(f"--json 경로가 없습니다: {args.json}", file=sys.stderr)
        return 2
    try:
        stats = json.loads(args.json.read_text())
    except json.JSONDecodeError as e:
        print(f"--json 파싱 실패: {args.json} ({e})", file=sys.stderr)
        return 2
    if stats.get("schema_version") != 1:
        print(f"schema_version 불일치: {stats.get('schema_version')!r} (1을 기대) — "
              f"{args.json}", file=sys.stderr)
        return 2

    try:
        prose = run_runner(args.runner,
                           PROMPT.format(stats=json.dumps(stats, ensure_ascii=False)))
    except RunnerFailed as e:
        print(f"러너 실패: {e}", file=sys.stderr)
        return 3

    if not args.no_verify:
        violations = verify(prose, stats)
        if violations:
            print("환각 가드 위반 — stats.json에 없는 수치를 인용했습니다:",
                  file=sys.stderr)
            for token, lineno in violations:
                print(f"  line {lineno}: {token}", file=sys.stderr)
            return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(prose)
    print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
