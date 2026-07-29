"""데이터셋 자동탐지와 선택 검증 (REQ-005, 008, 009, 010, 011).

이 모듈은 두 가지 문제를 다룬다:

1. **선택 0건 가드** (`check_selection`/`SelectionEmpty`) — 프로파일이 기대하는
   run_id와 `--runs`에 실재하는 run_id의 교집합이 비면, 원인 모를 빈 리포트나
   div/0류 크래시 대신 exit 2 + 진단을 낸다. **진단은 run_id 수준으로 낸다** —
   arm은 서로 다른 두 프로파일의 실측 runs/ 사이에 겹칠 수 있다(예: 두 프로파일
   모두 `flat`/`flat_template` arm을 담고 있는 경우). 비어 있는 것은 run_id
   조합(arm×rep)이지 arm 자체가 아니므로 "arm 교집합 0"이라고 쓰면 거짓 진단이 된다.
2. **자동탐지** (`autodetect`) — `--profile`을 생략했을 때의 폴백. 실재하는
   run_id/variant/role/rep만 데이터에서 유도하고, 데이터로부터 유도할 수 없는
   의미론적 판정(어느 arm이 pack_based인지, 미측정 셀 WARNING, 열 순서·표시
   라벨, 뷰 C/D의 run 선택)은 만들어내지 않는다 — 호출부(CLI)가 그 보류 목록을
   리포트 본문에 명시해야 한다(REQ-010: 조용한 생략 금지).
"""
import re
from collections import Counter
from pathlib import Path

from tokenstats.core.ledger import load_ledger

_RID_RE = re.compile(r"^(?P<arm>.+)-n(?P<n>\d+)-r(?P<rep>\d+)$")


def _representative_sample(run_ids: list[str], cap: int = 5) -> list[str]:
    """run_id 목록에서 arm당 1건씩 뽑은 대표 표본을 낸다.

    단순 알파벳순 자르기는 arm 하나가 rep을 여러 개 가지면(예: ctx_clear가 3개)
    다른 arm을 밀어내 표본이 편향된다(HANDOFF에서 실측: 알파벳순 상위 5건이
    ctx_clear/flat 계열의 n=1 스모크런에 쏠려 정작 실측 n=8 run이 안 보였다).
    데이터의 최빈 n(피험자 수)에 맞는 run을 arm마다 하나씩, rep 오름차순으로
    고른다 — 스모크런(예: `-r99`, n=1)보다 실측 표본이 우선 노출된다.
    """
    parsed = []
    for rid in run_ids:
        m = _RID_RE.match(rid)
        parsed.append((rid, m.group("arm"), int(m.group("n")), int(m.group("rep")))
                      if m else (rid, rid, None, None))
    ns = [n for _, _, n, _ in parsed if n is not None]
    n_mode = Counter(ns).most_common(1)[0][0] if ns else None
    by_arm: dict[str, list] = {}
    for rid, arm, n, rep in parsed:
        by_arm.setdefault(arm, []).append((n, rep, rid))
    sample = []
    for arm in sorted(by_arm):
        cands = by_arm[arm]
        preferred = [c for c in cands if c[0] == n_mode] or cands
        preferred.sort(key=lambda c: (c[1] if c[1] is not None else 0, c[2]))
        sample.append(preferred[0][2])
    return sorted(sample)[:cap]


class SelectionEmpty(Exception):
    """프로파일이 기대한 run_id와 실재 run_id의 교집합이 0건일 때."""

    def __init__(self, expected: list[str], actual: list[str], profile_name: str):
        self.expected, self.actual, self.profile_name = expected, actual, profile_name
        super().__init__(self.diagnostic())

    def diagnostic(self) -> str:
        exp_sample = _representative_sample(self.expected)
        act_sample = _representative_sample(self.actual)
        lines = [
            "선택된 run 0건 — 리포트를 생성하지 않습니다.",
            f"  프로파일 '{self.profile_name}'이 기대한 run_id: "
            f"{', '.join(exp_sample)}{' …' if len(self.expected) > len(exp_sample) else ''}"
            f"  (총 {len(self.expected)}건)",
            f"  runs/에 실재하는 run_id 표본: "
            f"{', '.join(act_sample)}{' …' if len(self.actual) > len(act_sample) else ''}"
            f"  (총 {len(self.actual)}건)",
            "  교집합: 0건",
        ]
        exp_arms = {r.rsplit("-n", 1)[0] for r in self.expected}
        act_arms = {r.rsplit("-n", 1)[0] for r in self.actual}
        shared = exp_arms & act_arms
        if shared:
            lines.append(
                f"  힌트: arm은 {{{', '.join(sorted(shared))}}}가 겹치나 rep 대역이 다릅니다. "
                f"--profile 또는 --reps를 확인하십시오.")
        return "\n".join(lines)


def check_selection(profile, runs: Path, reps: list[int]) -> None:
    """선택된 run이 0건이면 SelectionEmpty."""
    expected = [profile.run_id(c, r) for c in profile.cells for r in reps]
    actual = sorted(p.name for p in Path(runs).iterdir() if p.is_dir())
    if expected and not (set(expected) & set(actual)):
        raise SelectionEmpty(expected, actual, profile.name)


def autodetect(runs: Path, ledger: Path | None = None) -> dict:
    """실재하는 run_id/variant/role/rep. `--profile` 없을 때의 폴백 정보원.

    ledger가 없으면(stage-stats) run_id만 낸다 — variant/role/rep은 run_id 디렉터리
    이름 파싱(각 CLI 몫)이나 ledger에서만 신뢰성 있게 얻을 수 있다.
    """
    info = {"run_ids": sorted(p.name for p in Path(runs).iterdir() if p.is_dir())}
    if ledger and Path(ledger).exists():
        rows = load_ledger(ledger)
        info["variants"] = sorted({r["variant"] for r in rows if "variant" in r})
        info["roles"] = sorted({r.get("role") for r in rows if r.get("role")})
        info["reps"] = sorted({r["rep"] for r in rows if "rep" in r})
    return info


def discover_arms(runs: Path, reps: list[int]) -> dict[str, Counter]:
    """`{runs}` 아래 실재 디렉터리 이름을 파싱해 arm -> Counter(n)을 낸다.

    지정된 reps에 걸리는 run_id만 센다. n(피험자 수)이 arm마다 다를 수 있어
    최빈값을 셀 단위로 각각 들고 있게 Counter로 반환한다 — 호출부가 전역
    n(대표값)을 고를지 셀별로 걸러낼지 정한다.
    """
    found: dict[str, Counter] = {}
    for p in sorted(Path(runs).iterdir()):
        if not p.is_dir():
            continue
        m = _RID_RE.match(p.name)
        if not m or int(m.group("rep")) not in reps:
            continue
        found.setdefault(m.group("arm"), Counter())[int(m.group("n"))] += 1
    return found
