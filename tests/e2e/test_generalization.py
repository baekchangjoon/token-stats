"""generalization REQ 게이트·결정성 E2E. REQ 정의는
docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md."""
import json
import subprocess
from pathlib import Path

from tests.fixtures.kiro import build
from tokenstats.core import domain

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")

# 금지 토큰은 조합식으로 둔다 — 이 파일 자신이 게이트 grep에 걸리지 않게
# (denylist를 평문으로 두면 공개 시 코드네임이 그대로 노출된다).
_DENY = ["nim" + "bus", "smart" + "plant", "reduce" + "-token",
         "tools/token" + "_stats"]
GATE_PATTERN = "|".join(_DENY)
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


def _token(tmp_path, profile_path, extra=()):
    demo = REPO / "examples" / "demo"
    return subprocess.run(
        [PY, "-m", "tokenstats.cli_token",
         "--ledger", str(demo / "run_ledger.jsonl"), "--runs", str(demo / "runs"),
         "--endpoints", str(demo / "endpoints.json"), "--sut", str(demo / "sut"),
         "--profile", str(profile_path), "--out", str(tmp_path / "t.md"), *extra],
        cwd=tmp_path, capture_output=True, text=True)


def test_gen_req007_ep_ref_bad_capture_group_count_exit2(tmp_path):
    """generalization REQ-007: ep_ref 캡처그룹이 정확히 1개가 아니면 exit 2 +
    진단(CLI 전체 경로). 프로파일 로드는 --ledger/--runs 존재 확인보다 먼저 실행
    되므로(cli_token.main) 최소 프로파일 하나만으로 검증 가능하다."""
    prof = tmp_path / "bad.toml"
    prof.write_text('name = "t"\n[markers]\nep_ref = "(E)(\\\\d+)"\n')
    p = subprocess.run([PY, "-m", "tokenstats.cli_token", "--profile", str(prof)],
                       cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 2, p.stdout
    assert "ep_ref" in p.stderr


def test_gen_req007_ep_ref_custom_and_e10(tmp_path):
    """generalization REQ-007: 커스텀 [markers] ep_ref 프로파일이 cli_token 전체
    경로(load_profile → Profile.ep_ref → per_endpoint_costs)로 실제 배선되어
    엔드포인트별 비용 귀속에 쓰인다 — demo 데이터의 기본 표기(`E1 GET /items …`)를
    기본 패턴과 다른 정규식(공백 경계)으로 매칭시켜, 텍스트만 다른 게 아니라
    실제로 다른 패턴이 적용됐음을 증명한다. E10(다자리 EP 인덱스) 귀속의 정확한
    수치 계약(과거 `E(\\d)`의 오귀속 회귀 방지)은 표본 조작이 필요 없는
    tests/unit/test_ep_attribution.py 쪽이 담당한다(브리프의 unit-충분 예외).
    """
    demo_toml = (REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
    assert "[markers]\n" in demo_toml
    custom = demo_toml.replace(
        "[markers]\n", "[markers]\nep_ref = 'E(\\d+)\\s'\n", 1)
    prof = tmp_path / "custom.toml"
    prof.write_text(custom)

    p = _token(tmp_path, prof)
    assert p.returncode == 0, p.stderr

    body = (tmp_path / "t.md").read_text()
    assert "## C. 엔드포인트별 비용" in body
    # per_ep가 실제로 채워졌다는 증거 — 생략 사유 없이 표 행이 렌더됨
    assert "EP 귀속 표본 0건" not in body
    assert "GET /items" in body and "$" in body


def _kiro_cli(tmp_path, db, led, extra=()):
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = subprocess.run(
        [PY, "-m", "tokenstats.cli_kiro", "--db", str(db), "--ledger", str(led),
         "--out", str(out), "--json", str(js), *extra],
        cwd=tmp_path, capture_output=True, text=True)
    return p, out, js


def test_gen_req006_kiro_renders_without_schema(tmp_path):
    """generalization REQ-006: 스키마 미선언(--profile 없이) + 마커 있는 kiro 픽스처
    → 단계 표가 마커 실측 등장순(plan → build → verify, tests/fixtures/kiro/build.py
    의 _STAGE_PLAN 순서)으로 렌더된다."""
    conv = build.plan_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])

    p, out, _ = _kiro_cli(tmp_path, db, led)
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    idx = {s: md.index(f"| {s} |") for s in ("plan", "build", "verify")}
    assert idx["plan"] < idx["build"] < idx["verify"], md


_DEMO_SCHEMA_BLOCK = (
    '[[stage_schema.stages]]\nid = "plan"\nrole = "계획"\n\n'
    '[[stage_schema.stages]]\nid = "build"\nrole = "구현"\n\n'
    '[[stage_schema.stages]]\nid = "verify"\nrole = "검증"\n'
)
_DEMO_SCHEMA_BLOCK_REORDERED = (
    '[[stage_schema.stages]]\nid = "verify"\nrole = "검증"\n\n'
    '[[stage_schema.stages]]\nid = "build"\nrole = "구현"\n\n'
    '[[stage_schema.stages]]\nid = "plan"\nrole = "계획"\n'
)


def test_gen_req012_kiro_domain_sections(tmp_path):
    """generalization REQ-012: kiro-stats --profile이 [markers]/[stage_schema]를
    적용한다.

    (a) demo.toml의 stage_schema 선언 순서를 자연 등장순(plan,build,verify)과
    다르게(verify,build,plan) 뒤집어서 넘긴다 — 표 정렬이 등장순이 아니라 실제로
    "선언 순서"를 따른다는 것을 증명한다(등장순 그대로였다면 이 단언은 실패한다).
    (b) [paths]만 있는 프로파일은 도메인 섹션이 없어 기존 동작 그대로다(회귀 없음
    — usability REQ-015가 검증하던 계약과 동일).
    """
    conv = build.plan_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])

    demo_toml = (REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
    assert _DEMO_SCHEMA_BLOCK in demo_toml, "demo.toml 형식이 바뀌었다 — 아래 치환 갱신 필요"
    reordered = demo_toml.replace(_DEMO_SCHEMA_BLOCK, _DEMO_SCHEMA_BLOCK_REORDERED, 1)
    prof = tmp_path / "reordered.toml"
    prof.write_text(reordered)

    p, out, _ = _kiro_cli(tmp_path, db, led, extra=["--profile", str(prof)])
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    idx = {s: md.index(f"| {s} |") for s in ("plan", "build", "verify")}
    assert idx["verify"] < idx["build"] < idx["plan"], md

    # (b) [paths]만 있는 프로파일 — 회귀 없음.
    paths_prof = tmp_path / "paths.toml"
    paths_prof.write_text(f'[paths]\ndb = "{db}"\nledger = "{led}"\nout = "out/pp.md"\n')
    p2 = subprocess.run([PY, "-m", "tokenstats.cli_kiro", "--profile", str(paths_prof)],
                        cwd=tmp_path, capture_output=True, text=True)
    assert p2.returncode == 0, p2.stderr
    assert (tmp_path / "out" / "pp.md").exists()


def test_gen_req013_custom_marker_kiro(tmp_path):
    """generalization REQ-013: 커스텀 마커(MYEXP_STAGE)로 만든 kiro 픽스처를
    [markers] 프로파일로 분석하면 커스텀 마커의 단계들이 렌더된다.

    먼저 음성통제로 --profile 없이(기본 마커 STAGE_BEGIN) 실행하면 MYEXP_STAGE
    리터럴이 매칭되지 않아 마커<3 → 단계 표가 생략됨을 확인한다 — 그래야 이어지는
    긍정 케이스가 "어차피 기본 마커로도 매칭됐다"는 위양성이 아님을 증명한다.
    """
    conv = build.bedrock_conv(marker_name="MYEXP_STAGE")
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/custom/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])

    p0, out0, _ = _kiro_cli(tmp_path, db, led)
    assert p0.returncode == 0, p0.stderr
    assert "단계 표 생략" in out0.read_text()

    custom_pattern = domain.DEFAULT_MARKER_PATTERN.replace("STAGE_BEGIN", "MYEXP_STAGE", 1)
    prof = tmp_path / "custom_marker.toml"
    prof.write_text(
        f'name = "t"\n[markers]\nname = "MYEXP_STAGE"\nregex = \'{custom_pattern}\'\n')

    p, out, _ = _kiro_cli(tmp_path, db, led, extra=["--profile", str(prof)])
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    for stage in ("plan", "build", "verify"):
        assert f"| {stage} |" in md


def test_gen_req026_schema_mismatch_disclosed(tmp_path):
    """generalization REQ-026(역전파, Task 6 리뷰 재심): [stage_schema]가
    선언됐는데 데이터의 마커(plan/build/verify)가 그 스키마(design/code)와 전혀
    안 맞으면, 필터 후 걸러진 대화가 "마커 3개 이상인 파이프라인 대화가
    없습니다"라는 거짓 사유로 조용히 드롭되면 안 된다 — 마커 자체는 존재하고
    스키마와 안 맞을 뿐이라는 사실을 limits에 schema_stage_mismatch로 공시하고,
    리포트 생략 사유 문구도 그 사실에 맞아야 한다.
    """
    conv = build.plan_conv()      # 마커: plan/build/verify (STAGE_BEGIN)
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(conversation_id=conv["conversation_id"])])

    demo_toml = (REPO / "tokenstats" / "profiles" / "demo.toml").read_text()
    assert _DEMO_SCHEMA_BLOCK in demo_toml, "demo.toml 형식이 바뀌었다 — 아래 치환 갱신 필요"
    assert 'analysis_stages = ["plan"]' in demo_toml, "demo.toml 형식이 바뀌었다 — 아래 치환 갱신 필요"
    mismatched_block = (
        '[[stage_schema.stages]]\nid = "design"\nrole = "설계"\n\n'
        '[[stage_schema.stages]]\nid = "code"\nrole = "코딩"\n'
    )
    mismatched = demo_toml.replace('analysis_stages = ["plan"]', 'analysis_stages = ["design"]', 1)
    mismatched = mismatched.replace(_DEMO_SCHEMA_BLOCK, mismatched_block, 1)
    prof = tmp_path / "mismatched.toml"
    prof.write_text(mismatched)

    p, out, js = _kiro_cli(tmp_path, db, led, extra=["--profile", str(prof)])
    assert p.returncode == 0, p.stderr

    stats = json.loads(js.read_text())
    codes = [x["code"] for x in stats["limits"]]
    assert "schema_stage_mismatch" in codes, stats["limits"]

    md = out.read_text()
    assert "마커 3개 이상인 파이프라인 대화가 없습니다" not in md, md
    assert "단계 표 생략" in md, md


def test_gen_req022_docs_synced():
    """generalization REQ-022: 부속 문서·스킬이 현행화됐다 — 요구사항 REQ-022의
    문서별 substring 단언을 그대로 구현한다(문서명 병기, plan에 substring 목록 고정).
    """
    readme = (REPO / "README.md").read_text()
    assert "examples/demo" in readme
    assert "--profile demo" in readme

    guide = (REPO / "docs" / "guide.md").read_text()
    assert "examples/demo" in guide                    # demo 흐름
    assert "kiro-run → kiro-stats" in guide             # kiro 마커 전달 흐름
    assert "[markers]" in guide

    profile_schema = (REPO / "docs" / "profile-schema.md").read_text()
    assert "빈 기본값" in profile_schema                # [stage_schema]/[marker_sets] 빈 기본
    assert "ep_ref" in profile_schema
    assert "marker_sets" in profile_schema
    assert "범위 밖" in profile_schema                  # kiro [pricing] 범위 밖

    stats_json_contract = (REPO / "docs" / "stats-json-contract.md").read_text()
    assert "skipped_reason" in stats_json_contract      # 스키마 의존 뷰 생략 사유 필드
    assert "schema_mismatch" in stats_json_contract

    for skill in (".claude/skills/token-stats/SKILL.md", ".claude/skills/kiro-stats/SKILL.md"):
        text = (REPO / skill).read_text()
        assert "examples/demo" in text, skill
        assert "STAGE_BEGIN" in text, skill             # 중립 마커
        assert "LEGACY" not in text, skill

    claude_md = (REPO / "CLAUDE.md").read_text()
    assert "회귀 앵커" in claude_md                     # 새 골든 역할 문구
    assert "재생성 금지" not in claude_md               # 구 문구 부재

