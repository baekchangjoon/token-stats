"""rules 모드 — 선언 규칙의 결정적 턴 라벨링 (segmentation REQ-014).

알고리즘: 턴마다 규칙을 선언 순서로 평가, 첫 매칭 stage가 라벨(멤버십·경계 동시
매칭도 선언 순서가 유일한 우선순위). 무매칭 턴은 직전 라벨 전방 귀속, 첫 라벨
이전은 None(미귀속). 결과 스트림은 canon.rle_segments로 캐논 구간이 된다.
"""


def label_turns(seq, marker_set) -> list:
    labels = []
    for turn_idx, e in enumerate(seq, start=1):
        stage = None
        calls = [("", "", "")]
        if e["kind"] == "a":
            tool_calls = [(b.get("input", {}).get("command", "") or "",
                           b.get("input", {}).get("file_path", "") or "",
                           b.get("name", "") or "")
                          for b in e["blocks"] if b.get("type") == "tool_use"]
            calls = tool_calls or calls
        for rule in marker_set.rules:
            if any(rule.matches(cmd, path, tool_name=tool, turn_idx=turn_idx)
                   for cmd, path, tool in calls):
                stage = rule.stage
                break
        labels.append(stage)
    resolved, last = [], None
    for s in labels:
        last = s or last
        resolved.append(last)
    return resolved
