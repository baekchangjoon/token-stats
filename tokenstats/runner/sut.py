"""SUT 작업트리 리셋(sequential) / 격리 사본(parallel) / 정리. git worktree 우선, 아니면 복사."""
import shutil
import subprocess
import warnings
from pathlib import Path

_PREFIX = "kiro_run_iso_"


class SutError(Exception):
    """SUT 준비/정리 실패."""


def _run(cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def _is_git(sut_dir) -> bool:
    return (Path(sut_dir) / ".git").exists()


def reset_sut(sut_dir, *, run=_run) -> None:
    """sequential: 공유 SUT를 클린 상태로. git repo면 checkout+clean, 아니면 no-op(warnings로 경고)."""
    if _is_git(sut_dir):
        try:
            run(["git", "-C", str(sut_dir), "checkout", "--", "."])
            run(["git", "-C", str(sut_dir), "clean", "-fdq"])
        except subprocess.CalledProcessError as e:
            raise SutError(f"SUT 리셋 실패: {sut_dir} ({e})") from e
    else:
        warnings.warn(
            f"reset_sut: {sut_dir} is not a git repo; cannot clean between runs",
            stacklevel=2,
        )


def isolate_sut(sut_dir, run_id, work_root, *, run=_run) -> str:
    """parallel: 격리 사본 경로 반환. git repo면 worktree, 아니면 디렉터리 복사."""
    dest = Path(work_root) / f"{_PREFIX}{run_id}"
    if dest.exists():
        teardown_sut(dest, sut_dir, run=run)
    try:
        if _is_git(sut_dir):
            # 이전 teardown이 rmtree 폴백으로 끝났으면 디스크는 지워졌어도 git의 worktree
            # registry에는 여전히 "missing but registered"로 남아, 같은 경로 재사용 시
            # `worktree add`가 실패한다 — add 직전에 prune으로 stale entry를 걷어낸다.
            run(["git", "-C", str(sut_dir), "worktree", "prune"])
            run(["git", "-C", str(sut_dir), "worktree", "add", "--detach", str(dest), "HEAD"])
        else:
            shutil.copytree(sut_dir, dest)
    except (subprocess.CalledProcessError, OSError) as e:
        raise SutError(f"SUT 격리 실패: {run_id} ({e})") from e
    return str(dest)


def teardown_sut(isolated_path, sut_dir=None, *, run=_run) -> None:
    """모든 종료 경로에서 호출 — 격리 사본/worktree 제거(존재하지 않아도 조용히).

    git worktree remove는 **SUT repo(sut_dir)에서** 실행해야 admin 메타데이터까지 정리된다
    (리뷰 I5 — cwd 없이 돌리면 엉뚱한 repo/무력화). sut_dir이 git repo면 그것으로."""
    p = Path(isolated_path)
    if not p.exists():
        return
    if _looks_worktree(p) and sut_dir and _is_git(sut_dir):
        try:
            run(["git", "-C", str(sut_dir), "worktree", "remove", "--force", str(p)])
            return
        except subprocess.CalledProcessError:
            pass
    shutil.rmtree(p, ignore_errors=True)


def _looks_worktree(p) -> bool:
    gitfile = Path(p) / ".git"
    return gitfile.is_file()   # worktree는 .git이 파일(gitdir 포인터)


def prune_orphans(sut_dir, work_root, *, run=_run) -> None:
    """오케스트레이터 시작 시 이전 세션 고아 사본 정리 + git worktree prune(SUT repo에서)."""
    if _is_git(sut_dir):
        try:
            run(["git", "-C", str(sut_dir), "worktree", "prune"])
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    root = Path(work_root)
    if root.exists():
        for child in root.iterdir():
            if child.name.startswith(_PREFIX):
                teardown_sut(child, sut_dir, run=run)
