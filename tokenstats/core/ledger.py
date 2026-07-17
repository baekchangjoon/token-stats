"""run 원장(jsonl) 로딩."""
import json
from pathlib import Path


def load_ledger(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines()
            if line.strip()]
