"""usability-improvements 요구사항 E2E — REQ 정의는
docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md.
블랙박스: 설치된 모듈을 서브프로세스로 구동 (tests/e2e/test_kiro_stats.py 관례)."""
import json
import subprocess
from pathlib import Path

import pytest

from tests.fixtures.kiro import build

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")
SESSION1 = REPO / "results" / "prior-e44fa24"


def _run(mod, args, cwd):
    return subprocess.run([PY, "-m", mod, *args], cwd=cwd,
                          capture_output=True, text=True)


def _kiro(tmp_path, conv):
    """conv 하나를 DB+원장으로 만들어 kiro-stats 실행 → (proc, md_path, json_path)."""
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = _run("tokenstats.cli_kiro",
             ["--db", str(db), "--ledger", str(led),
              "--out", str(out), "--json", str(js)], cwd=tmp_path)
    return p, out, js


def test_req001_stage_table_rendered(tmp_path):
    """usability REQ-001: 모든 모드에서 단계 이름 행을 가진 표 렌더."""
    p, out, _ = _kiro(tmp_path, build.plan_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 |" in md
    for stage in ("prestep", "step3", "step4", "step5"):
        assert f"| {stage} |" in md


def test_req002_bedrock_stage_cost_columns(tmp_path):
    """usability REQ-002: bedrock 모드만 cost_usd/out_tokens 열, 값은 JSON과 동일."""
    p, out, js = _kiro(tmp_path, build.bedrock_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 | cost_usd | out_tokens |" in md
    stages = json.loads(js.read_text())["views"]["marker"]["stages"]
    assert stages, "bedrock fixture 는 stages 를 채워야 한다"
    for stage, d in stages.items():
        assert f"| {stage} | {d['cost_usd']} | {d['out_tokens']} |" in md


def test_req003_plan_no_cost_columns(tmp_path):
    """usability REQ-003(a): plan 모드 — 단계 표는 있되 수치 열 부재(음성통제)."""
    p, out, js = _kiro(tmp_path, build.plan_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 |" in md
    assert "$" not in md and "cost_usd" not in md
    assert "cost_usd" not in str(json.loads(js.read_text())["views"]["marker"]["stages"])


def test_req004_empty_stages_omitted_with_reason(tmp_path):
    """usability REQ-004: 마커<3 만 있으면 단계 표 생략 + 사유 앵커, exit 0."""
    p, out, _ = _kiro(tmp_path, build.sparse_marker_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 |" not in md
    assert "단계 표 생략" in md
