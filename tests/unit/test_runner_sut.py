import shutil
import subprocess
from pathlib import Path

import pytest

from tokenstats.runner.sut import isolate_sut, teardown_sut, reset_sut


def _git(path, *args):
    subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)


def _make_repo(tmp_path):
    r = tmp_path / "sut"
    r.mkdir()
    _git(r, "init", "-q")
    (r / "a.txt").write_text("orig")
    _git(r, "add", ".")
    _git(r, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    return r


def test_reset_sut_restores_clean(tmp_path):
    r = _make_repo(tmp_path)
    (r / "a.txt").write_text("dirty")
    (r / "new.txt").write_text("x")
    reset_sut(r)
    assert (r / "a.txt").read_text() == "orig" and not (r / "new.txt").exists()


def test_isolate_and_teardown_removes_worktree_entry(tmp_path):
    r = _make_repo(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    iso = isolate_sut(r, "flat-0-r0", work)
    assert Path(iso).exists() and Path(iso) != r and (Path(iso) / "a.txt").exists()
    teardown_sut(iso, r)
    assert not Path(iso).exists()
    # git worktree admin 메타데이터도 정리됐는지(디스크만 지운 게 아니라, 리뷰 I5)
    lst = subprocess.run(["git", "worktree", "list"], cwd=r, capture_output=True, text=True)
    assert str(iso) not in lst.stdout


def test_isolate_reuses_path_after_rmtree_fallback(tmp_path):
    r = _make_repo(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    iso = isolate_sut(r, "flat-0-r0", work)
    assert Path(iso).exists()
    # teardown_sut의 rmtree 폴백을 흉내: 디스크 사본만 지우고 git worktree registry는
    # 그대로 남긴다(= "missing but already registered" 상태 재현).
    shutil.rmtree(iso)
    # 같은 run_id로 재격리 시도 — prune 없이는 `worktree add`가
    # "is a missing but already registered worktree"로 실패한다.
    iso2 = isolate_sut(r, "flat-0-r0", work)
    assert Path(iso2).exists() and (Path(iso2) / "a.txt").exists()


def test_reset_sut_non_git_warns(tmp_path):
    non_git = tmp_path / "not-a-repo"
    non_git.mkdir()
    with pytest.warns(UserWarning):
        reset_sut(non_git)


def test_orphan_prune_on_startup(tmp_path):
    from tokenstats.runner.sut import prune_orphans

    r = _make_repo(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    iso = isolate_sut(r, "flat-0-r0", work)  # 고아 사본 생성(정리 안 함)
    assert Path(iso).exists()
    prune_orphans(r, work)  # 시작 시 prune
    assert not Path(iso).exists()
