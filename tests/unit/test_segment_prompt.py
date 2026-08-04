"""segmentation REQ-022 — 프롬프트: 턴 원문 전문·선언 어휘 한정."""
from tokenstats.core.domain import StageDef, StageSchema
from tokenstats.segment.labeler import build_prompt

SCHEMA = StageSchema(stages=(StageDef(id="plan", unit="plan", role="계획"),
                             StageDef(id="build", unit="build", role="구현")))
SEQ = [{"kind": "a", "usage": {}, "model": "m",
        "blocks": [{"type": "text", "text": "긴 본문 원문입니다"},
                   {"type": "tool_use", "name": "Bash",
                    "input": {"command": "echo hi"}}]},
       {"kind": "r", "text": "도구 결과 원문"}]


def test_seg_req022_prompt_contains_full_turn_text_and_numbers():
    p = build_prompt(SEQ, SCHEMA)
    assert "[턴 1]" in p and "[턴 2]" in p
    assert "긴 본문 원문입니다" in p and "echo hi" in p and "도구 결과 원문" in p


def test_seg_req022_prompt_lists_declared_ids_only():
    p = build_prompt(SEQ, SCHEMA)
    assert "plan" in p and "build" in p
    assert "선언된" in p and "evidence_quote" in p
