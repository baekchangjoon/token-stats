"""트랜스크립트 → 턴 목록 파싱 (마커 귀속).

귀속 규칙:
  - 마커는 등장 시점부터 상태(stage, target)를 전환. 한 턴에 여러 마커(루프 배치)면
    그 턴은 (첫 마커 stage, "(batch)")로, 이후 턴은 마지막 마커 상태로.
  - Write 턴은 파일 경로 슬러그를 엔드포인트에 매칭해 target을 교차 보정.
"""
import re
from difflib import SequenceMatcher
from pathlib import Path

from tokenstats.core.classify import Classifier
from tokenstats.core.pricing import msg_cost, resolve_model
from tokenstats.core.transcript import load_sequence
from tokenstats.stage.marker import MARKER_RE, STAGES, norm_stage

ART_PATTERNS = [
    ("SQL", re.compile(r"\.sql$")),
    ("Stub(WireMock)", re.compile(r"(wiremock|stub).*\.json$", re.I)),
    ("TestCode", re.compile(r"(Test\w*\.java|src/(test|integrationtest)/.*\.java)$")),
    ("Spec(template)", re.compile(r"\.legacy-exp/specs/.*\.json$")),
    ("분석 산출물(.legacy-exp)", re.compile(r"\.legacy-exp/artifacts/")),
    ("환경/기타 파일", re.compile(r".")),
]

CLASSIFIER = Classifier(ART_PATTERNS, fallback="환경/기타 파일")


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


def parse_run(runs: Path, run_id: str, ep_keys):
    """턴 목록 [(stage, target, cost, out_tokens, writes)]. 마커<3이면 None."""
    seq = load_entries(runs, run_id)
    if seq is None:
        return None
    return parse_sequence(seq, ep_keys)


def parse_sequence(seq, ep_keys):
    """캐논 시퀀스(load_sequence 형태)를 턴 목록으로. 파일 IO와 무관 —
    다른 소스(예: Kiro SQLite)가 같은 형태의 seq를 만들면 이 로직을 그대로 재사용한다."""
    turns, stage, target, n_markers = [], "초기(마커 이전)", "GLOBAL", 0
    for e in seq:
        if e["kind"] == "r":  # 루프 echo의 런타임 마커 — 이후 턴에 적용
            mks = [(norm_stage(s), t.strip()) for s, t in MARKER_RE.findall(e["text"])
                   if norm_stage(s) in STAGES]
            if mks:
                n_markers += len(mks)
                # 직전 assistant 턴(배치 실행)을 소급 재귀속: (첫 마커, batch)
                if len(mks) > 1 and turns:
                    _, _, c0, o0, w0 = turns[-1]
                    turns[-1] = (mks[0][0], "(batch)", c0, o0, w0)
                stage, target = mks[-1]
            continue
        writes, literal_marker = [], None
        for b in e["blocks"]:
            if b.get("type") != "tool_use":
                continue
            inp = b.get("input", {})
            if b.get("name") == "Bash":
                mk = MARKER_RE.search(inp.get("command", "") or "")
                if mk and norm_stage(mk.group(1)) in STAGES:
                    literal_marker = (norm_stage(mk.group(1)), mk.group(2).strip())
                    n_markers += 1
            elif b.get("name") in ("Write", "Edit"):
                p = inp.get("file_path", "")
                sz = len(inp.get("content") or inp.get("new_string") or "")
                writes.append((CLASSIFIER.classify(p), sz, p))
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
        model = resolve_model(e["model"])
        turns.append((stage, t_target, msg_cost(e["usage"], model),
                      e["usage"].get("output_tokens", 0), writes))
    return turns if n_markers >= 3 else None
