"""kirocrew 사용량 로그 샤드 파싱 (kirocrew REQ-001/002).

kirocrew(<https://github.com/kirodotdev/kirocrew>)가 <data_home>/usage/tokens/
YYYY-MM-DD.jsonl 에 남기는 턴 단위 레코드를 읽는다 — 스키마 스냅샷은 design
spec §배경 2 (2026-08-05, kirocrew 0.1.2). 패키지 의존 없음(파일 포맷 소비).
"""
import json
import os
import re
from pathlib import Path

_SHARD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.jsonl$")


def default_usage_dir() -> Path:
    home = os.environ.get("KIROCREW_HOME")
    base = Path(home) if home else Path.home() / ".kiro" / "crew"
    return base / "usage" / "tokens"


def load_records(usage_dir: Path) -> tuple[list[dict], int, int]:
    """(tokens 레코드, 파싱 불가 줄 수, 실패 샤드 수).

    유효한 비-tokens 레코드는 정상 무시(무카운트) — kirocrew가 같은 샤드에
    다른 타입을 쓸 여지. 파일 단위 실패(open/디코드)는 n_skipped_shards로
    분리(줄 수를 알 수 없는 실패를 줄 카운터에 뭉개지 않는다).
    """
    records: list[dict] = []
    n_lines = 0
    n_shards = 0
    if not usage_dir.is_dir():            # 방어 가드 — 독립 호출 안전 (리뷰 반영)
        return records, n_lines, n_shards
    for p in sorted(usage_dir.iterdir()):
        if not _SHARD_RE.match(p.name):
            continue
        try:
            text = p.read_text()
        except (OSError, UnicodeDecodeError):
            n_shards += 1
            continue
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                n_lines += 1
                continue
            if not isinstance(obj, dict):
                n_lines += 1
                continue
            if obj.get("_type") != "tokens":
                continue
            records.append(obj)
    return records, n_lines, n_shards
