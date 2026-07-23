import pytest
from tokenstats.runner.experiment import load_experiment, ExperimentError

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
