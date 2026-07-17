"""메소드 크기 (C′의 w_m).

w_m = 핸들러 메소드 + 호출되는 서비스 메소드 본문 크기(bytes/4) — 파일 단위
슬라이스보다 좁은 '실제 로직' 척도.
"""
import re
from pathlib import Path

from tokenstats.core import endpoints as _ep
from tokenstats.core.endpoints import load_endpoints

FIELD_DECL_RE = re.compile(r"(?:private|protected|public)\s+(?:final\s+)?([A-Z]\w+)\s+(\w+)\s*;")


def method_sizes(sut: Path, endpoints: Path) -> dict:
    root = Path(sut)
    _, eps = load_endpoints(endpoints)
    idx = {}
    for f in root.glob("src/main/java/**/*.java"):
        idx.setdefault(f.stem, f)
    out = {}
    for e in eps:
        key = f"{e['method']} {e['path']}"
        src = (root / e["file"]).read_text(errors="replace")
        fields = {n: t for t, n in FIELD_DECL_RE.findall(src)}
        handler_body, handler_len = None, 0
        for anns, name, body in _ep._methods(src, src.find("public class")):
            if name == e["handler"]:
                handler_body, handler_len = body, len((anns + body).encode())
                break
        svc_len = 0
        if handler_body:
            for fld, meth in set(re.findall(r"(\w+)\.(\w+)\s*\(", handler_body)):
                f = idx.get(fields.get(fld, ""))
                if not f:
                    continue
                ssrc = f.read_text(errors="replace")
                for anns, name, body in _ep._methods(ssrc, ssrc.find("public class")):
                    if name == meth:
                        svc_len += len((anns + body).encode())
                        break
        out[key] = {"w_m_tokens": (handler_len + svc_len) // 4}
    return out
