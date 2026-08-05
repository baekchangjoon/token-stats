"""kirocrew 사용량 로그 집계·렌더 (kirocrew REQ-009/010).

crew_ledger.load_records가 넘긴 무가공 tokens 레코드를 일별×provider·slot으로
집계해 stats.json `kirocrew` 블록(build)과 리포트 절(render)을 만든다. 대화·
run_ledger와는 조인하지 않는 독립 절이다(design spec §1 "범위 한정").

수치 coerce 책임은 여기 있다 — load_records는 무가공 파싱 계층이라 문자열
숫자·bool·None이 그대로 섞여 들어올 수 있다. `_num`은 kirocrew 자체의
`_coerce_int`와 같은 0-강등 실패 정책(bool도 포함 — bool은 int의 서브클래스라
그대로 두면 True가 1로 새어든다)을 따르되, 반환형은 "숫자 또는 0"이지 항상
int는 아니다(정수 문자열은 int, 소수 문자열은 float로 남는다).
"""
from collections import defaultdict
from datetime import datetime
from pathlib import Path

_FLOAT_FIELDS = ("credits", "cost_usd")
_TOP_SLOTS = 8
_ROUND_NDIGITS = 10


def _round10(x: float) -> float:
    return round(x, _ROUND_NDIGITS)


def _num(rec: dict, key: str):
    """.get + int()/float() coerce. bool은 0, 변환 실패도 0(레코드 스킵 아님)."""
    v = rec.get(key, 0)
    if isinstance(v, bool):
        return 0
    if isinstance(v, (int, float)):
        return v
    try:
        return int(v)
    except (TypeError, ValueError):
        pass
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0


def _date_bucket(ts) -> str:
    """ts의 로컬 날짜(ts 자체에 담긴 offset 기준). 파싱 실패 → "unknown"."""
    if not isinstance(ts, str) or not ts:
        return "unknown"
    text = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    try:
        return datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        return "unknown"


def _empty_bucket() -> dict:
    return {"turns": 0, "credits": 0.0, "input": 0, "output": 0,
            "cache_read": 0, "cache_create": 0, "cost_usd": 0.0}


def _accumulate(bucket: dict, rec: dict) -> None:
    bucket["turns"] += 1
    bucket["credits"] += _num(rec, "credits")
    bucket["input"] += _num(rec, "input")
    bucket["output"] += _num(rec, "output")
    bucket["cache_read"] += _num(rec, "cache_read")
    bucket["cache_create"] += _num(rec, "cache_create")
    bucket["cost_usd"] += _num(rec, "cost")


def _finalize(bucket: dict) -> None:
    # float 합산 잔차 방어(리뷰 정정 반영) — 이 워크드 쌍(0.03+0.04)은 우연히
    # 정확하지만 다른 조합(예: 0.1+0.2)은 잔차가 생긴다.
    for field in _FLOAT_FIELDS:
        bucket[field] = _round10(bucket[field])


def build(records: list[dict], n_skipped_lines: int, n_skipped_shards: int,
          source_dir: Path, auto_detected: bool) -> dict:
    """stats.json `kirocrew` 블록 전체(요구사항 REQ-010 스키마).

    turns는 레코드의 raw `turns` 필드가 아니라 **버킷에 속한 레코드 개수**다
    (kirocrew TurnUsage.num_turns 잔재를 소비하지 않는다). `slots`는 credits
    내림차순·동률 slot id 오름차순으로 정렬한 뒤 상위 `_TOP_SLOTS`개로 자른
    부분집합이며, 전체 slot 합계가 아니다(합계는 `total`을 봐야 한다)."""
    daily: dict = defaultdict(lambda: defaultdict(_empty_bucket))
    total = _empty_bucket()
    slot_agg: dict = {}          # slot -> {"turns": int, "credits": float}
    slot_peak: dict = {}         # slot -> (peak_context_used, context_window)

    for rec in records:
        date = _date_bucket(rec.get("ts"))
        provider = rec.get("provider") or "unknown"
        _accumulate(daily[date][provider], rec)
        _accumulate(total, rec)

        slot = rec.get("slot") or "unknown"
        s = slot_agg.setdefault(slot, {"turns": 0, "credits": 0.0})
        s["turns"] += 1
        s["credits"] += _num(rec, "credits")
        ctx_used = _num(rec, "context_used")
        # 첫 레코드는 무조건 기준선으로 잡는다. 이후는 엄격 초과(>)일 때만
        # 갱신한다 — 동률이면 먼저 본 레코드의 context_window를 유지한다
        # (나중 레코드가 context_window 미보고=0이면 알던 값을 잃는 리뷰
        # 지적 반영).
        if slot not in slot_peak or ctx_used > slot_peak[slot][0]:
            slot_peak[slot] = (ctx_used, _num(rec, "context_window"))

    for providers in daily.values():
        for bucket in providers.values():
            _finalize(bucket)
    _finalize(total)

    slots = []
    for slot, s in slot_agg.items():
        peak_used, context_window = slot_peak[slot]
        slots.append({"slot": slot, "turns": s["turns"],
                      "credits": _round10(s["credits"]),
                      "peak_context_used": peak_used,
                      "context_window": context_window})
    slots.sort(key=lambda s: (-s["credits"], s["slot"]))
    slots = slots[:_TOP_SLOTS]

    return {
        "attribution": "measured",
        "cost_basis": "provider_reported",
        "source_dir": str(Path(source_dir).resolve()),
        "auto_detected": bool(auto_detected),
        "n_records": len(records),
        "n_skipped_lines": n_skipped_lines,
        "n_skipped_shards": n_skipped_shards,
        "daily": {date: dict(providers) for date, providers in daily.items()},
        "slots": slots,
        "total": total,
    }


def render(block: dict) -> list[str]:
    """리포트 절 줄 목록 — 머리말·일별×provider 표·합계·slot 상위 8 표."""
    lines = [
        "", "## kirocrew 사용량 로그 (measured)", "",
        "- kirocrew 사용량 로그 실측(measured) — 턴 단위 provider 집계이며,"
        " 이 절만의 독립 원천입니다(대화·run과 조인하지 않음).",
        "- cost_usd는 provider 보고값(청구 실측 아님)입니다 — credits는"
        " backend metering 실측, cost_usd는 provider 자체 보고치로 구분됩니다.",
        "- provider별 상보 채움: acp는 credits만, claude_code/bedrock은"
        " 토큰+cost_usd만 채워지는 것이 정상입니다.",
    ]
    if block.get("auto_detected"):
        lines.append(f"- 자동 탐지: {block.get('source_dir', '?')}")

    lines += ["", "| 날짜 | provider | 턴 | credits | input | output |"
                    " cache_read | cache_write | cost_usd |",
              "|---|---|---|---|---|---|---|---|---|"]
    daily = block.get("daily", {})
    for date in sorted(daily):
        for provider in sorted(daily[date]):
            d = daily[date][provider]
            lines.append(
                f"| {date} | {provider} | {d['turns']} | {d['credits']} |"
                f" {d['input']} | {d['output']} | {d['cache_read']} |"
                f" {d['cache_create']} | {d['cost_usd']} |")
    t = block.get("total", _empty_bucket())
    lines.append(
        f"| 합계 | - | {t['turns']} | {t['credits']} | {t['input']} |"
        f" {t['output']} | {t['cache_read']} | {t['cache_create']} |"
        f" {t['cost_usd']} |")
    lines += ["", f"- n_records: {block.get('n_records', 0)},"
                   f" n_skipped_lines: {block.get('n_skipped_lines', 0)},"
                   f" n_skipped_shards: {block.get('n_skipped_shards', 0)}"]

    lines += ["", "| slot | 턴 | credits | peak_context_used | context_window |",
              "|---|---|---|---|---|"]
    for s in block.get("slots", []):
        lines.append(f"| {s['slot']} | {s['turns']} | {s['credits']} |"
                      f" {s['peak_context_used']} | {s['context_window']} |")
    return lines
