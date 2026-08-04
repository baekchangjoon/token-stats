"""트랜스크립트 → 턴 목록 파싱 (마커 귀속).

귀속 규칙:
  - 마커는 등장 시점부터 상태(stage, target)를 전환. 한 턴에 여러 마커(루프 배치)면
    그 턴은 (첫 마커 stage, "(batch)")로, 이후 턴은 마지막 마커 상태로.
  - Write 턴은 파일 경로 슬러그를 엔드포인트에 매칭해 target을 교차 보정.
"""
import re
from difflib import SequenceMatcher
from pathlib import Path

from tokenstats.core import domain
from tokenstats.core.profile import Profile
from tokenstats.core.transcript import load_sequence

# 분류표·마커 정규식·단계 체계의 정본은 core/domain.py 기본값 + 프로파일 TOML이다
# (범용화 ①·②). 이 모듈은 profile을 인자로 받아 그 설정을 쓴다.


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def match_ep_by_slug(path, ep_keys):
    """write 파일 경로 → 엔드포인트 (정규화 최장 공통 부분열 매칭)."""
    base = _norm(Path(path).stem)
    best, best_score = None, 0
    for k in ep_keys:
        p = _norm(k.split(" ", 1)[1])
        m = SequenceMatcher(None, base, p).find_longest_match(0, len(base), 0, len(p))
        if m.size > best_score:
            best, best_score = k, m.size
    return best if best_score >= 6 else None


def transcript_path(runs: Path, run_id: str) -> Path:
    return Path(runs) / run_id / "transcript.jsonl"


def load_entries(runs: Path, run_id: str):
    """전 타입 엔트리를 순서대로: assistant는 message.id 병합, user는 tool_result만."""
    return load_sequence(transcript_path(runs, run_id), include_tool_results=True)


def parse_run(runs: Path, run_id: str, ep_keys, profile: Profile):
    """턴 목록 [(stage, target, cost, out_tokens, writes)]. 마커<3이면 None.

    segmentation REQ-014: profile.segmentation.mode == "rules"면 마커 대신
    [marker_sets] 규칙으로 턴을 라벨링하는 parse_sequence_rules를 쓴다(마커≥3
    임계 없음 — rules 모드는 마커가 없는 데이터가 전제)."""
    seq = load_entries(runs, run_id)
    if seq is None:
        return None
    if profile is not None and profile.segmentation.mode == "rules":
        return parse_sequence_rules(seq, ep_keys, profile)
    return parse_sequence(seq, ep_keys, profile)


def parse_run_ex(runs: Path, run_id: str, ep_keys, profile: Profile):
    """(turns, skip_reason) — parse_run의 확장판(segmentation REQ-016).

    markers/rules 모드는 기존 parse_run에 그대로 위임하고 skip_reason은 항상
    None이다(두 모드엔 '이 run이 대상인가'라는 판단 자체가 없다). mode=llm이면
    이 run이 boundaries.json의 target.id인지부터 값싸게 확인해(`consume.
    peek_target_id`) 불일치 run은 재검증 없이 (None, 사유)로 돌려보낸다. 대상인
    run만 `consume.load_boundaries`로 정식 재검증(턴 수·구간·evidence 전부)한
    뒤 구간→턴 변환. `consume.BoundariesError`는 그대로 전파해 CLI가
    stderr + exit 1로 잇는다(호출부 책임)."""
    if profile is not None and profile.segmentation.mode == "llm":
        return _parse_run_llm(runs, run_id, ep_keys, profile)
    return parse_run(runs, run_id, ep_keys, profile), None


def _parse_run_llm(runs: Path, run_id: str, ep_keys, profile: Profile):
    from tokenstats.segment.consume import load_boundaries, peek_target_id
    boundaries_path = profile.segmentation.boundaries
    target_id = peek_target_id(boundaries_path)
    if target_id != run_id:
        return None, f"boundaries 대상 아님(target={target_id})"
    seq = load_entries(runs, run_id)
    if seq is None:
        return None, None
    segments = load_boundaries(boundaries_path, seq, run_id, profile.stage_schema.ids)
    return turns_from_segments(seq, segments, ep_keys, profile), None


def labels_from_segments(seq, segments) -> list:
    """boundaries.json에서 얻은 Segment 리스트 → 캐논 턴별 stage 라벨 스트림
    (길이 = len(seq), 구간 밖 턴은 None=미귀속). `turns_from_segments`와
    kiro-stats의 approx 층(`kiro/approx_view.py::_labels_for`)이 공유하는
    구간→라벨 전개 로직(segmentation REQ-007/016) — 중복 구현 방지."""
    labels = [None] * len(seq)
    for seg in segments:
        for i in range(seg.start_turn, seg.end_turn + 1):
            labels[i - 1] = seg.stage
    return labels


def turns_from_segments(seq, segments, ep_keys, profile: Profile):
    """boundaries.json에서 얻은 Segment 리스트 → 5-튜플 턴 목록(llm 모드 공유
    헬퍼 — stage-stats의 `_parse_run_llm`과 kiro-stats의 `kiro/marker_view.py
    ::build`가 함께 쓴다). 구간 밖 턴은 '미귀속'(parse_sequence_rules와 동일
    관례)."""
    return _turns_from_labels(seq, labels_from_segments(seq, segments), ep_keys, profile)


def parse_sequence(seq, ep_keys, profile: Profile | None = None, with_indices: bool = False):
    """캐논 시퀀스(load_sequence 형태)를 턴 목록으로. 파일 IO와 무관 —
    다른 소스(예: Kiro SQLite)가 같은 형태의 seq를 만들면 이 로직을 그대로 재사용한다.

    profile 생략 시 도메인 기본값(마커/단계/분류/단가의 범용 기본값 — 단계 체계는
    빈 기본)을 쓴다 — 프로파일이 없는 소비자(Kiro 등)용. parse_run은 자신의
    profile을 넘긴다.

    스키마가 비어 있으면(단계 체계 미선언) 마커 회수를 필터링하지 않는다 — 등장하는
    단계명을 전부 통과시킨다(generalization REQ-006 "kiro-stats는 스키마 없이도
    마커 실측 기반으로 렌더"의 전제). 스키마가 선언된 경우의 기존 필터(선언된 단계
    id만 통과)는 그대로다.

    segmentation REQ-001/002: with_indices=True면 각 튜플 끝에 캐논 시퀀스
    1-기준 인덱스(kind:'r' 포함해 센 위치)를 덧붙인다(옵트인 — 기존 호출부
    무파괴)."""
    if profile is None:
        schema, marker_re = domain.DEFAULT_STAGE_SCHEMA, domain.DEFAULT_MARKER_RE
        classify_stage, pricing = domain.DEFAULT_STAGE_CLASSIFY, domain.DEFAULT_PRICING
    else:
        schema, marker_re = profile.stage_schema, profile.marker_re
        classify_stage, pricing = profile.classify_stage, profile.pricing
    stage_ids, norm_stage = set(schema.ids), schema.norm
    schema_declared = bool(stage_ids)
    turns, stage, target, n_markers = [], "초기(마커 이전)", "GLOBAL", 0
    for turn_idx, e in enumerate(seq, start=1):
        if e["kind"] == "r":  # 루프 echo의 런타임 마커 — 이후 턴에 적용
            mks = [(norm_stage(s), t.strip()) for s, t in marker_re.findall(e["text"])
                   if not schema_declared or norm_stage(s) in stage_ids]
            if mks:
                n_markers += len(mks)
                # 직전 assistant 턴(배치 실행)을 소급 재귀속: (첫 마커, batch)
                if len(mks) > 1 and turns:
                    _, _, c0, o0, w0, *rest = turns[-1]
                    turns[-1] = (mks[0][0], "(batch)", c0, o0, w0, *rest)
                stage, target = mks[-1]
            continue
        writes, literal_marker = [], None
        for b in e["blocks"]:
            if b.get("type") != "tool_use":
                continue
            inp = b.get("input", {})
            if b.get("name") == "Bash":
                mk = marker_re.search(inp.get("command", "") or "")
                if mk and (not schema_declared or norm_stage(mk.group(1)) in stage_ids):
                    literal_marker = (norm_stage(mk.group(1)), mk.group(2).strip())
                    n_markers += 1
            elif b.get("name") in ("Write", "Edit"):
                p = inp.get("file_path", "")
                sz = len(inp.get("content") or inp.get("new_string") or "")
                writes.append((classify_stage.classify(p), sz, p))
        if literal_marker:
            stage, target = literal_marker
        # write 슬러그로 target 교차 보정 (저작 턴의 EP 귀속 정밀화)
        t_target = target
        for kind, _, p in writes:
            if kind in ("SQL", "TestCode", "Spec(template)"):
                m = match_ep_by_slug(p, ep_keys)
                if m:
                    t_target = m
                    break
        model = pricing.resolve(e["model"])
        row = (stage, t_target, pricing.msg_cost(e["usage"], model),
               e["usage"].get("output_tokens", 0), writes)
        turns.append((row + (turn_idx,)) if with_indices else row)
    return turns if n_markers >= 3 else None


def parse_sequence_rules(seq, ep_keys, profile: Profile):
    """rules 모드 턴 목록 — 마커 대신 [marker_sets] 규칙 라벨 (segmentation REQ-014).

    반환 형태는 parse_sequence와 동일한 5-튜플 리스트(하류 렌더 재사용). 마커≥3
    임계는 적용하지 않는다 — rules 모드는 마커가 없는 데이터가 전제다."""
    from tokenstats.segment.rules import label_turns
    marker_set = profile.marker_sets[profile.segmentation.marker_set]
    labels = label_turns(seq, marker_set)
    return _turns_from_labels(seq, labels, ep_keys, profile)


def _turns_from_labels(seq, labels, ep_keys, profile: Profile):
    """턴별 stage 라벨 스트림(None=미귀속) → 5-튜플 턴 목록 — rules 모드
    (parse_sequence_rules)와 llm 모드(turns_from_segments)가 공유하는 조립 로직
    (segmentation REQ-014/016)."""
    classify_stage, pricing = profile.classify_stage, profile.pricing
    turns = []
    for e, stage in zip(seq, labels):
        if e["kind"] != "a":
            continue
        writes = []
        for b in e["blocks"]:
            if b.get("type") == "tool_use" and b.get("name") in ("Write", "Edit"):
                inp = b.get("input", {})
                p = inp.get("file_path", "")
                sz = len(inp.get("content") or inp.get("new_string") or "")
                writes.append((classify_stage.classify(p), sz, p))
        t_target = "GLOBAL"
        for kind, _, p in writes:
            if kind in ("SQL", "TestCode", "Spec(template)"):
                m = match_ep_by_slug(p, ep_keys)
                if m:
                    t_target = m
                    break
        model = pricing.resolve(e["model"])
        turns.append((stage or "미귀속", t_target,
                      pricing.msg_cost(e["usage"], model),
                      e["usage"].get("output_tokens", 0), writes))
    return turns
