"""approx 층 — plan 모드 근사 토큰 (segmentation REQ-003~009).

정직 게이트: 여기 수치는 측정이 아니라 근사다. measured 키 공간(views.*)과
분리된 최상위 approx 블록에만 담고, $ 환산을 절대 만들지 않는다.
"""
from collections import defaultdict

from tokenstats.core.kiro import to_sequence, usage_or_none
from tokenstats.core.kiro_cost import KIRO_CONTEXT_WINDOW
from tokenstats.segment.canon import rle_segments
from tokenstats.stage.parse import parse_sequence

_BASIS = ["context_usage_percentage", "response_size"]


def is_plan_like(conv) -> bool:
    """대화의 모든 request_metadata가 실측 토큰 부재(usage_or_none None)인가.

    REQ-006의 정직 게이트 술어 — bedrock 등 실측 대화는 False. 빈 history는
    "plan-like"로 보지 않는다(근거가 아예 없으므로). `build()`의 내부 필터
    루프와 `cli_kiro`의 approx_view.build 호출 게이트가 이 술어를 공유한다
    (fix round 1, Important 2 — 정직 게이트 술어 중복 제거)."""
    rms = [h.get("request_metadata") or {} for h in (conv.get("history") or [])]
    return bool(rms) and all(usage_or_none(rm) is None for rm in rms)


def _window(conv) -> tuple[int, str]:
    w = (conv.get("model_info") or {}).get("context_window_tokens")
    if isinstance(w, int) and not isinstance(w, bool) and w > 0:
        return w, "model_info"
    return KIRO_CONTEXT_WINDOW, "fallback_constant"


def _labels_for(conv, seq, ep_keys, profile):
    """대화의 캐논 턴별 stage 라벨(길이 = len(seq)) — [segmentation] 모드 소비."""
    mode = profile.segmentation.mode if profile is not None else "markers"
    if mode == "rules":
        from tokenstats.segment.rules import label_turns
        return label_turns(seq, profile.marker_sets[profile.segmentation.marker_set])
    if mode == "llm":
        # segmentation REQ-016: boundaries.json이 대화 하나만 겨냥한다 — cid가
        # target.id와 다르면(대상 아님) kiro의 llm 소비 생략 의미론과 일치하게
        # 전 턴 None(미귀속)으로 돌려보낸다(marker_view.build의 skipped와 동일
        # 판정, peek_target_id로 값싸게 먼저 거른다). 대상 대화만
        # load_boundaries로 정식 재검증한 뒤 구간을 라벨 스트림으로 펼친다
        # (turns_from_segments와 동일 로직 — stage/parse.labels_from_segments
        # 공유 헬퍼). BoundariesError는 그대로 전파해 cli_kiro의 exit 1
        # 경로가 잡는다(marker_view와 동일 계약).
        from tokenstats.segment.consume import load_boundaries, peek_target_id
        from tokenstats.stage.parse import labels_from_segments
        cid = conv.get("_conversation_id")
        boundaries_path = profile.segmentation.boundaries
        target_id = peek_target_id(boundaries_path)
        if target_id != cid:
            return [None] * len(seq)
        segments = load_boundaries(boundaries_path, seq, cid, profile.stage_schema.ids)
        return labels_from_segments(seq, segments)
    # markers(기본): with_indices 턴에서 라벨 스트림 복원(마커<3이면 전부 미귀속).
    # r 턴 위치는 직전 stage로 전방 귀속한다 — 마커 의미론(마커는 등장부터 상태
    # 전환)과 일치하고, 안 하면 rle_segments가 같은 stage 연속 구간을 r 턴마다
    # 1턴 구간으로 조각내 REQ-002 계약을 어긴다(리뷰 G-I1/F-I3).
    turns = parse_sequence(seq, ep_keys, profile=profile, with_indices=True)
    labels = [None] * len(seq)
    for stage, _t, _c, _o, _w, idx in (turns or []):
        # parse_sequence의 마커 이전 sentinel("초기(마커 이전)")은 선언된 단계가
        # 아니다 — approx에서는 미귀속(None)으로 매핑한다(REQ-007 unattributed).
        labels[idx - 1] = None if stage == "초기(마커 이전)" else stage
    resolved, last = [], None
    for s in labels:
        last = s or last
        resolved.append(last)
    return resolved


def build(conversations, profile=None, ep_keys=()) -> dict:
    rows = defaultdict(lambda: {"approx_context_tokens_delta": 0,
                                "response_size_sum": 0, "n_turns": 0,
                                "n_context_shrink": 0})
    sources = {"model_info": 0, "fallback_constant": 0}
    n_convs, any_basis = 0, False
    for conv in conversations:
        # REQ-006: 실측 토큰이 있는 대화는 approx를 만들지 않는다
        if not is_plan_like(conv):
            continue
        rms = [h.get("request_metadata") or {} for h in (conv.get("history") or [])]
        cups = [rm.get("context_usage_percentage") for rm in rms]
        if not any(isinstance(c, (int, float)) for c in cups):
            continue                     # 구버전 스키마 — 생략 사유는 호출부가
        any_basis = True
        n_convs += 1
        w, src = _window(conv)
        sources[src] += 1
        seq = to_sequence(conv)
        labels = _labels_for(conv, seq, ep_keys, profile)
        # a 엔트리 k번째 ↔ hist[k] ↔ 캐논 인덱스 매핑
        a_indices = [i + 1 for i, e in enumerate(seq) if e["kind"] == "a"]
        seg_of = {}
        for s in rle_segments(labels):
            for t in range(s.start_turn, s.end_turn + 1):
                seg_of[t] = s.stage
        prev_ctx = 0
        for k, rm in enumerate(rms):
            cup = rm.get("context_usage_percentage")
            if not isinstance(cup, (int, float)):
                continue
            ctx = round(cup / 100 * w)
            delta = ctx - prev_ctx
            prev_ctx = ctx
            stage = seg_of.get(a_indices[k]) if k < len(a_indices) else None
            row = rows[stage if stage is not None else "__unattributed__"]
            row["n_turns"] += 1
            rs = rm.get("response_size")
            if isinstance(rs, (int, float)):
                row["response_size_sum"] += int(rs)
            if delta >= 0:
                row["approx_context_tokens_delta"] += delta
            else:
                row["n_context_shrink"] += 1
    if not any_basis:
        return {"rendered": False,
                "reason": "plan 대화에 context_usage_percentage가 없어 approx 층을 "
                          "만들 수 없습니다(구버전 스키마 또는 실측 대화만 존재)"}
    unattributed = rows.pop("__unattributed__", None)
    total = {"approx_context_tokens_delta": 0, "response_size_sum": 0,
             "n_turns": 0, "n_context_shrink": 0}
    for row in list(rows.values()) + ([unattributed] if unattributed else []):
        for key in total:
            total[key] += row[key]
    out = {"rendered": True, "attribution": "approx",
           "assumptions": {"basis": list(_BASIS), "window_sources": sources,
                           "fallback_window": KIRO_CONTEXT_WINDOW},
           "n_conversations": n_convs, "stages": dict(rows), "total": total}
    if unattributed:
        out["unattributed"] = unattributed
    return out
