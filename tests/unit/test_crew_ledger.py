"""kirocrew REQ-001/002/011 — 샤드 파싱·기본 위치·격리."""
import json
import os
from pathlib import Path

from tokenstats.kiro.crew_ledger import default_usage_dir, load_records


def _w(p: Path, lines):
    p.write_text("\n".join(lines) + "\n")


def test_kc_req001_parse_contract(tmp_path):
    d = tmp_path / "tokens"
    d.mkdir()
    ok = json.dumps({"_type": "tokens", "credits": 0.1, "provider": "acp"})
    other = json.dumps({"_type": "meta", "x": 1})       # 유효 비-tokens — 무카운트
    _w(d / "2026-08-01.jsonl", [ok, "not-json", other, json.dumps([1, 2])])
    _w(d / "notes.jsonl", [ok])                          # 비날짜 — 무시·무카운트
    (d / "2026-08-02.jsonl").symlink_to(d / "missing-target.jsonl")  # 깨진 심링크
    records, n_lines, n_shards = load_records(d)
    assert len(records) == 1 and records[0]["credits"] == 0.1
    assert n_lines == 2      # "not-json" + 비-dict([1,2])
    assert n_shards == 1     # 깨진 심링크 샤드


def test_kc_req002_default_dir_env(monkeypatch, tmp_path):
    monkeypatch.setenv("KIROCREW_HOME", str(tmp_path / "kc"))
    assert default_usage_dir() == tmp_path / "kc" / "usage" / "tokens"


def test_kc_req002_default_dir_home(monkeypatch):
    monkeypatch.delenv("KIROCREW_HOME", raising=False)
    assert default_usage_dir() == Path.home() / ".kiro" / "crew" / "usage" / "tokens"


def test_kc_req011_autouse_isolation():
    # autouse 픽스처가 이 테스트에도 적용돼 있어야 한다.
    v = os.environ.get("KIROCREW_HOME", "")
    assert v and "no-kirocrew-here" in v and not Path(v).exists()


def test_kc_req011_no_leak_between_tests():
    """autouse 픽스처가 매 테스트마다 새로 적용됨을 확인 — 앞선 테스트의
    setenv/delenv와 무관하게 이 테스트에서도 격리 경로다. (monkeypatch 함수
    스코프의 자동 복원 + autouse 재적용의 합성이 누수를 구조적으로 막는다 —
    리뷰 정정: 이 단언이 검증하는 것은 재적용이며, raw os.environ 변이가 없는
    한 복원은 monkeypatch가 보장한다.)"""
    v = os.environ.get("KIROCREW_HOME", "")
    assert "no-kirocrew-here" in v
