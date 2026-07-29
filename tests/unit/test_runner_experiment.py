import pytest
from tokenstats.runner.experiment import load_experiment, ExperimentError, Markers

def _write(tmp_path, text):
    p = tmp_path / "exp.toml"; p.write_text(text); return p

VALID = '''
name = "kiro-flat-vs-subagent"
model = "auto"
[[arms]]
name = "flat"
topology = "flat"
[[arms]]
name = "subagent_per_endpoint"
topology = "subagent_per_endpoint"
'''

def test_load_experiment_ok(tmp_path):
    exp = load_experiment(_write(tmp_path, VALID))
    assert exp.name == "kiro-flat-vs-subagent"
    assert [a.name for a in exp.arms] == ["flat", "subagent_per_endpoint"]
    assert exp.execution == "sequential" and exp.max_parallel == 2   # 기본값
    assert exp.timeout_s == 1800
    assert exp.markers == Markers(name="STAGE_BEGIN", stages=())   # [markers] 미선언 기본값(REQ-014)

def test_load_experiment_invalid_raises(tmp_path):
    for bad in ['name="x"\nmodel="auto"\n',                              # 빈 arms
                VALID + '\n[[arms]]\nname="flat"\ntopology="flat"\n',    # 중복 name
                'name="x"\nmodel="auto"\n[[arms]]\nname="a"\ntopology="zzz"\n']:  # 미지 topology
        with pytest.raises(ExperimentError):
            load_experiment(_write(tmp_path, bad))

def test_load_experiment_invalid_execution_raises(tmp_path):
    bad_exec = '''
name = "kiro-flat-vs-subagent"
model = "auto"
execution = "prallel"
[[arms]]
name = "flat"
topology = "flat"
[[arms]]
name = "subagent_per_endpoint"
topology = "subagent_per_endpoint"
'''
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, bad_exec))

    bad_max = '''
name = "kiro-flat-vs-subagent"
model = "auto"
execution = "parallel"
max_parallel = 0
[[arms]]
name = "flat"
topology = "flat"
[[arms]]
name = "subagent_per_endpoint"
topology = "subagent_per_endpoint"
'''
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, bad_max))


# ══════════════════════════════════════════════════════════════════════════
# generalization REQ-014 — experiment.toml [markers]
# ══════════════════════════════════════════════════════════════════════════

def test_load_experiment_custom_markers(tmp_path):
    custom = VALID + '\n[markers]\nname = "MYEXP_STAGE"\nstages = ["plan", "build", "verify"]\n'
    exp = load_experiment(_write(tmp_path, custom))
    assert exp.markers == Markers(name="MYEXP_STAGE", stages=("plan", "build", "verify"))


def test_load_experiment_markers_unknown_key_raises(tmp_path):
    bad = VALID + '\n[markers]\nname = "MYEXP_STAGE"\nstagess = ["plan"]\n'   # 오타
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, bad))


def test_load_experiment_markers_stages_not_str_list_raises(tmp_path):
    bad = VALID + '\n[markers]\nstages = [1, 2]\n'
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, bad))


def test_load_experiment_markers_not_a_table_raises(tmp_path):
    """[markers] 자리에 테이블이 아닌 값(예: `[[markers]]` 오타로 인한 dict 리스트)이
    오면 TypeError(unhashable dict) traceback이 아니라 ExperimentError(exit 2)여야
    한다(코드 품질 리뷰 지적 — [paths]의 _paths_from_toml과 대칭 방어)."""
    bad = 'name="x"\n[[arms]]\nname="a"\ntopology="flat"\n[[markers]]\nname="X"\n'
    with pytest.raises(ExperimentError):
        load_experiment(_write(tmp_path, bad))
