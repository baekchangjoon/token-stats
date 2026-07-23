"""kiro-run CLI E2E (일부) — 비용 게이트(REQ-019) + 입력 검증(REQ-020).

전체 E2E(파이프라인 실행·병렬 격리 등)는 Task 11에서 확장한다.
"""
import json
import subprocess
import sys


def _run(args, tmp_path):
    return subprocess.run(
        [sys.executable, "-m", "tokenstats.cli_kiro_run", *args],
        capture_output=True, text=True, cwd=tmp_path,
    )


def _make_valid_inputs(tmp_path):
    """비용 게이트까지 통과할 수 있는 최소 유효 입력(experiment/db/sut/endpoints)."""
    sut = tmp_path / "sut"
    sut.mkdir()
    db = tmp_path / "db.sqlite3"
    db.touch()
    experiment = tmp_path / "experiment.toml"
    experiment.write_text(
        'name = "exp"\n'
        "est_credits_per_run = 0.05\n\n"
        "[[arms]]\n"
        'name = "flat"\n'
        'topology = "flat"\n'
    )
    endpoints = tmp_path / "endpoints.json"
    endpoints.write_text(json.dumps({
        "n8": [
            {"method": "GET", "path": "/users"},
            {"method": "GET", "path": "/orders"},
            {"method": "POST", "path": "/users"},
        ]
    }))
    return experiment, db, sut, endpoints


def test_e2e_cost_gate_blocks_without_yes(tmp_path):
    # 최소 유효 입력 준비(experiment/db/sut/endpoints) 생략 없이 실제 파일 생성 후,
    # --yes 없이 실 invoker 경로 요청 → exit 3 + 예상 크레딧 출력, kiro-cli 미호출
    experiment, db, sut, endpoints = _make_valid_inputs(tmp_path)
    p = _run(["--experiment", str(experiment), "--db", str(db), "--sut", str(sut),
              "--endpoints", str(endpoints)], tmp_path)   # --dry-run 없음, --yes 없음
    assert p.returncode == 3 and "예상 크레딧" in p.stderr


def test_e2e_missing_sut_exit2(tmp_path):
    p = _run(["--experiment", "x.toml", "--db", "x.db", "--sut", "/nope",
              "--endpoints", "e.json"], tmp_path)
    assert p.returncode == 2 and "Traceback" not in p.stderr
