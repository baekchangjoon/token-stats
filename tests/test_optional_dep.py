"""REQ-013 — kn_estimator는 optional 의존이다."""
import subprocess
import sys
from pathlib import Path

from conftest import PY, run


def test_req013_view_c_skipped_without_kn_estimator(repo, sut, tmp_path, monkeypatch):
    """kn_estimator를 import 불가로 만들어도 뷰 C만 생략되고 나머지는 정상."""
    prior = repo / "results" / "prior-e44fa24"
    out = tmp_path / "r.md"
    # sitecustomize로 vendored kn_estimator import를 차단한 환경에서 실행
    #
    # 주의: 브리프 원안은 legacy find_module/load_module 파인더 프로토콜을 썼으나
    # Python 3.12는 meta_path 파인더에서 find_spec만 호출한다(PEP 451, find_module은
    # 더 이상 소비되지 않음) — 실측 결과 그 원안은 아무것도 차단하지 못했다(뷰 C가
    # 정상 렌더됨). find_spec 기반으로 교체해 실제로 ImportError를 유발시킨다.
    blocker = tmp_path / "sitecustomize.py"
    blocker.write_text(
        "import sys\n"
        "class _Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if 'kn_estimator' in name:\n"
        "            raise ImportError('blocked for test')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Block())\n")
    env = {"PYTHONPATH": str(tmp_path)}
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_token",
         "--ledger", str(prior / "run_ledger.jsonl"),
         "--runs", str(prior / "runs"),
         "--endpoints", str(prior / "endpoints.json"),
         "--sut", str(sut), "--profile", "session1",
         "--out", str(out)],
        cwd=repo, capture_output=True, text=True,
        env={**dict(__import__("os").environ), **env})
    assert p.returncode == 0, p.stderr
    text = out.read_text()
    assert "kn_estimator" in text, "생략 사유가 리포트에 명시돼야 한다"
    assert "## A." in text and "## B." in text, "뷰 A·B는 정상 렌더돼야 한다"


def test_req013_load_build_slices_returns_same_arity_both_paths():
    """성공/실패 경로의 반환 타입이 같아야 호출부가 언패킹할 수 있다."""
    from tokenstats.views.c_endpoint import load_build_slices
    fn, reason = load_build_slices()
    assert (fn is None) != (reason is None), "정확히 하나만 None이어야 한다"
