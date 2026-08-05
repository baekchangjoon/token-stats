"""kirocrew 사용량 로그 합성 픽스처 (kirocrew 미션 — 결정적).

스키마 스냅샷: design spec §배경 2 (2026-08-05, kirocrew 0.1.2).
"""
import json
from pathlib import Path

_DEFAULTS = {
    "_type": "tokens", "ts": "2026-08-01T10:00:00+09:00", "slot": "s1",
    "provider": "acp", "model": "auto", "input": 0, "output": 0,
    "cache_create": 0, "cache_read": 0, "cost": 0.0, "credits": 0.0,
    "turns": 0, "duration_ms": 0, "surface": "poc", "agent": "",
    "context_used": 0, "context_window": 0, "ctx_blocks": {}, "phase": "",
}


def token_record(**overrides) -> dict:
    rec = dict(_DEFAULTS)
    rec.update(overrides)
    return rec


def write_shards(usage_dir: Path, records_by_date: dict) -> None:
    """{"2026-08-01": [record, ...], ...} → 날짜별 샤드 기록."""
    usage_dir.mkdir(parents=True, exist_ok=True)
    for date, records in records_by_date.items():
        with open(usage_dir / f"{date}.jsonl", "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")
