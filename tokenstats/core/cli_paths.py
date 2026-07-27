"""프로파일 [paths] → argparse 병합 — usability REQ-011~015.

우선순위: CLI 인자 > [paths]. 병합·누락 검증은 자동탐지 분기 진입 이전에
수행한다 — None 경로가 autodetect 로 흘러들지 않게 (usability REQ-013).
"""
import sys
from pathlib import Path


def exit2_if_outdir(prog: str, *labeled_paths) -> bool:
    """출력 경로가 기존 디렉터리면 진단 후 True — 호출자가 exit 2 한다.

    usability REQ-025: IsADirectoryError raw 트레이스백 방지. (label, path) 쌍을
    받고 None 경로는 건너뛴다.
    """
    for label, p in labeled_paths:
        if p is not None and Path(p).is_dir():
            print(f"{prog}: {label} 경로가 기존 디렉터리입니다 — 파일 경로를 "
                  f"주십시오: {p}", file=sys.stderr)
            return True
    return False


def apply_profile_paths(args, profile, keys) -> None:
    """args 의 None 인 키를 profile.paths 값으로 채운다 — CLI 인자가 우선."""
    for key in keys:
        if getattr(args, key, None) is None and key in profile.paths:
            setattr(args, key, profile.paths[key])


def exit2_if_missing(args, required, prog: str) -> bool:
    """병합 후에도 None 인 필수 키를 stderr 에 나열. True 면 호출자가 exit 2."""
    missing = [f"--{key}" for key in required if getattr(args, key) is None]
    if missing:
        print(f"{prog}: 필수 경로가 CLI 인자에도 프로파일 [paths]에도 없습니다: "
              f"{', '.join(missing)}", file=sys.stderr)
        return True
    return False
