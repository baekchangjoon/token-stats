"""마커 분석기: SQLite 트랜스크립트의 LEGACY 마커로 단계, fs_write로 산출물유형.

정직 게이트: cost_policy(billing).render_usd가 False(plan/unknown)면 cost·토큰을
view_data에 담지 않는다 — msg_cost는 bedrock 경로에서만.
"""
from collections import defaultdict

from tokenstats.core.kiro import to_sequence
from tokenstats.core.kiro_cost import cost_policy
from tokenstats.stage.parse import parse_sequence


def build(conversations, billing, ep_keys) -> dict:
    policy = cost_policy(billing)
    render_usd = policy["render_usd"]
    stages = defaultdict(dict)
    arts = defaultdict(lambda: [0, 0])
    n_runs = 0
    for conv in conversations:
        seq = to_sequence(conv)
        turns = parse_sequence(seq, ep_keys)   # 마커<3이면 None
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
