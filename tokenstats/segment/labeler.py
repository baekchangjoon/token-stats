"""LLM 라벨러 — 프롬프트 생성·출력 파싱·기계 검증 가드 (segmentation REQ-018/022).

`tokenstats-segment` CLI(`tokenstats/cli_segment.py`)가 소비한다: 캐논 시퀀스를
턴 원문 전문으로 프롬프트화하고(REQ-022 — 손실 요약 금지), LLM 러너 출력을
파싱해(`parse_output`) `segments` 리스트를 얻은 뒤, 기계 검증 가드로 재확인한다
(`verify` — REQ-018, 보수적 실패). 가드를 통과한 구간만 boundaries.json에
쓰인다.
"""
import json
import re


def _turn_texts(e) -> list[str]:
    """캐논 엔트리 하나의 원문 조각들(텍스트 블록·tool_use name/command/file_path,
    또는 r 턴의 text) — 프롬프트 전문 나열과 evidence_quote 부분 문자열 검사가
    공유하는 원문 소스."""
    if e["kind"] == "r":
        return [e.get("text", "")]
    parts = []
    for b in e.get("blocks", []):
        if b.get("type") == "text":
            parts.append(b.get("text", ""))
        elif b.get("type") == "tool_use":
            inp = b.get("input", {})
            parts += [b.get("name", ""), inp.get("command", "") or "",
                      inp.get("file_path", "") or ""]
    return parts


def _turn_text(e) -> str:
    """`_turn_texts` 조각들을 build_prompt와 동일하게 개행으로 이어붙인 턴 원문
    전체 — evidence_quote가 프롬프트에 실제로 보이는 대로(조각 경계를 넘나드는
    인용 포함) 부분 문자열인지 검사하려면 조각 단위가 아니라 이 통짜 문자열
    기준이어야 한다(코드 리뷰 m-4)."""
    return "\n".join(t for t in _turn_texts(e) if t)


def build_prompt(seq, schema) -> str:
    """캐논 시퀀스 → LLM 라벨링 프롬프트 (REQ-022).

    각 캐논 턴을 `[턴 N] (kind)` 헤더와 원문 그대로 나열한다(요약·생략 없음 —
    가드 ③ evidence_quote 부분문자열 검사가 이 전문에 대해 성립해야 하므로).
    선언된 단계 id·role 목록을 주고, 그 어휘만 쓰라고 명시한다.
    """
    lines = []
    for i, e in enumerate(seq, start=1):
        lines.append(f"[턴 {i}] ({e['kind']})")
        for t in _turn_texts(e):
            if t:
                lines.append(t)
    transcript = "\n".join(lines)

    stage_lines = "\n".join(f"- {s.id}: {s.role}" if s.role else f"- {s.id}"
                            for s in schema.stages)

    return f"""다음은 에이전트 세션의 턴 원문 전문이다(캐논 턴 번호 1-기준, a=에이전트
발화, r=도구 결과).

{transcript}

위 턴들을 아래 선언된 단계로 구간 분할하라. **선언된 id만** 사용하고 어휘를
새로 만들지 마라:

{stage_lines}

각 구간에 대해 다음 JSON을 출력하라(다른 설명 없이 JSON 객체 하나만):

{{"segments": [{{"stage": "<선언된 id>", "start_turn": <int>, "end_turn": <int>,
"evidence_quote": "<그 구간 내 턴 원문에서 그대로 40자 이내 인용>"}}]}}

규칙:
- stage는 위 목록의 id만 쓴다.
- start_turn/end_turn은 1..{len(seq)} 범위의 캐논 턴 번호이며, 구간은 겹치지
  않고 start가 단조 증가해야 한다.
- evidence_quote는 그 구간 내 턴 원문(위 전문)에서 **그대로** 40자 이내로
  인용한다 — 지어내거나 바꿔 쓰면 안 된다.
"""


class GuardViolation(Exception):
    """LLM 출력이 파싱 불가하거나 구조가 어긋났을 때(REQ-018) — CLI는 exit 1."""


def parse_output(stdout: str) -> list[dict]:
    """LLM 출력에서 JSON 객체를 추출해 `segments` 리스트를 반환한다.

    첫 `{`부터 마지막 `}`까지(greedy)를 잡는다 — 산문 뒤 JSON, 코드펜스로 감싼
    JSON은 통과하지만 JSON 뒤에 또 중괄호 섞인 산문이 오거나 객체가 2개 이상
    섞이면 파싱 실패로 GuardViolation을 낸다(코드 리뷰 m-1). 오염된 결과가
    조용히 통과하는 것보다는 안전한 쪽이므로 정규식은 그대로 두되, 이 실패
    모드는 문서화해 둔다.

    파싱 불가·`segments` 키 부재는 GuardViolation — 보수적 실패(REQ-018).
    """
    m = re.search(r"\{.*\}", stdout, re.S)
    if not m:
        raise GuardViolation("LLM 출력에서 JSON 객체를 찾을 수 없습니다")
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise GuardViolation(f"LLM 출력 JSON 파싱 실패: {e}") from e
    segments = obj.get("segments")
    if not isinstance(segments, list):
        raise GuardViolation("LLM 출력 JSON에 'segments' 리스트가 없습니다")
    return segments


def _is_turn_int(v) -> bool:
    """턴 번호는 정수여야 한다 — bool은 int의 서브클래스라 별도 배제(코드 리뷰 m-2:
    `true`/`false`가 턴 1/0으로 오인되면 안 된다)."""
    return isinstance(v, int) and not isinstance(v, bool)


def verify(segments, seq, schema_ids) -> list[str]:
    """가드 3종 — 위반 메시지 목록(빈 리스트 = 통과, REQ-018, 보수적 실패):

    ① stage가 선언된 [stage_schema] id 집합에 속함
    ② 1 <= start <= end <= len(seq), 구간 겹침 없음·start 단조 증가
    ③ evidence_quote가 해당 구간 내 어느 턴 원문의 정확한 부분 문자열

    빈 segments는 그 자체로 위반이다(코드 리뷰 M-2) — 라벨링이 구간을 하나도
    못 만들었다는 뜻이고, 이걸 그냥 통과시키면 빈 boundaries.json이 exit 0로
    나가 하류가 "라벨링 성공"으로 오인한다. 세그먼트 원소가 dict가 아니면
    AttributeError로 크래시하는 대신 위반으로 기록한다(코드 리뷰 M-1) — 신뢰할
    수 없는 LLM 출력을 다루는 가드가 스스로 트레이스백을 내면 안 된다.
    """
    if not segments:
        return ["segments가 비어 있습니다 — 라벨링이 구간을 하나도 만들지 못했습니다"]
    violations, prev_end = [], 0
    id_set = set(schema_ids)
    for i, s in enumerate(segments):
        if not isinstance(s, dict):
            violations.append(f"segments[{i}]: 세그먼트가 객체가 아닙니다: {s!r}")
            continue
        stage, st, en = s.get("stage"), s.get("start_turn"), s.get("end_turn")
        q = s.get("evidence_quote", "")
        if stage not in id_set:
            violations.append(f"segments[{i}]: stage '{stage}' 는 선언된 "
                              f"[stage_schema] id가 아닙니다 ({sorted(id_set)})")
            continue
        if not (_is_turn_int(st) and _is_turn_int(en) and 1 <= st <= en <= len(seq)):
            violations.append(f"segments[{i}]: 턴 구간 [{st},{en}] 이 유효하지 "
                              f"않습니다 (캐논 턴 1..{len(seq)})")
            continue
        if st <= prev_end:
            violations.append(f"segments[{i}]: 구간이 겹치거나 역행합니다 "
                              f"(이전 end={prev_end}, start={st})")
            continue
        prev_end = en
        if not q or not any(q in _turn_text(seq[k]) for k in range(st - 1, en)):
            violations.append(f"segments[{i}]: evidence_quote {q!r} 가 구간 "
                              f"[{st},{en}] 턴 원문의 부분 문자열이 아닙니다")
    return violations
