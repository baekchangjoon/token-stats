"""REQ-015 — 도구는 데이터에 없는 결론을 단언하지 않는다."""
import re

from conftest import run


def test_req015_no_claims_about_absent_arms(repo, sut, tmp_path):
    """rv3엔 batched/per_endpoint arm이 없다 — 그 수치를 단언하면 안 된다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(repo / "results" / "run_ledger.jsonl"),
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    # 이 문장들은 정적 문자열이었고, batched arm이 없는 rv3에서도 출력됐다
    assert "batched는 step3+step4가 83%" not in text
    assert "per_endpoint의 낭비는" not in text
    assert "step2b(35배)" not in text


def test_req015_no_static_view_a_commentary(repo, sut, tmp_path):
    """뷰 A 종합 해설 블록 자체가 사라졌다 — 세션1(원 데이터셋)에서도 마찬가지다.

    "그 arm이 없는 데이터셋에서만 지운다"가 아니다. 산문은 계산값이 아니므로
    원 데이터셋에서도 도구가 낼 것이 아니다.
    """
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "### 뷰 A 종합 해설" not in text
    assert "tiering의 절감 위치가 정확히 보인다" not in text
    assert "해설: 코드 크기와 비용은 거의 무관하다" not in text
    assert "고정 턴 오버헤드가 지배" not in text
    assert "kn-estimator 함의" not in text


def test_req015_view_c_keeps_computed_elasticity(repo, sut, tmp_path):
    """계산되는 부분은 남는다 — α/r 실측 줄과 w/비용 배수 문장."""
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert re.search(r"α\(실측\) = -?\d+\.\d+,\s+상관계수 r = -?\d+\.\d+\s+\(n=\d+\)", text)
    assert re.search(r"w 배수는 최대 \*\*\d+x\*\*까지 벌어지지만 비용 배수는 \*\*\d+\.\d+x\*\*", text)


def test_req015_run_count_claim_is_computed_not_hardcoded(repo, sut, tmp_path):
    """뷰 C 헤더의 run 수는 실제 귀속된 run 수여야 한다 — '3 run'은 거짓이었다.

    session1의 per_endpoint-n8-r1/-r2는 E# 메타가 0건이라 귀속에 기여하지 않는다.
    실제로는 r3 한 run만 기여한다.
    """
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(prior / "run_ledger.jsonl"),
             "--runs", str(prior / "runs"),
             "--endpoints", str(prior / "endpoints.json"),
             "--sut", str(sut), "--profile", "session1",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "3 run 중앙값" not in text
    assert "1 run 중앙값" in text


def test_req015_stage_report_names_a_file_that_exists(repo, sut, tmp_path):
    """stage 리포트의 '생성:' 줄이 삭제된 tools/stage_stats.py를 가리키면 안 된다."""
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(repo / "results" / "runs"),
             "--endpoints", str(repo / "results" / "endpoints.json"),
             "--sut", str(sut), "--profile", "rv3", "--reps", "41", "42", "43",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "tools/stage_stats.py" not in text
    assert "stage-stats" in text
