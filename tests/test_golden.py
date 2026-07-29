"""REQ-003 / REQ-004 — 행위 보존 게이트 (P3: 표 수치 순서열) — demo 데이터 승계.

이 테스트는 리팩토링의 안전그물이다. 커밋본 md를 정답지로 삼는다.

P1~P2에서는 byte-identical 비교였다. P3에서 정적 해석 산문을 제거하면서 게이트를
**표 행·α 실측 줄의 수치 순서열 동일**로 전환했다 — 산문이 있는 골든과 산문이 없는
출력을 표 행 한정으로 비교해 일치하는 것이 '수치는 그대로고 산문만 빠졌다'의
증명이기 때문이다. generalization REQ-018로 골든을 examples/demo 데이터셋 기준으로
전면 재생성했다(REQ-020~025로 rv3/session1 데이터가 삭제됐으므로) — 이 골든은 앞으로도
demo 산출이 바뀔 때마다(의도된 변경이면) 재생성 대상이다.

kiro-stats 골든은 tests/fixtures/kiro/build.py의 결정적 fixture(고정 시드 PRNG)로
생성한다 — generalization REQ-018.
"""
from pathlib import Path

from conftest import run

from tests.fixtures.kiro import build
from tokenstats.core.numbers import extract_table_numbers

GOLDEN = Path(__file__).parent / "golden"


def test_req004_token_stats_table_numbers_match_golden(repo, sut, tmp_path):
    """REQ-004 (P3): 표의 수치가 demo 골든과 동일하다."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "token-stats.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "demo",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert (extract_table_numbers(out.read_text())
            == extract_table_numbers((GOLDEN / "token-stats.demo.md").read_text()))


def test_req003_stage_stats_table_numbers_match_golden(repo, sut, tmp_path):
    """REQ-003 (P3): 표의 수치가 demo 골든과 동일하다."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "stage-stats.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "demo",
             "--reps", "1", "2",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert (extract_table_numbers(out.read_text())
            == extract_table_numbers((GOLDEN / "stage-stats.demo.md").read_text()))


def test_gen_req018_kiro_stats_table_numbers_match_golden(tmp_path):
    """generalization REQ-018: kiro-stats도 결정적 fixture 골든과 동일 수치."""
    build.reset_rng()
    conv = build.bedrock_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_kiro",
             "--db", str(db), "--ledger", str(led), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (extract_table_numbers(out.read_text())
            == extract_table_numbers((GOLDEN / "kiro-stats.demo.md").read_text()))


def test_req001_stage_stats_runs_outside_repo(repo, sut, tmp_path):
    """REQ-001: 저장소 루트 가정 없이 임의 경로로 동작."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "deep" / "nested" / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "demo", "--reps", "1",
             "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert out.exists()


def test_req002_stage_stats_needs_no_ledger(repo, sut, tmp_path):
    """REQ-002: 원장 없이도 동작한다 (stage_stats는 원장을 읽지 않는다)."""
    demo = repo / "examples" / "demo"
    runs = tmp_path / "runs"
    runs.symlink_to(demo / "runs")
    # 원장 파일이 없는 디렉터리다 — --ledger 인자 자체가 존재하지 않아야 한다
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(runs),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut),
             "--profile", "demo", "--reps", "1", "2",
             "--out", str(tmp_path / "r.md")], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (extract_table_numbers((tmp_path / "r.md").read_text())
            == extract_table_numbers((GOLDEN / "stage-stats.demo.md").read_text()))


def test_req027_reps_override(repo, sut, tmp_path):
    """REQ-027: --reps가 프로파일 default_reps를 덮어쓴다."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo", "--reps", "1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    # rep 1 단독이면 "1회차 단일 측정" 취지 문구를 낸다
    assert "v2 — rep [1] 중앙값" in out.read_text()
