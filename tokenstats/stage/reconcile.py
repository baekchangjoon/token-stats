"""마커-증거 대사(reconciliation).

마커는 '단계를 시작했다는 선언'일 뿐이므로, 스킬 실행 횟수와 산출물 존재로 실제
수행 여부를 교차 검증한다.

두 술어를 구분해 쓴다 — 하나로 합치면 수치가 조용히 바뀐다:
  - cell.template_like (넓음): spec JSON의 VTC_ 케이스를 step2b 증거에 가산
  - cell.pack_based    (좁음): 마커 부재 + 증거 존재 = '프리번들 수행(정상)' 판정
"""
from collections import Counter
from pathlib import Path

from tokenstats.core.profile import Cell, Profile
from tokenstats.stage.parse import load_entries

# pack 기반 암(프리번들로 분석 단계를 하네스가 대신 수행하는 토폴로지)은
# analysis_stages에 속한 단계에서 마커 부재+증거 존재가 정상이다. 정본은
# profile.stage_schema.analysis_stages(프로파일 [stage_schema] 선언) 하나뿐이다 —
# reconcile()은 그 값을 인자로 받아 판정한다(generalization REQ-009: 모듈 상수
# ANALYSIS_STAGES는 잔여 결합이었을 뿐 런타임 판정은 이미 profile 경유였다).


def _verdict_for_stage(mk: int, ev: int, cell: Cell, stage: str, analysis_stages: set) -> str:
    """단계 하나의 판정. reconcile()에서 추출 — 순수 함수라 단위 테스트로 직접
    구동할 수 있고(tests/unit/test_reconcile_predicates.py 참고), 로직은 옮기기만
    했을 뿐 바꾸지 않았다.

    반드시 cell.pack_based만 읽는다 — cell.template_like로 바뀌면 프리번들 암이
    아닌데도 '정상'으로 오판정된다. 두 술어는 독립이다(core/profile.py 참고)."""
    if not mk and ev and cell.pack_based and stage in analysis_stages:
        return "△ 프리번들 수행(정상)"
    return ("✅ 일치" if mk and ev else
            "⚠️ 마커만 — 작업 생략 의심" if mk else
            "△ 증거만 — 마커 누락" if ev else "—")


def count_step2b_artifacts(snap: Path) -> int:
    """vtc-* 디렉터리의 산출물 수.

    legacy는 `vtc-red/*` + `vtc*/*` 를 더했는데, 후자가 전자를 포함하므로
    vtc-red 안의 파일이 두 번 세졌다 (세션1 batched-n8-r3에서 8건 실측 — 버그가
    있으면 16으로 이중집계됨). set으로 합집합을 취한다.
    """
    return count_evidence(snap, ("artifacts/vtc*/*",))


def count_evidence(snap: Path, globs) -> int:
    """증거 글롭들의 산출물 수 — resolve 합집합.

    글롭끼리 겹치는 파일을 두 번 세지 않는다(REQ-020의 vtc glob 이중집계와 같은
    부류의 버그를 글롭 목록 일반화 시점에 원천 차단). legacy는 글롭별 len 합산이라
    겹치면 이중집계였다 — 예: step4의 `**/*Test*.java`와 `specs/*`는
    `snapshot/specs/FooTest.java` 같은 병리적 레이아웃에서 겹칠 수 있다. 그런
    레이아웃에서 legacy보다 작은(=정확한) 값이 나오는 것은 **의도된 수리**다.
    골든 데이터셋(rv3/session1)에는 겹침이 없어 골든 무영향(테스트로 확인).
    """
    return len({p.resolve() for g in globs for p in snap.glob(g)})


def reconcile(runs: Path, run_id: str, cell: Cell, profile: Profile):
    """단계별: 마커 수 vs 실행/산출물 증거 → 일치/마커만/증거만."""
    seq = load_entries(runs, run_id)
    if seq is None:
        return None
    schema, marker_re = profile.stage_schema, profile.marker_re
    stage_ids, norm_stage = set(schema.ids), schema.norm
    skill_stage = schema.skill_stage
    markers = Counter()
    skills = Counter()
    for e in seq:
        if e["kind"] == "r":
            for s, t in marker_re.findall(e["text"]):
                if norm_stage(s) in stage_ids:
                    markers[norm_stage(s)] += 1
        else:
            for b in e["blocks"]:
                if b.get("type") == "tool_use" and b.get("name") == "Bash":
                    cmd = b.get("input", {}).get("command", "") or ""
                    # command 텍스트 마커는 tool_result에서 중복 집계되므로 카운트 제외
                    for sk, st in skill_stage.items():
                        if sk in cmd:
                            skills[st] += 1
    snap = Path(runs) / run_id / "snapshot"
    art = {s.id: count_evidence(snap, s.evidence_globs) for s in schema.stages}
    rows = []
    for st in schema.ids:
        mk, ev = markers.get(st, 0), skills.get(st, 0) + art.get(st, 0)
        verdict = _verdict_for_stage(mk, ev, cell, st, schema.analysis_stages)
        rows.append((st, mk, skills.get(st, 0), art.get(st, 0), verdict))
    return rows
