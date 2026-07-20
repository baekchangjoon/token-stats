"""run 원장(run_ledger.jsonl) 생성 — Claude Code 세션 트랜스크립트 → 유닛별 토큰 회계.

원 실험 하네스(legacy-repo-rv/harness/{ledger,parse_transcript}.py)의 회계 규칙을
이식한 것이다 (REQ-037). 규칙:
  - assistant 항목은 content 블록별로 중복 기재되므로 message.id 기준 usage dedup.
  - 유닛은 서브에이전트 파일별 분리 — meta.json의 agentType을 ts_first 순으로
    `{agentType}#<n>` 넘버링. meta 없는 파일은 `unknown-<파일명>` 귀속 + 비율 기록.
  - run_total의 cost_usd는 run 디렉터리에 result.json이 있으면 그 total_cost_usd
    (Claude Code 실측), 없으면 유닛 비용 합산.

출력 행 스키마는 docs/ledger-contract.md가 계약이다.
"""
import json
import re
from pathlib import Path

from tokenstats.core.domain import DEFAULT_PRICING, Pricing


class LedgerGenError(Exception):
    """생성 불가 — CLI는 사유를 stderr에 내고 exit 2 한다."""


def _zero():
    return {"input_tokens": 0, "output_tokens": 0,
            "cache_read_tokens": 0, "cache_write_tokens": 0}


def _aggregate(jsonl_path: Path):
    """message.id 기준 dedup 집계.

    반환: (acc, model, msg_count, ts_first, ts_last, first_cache_read)
    """
    acc, seen = _zero(), set()
    model, ts_first, ts_last, first_cr = None, None, None, None
    for line in Path(jsonl_path).read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("type") != "assistant":
            continue
        m = r.get("message") or {}
        mid = m.get("id") or r.get("uuid")
        u = m.get("usage") or {}
        if mid in seen or not u:
            continue
        seen.add(mid)
        if first_cr is None:
            first_cr = u.get("cache_read_input_tokens", 0)
        acc["input_tokens"] += u.get("input_tokens", 0)
        acc["output_tokens"] += u.get("output_tokens", 0)
        acc["cache_read_tokens"] += u.get("cache_read_input_tokens", 0)
        acc["cache_write_tokens"] += u.get("cache_creation_input_tokens", 0)
        model = m.get("model") or model
        ts_first = ts_first or r.get("timestamp")
        ts_last = r.get("timestamp") or ts_last
    return acc, model, len(seen), ts_first, ts_last, (first_cr or 0)


def _cost(acc: dict, model: str, pricing: Pricing) -> float:
    usage = {"input_tokens": acc["input_tokens"], "output_tokens": acc["output_tokens"],
             "cache_creation_input_tokens": acc["cache_write_tokens"],
             "cache_read_input_tokens": acc["cache_read_tokens"]}
    return round(pricing.msg_cost(usage, pricing.resolve(model or "")), 6)


def parse_run_id(run_id: str, template: str) -> dict:
    """run_id 디렉터리 이름에서 {arm}/{n}/{rep}를 역파싱한다."""
    pat = re.escape(template)
    pat = pat.replace(r"\{arm\}", r"(?P<arm>.+)")
    pat = pat.replace(r"\{n\}", r"(?P<n>\d+)")
    pat = pat.replace(r"\{rep\}", r"(?P<rep>\d+)")
    m = re.fullmatch(pat, run_id)
    if not m:
        raise LedgerGenError(
            f"run_id '{run_id}' 가 템플릿 '{template}' 과 맞지 않습니다 — "
            "--arm/--n/--rep 로 직접 지정하거나 --run-id-template 을 조정하십시오.")
    return {"arm": m.group("arm"), "n": int(m.group("n")), "rep": int(m.group("rep"))}


def _script_mode_rows(run_dir: Path, run_id: str, arm: str, meta: dict) -> list[dict]:
    """스테이지별 headless 호출 run — `{run_id}_<stage>.json` 결과 파일 합산.

    트랜스크립트가 없으므로 각 스테이지 result JSON의 usage/total_cost_usd
    (Claude Code 실측)를 그대로 옮긴다 (하네스 ledger.py else 분기 이식).
    """
    rows, total, first_cr = [], _zero(), None
    for f in sorted(run_dir.glob(f"{run_id}_*.json")):
        r = json.loads(f.read_text())
        u = r.get("usage", {})
        if first_cr is None:
            first_cr = u.get("cache_read_input_tokens", 0)
        acc = {"input_tokens": u.get("input_tokens", 0),
               "output_tokens": u.get("output_tokens", 0),
               "cache_read_tokens": u.get("cache_read_input_tokens", 0),
               "cache_write_tokens": u.get("cache_creation_input_tokens", 0)}
        for k in total:
            total[k] += acc[k]
        rows.append({"run_id": run_id, "variant": arm, "role": "subagent",
                     "unit": f.stem.replace(f"{run_id}_", ""),
                     "model_resolved": r.get("model", "sonnet"), **acc,
                     "cost_usd": r.get("total_cost_usd", 0), "msg_count": 1,
                     "ts_first": None, "ts_last": None,
                     "first_msg_cache_read": u.get("cache_read_input_tokens", 0), **meta})
    rows.append({"run_id": run_id, "variant": arm, "role": "run_total", "unit": "total",
                 "model_resolved": None, **total,
                 "cost_usd": round(sum(r["cost_usd"] for r in rows), 6),
                 "msg_count": len(rows), "ts_first": None, "ts_last": None,
                 "first_msg_cache_read": first_cr or 0,
                 "unknown_attribution_ratio": 0.0, **meta})
    return rows


def generate_rows(run_dir: Path, run_id: str, arm: str, n: int, rep: int,
                  pricing: Pricing = DEFAULT_PRICING) -> list[dict]:
    """run 디렉터리 하나의 원장 행 목록 (orchestrator + subagent* + run_total).

    transcript.jsonl이 없고 `{run_id}_*.json` 스테이지 결과만 있으면 script 모드로
    합산한다.
    """
    run_dir = Path(run_dir)
    main = run_dir / "transcript.jsonl"
    if not main.exists():
        if list(run_dir.glob(f"{run_id}_*.json")):
            return _script_mode_rows(run_dir, run_id, arm, {"n": n, "rep": rep})
        raise LedgerGenError(
            f"transcript.jsonl 도 {run_id}_*.json 스테이지 결과도 없습니다: {run_dir}")
    meta = {"n": n, "rep": rep}
    total, rows, run_first_cr = _zero(), [], None

    def emit(role, unit, agg):
        nonlocal run_first_cr
        acc, model, cnt, t0, t1, first_cr = agg
        if run_first_cr is None:
            run_first_cr = first_cr
        for k in total:
            total[k] += acc[k]
        rows.append({"run_id": run_id, "variant": arm, "role": role, "unit": unit,
                     "model_resolved": model, **acc,
                     "cost_usd": _cost(acc, model, pricing), "msg_count": cnt,
                     "ts_first": t0, "ts_last": t1,
                     "first_msg_cache_read": first_cr, **meta})

    emit("orchestrator", "main", _aggregate(main))

    subs, unknown = [], 0
    sub_dir = run_dir / "transcript" / "subagents"
    if sub_dir.is_dir():
        for f in sorted(sub_dir.glob("agent-*.jsonl")):
            meta_f = f.with_name(f.stem + ".meta.json")
            atype = None
            if meta_f.exists():
                try:
                    atype = json.loads(meta_f.read_text()).get("agentType")
                except Exception:
                    pass
            subs.append((atype or f"unknown-{f.stem}", 0 if atype else 1, _aggregate(f)))
        counts = {}
        for atype, add_unknown, agg in sorted(subs, key=lambda x: x[2][3] or ""):
            counts[atype] = counts.get(atype, 0) + 1
            unknown += add_unknown
            emit("subagent", f"{atype}#{counts[atype]}", agg)

    # run_total: Claude Code가 실측 비용(result.json)을 남겼으면 그것이 정본이다.
    total_cost = round(sum(r["cost_usd"] for r in rows), 6)
    result_f = run_dir / "result.json"
    if result_f.exists():
        try:
            total_cost = json.loads(result_f.read_text()).get("total_cost_usd", total_cost)
        except Exception:
            pass
    rows.append({"run_id": run_id, "variant": arm, "role": "run_total", "unit": "total",
                 "model_resolved": None, **total, "cost_usd": total_cost,
                 "msg_count": sum(r["msg_count"] for r in rows),
                 "ts_first": None, "ts_last": None,
                 "first_msg_cache_read": run_first_cr or 0,
                 "unknown_attribution_ratio":
                     round(unknown / max(1, len(subs)), 3) if subs else 0.0,
                 **meta})
    return rows
