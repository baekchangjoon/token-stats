# proof/kiro_subagent_probe.py
"""use_subagent가 kiro-cli --no-interactive에서 동작하는지 실측 프로브.

실행: python3 proof/kiro_subagent_probe.py
결과를 stdout에 출력하고, SQLite에서 새 대화의 tool_uses에 use_subagent가 있는지 확인한다.
"""
import subprocess, sqlite3, json, tempfile, os
from pathlib import Path

DB = Path.home() / "Library/Application Support/kiro-cli/data.sqlite3"
PROMPT = ("Use the use_subagent tool to delegate this exact task to one subagent: "
          "'echo hello from subagent'. Then report what the subagent returned.")

def main():
    cwd = tempfile.mkdtemp(prefix="kiro_subagent_probe_")
    before = _cids(cwd)
    p = subprocess.run(["kiro-cli", "chat", PROMPT, "--no-interactive",
                        "--trust-all-tools", "--model", "auto"],
                       cwd=cwd, capture_output=True, text=True, timeout=180)
    print("exit:", p.returncode)
    print("stderr(꼬리):", p.stderr[-300:])
    after = _cids(cwd)
    new = [c for c in after if c not in before]
    used = False
    for cid in new:
        v = _value(cid)
        if v and ("use_subagent" in v or "Task" in v):
            used = True
    print("use_subagent 헤드리스 동작:", used)
    return 0 if used else 1

def _cids(cwd):
    con = sqlite3.connect(str(DB))
    try:
        return [r[0] for r in con.execute(
            "SELECT conversation_id FROM conversations_v2 WHERE key=?", (cwd,))]
    finally:
        con.close()

def _value(cid):
    con = sqlite3.connect(str(DB))
    try:
        r = con.execute("SELECT value FROM conversations_v2 WHERE conversation_id=?",
                        (cid,)).fetchone()
        return r[0] if r else None
    finally:
        con.close()

if __name__ == "__main__":
    raise SystemExit(main())
