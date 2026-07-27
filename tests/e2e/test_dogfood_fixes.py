"""독푸딩 후속 수정 E2E — usability REQ-023~028.

2026-07-27 신선한 서브에이전트 독푸딩·탐색 테스트가 결함을 찾은 재현 방법을
그대로 테스트로 편입한 것이다(발견 방법 = 테스트). 블랙박스: 설치된 모듈을
서브프로세스로 구동.
"""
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


def _token(tmp_path, extra):
    return _run("tokenstats.cli_token",
                ["--ledger", str(SESSION1 / "run_ledger.jsonl"),
                 "--runs", str(SESSION1 / "runs"), "--profile", "session1",
                 "--out", str(tmp_path / "t.md"), *extra], cwd=tmp_path)


def _kiro_fixture(tmp_path):
    conv = build.plan_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    return db, led


# ── REQ-023: endpoints.json 스키마 검증 ─────────────────────────────────────

@pytest.mark.parametrize("payload", ["[1,2,3]", "{}", '{"n8": [1]}'])
def test_req023_token_wrong_schema_exit2(tmp_path, payload):
    """발견 재현: 유효 JSON이지만 스키마가 다른 endpoints → 크래시했다."""
    bad = tmp_path / "bad.json"
    bad.write_text(payload)
    p = _token(tmp_path, ["--endpoints", str(bad)])
    assert p.returncode == 2, p.stderr
    assert "Traceback" not in p.stderr
    assert "endpoints" in p.stderr


def test_req023_stage_wrong_schema_exit2(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("[1,2,3]")
    p = _run("tokenstats.cli_stage",
             ["--runs", str(REPO / "results" / "runs"), "--profile", "rv3",
              "--reps", "41", "42", "43", "--endpoints", str(bad),
              "--out", str(tmp_path / "s.md")], cwd=tmp_path)
    assert p.returncode == 2, p.stderr
    assert "Traceback" not in p.stderr


def test_req023_kiro_wrong_schema_exit2(tmp_path):
    db, led = _kiro_fixture(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text("[1,2,3]")
    p = _run("tokenstats.cli_kiro",
             ["--db", str(db), "--ledger", str(led), "--endpoints", str(bad),
              "--out", str(tmp_path / "r.md")], cwd=tmp_path)
    assert p.returncode == 2, p.stderr
    assert "Traceback" not in p.stderr


# ── REQ-024: 불완전 SUT → 크래시 대신 뷰 생략 ────────────────────────────────

def test_req024_token_incomplete_sut_view_c_skipped(tmp_path):
    """발견 재현: 존재하지만 빈 --sut → FileNotFoundError 크래시했다."""
    sut = tmp_path / "empty_sut"
    sut.mkdir()
    p = _token(tmp_path, ["--endpoints", str(SESSION1 / "endpoints.json"),
                          "--sut", str(sut)])
    assert p.returncode == 0, p.stderr
    assert "Traceback" not in p.stderr
    md = (tmp_path / "t.md").read_text()
    assert "생략" in md and "SUT 불완전" in md


def test_req024_stage_incomplete_sut_cprime_skipped(tmp_path):
    sut = tmp_path / "empty_sut"
    sut.mkdir()
    p = _run("tokenstats.cli_stage",
             ["--runs", str(REPO / "results" / "runs"), "--profile", "rv3",
              "--reps", "41", "42", "43",
              "--endpoints", str(REPO / "results" / "endpoints.json"),
              "--sut", str(sut), "--out", str(tmp_path / "s.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "Traceback" not in p.stderr
    md = (tmp_path / "s.md").read_text()
    assert "SUT 불완전" in md


# ── REQ-025: 출력 경로가 디렉터리 → 진단 + exit 2 ───────────────────────────

def _outdir_cases(tmp_path):
    """6개 CLI 각각의 최소 호출(--out=기존 디렉터리). 디렉터리 검사가 다른
    입력 검증보다 먼저 수행되므로 나머지 인자는 더미로 충분하다."""
    d = tmp_path / "outdir"
    d.mkdir(exist_ok=True)
    dummy = tmp_path / "x"
    return {
        "tokenstats.cli_token": ["--ledger", str(dummy), "--runs", str(dummy),
                                 "--out", str(d)],
        "tokenstats.cli_stage": ["--runs", str(dummy), "--reps", "1",
                                 "--out", str(d)],
        "tokenstats.cli_kiro": ["--db", str(dummy), "--ledger", str(dummy),
                                "--out", str(d)],
        "tokenstats.cli_ledger": ["--run", str(dummy), "--out", str(d)],
        "tokenstats.cli_narrate": ["--json", str(dummy), "--out", str(d)],
        "tokenstats.cli_kiro_run": ["--experiment", str(dummy), "--db", str(dummy),
                                    "--sut", str(dummy), "--endpoints", str(dummy),
                                    "--out", str(d)],
    }


@pytest.mark.parametrize("mod", ["tokenstats.cli_token", "tokenstats.cli_stage",
                                 "tokenstats.cli_kiro", "tokenstats.cli_ledger",
                                 "tokenstats.cli_narrate",
                                 "tokenstats.cli_kiro_run"])
def test_req025_out_is_directory_exit2(tmp_path, mod):
    """발견 재현: --out이 기존 디렉터리 → IsADirectoryError 크래시했다."""
    p = _run(mod, _outdir_cases(tmp_path)[mod], cwd=tmp_path)
    assert p.returncode == 2, f"{mod}: {p.stderr}"
    assert "Traceback" not in p.stderr
    assert "디렉터리" in p.stderr


def test_req025_json_is_directory_exit2(tmp_path):
    d = tmp_path / "jsondir"
    d.mkdir()
    p = _token(tmp_path, ["--json", str(d)])
    assert p.returncode == 2, p.stderr
    assert "디렉터리" in p.stderr


# ── REQ-026: 빈 원장 → exit 2 ───────────────────────────────────────────────

@pytest.mark.parametrize("content", ["", "\n\n  \n"])
def test_req026_empty_ledger_exit2(tmp_path, content):
    """발견 재현: 0바이트 원장 → '정상처럼 보이는' 리포트가 exit 0으로 나왔다."""
    led = tmp_path / "empty.jsonl"
    led.write_text(content)
    p = _run("tokenstats.cli_token",
             ["--ledger", str(led), "--runs", str(SESSION1 / "runs"),
              "--profile", "session1", "--out", str(tmp_path / "t.md")],
             cwd=tmp_path)
    assert p.returncode == 2, p.stderr
    assert "0건" in p.stderr


# ── REQ-027: kiro-run --version ─────────────────────────────────────────────

def test_req027_kiro_run_version(tmp_path):
    """발견 재현: kiro-run --version이 '필수 인자 누락' 에러를 냈다."""
    binp = REPO / ".venv" / "bin" / "kiro-run"
    p = subprocess.run([str(binp), "--version"], cwd=tmp_path,
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert p.stdout.startswith("kiro-run ")


def test_req027_guide_version_wording():
    text = (REPO / "docs" / "guide.md").read_text()
    assert "다섯 CLI 모두 `--version`" not in text
    assert "--version" in text


# ── REQ-028: default_reps 타입 검증 ─────────────────────────────────────────

def test_req028_default_reps_wrong_type_exit2(tmp_path):
    """발견 재현: default_reps = "not-a-list" → 글자 단위 순회로 flat-n8-r- 류
    무의미한 run_id 진단이 나왔다."""
    prof = tmp_path / "bad.toml"
    prof.write_text('name = "bad"\ndefault_reps = "not-a-list"\n')
    p = _run("tokenstats.cli_stage",
             ["--profile", str(prof), "--runs", str(REPO / "results" / "runs"),
              "--out", str(tmp_path / "s.md")], cwd=tmp_path)
    assert p.returncode == 2, p.stderr
    assert "default_reps" in p.stderr
    assert "flat-n8-r-" not in p.stderr


def test_req024_missing_field_blames_endpoints_not_sut(tmp_path):
    """품질 리뷰 발견 재현: file/handler 없는 endpoints + --sut → 'SUT 불완전'
    오진단이 나왔다. 원인(endpoints.json 필드 누락)을 가리켜야 한다."""
    sut = tmp_path / "sut"
    sut.mkdir()
    eps = tmp_path / "no_file_field.json"
    eps.write_text('{"n8": [{"method": "GET", "path": "/x"}]}')
    p = _token(tmp_path, ["--endpoints", str(eps), "--sut", str(sut)])
    assert p.returncode == 0, p.stderr
    md = (tmp_path / "t.md").read_text()
    assert "endpoints.json 항목에" in md
    assert "SUT 불완전" not in md
    # 범위 밖 EP 인덱스 스킵은 조용하면 안 된다 — stderr 경고 1건 이상.
    assert "귀속에서 제외" in p.stderr


def test_req024_stage_missing_field_blames_endpoints_not_sut(tmp_path):
    sut = tmp_path / "sut"
    sut.mkdir()
    eps = tmp_path / "no_file_field.json"
    eps.write_text('{"n8": [{"method": "GET", "path": "/x"}]}')
    p = _run("tokenstats.cli_stage",
             ["--runs", str(REPO / "results" / "runs"), "--profile", "rv3",
              "--reps", "41", "42", "43", "--endpoints", str(eps),
              "--sut", str(sut), "--out", str(tmp_path / "s.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    md = (tmp_path / "s.md").read_text()
    assert "endpoints.json 항목에" in md
    assert "SUT 불완전" not in md
