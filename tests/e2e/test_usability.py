"""usability-improvements 요구사항 E2E — REQ 정의는
docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md.
블랙박스: 설치된 모듈을 서브프로세스로 구동 (tests/e2e/test_kiro_stats.py 관례)."""
import json
import subprocess
from importlib.metadata import version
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
    for stage in ("plan", "build", "verify"):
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


def _paths_profile(tmp_path, extra="", name="p.toml"):
    body = (f'[paths]\nledger = "{SESSION1}/run_ledger.jsonl"\n'
            f'runs = "{SESSION1}/runs"\n'
            'out = "out/r.md"\njson = "out/r.json"\n' + extra)
    f = tmp_path / name
    f.write_text(body)
    return f


def test_req011_paths_only_profile_runs(tmp_path):
    """usability REQ-011: [paths]만으로 실행 — 상대 out 은 TOML 위치 기준."""
    f = _paths_profile(tmp_path)
    p = _run("tokenstats.cli_token", ["--profile", str(f)], cwd=REPO)
    assert p.returncode == 0, p.stderr
    md = (tmp_path / "out" / "r.md").read_text()
    assert (tmp_path / "out" / "r.json").exists()
    # 빈 cells 프로파일 명시 — 조용한 생략 금지 (REQ-011 AC2)
    assert "[[cells]] 선언이 없습니다" in md
    assert "[[cells]]" in p.stderr


def test_req012_cli_args_override_paths(tmp_path):
    f = _paths_profile(tmp_path)
    cli_out = tmp_path / "cli.md"
    p = _run("tokenstats.cli_token",
             ["--profile", str(f), "--out", str(cli_out)], cwd=REPO)
    assert p.returncode == 0, p.stderr
    assert cli_out.exists()
    assert not (tmp_path / "out" / "r.md").exists()


@pytest.mark.parametrize("mod,missing", [
    ("tokenstats.cli_token", "--ledger"),
    ("tokenstats.cli_stage", "--runs"),
    ("tokenstats.cli_kiro", "--db"),
])
def test_req013_missing_paths_diagnostic_exit2(tmp_path, mod, missing):
    """usability REQ-013: 3-CLI 공통 — 누락 키 나열 + exit 2."""
    f = tmp_path / "empty.toml"
    f.write_text("[paths]\n")
    p = _run(mod, ["--profile", str(f)], cwd=tmp_path)
    assert p.returncode == 2
    assert missing in p.stderr


def test_req013_autodetect_regression(tmp_path):
    """usability REQ-013 AC2: --profile 생략 + 직접 인자 = 기존 자동탐지 그대로."""
    out = tmp_path / "r.md"
    p = _run("tokenstats.cli_token",
             ["--ledger", str(SESSION1 / "run_ledger.jsonl"),
              "--runs", str(SESSION1 / "runs"), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "자동탐지 모드" in out.read_text()


def test_req014_stage_and_kiro_use_paths(tmp_path):
    """usability REQ-014: stage/kiro 가 자기 키만 쓰고 모르는 키는 무시."""
    conv = build.bedrock_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "kl.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    f = tmp_path / "mixed.toml"
    f.write_text(f'''[paths]
runs = "{REPO}/results/runs"
db = "{db}"
ledger = "{led}"
out = "out/r.md"
unknown_key = "ignored/anywhere"
''')
    p1 = _run("tokenstats.cli_stage",
              ["--profile", str(f), "--reps", "41", "42", "43"], cwd=tmp_path)
    assert p1.returncode == 0, p1.stderr
    assert (tmp_path / "out" / "r.md").exists()
    (tmp_path / "out" / "r.md").unlink()
    p2 = _run("tokenstats.cli_kiro", ["--profile", str(f)], cwd=tmp_path)
    assert p2.returncode == 0, p2.stderr
    assert (tmp_path / "out" / "r.md").exists()


def test_req015_kiro_profile_flag(tmp_path):
    """usability REQ-015(generalization REQ-012가 대체): [paths]만 있는 프로파일은
    지금도 [paths] 해석만 하고 도메인 섹션은 적용할 게 없다 — 회귀 없음 회귀 테스트."""
    conv = build.plan_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    f = tmp_path / "p.toml"
    f.write_text(f'[paths]\ndb = "{db}"\nledger = "{led}"\nout = "r.md"\n')
    p = _run("tokenstats.cli_kiro", ["--profile", str(f)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "r.md").exists()


@pytest.mark.parametrize("script", [
    "token-stats", "stage-stats", "kiro-stats", "tokenstats-ledger",
    "tokenstats-narrate"])
def test_req016_version_flag_all_clis(tmp_path, script):
    """usability REQ-016: --version → exit 0 + 정확한 버전 문자열 (설치 환경)."""
    binp = REPO / ".venv" / "bin" / script
    p = subprocess.run([str(binp), "--version"], cwd=tmp_path,
                       capture_output=True, text=True)
    assert p.returncode == 0, f"{script} --version exit non-zero: {p.stderr}"
    expected = f"{script} {version('tokenstats')}"
    assert p.stdout.strip() == expected, f"Expected '{expected}', got '{p.stdout.strip()}'"


def _minimal_transcript_run(tmp_path, run_id):
    """transcript.jsonl 하나만 있는 최소 run 디렉터리 생성."""
    d = tmp_path / run_id
    d.mkdir()
    line = json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                       "message": {"id": "m1", "model": "claude-opus-4-8",
                                   "usage": {"output_tokens": 5}}})
    (d / "transcript.jsonl").write_text(line + "\n")
    return d


def test_req017_coexistence_notice(tmp_path):
    """usability REQ-017: transcript+스테이지 json 공존 → stderr 안내, 동작 불변."""
    d = _minimal_transcript_run(tmp_path, "arm-n1-r1")
    (d / "arm-n1-r1_seg00_x.json").write_text("{}")
    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--run", str(d), "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" in p.stderr
    assert led.exists()


def test_req018_transcript_only_no_notice(tmp_path):
    """usability REQ-018: 트랜스크립트형(공존 없음)은 안내 없음."""
    d = _minimal_transcript_run(tmp_path, "arm-n1-r2")
    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--run", str(d), "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" not in p.stderr


def test_req018_session1_parity_no_notice(tmp_path):
    """usability REQ-018: 세션1 계약 안 run 도 안내 없음 (parity 불변은 기존 REQ-037 테스트가 잠금)."""
    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--run", str(SESSION1 / "runs" / "batched-n1-r1"),
              "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" not in p.stderr


def test_req005_kiro_skill_exists_agent_agnostic():
    """usability REQ-005: 스킬 존재 + 프론트매터 + Claude 전용 도구명 부재."""
    text = (REPO / ".claude" / "skills" / "kiro-stats" / "SKILL.md").read_text()
    assert text.startswith("---") and "name: kiro-stats" in text
    assert "description:" in text
    for claude_only in ("AskUserQuestion", "TodoWrite", "Task tool"):
        assert claude_only not in text
    assert "macOS" in text          # DB 기본 경로의 플랫폼 한정 명시


def test_req019_token_stats_skill_updated():
    """usability REQ-019: 5종 반영 + kiro 라우팅 + [paths] 언급."""
    text = (REPO / ".claude" / "skills" / "token-stats" / "SKILL.md").read_text()
    assert "4종" not in text
    assert "kiro-stats" in text and "[paths]" in text


def test_req017_req018_multi_run_mode_per_run_notice(tmp_path):
    """usability REQ-017/018: --runs 다중 run 모드에서 run별 안내 분리."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()

    # run 1: transcript + 스테이지 공존 → 안내 예상
    d1 = _minimal_transcript_run(runs_dir, "coexista-n1-r1")
    (d1 / "coexista-n1-r1_seg00_x.json").write_text("{}")

    # run 2: transcript 단독 → 안내 없음
    _minimal_transcript_run(runs_dir, "soloonly-n1-r1")

    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--runs", str(runs_dir), "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" in p.stderr
    assert "coexista-n1-r1" in p.stderr
    assert "soloonly-n1-r1" not in p.stderr
    assert led.exists()


def _bash_blocks(text, section):
    """마크다운 text 에서 `## section` 절 안의 ```bash 블록들을 반환."""
    seg = text.split(f"## {section}")[1].split("\n## ")[0]
    return [b.split("```")[0] for b in seg.split("```bash")[1:]]


def test_req007_readme_first_run_copy_pastable():
    """usability REQ-007: 첫 실행 기본 명령 2개(--sut 없음)가 그대로 exit 0.

    실 저장소 루트의 out/ 에 산출하므로 테스트가 스스로 정리한다. out/ 이 실행
    전부터 사용자 산출물을 담고 있었을 수 있으므로 무차별 rmtree 대신 스코프
    격리로 정리한다 — 실행 전 out/ 존재 여부와 기존 엔트리 집합을 기록해두고,
    finally 에서 (a) 사전에 존재했다면 새로 생긴 엔트리만 제거, (b) 사전에
    부재했다면 out/ 전체를 제거한다.
    """
    import shutil
    blocks = _bash_blocks((REPO / "README.md").read_text(), "첫 실행")
    base = [b for b in blocks if "--sut" not in b]
    assert len(base) >= 2, "SUT 없는 기본 명령이 stage/token 각 1개 있어야 한다"

    out_dir = REPO / "out"
    pre_existed = out_dir.exists()
    pre_entries = set(out_dir.iterdir()) if pre_existed else set()
    try:
        for cmd in base[:2]:
            p = subprocess.run(["bash", "-c", cmd], cwd=REPO,
                               capture_output=True, text=True)
            assert p.returncode == 0, f"{cmd}\n{p.stderr}"
        assert out_dir.exists(), "기본 명령은 미커밋 out/ 아래에 산출해야 한다"
    finally:
        if pre_existed:
            for entry in out_dir.iterdir():
                if entry in pre_entries:
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
        else:
            shutil.rmtree(out_dir, ignore_errors=True)


def test_req006_guide_other_agents_and_sqlite_fix():
    text = (REPO / "docs" / "guide.md").read_text()
    assert "다른 에이전트 로그는 못 읽는다" not in text
    assert "kiro-stats" in text and "SQLite" in text
    assert "다른 에이전트" in text          # 타 에이전트에서 스킬 쓰기 절


def test_req008_guide_ledger_contract_notes():
    text = (REPO / "docs" / "guide.md").read_text()
    assert "main/total" in text             # 재생성 계약 밖(세그먼트형) 설명
    assert "동시" in text                    # 동시 실행 비안전 주의


def test_req020_docs_synced():
    assert "[paths]" in (REPO / "docs" / "profile-schema.md").read_text()
    assert ".local.toml" in (REPO / "docs" / "profile-schema.md").read_text()
    assert "kiro-stats" in (REPO / "docs" / "stats-json-contract.md").read_text()
    readme = (REPO / "README.md").read_text()
    assert "--version" in readme and "[paths]" in readme
    guide = (REPO / "docs" / "guide.md").read_text()
    assert "[paths]" in guide and "--version" in guide
