"""REQ-038 — --endpoints/--sut 옵션화: SUT 없는 사용자도 뷰 A/B는 바로 얻는다.

두 입력이 주어지면 종전과 완전히 동일(골든 게이트가 겸함). 생략하면 의존 뷰만
사유와 함께 생략되고 나머지는 정상 — 조용한 생략 금지 원칙 그대로.

인벤토리 #5 승계(generalization REQ-024) — rv3 데이터를 demo로 교체.
"""
import json

from conftest import run


def test_req038_token_stats_runs_without_endpoints_and_sut(repo, tmp_path):
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--profile", "demo", "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "Traceback" not in p.stderr
    text = out.read_text()
    assert "## A." in text, "뷰 A는 endpoints/sut 없이 렌더된다"
    data = json.loads(js.read_text())
    assert data["views"]["A"]["rendered"] is True
    assert data["views"]["C"]["rendered"] is False
    assert "--sut/--endpoints 미지정" in data["views"]["C"]["skipped_reason"]
    assert "미지정" in p.stderr, "생략 사유는 stderr에도 반향된다"
    assert "))" not in text, "생략 사유가 중첩 괄호로 감싸이면 안 된다"


def test_req038_stage_stats_runs_without_endpoints_and_sut(repo, tmp_path):
    demo = repo / "examples" / "demo"
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--profile", "demo", "--reps", "1", "2",
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    assert "Traceback" not in p.stderr
    text = out.read_text()
    assert "## A′." in text and "## 대사" in text, "A′/대사는 sut 없이 렌더된다"
    assert "## C′." in text and "생략" in text
    data = json.loads(js.read_text())
    assert data["views"]["A_prime"]["rendered"] is True
    assert data["views"]["C_prime"]["rendered"] is False
    assert "--sut/--endpoints 미지정" in data["views"]["C_prime"]["skipped_reason"]


def test_req038_missing_provided_path_still_exits_2(repo, tmp_path):
    """옵션화됐어도 '지정했는데 없는 경로'는 여전히 정직한 exit 2다."""
    demo = repo / "examples" / "demo"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(tmp_path / "nope.json"),
             "--profile", "demo", "--reps", "1",
             "--out", str(tmp_path / "r.md")], cwd=repo)
    assert p.returncode == 2
    assert "nope.json" in p.stderr
