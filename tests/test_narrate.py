"""REQ-017/018/019 — 서술기 (tokenstats-narrate).

실제 LLM 호출은 비결정적이고 느리므로, 러너를 가짜(PATH 앞에 놓은 shim 스크립트)로
바꿔 가드와 3층 분리(격리)를 검증한다. 실제 러너를 쓰는 E2E는 마지막 테스트
하나뿐이고, `TOKENSTATS_E2E_LLM=1`일 때만 돈다(기본 skip) — 브리프 Step 7 참고.
"""
import json
import os
import subprocess

import pytest

from conftest import PY, run

STATS = {"schema_version": 1, "tool": "token-stats",
         "views": {"A": {"rendered": True, "groups": [
             {"label": "g", "stages": [{"stage": "step3", "cost_usd": 5.4321,
                                        "share": 0.41}]}]}}}


def _shim(tmp_path, name: str, script: str):
    """`name` 실행 파일을 담은 디렉터리를 만들고, 그 디렉터리를 앞에 놓은 PATH를 낸다."""
    shim_dir = tmp_path / "bin"
    shim_dir.mkdir(exist_ok=True)
    exe = shim_dir / name
    exe.write_text(script)
    exe.chmod(0o755)
    return dict(os.environ, PATH=f"{shim_dir}:{os.environ['PATH']}")


def test_req019_runner_failure_does_not_touch_artifacts(tmp_path):
    """REQ-019: 러너 실패는 서술 단계만 죽인다 — 3층 분리의 실질적 이득.

    실제 LLM을 부르지 않는다 — PATH 앞에 놓은 가짜 'claude'(기본 러너)가 항상
    비0으로 죽게 해 결정적으로 러너 실패(exit 3)를 재현한다.
    """
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    report = tmp_path / "r.md"
    report.write_text("# 리포트\n| a | $5.43 |\n")
    before = report.read_bytes()

    env = _shim(tmp_path, "claude", "#!/bin/sh\nexit 7\n")
    p = subprocess.run([PY, "-m", "tokenstats.cli_narrate", "--json", str(js),
                        "--out", str(tmp_path / "c.md")],
                       cwd=tmp_path, capture_output=True, text=True, env=env)
    assert p.returncode == 3, p.stderr
    assert report.read_bytes() == before, "리포트가 훼손되면 안 된다"
    assert js.read_bytes() == json.dumps(STATS).encode(), "stats.json도 훼손되면 안 된다"
    assert not (tmp_path / "c.md").exists(), "실패한 서술은 출력을 남기면 안 된다"


def test_req019_runner_missing_from_path_exits_3(tmp_path):
    """REQ-019: 러너 바이너리가 PATH에 아예 없어도 exit 3 (환경 문제로 분류)."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    env = dict(os.environ, PATH="/nonexistent-bin-dir")
    p = subprocess.run([PY, "-m", "tokenstats.cli_narrate", "--json", str(js),
                        "--out", str(tmp_path / "c.md"), "--runner", "gemini"],
                       cwd=tmp_path, capture_output=True, text=True, env=env)
    assert p.returncode == 3, p.stderr
    assert "gemini" in p.stderr
    assert not (tmp_path / "c.md").exists()


def test_req018_guard_rejects_fabricated_via_cli(tmp_path):
    """REQ-018 — 조작 산문 → exit 1 + 위반 토큰 보고, 반려된 산문은 쓰지 않는다."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    env = _shim(tmp_path, "claude",
                "#!/bin/sh\necho 'step4가 99.9%를 차지한다.'\n")
    p = subprocess.run([PY, "-m", "tokenstats.cli_narrate", "--json", str(js),
                        "--out", str(tmp_path / "c.md")],
                       cwd=tmp_path, capture_output=True, text=True, env=env)
    assert p.returncode == 1, p.stderr
    assert "99.9%" in p.stderr
    assert not (tmp_path / "c.md").exists(), "반려된 산문을 쓰면 안 된다"


def test_req018_no_verify_flag_bypasses_guard(tmp_path):
    """--no-verify는 가드를 끈다 — 조작 산문도 그대로 통과해 exit 0으로 쓰인다."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    env = _shim(tmp_path, "claude",
                "#!/bin/sh\necho 'step4가 99.9%를 차지한다.'\n")
    p = subprocess.run([PY, "-m", "tokenstats.cli_narrate", "--json", str(js),
                        "--out", str(tmp_path / "c.md"), "--no-verify"],
                       cwd=tmp_path, capture_output=True, text=True, env=env)
    assert p.returncode == 0, p.stderr
    assert "99.9%" in (tmp_path / "c.md").read_text()


def test_req017_success_path_writes_narration(tmp_path):
    """REQ-017 성공 경로 — 가짜 러너가 stats.json의 실제 수치만 인용하면 exit 0."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS))
    env = _shim(tmp_path, "claude",
                "#!/bin/sh\necho 'step3 비용은 $5.43로 전체의 41%를 차지한다.'\n")
    p = subprocess.run([PY, "-m", "tokenstats.cli_narrate", "--json", str(js),
                        "--out", str(tmp_path / "c.md")],
                       cwd=tmp_path, capture_output=True, text=True, env=env)
    assert p.returncode == 0, p.stderr
    assert "written:" in p.stdout
    assert "$5.43" in (tmp_path / "c.md").read_text()


def test_seg_req027_prompt_covers_approx_and_llm_attribution():
    """segmentation REQ-027: PROMPT의 attribution 서술 지침이 measured/heuristic
    뿐 아니라 approx(근사치)·llm(LLM 추정 경계)까지 명시한다 — 정직 게이트의
    narrate 층 연장."""
    from tokenstats.cli_narrate import PROMPT
    assert "approx" in PROMPT and "llm" in PROMPT
    assert "근사" in PROMPT      # approx 서술 규칙


def test_missing_json_path_exits_2(tmp_path):
    p = run(["-m", "tokenstats.cli_narrate", "--json", str(tmp_path / "nope.json"),
             "--out", str(tmp_path / "c.md")], cwd=tmp_path)
    assert p.returncode == 2
    assert "nope.json" in p.stderr


def test_corrupt_json_exits_2(tmp_path):
    js = tmp_path / "s.json"
    js.write_text("not json{{{")
    p = run(["-m", "tokenstats.cli_narrate", "--json", str(js),
             "--out", str(tmp_path / "c.md")], cwd=tmp_path)
    assert p.returncode == 2
    assert "s.json" in p.stderr


def test_wrong_schema_version_exits_2(tmp_path):
    js = tmp_path / "s.json"
    js.write_text(json.dumps({"schema_version": 99}))
    p = run(["-m", "tokenstats.cli_narrate", "--json", str(js),
             "--out", str(tmp_path / "c.md")], cwd=tmp_path)
    assert p.returncode == 2
    assert "schema_version" in p.stderr


@pytest.mark.skipif(not os.environ.get("TOKENSTATS_E2E_LLM"),
                    reason="실제 LLM 호출 — TOKENSTATS_E2E_LLM=1 일 때만")
def test_req017_narrate_generates_and_passes_guard_real_llm(tmp_path):
    """REQ-017 (수동/E2E) — 실제 러너로 해설 생성 + 가드 통과."""
    js = tmp_path / "s.json"
    js.write_text(json.dumps(STATS, ensure_ascii=False))
    p = run(["-m", "tokenstats.cli_narrate", "--json", str(js),
             "--out", str(tmp_path / "c.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "c.md").read_text().strip()
