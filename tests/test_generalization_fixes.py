"""범용화 ①에서 함께 수리한 경미 발견 3건의 회귀 테스트 (2026-07-17 검증 리포트 §4).

  (a) 뷰 D 검정력 문장의 표본 수가 상수 "8"이 아니라 계산값이어야 한다.
  (b) view_groups.D.stub_manifest_runs 미선언 시 "0건"을 측정된 값처럼 찍지 않고
      사유와 함께 생략한다 (ext_flag의 '빈 값 0건/8 금지' 원칙과 대칭).
  (c) view_groups.B 미선언 시 방법론 산문만 있는 빈 섹션을 rendered=True로 두지
      않고 skip으로 기록한다.
"""
import json

from conftest import run
from tokenstats.core.profile import Profile
from tokenstats.stage.render import render as stage_render
from tokenstats.views import a_stage, b_artifacts, d_external


def _profile(view_groups):
    return Profile(name="unit-test", cells=[], default_reps=[1], n=1,
                   run_id_template="{arm}-n{n}-r{rep}", view_groups=view_groups)


def test_a_low_power_sentence_uses_computed_sample_count(tmp_path):
    """(a) keys가 3개면 '이번 3개 표본' — n≠8 데이터셋에서 거짓 문장이 되면 안 된다."""
    runs = tmp_path / "runs"
    (runs / "m-n1-r1").mkdir(parents=True)  # manifest 없음 → stub 0건 (선언은 했음)
    keys = ["GET /a", "GET /b", "GET /c"]
    per_ep = {"GET /a": {"r1": 1.0}}
    lines, data = d_external.render(
        runs=runs, profile=_profile({"D": {"stub_manifest_runs": ["m-n1-r1"]}}),
        keys=keys, per_ep=per_ep, ext_flag=None)
    body = "\n".join(lines)
    assert "이번 3개 표본" in body
    assert "이번 8개 표본" not in body
    assert data["low_power_note"] is True


def test_b_undeclared_stub_manifest_skips_instead_of_zero(tmp_path):
    """(b) 미선언이면 스캔 대상이 0건이라 '0건'은 측정이 아니다 — 생략+사유."""
    runs = tmp_path / "runs"
    runs.mkdir()
    keys = ["GET /a"]
    lines, data = d_external.render(runs=runs, profile=_profile({}), keys=keys,
                                    per_ep={"GET /a": {"r1": 1.0}}, ext_flag=None)
    body = "\n".join(lines)
    assert "스텁이 포함된 엔드포인트: 생략" in body
    assert "스텁이 포함된 엔드포인트: 0건" not in body
    assert "비교 검정력" not in body, "스텁 판정이 없으면 유무 비교 문장도 나올 수 없다"
    assert data["stub_endpoints"] is None
    assert data["stub_skipped_reason"]
    assert data["low_power_note"] is False


def test_b_declared_empty_list_also_skips(tmp_path):
    """(b 경계) 명시적 빈 목록도 스캔 대상 0건이므로 미선언과 같이 생략+사유 (3벤더 리뷰 U1)."""
    runs = tmp_path / "runs"
    runs.mkdir()
    lines, data = d_external.render(
        runs=runs, profile=_profile({"D": {"stub_manifest_runs": []}}),
        keys=["GET /a"], per_ep={"GET /a": {"r1": 1.0}}, ext_flag=None)
    assert "스텁이 포함된 엔드포인트: 생략" in "\n".join(lines)
    assert data["stub_endpoints"] is None
    assert "빈 목록" in data["stub_skipped_reason"]


def test_b_declared_zero_stubs_still_reports_measured_zero(tmp_path):
    """(b 대조군) 선언했고 스캔 결과가 진짜 0이면 '0건 (없음)'은 측정값 — 유지한다."""
    runs = tmp_path / "runs"
    (runs / "m-n1-r1").mkdir(parents=True)
    lines, data = d_external.render(
        runs=runs, profile=_profile({"D": {"stub_manifest_runs": ["m-n1-r1"]}}),
        keys=["GET /a"], per_ep={}, ext_flag=None)
    assert "스텁이 포함된 엔드포인트: 0건 (없음)" in "\n".join(lines)
    assert data["stub_endpoints"] == []
    assert data["stub_skipped_reason"] is None


def test_c_empty_view_b_is_skipped_not_empty_rendered(tmp_path):
    """(c) 그룹 0개면 rendered=False + 사유 — 빈 섹션이 측정처럼 보이면 안 된다."""
    lines, data = b_artifacts.render(tmp_path, _profile({}))
    body = "\n".join(lines)
    assert data["rendered"] is False
    assert data["skipped_reason"]
    assert "생략" in body
    assert "콘텐츠 환산 토큰" not in body, "그룹이 없으면 방법론 산문도 내지 않는다"


def test_d_stage_report_header_is_profile_derived(tmp_path):
    """(d) 리포트 머리말의 측정 대상·마커 이름은 상수가 아니라 프로파일 유도값이다.

    예전엔 "측정: flat / flat+template × opus / sonnet, N=8"이 상수라 어떤
    데이터셋을 물려도 그대로 나왔다 — REQ-015와 같은 부류의 거짓 문장."""
    md = stage_render({}, [1], "v", _profile({}), {"EP1": {"w_m_tokens": 100}})
    assert "프로파일 'unit-test' 선언 셀 0개, N=1" in md
    # generalization REQ-004: 기본 마커 이름은 중립화된 STAGE_BEGIN이다
    assert "STAGE_BEGIN" in md, "마커 이름 기본값은 유지된다"
    assert "flat / flat+template × opus / sonnet" not in md


def test_unknown_marker_set_is_skipped_with_reason(tmp_path):
    """뷰 A 그룹이 정의되지 않은 마커셋을 참조하면 크래시 대신 사유와 함께 생략한다."""
    profile = _profile({"A": [{"label": "g", "run_ids": ["x-n1-r1"],
                               "model": "opus", "markers": "no-such-set"}]})
    lines, data = a_stage.render([], tmp_path, profile)
    body = "\n".join(lines)
    assert "생략" in body and "no-such-set" in body
    skipped = [g for g in data["groups"] if g.get("rendered") is False]
    assert skipped and "no-such-set" in skipped[0]["skipped_reason"]


def _demo_profile_without_view_b(repo, tmp_path):
    """demo.toml 사본에서 [[view_groups.B]] 블록만 제거 — B "미선언" 시나리오 재현용.

    demo.toml은 view_groups.D를 애초에 선언하지 않으므로(생략 계약이 이미
    실측되는 상태) 이 사본도 B·D 둘 다 미선언이다."""
    text = (repo / "tokenstats" / "profiles" / "demo.toml").read_text()
    head, _, tail = text.partition("[[view_groups.B]]")
    _, _, after = tail.partition("[view_groups.C]")
    f = tmp_path / "demo_no_b.toml"
    f.write_text(head + "[view_groups.C]" + after)
    return f


def test_e2e_demo_profile_records_b_and_stub_skips_in_stats_json(repo, sut, tmp_path):
    """(b)(c) E2E — demo 프로파일 변형(B/D 미선언)으로 실행하면 stats.json에 skip이 남는다."""
    demo = repo / "examples" / "demo"
    prof = _demo_profile_without_view_b(repo, tmp_path)
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = run(["-m", "tokenstats.cli_token",
             "--ledger", str(demo / "run_ledger.jsonl"),
             "--runs", str(demo / "runs"),
             "--endpoints", str(demo / "endpoints.json"),
             "--sut", str(sut), "--profile", str(prof),
             "--out", str(out), "--json", str(js)], cwd=repo)
    assert p.returncode == 0, p.stderr
    data = json.loads(js.read_text())
    assert data["views"]["B"]["rendered"] is False
    assert data["views"]["B"]["skipped_reason"]
    assert data["views"]["D"]["stub_skipped_reason"]
    assert data["views"]["D"]["stub_endpoints"] is None
    text = out.read_text()
    assert "스텁이 포함된 엔드포인트: 0건" not in text
    # 생략 사유는 본문과 stderr 양쪽에 (REQ-010 원칙 유지) — B와 D 스텁 줄 모두
    assert "view_groups.B 선언이 없습니다" in text
    assert "view_groups.B 선언이 없습니다" in p.stderr
    assert "stub_manifest_runs 미선언" in p.stderr
