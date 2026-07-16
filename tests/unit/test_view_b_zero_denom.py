"""REQ-005 — 뷰 B의 rt/(rt+gen_total) div/0 가드.

골든(session1)은 이 분기를 구조적으로 보호하지 못한다 — session1의 뷰 B 그룹(flat ×
opus, batched × sonnet, flat+template × sonnet)은 실제로 write도 하고 추론 output도
0이 아니라서 rt+gen_total이 항상 양수다. 이 분기(write 전무 *이면서* 추론 output도
전무한 run)를 golden으로 구동할 방법이 없어, 합성 트랜스크립트로 단위 테스트한다
(task-9-brief.md 트랩 경고 참고).
"""
import json

from tokenstats.core.profile import Profile
from tokenstats.views import b_artifacts


def _write_zero_output_transcript(run_dir):
    run_dir.mkdir(parents=True)
    line = {"type": "assistant",
           "message": {"id": "msg1", "model": "claude-opus-4-8",
                       "usage": {"output_tokens": 0}, "content": []}}
    (run_dir / "transcript.jsonl").write_text(json.dumps(line) + "\n")


def test_zero_writes_and_zero_reasoning_output_skips_with_reason(tmp_path):
    """write도 없고(gen_total=0) 추론 output도 없으면(rt=0) division 없이 생략 문구를 낸다.

    Finding 1 회귀 테스트: 생략 사유 문장이 있어도 표의 '추론/탐색/보고' 행이
    grand=1 폴백 때문에 fabricated **0%**를 찍으면 "측정된 0%"로 오독된다 —
    그 행은 반드시 '—'여야 한다. 라벨이 이미 '그룹'을 포함해도 문구가
    '그룹 그룹'으로 겹치지 않아야 한다.
    """
    runs = tmp_path / "runs"
    _write_zero_output_transcript(runs / "fake-n1-r1")
    profile = Profile(
        name="unit-test", cells=[], default_reps=[1], n=1,
        run_id_template="{arm}-n{n}-r{rep}",
        view_groups={"B": [{"label": "제로 그룹", "run_ids": ["fake-n1-r1"], "model": "opus"}]})

    lines, view_data = b_artifacts.render(runs, profile)
    body = "\n".join(lines)

    assert "ZeroDivisionError" not in body  # render 자체가 크래시하지 않았다는 방증
    assert "생략" in body
    assert "제로 그룹" in body
    assert "그룹 그룹" not in body, "라벨에 이미 '그룹'이 있으면 단어가 겹치면 안 된다"
    reasoning_row = next(line for line in lines if "추론/탐색/보고" in line)
    assert "0%" not in reasoning_row, "denom=0인데도 fabricated 0%가 렌더되면 안 된다"
    assert "—" in reasoning_row, "denom=0이면 비율 열은 '—'여야 한다"

    # REQ-016: 이 분기는 골든이 구조적으로 보호하지 못하므로(위 docstring 참고),
    # JSON view_data의 summary_skipped_reason 필드도 여기서 직접 검증한다.
    group = view_data["groups"][0]
    assert group["reasoning"]["share"] is None, "denom=0이면 share가 fabricated 0.0이면 안 된다"
    assert group["summary_skipped_reason"] and "제로 그룹" in group["summary_skipped_reason"]
