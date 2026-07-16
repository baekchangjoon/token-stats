"""마커-증거 대사(reconciliation).

마커는 '단계를 시작했다는 선언'일 뿐이므로, 스킬 실행 횟수와 산출물 존재로 실제
수행 여부를 교차 검증한다.

두 술어를 구분해 쓴다 — 하나로 합치면 수치가 조용히 바뀐다:
  - cell.template_like (넓음): spec JSON의 VTC_ 케이스를 step2b 증거에 가산
  - cell.pack_based    (좁음): 마커 부재 + 증거 존재 = '프리번들 수행(정상)' 판정
"""
import json
from collections import Counter
from pathlib import Path

from tokenstats.core.profile import Cell
from tokenstats.stage.marker import MARKER_RE, SKILL_STAGE, STAGES, norm_stage
from tokenstats.stage.parse import load_entries


def reconcile(runs: Path, run_id: str, cell: Cell):
    """단계별: 마커 수 vs 실행/산출물 증거 → 일치/마커만/증거만."""
    seq = load_entries(runs, run_id)
    if seq is None:
        return None
    markers = Counter()
    skills = Counter()
    for e in seq:
        if e["kind"] == "r":
            for s, t in MARKER_RE.findall(e["text"]):
                if norm_stage(s) in STAGES:
                    markers[norm_stage(s)] += 1
        else:
            for b in e["blocks"]:
                if b.get("type") == "tool_use" and b.get("name") == "Bash":
                    cmd = b.get("input", {}).get("command", "") or ""
                    mk = MARKER_RE.search(cmd)
                    if mk and norm_stage(mk.group(1)) in STAGES:
                        pass  # command 텍스트 마커는 tool_result에서 중복 집계되므로 카운트 제외
                    for sk, st in SKILL_STAGE.items():
                        if sk in cmd:
                            skills[st] += 1
    snap = Path(runs) / run_id / "snapshot"
    art = {
        "prestep": len(list(snap.glob("artifacts/test-env/*"))),
        "step1": len(list(snap.glob("artifacts/dev-stack/*"))),
        "step0": len(list(snap.glob("artifacts/dep-tree/*"))) + len(list(snap.glob("artifacts/dependency-tree/*"))),
        "step2": len(list(snap.glob("artifacts/test-plan/*"))),
        "step2b": len(list(snap.glob("artifacts/vtc-red/*"))) + len(list(snap.glob("artifacts/vtc*/*"))),
        "step3": len(list(snap.glob("**/sql/*.sql"))) + len(list(snap.glob("artifacts/analyze-*/*"))),
        "step4": len(list(snap.glob("**/*Test*.java"))) + len(list(snap.glob("artifacts/../.legacy-exp/specs/*"))) + len(list(snap.glob("specs/*"))),
        "step5": len(list(snap.glob("artifacts/validation/*"))),
    }
    # step2b 보강: 생성 테스트의 VTC_ 메소드 수 (template은 spec의 VTC 케이스)
    vtc = 0
    for f in snap.glob("**/*Test*.java"):
        vtc += f.read_text(errors="replace").count("void VTC_")
    if cell.template_like:
        for f in snap.glob("**/specs/*.json"):
            try:
                vtc += sum(1 for t in json.loads(f.read_text()).get("tests", [])
                           if t.get("name", "").startswith("VTC_"))
            except Exception:
                pass
    art["step2b"] += vtc
    rows = []
    # pack 기반 암(prebundled/graph_rag/ctx_clear-팩주입)은 분석(step0~3)을 하네스가
    # 프리번들로 수행하므로 마커 부재+증거 존재가 정상이다 (rv2 백서 §5.3, agy R1).
    analysis_stages = {"step0", "step1", "step2", "step2b", "step3"}
    for st in STAGES:
        mk, ev = markers.get(st, 0), skills.get(st, 0) + art.get(st, 0)
        if not mk and ev and cell.pack_based and st in analysis_stages:
            verdict = "△ 프리번들 수행(정상)"
        else:
            verdict = ("✅ 일치" if mk and ev else
                       "⚠️ 마커만 — 작업 생략 의심" if mk else
                       "△ 증거만 — 마커 누락" if ev else "—")
        rows.append((st, mk, skills.get(st, 0), art.get(st, 0), verdict))
    return rows
