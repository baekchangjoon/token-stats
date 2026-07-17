import json

from tokenstats.core.transcript import load_sequence


def _write(path, records):
    path.write_text("\n".join(json.dumps(r) for r in records))


def test_load_sequence_merges_blocks_by_message_id(tmp_path):
    """같은 message.id의 content 블록이 여러 줄에 흩어져 있으면 하나로 병합한다.

    중요: 첫 번째 usage를 선택하는지 마지막 usage를 선택하는지 검증하기 위해
    두 레코드의 usage 값을 의도적으로 다르게 설정한다. 값이 같으면 회귀 감지 불가.
    """
    tr = tmp_path / "transcript.jsonl"
    _write(tr, [
        {"type": "assistant", "message": {"id": "m1", "usage": {"output_tokens": 5},
                                          "model": "claude-opus-4-8",
                                          "content": [{"type": "text", "text": "a"}]}},
        {"type": "assistant", "message": {"id": "m1", "usage": {"output_tokens": 999},
                                          "model": "claude-opus-4-8",
                                          "content": [{"type": "tool_use", "name": "Bash"}]}},
    ])
    seq = load_sequence(tr, include_tool_results=False)
    assert len(seq) == 1
    assert len(seq[0]["blocks"]) == 2
    # First occurrence's usage (5) is kept, not the second (999)
    assert seq[0]["usage"] == {"output_tokens": 5}


def test_load_sequence_excludes_tool_results_when_asked(tmp_path):
    tr = tmp_path / "transcript.jsonl"
    _write(tr, [
        {"type": "assistant", "message": {"id": "m1", "usage": {}, "model": "x",
                                          "content": []}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "STDOUT"}]}},
    ])
    assert len(load_sequence(tr, include_tool_results=False)) == 1

    seq = load_sequence(tr, include_tool_results=True)
    assert len(seq) == 2
    assert seq[1]["kind"] == "r"
    assert "STDOUT" in seq[1]["text"]


def test_load_sequence_missing_file_returns_none(tmp_path):
    assert load_sequence(tmp_path / "nope.jsonl", include_tool_results=True) is None
