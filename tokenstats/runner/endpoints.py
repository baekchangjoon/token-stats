"""endpoints.json에서 실행 슬라이스 선택. 기본 n8 상위 3(n1은 EP 1개라 부족)."""
import json
from pathlib import Path


def select_endpoints(endpoints_json_path, key="n8", top=3) -> list:
    data = json.loads(Path(endpoints_json_path).read_text())
    eps = data.get(key) or []
    return [f"{e['method']} {e['path']}" for e in eps[:top]]
