"""usability REQ-009/010 — [paths] 파싱, name 옵셔널화, 비문자열 값 진단."""
from pathlib import Path

import pytest

from tokenstats.core.profile import ProfileError, load_profile


def _write(tmp_path, body, name="p.toml"):
    f = tmp_path / name
    f.write_text(body)
    return f


def test_req009_paths_parsed(tmp_path):
    f = _write(tmp_path,
               'name = "x"\n[paths]\nledger = "sub/l.jsonl"\nout = "~/o.md"\n')
    prof = load_profile(str(f))
    assert prof.paths["ledger"] == (tmp_path / "sub/l.jsonl").resolve()
    assert prof.paths["out"] == Path("~/o.md").expanduser()


def test_req009_absent_paths_is_empty_dict(tmp_path):
    f = _write(tmp_path, 'name = "x"\n')
    assert load_profile(str(f)).paths == {}


def test_req009_existing_fields_unaffected(tmp_path):
    f = _write(tmp_path, 'name = "x"\ndefault_reps = [1]\n[paths]\nout = "o.md"\n')
    prof = load_profile(str(f))
    assert prof.name == "x" and prof.default_reps == [1]


def test_req010_name_optional_stem_default(tmp_path):
    f = _write(tmp_path, '[paths]\nledger = "l.jsonl"\n', name="mypaths.toml")
    prof = load_profile(str(f))
    assert prof.name == "mypaths"
    assert prof.cells == []


def test_req013_non_string_paths_value_profileerror(tmp_path):
    f = _write(tmp_path, '[paths]\nout = 123\n')
    with pytest.raises(ProfileError):
        load_profile(str(f))
