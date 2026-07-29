"""generalization REQ 게이트·결정성 E2E. REQ 정의는
docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md."""
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")

GATE_PATTERN = "legacy-exp|legacy-sut|legacy-repo|tools/token_stats"
GATE_EXCLUDES = [
    ":!docs/superpowers/specs/2026-07-29-full-generalization-design.md",
    ":!docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md",
    ":!docs/superpowers/plans/2026-07-29-full-generalization.md",
    ":!tests/e2e/test_generalization.py",
]


def test_gen_req001_no_internal_identifiers():
    """generalization REQ-001: 내부 식별자 작업본 0건."""
    p = subprocess.run(["git", "grep", "-liE", GATE_PATTERN, "--", ".", *GATE_EXCLUDES],
                       cwd=REPO, capture_output=True, text=True)
    assert p.returncode == 1, f"내부 식별자 잔존:\n{p.stdout}"


def test_gen_req002_artifacts_removed():
    """generalization REQ-002: legacy-exp 산물 부재."""
    for gone in ["results", "HANDOFF.md", "tokenstats/profiles/rv3.toml",
                 "tokenstats/profiles/session1.toml", "tests/golden/stage-stats.rv3.md",
                 "tests/golden/token-stats.session1.md",
                 "tokenstats/vendor/kn_estimator/tests/test_kn.py"]:
        assert not (REPO / gone).exists(), gone


def _stage(tmp_path, extra):
    return subprocess.run([PY, "-m", "tokenstats.cli_stage",
                           "--runs", str(REPO / "examples" / "demo" / "runs"),
                           "--out", str(tmp_path / "s.md"), *extra],
                          cwd=tmp_path, capture_output=True, text=True)


def test_gen_req004_default_marker_neutral_target(tmp_path):
    """generalization REQ-004: 기본 마커 STAGE_BEGIN + 비-HTTP target 매칭."""
    # demo 데이터는 STAGE_BEGIN 마커 — [markers] 미선언 프로파일로도 귀속돼야 한다.
    prof = tmp_path / "nomarker.toml"
    prof.write_text((REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
                    .replace("[markers]", "[x_removed_markers]", 1)
                    .replace('name = "STAGE_BEGIN"', 'x_name = "STAGE_BEGIN"', 1)
                    .replace("regex = ", "x_regex = ", 1))
    p = _stage(tmp_path, ["--profile", str(prof), "--reps", "1", "2"])
    assert p.returncode == 0, p.stderr
    assert "계획" in (tmp_path / "s.md").read_text()  # plan 단계 귀속됨


def test_gen_req005_no_schema_honest_skip(tmp_path):
    """generalization REQ-005: [stage_schema] 미선언 → 3면 노출 생략, exit 0."""
    prof = tmp_path / "noschema.toml"
    # demo.toml에서 stage_schema 블록 전체 제거한 사본
    text = (REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
    head, _, tail = text.partition("[stage_schema]")
    _, _, after = tail.partition("[view_groups]")
    prof.write_text(head + "[view_groups]" + after)
    p = _stage(tmp_path, ["--profile", str(prof), "--reps", "1", "2",
                          "--json", str(tmp_path / "s.json")])
    assert p.returncode == 0, p.stderr
    assert "단계 체계 미선언" in (tmp_path / "s.md").read_text()
    assert "단계 체계 미선언" in p.stderr
    assert "단계 체계 미선언" in (tmp_path / "s.json").read_text()


def test_gen_req004_unknown_marker_key_rejected(tmp_path):
    prof = tmp_path / "typo.toml"
    prof.write_text('name = "t"\n[markers]\nep_re = "E(\\\\d+)"\n')
    p = _stage(tmp_path, ["--profile", str(prof), "--reps", "1"])
    assert p.returncode == 2
    assert "ep_re" in p.stderr


def test_gen_req017_deterministic_fixtures(tmp_path):
    """generalization REQ-017: generate.py 재실행 = 커밋본과 byte 동일.

    파일셋 동등성을 먼저 단언한다 — byte 비교 루프는 tmp_path(재생성분) 기준으로만
    순회하므로, 재생성 쪽에서 파일이 누락되는 퇴행(예: run 하나가 안 써짐)은 그
    루프만으로는 절대 걸리지 않는다(순회 대상 자체가 줄어드니 '전부 일치'로 보인다).
    generate.py 자신과 README.md는 generate()가 쓰는 산출물이 아니므로(수동 저작
    문서 — generate.py 독스트링 참고) 커밋본 쪽 집합에서 제외한다.
    """
    p = subprocess.run([PY, str(REPO / "examples" / "demo" / "generate.py"),
                        "--out", str(tmp_path)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    committed = REPO / "examples" / "demo"
    regenerated_rel = {f.relative_to(tmp_path) for f in tmp_path.rglob("*") if f.is_file()}
    committed_rel = {f.relative_to(committed) for f in committed.rglob("*")
                     if f.is_file() and f.name not in ("generate.py", "README.md")}
    assert regenerated_rel == committed_rel, (
        f"파일셋 불일치 — 커밋본에만: {sorted(committed_rel - regenerated_rel)}, "
        f"재생성분에만: {sorted(regenerated_rel - committed_rel)}")
    for rel in sorted(regenerated_rel):
        assert (committed / rel).read_bytes() == (tmp_path / rel).read_bytes(), rel
