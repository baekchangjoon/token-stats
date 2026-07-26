"""패키지 버전 조회 — usability REQ-016."""
from importlib.metadata import PackageNotFoundError, version


def tokenstats_version() -> str:
    """설치 메타데이터의 버전. 미설치 소스 실행이면 크래시 대신 'unknown'."""
    try:
        return version("tokenstats")
    except PackageNotFoundError:
        return "unknown"
