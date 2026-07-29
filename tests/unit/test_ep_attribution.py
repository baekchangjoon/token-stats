"""EP 비용 귀속 — generalization REQ-007 ep_ref 프로파일 키.

기본 패턴 `E(\\d+)\\b`(캡처그룹 1개), 커스텀 패턴 적용, 캡처그룹 개수 검증
(2개 이상이면 DomainConfigError → 프로파일 로드 시 ProfileError/exit 2)을
자체 완결 fixture(tmp_path)로 검증한다. legacy `results/prior-e44fa24` 픽스처는
generalization REQ-002로 삭제됐으므로 더 이상 참조하지 않는다.
"""
import json
import re

import pytest

from tokenstats.core.profile import ProfileError, load_profile
from tokenstats.views import _ep_attribution


def _write_agent(subagents_dir, agent_id, description, output_tokens=100,
                 model="claude-sonnet-4-5-20260101"):
    """agent-<id>.meta.json + .jsonl 한 쌍을 만든다 — 실제 소비자(json.loads +
    usage 합산)와 동일한 최소 스키마."""
    meta = {"agentType": "build", "description": description,
            "toolUseId": f"toolu_{agent_id}", "spawnDepth": 1}
    (subagents_dir / f"agent-{agent_id}.meta.json").write_text(json.dumps(meta))
    rec = {"type": "assistant",
           "message": {"id": f"msg_{agent_id}", "model": model,
                       "usage": {"input_tokens": 10, "output_tokens": output_tokens}}}
    (subagents_dir / f"agent-{agent_id}.jsonl").write_text(json.dumps(rec) + "\n")


def _runs_with_agents(tmp_path, run_id, agents):
    """agents: [(agent_id, description), ...]. runs 부모 경로를 돌려준다."""
    subagents = tmp_path / run_id / "transcript" / "subagents"
    subagents.mkdir(parents=True)
    for agent_id, description in agents:
        _write_agent(subagents, agent_id, description)
    return tmp_path


def test_per_endpoint_costs_skips_missing_run(tmp_path):
    """서브에이전트 디렉터리가 없는 run_id는 조용히 건너뛴다 (legacy 동작)."""
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=tmp_path, keys=["EP1"] * 8, run_ids=["does-not-exist"])
    assert not per_ep and not per_ep_out


def test_per_endpoint_costs_no_keys_returns_empty(tmp_path):
    """--endpoints 미지정(REQ-038) — keys가 비면 귀속 자체를 생략한다."""
    runs = _runs_with_agents(tmp_path, "r1", [("a1", "E1 담당")])
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=[], run_ids=["r1"])
    assert not per_ep and not per_ep_out


def test_default_ep_ref_attributes_e1_and_e3(tmp_path):
    """기본 패턴이 E1/E3처럼 한 자리 EP 번호를 여전히 정확히 귀속한다
    (REQ-007 — 기존 계약 유지)."""
    runs = _runs_with_agents(tmp_path, "r1", [
        ("a1", "E1 GET /items 서비스 체인 분석"),
        ("a2", "E3 GET /items/{id} 조회용 컨트롤러 검증"),
    ])
    keys = [f"EP{i}" for i in range(1, 9)]
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=keys, run_ids=["r1"])
    assert per_ep["EP1"]["r1"] > 0
    assert per_ep["EP3"]["r1"] > 0
    assert per_ep_out["EP1"]["r1"] == 100
    assert "EP2" not in per_ep or "r1" not in per_ep["EP2"]


def test_default_ep_ref_attributes_e10(tmp_path):
    """generalization REQ-007: 기본 패턴 `E(\\d+)\\b`가 E10을 10번째 EP로
    귀속한다 — 현행(과거) `E(\\d)`는 첫 숫자 한 자리에서 끊겨 E10을 E1로
    오귀속했다(의도된 행위 변경)."""
    runs = _runs_with_agents(tmp_path, "r1", [("a1", "E10 마무리 검증")])
    keys = [f"EP{i}" for i in range(1, 11)]
    per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=keys, run_ids=["r1"])
    assert per_ep["EP10"]["r1"] > 0
    assert per_ep_out["EP10"]["r1"] == 100
    # 과거(E(\d)) 동작이었다면 EP1로 오귀속됐을 것 — 회귀하지 않았음을 명시적으로 부정
    assert "r1" not in per_ep.get("EP1", {})


def test_custom_ep_ref_pattern_applies(tmp_path):
    """커스텀 ep_ref 패턴이 실제로 적용된다 — 기본 패턴으론 안 걸리는 문자열도
    귀속되어야 한다."""
    runs = _runs_with_agents(tmp_path, "r1", [("a1", "ENDPOINT-2 처리")])
    keys = ["EP1", "EP2"]
    custom = re.compile(r"ENDPOINT-(\d+)")
    per_ep_default, _ = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=keys, run_ids=["r1"])
    assert not per_ep_default, "기본 패턴은 'ENDPOINT-2'에 매칭되지 않아야 한다"
    per_ep_custom, per_ep_out_custom = _ep_attribution.per_endpoint_costs(
        runs=runs, keys=keys, run_ids=["r1"], ep_ref=custom)
    assert per_ep_custom["EP2"]["r1"] > 0
    assert per_ep_out_custom["EP2"]["r1"] == 100


def test_out_of_range_ep_index_warns_and_skips(tmp_path):
    """범위 밖 EP 인덱스는 크래시 대신 경고와 함께 귀속에서 제외된다 (기존 계약 유지)."""
    runs = _runs_with_agents(tmp_path, "r1", [("a1", "E9 담당")])
    keys = ["EP1"]  # E9는 목록 밖
    with pytest.warns(UserWarning, match="EP 인덱스"):
        per_ep, per_ep_out = _ep_attribution.per_endpoint_costs(
            runs=runs, keys=keys, run_ids=["r1"])
    assert not per_ep and not per_ep_out


def test_ep_ref_capture_group_count_enforced_at_profile_load(tmp_path):
    """캡처그룹이 1개가 아닌 ep_ref는 프로파일 로드 시 DomainConfigError →
    ProfileError(exit 2 경로, generalization REQ-007)."""
    prof = tmp_path / "bad.toml"
    prof.write_text('name = "t"\n[markers]\nep_ref = "(E)(\\\\d+)"\n')
    with pytest.raises(ProfileError, match="ep_ref"):
        load_profile(str(prof))


def test_ep_ref_custom_pattern_loaded_from_profile(tmp_path):
    """프로파일 [markers] ep_ref가 Profile.ep_ref로 노출되고 실제로 그 패턴이
    쓰인다."""
    prof = tmp_path / "custom.toml"
    prof.write_text('name = "t"\n[markers]\nep_ref = "ENDPOINT-(\\\\d+)"\n')
    profile = load_profile(str(prof))
    assert profile.ep_ref.pattern == "ENDPOINT-(\\d+)"
    assert profile.ep_ref.groups == 1
