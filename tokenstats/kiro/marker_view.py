"""마커 분석기: SQLite 트랜스크립트의 LEGACY 마커로 단계, fs_write로 산출물유형.

정직 게이트: cost_policy(billing).render_usd가 False(plan/unknown)면 cost·토큰을
view_data에 담지 않는다 — msg_cost는 bedrock 경로에서만.
"""
import dataclasses
from collections import defaultdict

from tokenstats.core import domain
from tokenstats.core.kiro import to_sequence
from tokenstats.core.kiro_cost import cost_policy
from tokenstats.stage.parse import parse_sequence


def build(conversations, billing, ep_keys, profile=None) -> dict:
    """profile 생략 시 도메인 기본값(빈 단계 체계 — 마커 실측 등장순 렌더,
    generalization REQ-006)을 쓴다. profile을 주면 그 [markers]/[stage_schema]/
    [classify]가 파싱·정렬에 적용된다(generalization REQ-012).

    [pricing]은 REQ-012가 명시적으로 범위 밖으로 둔다 — kiro의 bedrock USD는
    cost_policy(billing)가 판정한 과금모드 하의 도메인 기본 단가로 계산해야지,
    프로파일의 [pricing](다른 CLI들의 모델 단가표 덮어쓰기 용도)이 여기 새어들어와
    kiro cost_usd를 재계산하면 안 된다. 그래서 parse_sequence에는 profile을 그대로
    넘기지 않고, pricing만 도메인 기본값으로 되돌린 사본을 넘긴다."""
    policy = cost_policy(billing)
    render_usd = policy["render_usd"]
    kiro_profile = (dataclasses.replace(profile, pricing=domain.DEFAULT_PRICING)
                   if profile is not None else None)
    stages = defaultdict(dict)
    arts = defaultdict(lambda: [0, 0])
    n_runs = 0
    for conv in conversations:
        seq = to_sequence(conv)
        turns = parse_sequence(seq, ep_keys, profile=kiro_profile)   # 마커<3이면 None
        if turns is None:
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
    return {"rendered": True, "n_runs": n_runs,
            "stages": {k: dict(v) for k, v in stages.items()},
            "artifact_types": {k: {"count": n, "chars": c} for k, (n, c) in arts.items()}}
