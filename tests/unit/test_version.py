"""tokenstats_version() 폴백 테스트 — usability REQ-016."""
from importlib.metadata import PackageNotFoundError

import pytest

from tokenstats.core import version as version_module


def test_tokenstats_version_returns_unknown_on_package_not_found(monkeypatch):
    """usability REQ-016: PackageNotFoundError 시 "unknown" 폴백."""
    def mock_version(name):
        if name == "tokenstats":
            raise PackageNotFoundError(f"No package named {name}")
        raise AssertionError(f"unexpected package lookup: {name}")

    monkeypatch.setattr(version_module, "version", mock_version)
    result = version_module.tokenstats_version()
    assert result == "unknown"
