from tokenstats.runner.experiment import Arm, Markers
from tokenstats.runner.prompt_builder import build_prompt


def test_build_prompt_has_run_id():
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0")
    assert 'RUN_ID flat-0-r0' in bp.text
    assert "GET /users" in bp.text
    # 조합식 리터럴 — REQ-001 게이트 grep에 스스로 걸리지 않으면서 잔존 금지를 검증한다.
    assert ("NIM" + "BUS") not in bp.text   # generalization REQ-001: 내부 식별자 잔존 금지


def test_build_prompt_default_markers_no_stage_clause():
    """[markers] 미선언(기본 stages=()) → 단계 지시 절 자체가 생략된다(빈 기본 철학)."""
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0")
    assert 'STAGE_BEGIN' not in bp.text


def test_build_prompt_custom_markers_injected():
    """generalization REQ-014: 커스텀 [markers] → 커스텀 마커명·단계 목록이 프롬프트에 주입된다."""
    markers = Markers(name="MYEXP_STAGE", stages=("plan", "build", "verify"))
    bp = build_prompt(Arm("flat", "flat"), ["GET /users"], "flat-0-r0", markers=markers)
    assert 'MYEXP_STAGE' in bp.text
    assert 'plan' in bp.text and 'build' in bp.text and 'verify' in bp.text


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
