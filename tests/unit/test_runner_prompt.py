from tokenstats.runner.experiment import Arm
from tokenstats.runner.prompt_builder import build_prompt


def test_build_prompt_has_run_id_and_stage_markers():
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0")
    assert 'LEGACY_RUN_ID flat-0-r0' in bp.text
    assert 'LEGACY_STAGE_BEGIN' in bp.text
    assert "GET /users" in bp.text


def test_build_prompt_flat_no_delegation():
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0")
    assert "위임" in bp.text and ("금지" in bp.text or "사용하지" in bp.text)


def test_build_prompt_subagent_delegates():
    bp = build_prompt(Arm("sub", "subagent_per_endpoint"), ["GET /users"], "sub-0-r0")
    assert "use_subagent" in bp.text and "엔드포인트" in bp.text


def test_build_prompt_measures_chars_not_zero():
    bp = build_prompt(Arm("flat", "flat"), ["GET /users", "GET /orders"], "flat-0-r0")
    assert bp.shared_chars > 0 and bp.variable_chars > 0     # 0 하드코딩 금지(REQ-008)
    assert bp.variable_chars == len("- GET /users\n- GET /orders".encode("utf-8"))
