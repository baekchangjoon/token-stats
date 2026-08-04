"""마커 분석기: SQLite 트랜스크립트의 단계 마커(STAGE_BEGIN)로 단계, fs_write로 산출물유형.

정직 게이트: cost_policy(billing).render_usd가 False(plan/unknown)면 cost·토큰을
view_data에 담지 않는다 — msg_cost는 bedrock 경로에서만.
"""
import dataclasses
from collections import defaultdict

from tokenstats.core import domain
from tokenstats.core.kiro import to_sequence
from tokenstats.core.kiro_cost import cost_policy
from tokenstats.segment.consume import load_boundaries, peek_target_id
from tokenstats.stage.parse import parse_sequence, parse_sequence_rules, turns_from_segments


def build(conversations, billing, ep_keys, profile=None) -> dict:
    """profile 생략 시 도메인 기본값(빈 단계 체계 — 마커 실측 등장순 렌더,
    generalization REQ-006)을 쓴다. profile을 주면 그 [markers]/[stage_schema]/
    [classify]가 파싱·정렬에 적용된다(generalization REQ-012).

    [pricing]은 REQ-012가 명시적으로 범위 밖으로 둔다 — kiro의 bedrock USD는
    cost_policy(billing)가 판정한 과금모드 하의 도메인 기본 단가로 계산해야지,
    프로파일의 [pricing](다른 CLI들의 모델 단가표 덮어쓰기 용도)이 여기 새어들어와
    kiro cost_usd를 재계산하면 안 된다. 그래서 parse_sequence에는 profile을 그대로
    넘기지 않고, pricing만 도메인 기본값으로 되돌린 사본을 넘긴다.

    반환에 `schema_mismatch`(bool)를 담는다(generalization REQ-026, Task 6 리뷰
    재심에서 역전파). [stage_schema]가 선언된 상태에서 어떤 대화가 필터 후
    None(마커<3 취급)이 됐을 때, 그게 "마커 자체가 없어서"인지 "마커는 있는데
    선언된 스키마 밖이라 걸러져서"인지를 구분해야 한다 — 후자를 전자로 오인하면
    "마커 3개 이상인 파이프라인 대화가 없습니다"라는 거짓 사유를 리포트에 남긴다.
    공유 parse_sequence의 시그니처(다른 소비자 stage-stats도 쓴다)는 바꾸지 않고,
    걸러진 대화에 한해 스키마만 비운 사본으로 한 번 더 파싱해 "필터 전에는 마커
    임계(≥3)를 충족했는가"만 확인한다(반환값 확장 대신 재파싱 — 단순함 우선)."""
    policy = cost_policy(billing)
    render_usd = policy["render_usd"]
    kiro_profile = (dataclasses.replace(profile, pricing=domain.DEFAULT_PRICING)
                   if profile is not None else None)
    # segmentation REQ-014: rules 모드는 마커가 없는 데이터가 전제 — 마커≥3 임계도
    # 그 임계를 우회했는지 판별하는 schema_mismatch 재파싱도 rules 모드엔 무의미하다
    # (parse_sequence_rules는 절대 None을 반환하지 않는다).
    rules_mode = kiro_profile is not None and kiro_profile.segmentation.mode == "rules"
    # segmentation REQ-016: llm 모드는 boundaries.json이 대화 하나만 겨냥한다 —
    # target.id와 다른 conversation_id는 재검증 없이 생략 사유로 넘긴다(대상
    # 판별도 마커 임계도 무의미해 rules_mode처럼 schema_mismatch 재파싱 대상이 아니다).
    llm_mode = kiro_profile is not None and kiro_profile.segmentation.mode == "llm"
    schema_declared = (not rules_mode and not llm_mode and kiro_profile is not None
                       and bool(kiro_profile.stage_schema.ids))
    unfiltered_profile = (dataclasses.replace(kiro_profile, stage_schema=domain.DEFAULT_STAGE_SCHEMA)
                         if schema_declared else None)
    stages = defaultdict(dict)
    arts = defaultdict(lambda: [0, 0])
    n_runs = 0
    schema_mismatch = False
    skipped = []
    for conv in conversations:
        seq = to_sequence(conv)
        if llm_mode:
            cid = conv.get("_conversation_id")
            boundaries_path = kiro_profile.segmentation.boundaries
            target_id = peek_target_id(boundaries_path)
            if target_id != cid:
                skipped.append({"conversation_id": cid,
                                "reason": f"boundaries 대상 아님(target={target_id})"})
                continue
            segments = load_boundaries(boundaries_path, seq, cid, kiro_profile.stage_schema.ids)
            turns = turns_from_segments(seq, segments, ep_keys, kiro_profile)
        elif rules_mode:
            turns = parse_sequence_rules(seq, ep_keys, kiro_profile)
        else:
            turns = parse_sequence(seq, ep_keys, profile=kiro_profile)   # 마커<3이면 None
            if turns is None:
                if (unfiltered_profile is not None
                        and parse_sequence(seq, ep_keys, profile=unfiltered_profile) is not None):
                    schema_mismatch = True  # 마커는 임계(≥3) 충족 — 스키마 밖이라 걸러졌을 뿐
                continue
        n_runs += 1
        for stage, _target, cost, out_t, writes in turns:
            s = stages[stage]
            if render_usd:                     # bedrock에서만 cost·토큰 키 자체를 생성
                s["cost_usd"] = s.get("cost_usd", 0.0) + cost
                s["out_tokens"] = s.get("out_tokens", 0) + out_t
            for kind, sz, _ in writes:
                arts[kind][0] += 1
                arts[kind][1] += sz
    return {"rendered": True, "n_runs": n_runs, "schema_mismatch": schema_mismatch,
            "stages": {k: dict(v) for k, v in stages.items()},
            "artifact_types": {k: {"count": n, "chars": c} for k, (n, c) in arts.items()},
            "skipped": skipped}
