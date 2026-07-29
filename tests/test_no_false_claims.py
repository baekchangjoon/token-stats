"""REQ-015 — 도구는 데이터에 없는 결론을 단언하지 않는다 (demo 데이터 승계).

인벤토리 #3 승계(generalization REQ-024). 정적 문자열 부재 단언은 소스 grep으로도
이미 확인되지만(해당 문자열은 코드 어디에도 없다), 리포트 본문 기준 회귀 net으로
유지한다.
"""
import re

import pytest

from conftest import run


def test_req015_no_claims_about_absent_arms(repo, sut, tmp_path):
    """demo에도 batched/per_endpoint류 legacy arm 이름은 없다 — 그 정적 문구가
    코드에 남아 있었다면 여기서도 출력됐을 것이다."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    # 이 문장들은 legacy 정적 문자열이었다 — 어떤 데이터셋에서도 다시 나오면 안 된다
    assert "batched는 step3+step4가 83%" not in text
    assert "per_endpoint의 낭비는" not in text
    assert "step2b(35배)" not in text


def test_req015_no_static_view_a_commentary(repo, sut, tmp_path):
    """뷰 A 종합 해설 블록 자체가 사라졌다 — demo 데이터셋에서도 마찬가지다.

    "그 arm이 없는 데이터셋에서만 지운다"가 아니다. 산문은 계산값이 아니므로
    어느 데이터셋에서도 도구가 낼 것이 아니다.
    """
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "### 뷰 A 종합 해설" not in text
    assert "tiering의 절감 위치가 정확히 보인다" not in text
    assert "해설: 코드 크기와 비용은 거의 무관하다" not in text
    assert "고정 턴 오버헤드가 지배" not in text
    assert "kn-estimator 함의" not in text


def test_req015_view_c_keeps_computed_elasticity(monkeypatch):
    """계산되는 부분은 남는다 — α/r 실측 줄과 w/비용 배수 문장.

    elasticity 블록은 EP 쌍 ≥4일 때만 렌더된다(`views/c_endpoint.py`의
    `len(pairs) >= 4`). demo 데이터셋은 실제 EP가 3개뿐이라 CLI 서브프로세스
    경로로는 이 분기에 도달할 수 없다 — 그래서 이 계약만은 `views.c_endpoint.render`를
    직접 호출해(kn_estimator SUT 스캔만 스텁, 렌더 로직은 실제 프로덕션 코드)
    4-EP 합성 입력으로 검증한다. 나머지 REQ-015 계약(정적 결론 부재)은 CLI
    블랙박스 그대로 유지된다.
    """
    import tokenstats.views.c_endpoint as c_endpoint

    keys = ["GET /x0", "GET /x1", "GET /x2", "GET /x3"]
    eps = [{"method": "GET", "path": f"/x{i}"} for i in range(4)]
    ws = [10, 20, 40, 80]
    costs = [2.0, 4.0, 8.0, 16.0]  # w와 정확히 비례 → α=1 실측

    def fake_build_slices(sut_root, eps_arg):
        return [{"endpoint": {"method": e["method"], "path": e["path"]},
                 "w_tokens": w, "external_call": False}
                for e, w in zip(eps_arg, ws)]

    monkeypatch.setattr(c_endpoint, "load_build_slices", lambda: (fake_build_slices, None))
    per_ep = {k: {"r1": c} for k, c in zip(keys, costs)}
    per_ep_out = {k: {"r1": 1000} for k in keys}

    lines, view_data = c_endpoint.render(object(), keys, eps, per_ep, per_ep_out)
    text = "\n".join(lines)
    assert re.search(r"α\(실측\) = -?\d+\.\d+,\s+상관계수 r = -?\d+\.\d+\s+\(n=\d+\)", text)
    assert re.search(r"w 배수는 최대 \*\*\d+x\*\*까지 벌어지지만 비용 배수는 \*\*\d+\.\d+x\*\*", text)
    assert view_data["elasticity"]["alpha"] == pytest.approx(1.0)


def test_req015_run_count_claim_is_computed_not_hardcoded(repo, sut, tmp_path):
    """뷰 C 헤더의 run 수는 실제 귀속된 run 수여야 한다 — legacy '3 run'은 거짓이었다.

    demo의 view_groups.C는 team-n3-r1 1건만 선언·기여하므로 '1 run 중앙값'이
    맞다. legacy가 소스에 박아뒀던 하드코딩 문구('3 run 중앙값')는 데이터와
    무관하게 나오면 안 된다는 관계가 여전히 유효한 회귀 net이다.
    """
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "3 run 중앙값" not in text
    assert "1 run 중앙값" in text


def test_req015_stage_report_names_a_file_that_exists(repo, sut, tmp_path):
    """stage 리포트의 '생성:' 줄이 삭제된 tools/stage_stats.py를 가리키면 안 된다."""
    demo = repo / "examples" / "demo"
    out = tmp_path / "r.md"
    p = run(["-m", "tokenstats.cli_stage",
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", "demo", "--reps", "1", "2",
             "--out", str(out)], cwd=repo)
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "tools/stage_stats.py" not in text
    assert "stage-stats" in text
