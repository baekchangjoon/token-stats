"""segmentation REQ-017~019/020~023 — tokenstats-segment CLI: 러너 공유 모듈·
플랫폼 매칭·라벨링 가드·boundaries.json 계약·비용 분리 표기.

kirocrew REQ-014~017(cli_segment 배선 — kiro ACP 디폴트·chat 폴백·
labeling_cost)도 이 파일에 함께 둔다(요구사항명세 매트릭스 배치 그대로)."""
import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

import tests.helpers.acp_stub as acp_stub_mod
from tokenstats.core import runner as runner_mod
from tokenstats.core.runner import RUNNERS, RunnerFailed, run_runner
from tokenstats.segment.labeler import verify

from tests.fixtures.kiro.build import build_sqlite, plan_conv
from tests.helpers.acp_stub import write_acp_stub

REPO = Path(__file__).resolve().parent.parent.parent
BIN = REPO / ".venv" / "bin" / "tokenstats-segment"

_SEQ = [{"kind": "a", "usage": {}, "model": "m",
         "blocks": [{"type": "text", "text": "alpha bravo"}]},
        {"kind": "r", "text": "charlie delta"},
        {"kind": "a", "usage": {}, "model": "m",
         "blocks": [{"type": "text", "text": "echo foxtrot"}]}]
_IDS = ["plan", "build"]


def _seg(stage, s, e, q):
    return {"stage": stage, "start_turn": s, "end_turn": e, "evidence_quote": q}


def test_seg_req018_guard_out_of_schema_stage():
    assert verify([_seg("nope", 1, 1, "alpha")], _SEQ, _IDS)


def test_seg_req018_guard_bad_turn_numbers():
    assert verify([_seg("plan", 3, 2, "echo")], _SEQ, _IDS)      # 역행
    assert verify([_seg("plan", 1, 9, "alpha")], _SEQ, _IDS)     # 부재 턴


def test_seg_req018_guard_overlap_with_monotonic_start():
    segs = [_seg("plan", 1, 2, "alpha"), _seg("build", 2, 3, "echo")]
    assert verify(segs, _SEQ, _IDS)                              # 겹침([1,2]∩[2,3])


def test_seg_req018_guard_fabricated_evidence():
    assert verify([_seg("plan", 1, 1, "not-in-transcript")], _SEQ, _IDS)


def test_seg_req018_all_guards_pass_on_valid():
    segs = [_seg("plan", 1, 2, "charlie"), _seg("build", 3, 3, "foxtrot")]
    assert verify(segs, _SEQ, _IDS) == []


def test_seg_req018_guard_empty_segments():
    """코드 리뷰 M-2: 빈 segments가 조용히 통과(exit 0 + 빈 boundaries.json)하면
    안 된다 — 라벨링이 구간을 하나도 못 만든 것도 보수적 실패 대상이다."""
    assert verify([], _SEQ, _IDS)


def test_seg_req018_guard_non_dict_segment_entry():
    """코드 리뷰 M-1: LLM이 {"segments": ["plan"]} 류를 내도 AttributeError로
    크래시하지 않고 위반으로 기록해야 한다(가드가 스스로 트레이스백을 내면 안 됨)."""
    assert verify(["plan", None, 42], _SEQ, _IDS)


def test_seg_req018_guard_bool_turn_number_rejected():
    """코드 리뷰 m-2: bool은 int의 서브클래스라 그대로 두면 true/false가 턴
    1/0으로 오인된다 — 명시적으로 거부해야 한다."""
    assert verify([_seg("plan", True, True, "alpha")], _SEQ, _IDS)


def test_seg_req018_guard_evidence_spans_turn_fragments():
    """코드 리뷰 m-4: 프롬프트는 한 턴의 텍스트/도구 조각을 개행으로 이어붙여
    보여준다(build_prompt) — evidence_quote가 그 이어붙인 원문 그대로의 부분
    문자열이면(조각 하나만의 부분 문자열이 아니어도) 통과해야 정직하다."""
    seq = [{"kind": "a", "usage": {}, "model": "m",
            "blocks": [{"type": "text", "text": "alpha"},
                       {"type": "tool_use", "name": "Bash",
                        "input": {"command": "echo hi"}}]}]
    assert verify([_seg("plan", 1, 1, "alpha\nBash")], seq, _IDS) == []


def test_seg_req020_kiro_runner_command_shape():
    cmd = RUNNERS["kiro"]("hello")
    assert cmd == ["kiro-cli", "chat", "hello", "--no-interactive"]


def test_seg_req020_narrate_shim_reexports():
    from tokenstats.narrate.runner import RUNNERS as legacy
    assert legacy is RUNNERS


def test_seg_req020_oserror_maps_to_runner_failed(monkeypatch):
    """리뷰 G-I3: ARG_MAX 초과(Errno 7) 등 OS 호출 실패도 RunnerFailed로 매핑돼야
    exit 3(러너 실패)로 이어진다 — 크래시로 새면 exit 1/트레이스백과 뒤섞인다."""
    monkeypatch.setattr(runner_mod.shutil, "which", lambda _cmd: "/usr/bin/claude")

    def _raise_oserror(*_args, **_kwargs):
        raise OSError(7, "Argument list too long")

    monkeypatch.setattr(runner_mod.subprocess, "run", _raise_oserror)

    with pytest.raises(RunnerFailed, match="Argument list too long"):
        run_runner("claude", "x" * 10)


# ══════════════════════════════════════════════════════════════════════════
# E2E — 스텁 러너로 CLI 전 구간 (Step 4). 스텁은 PATH에 가짜 claude/kiro-cli 셸
# 스크립트를 만들어 서브프로세스 환경 PATH를 덮어쓰는 방식(러너 코드는 실경로
# 그대로 탄다) — 실 claude/kiro-cli 호출 없음.
# ══════════════════════════════════════════════════════════════════════════

def _write_stub(bin_dir: Path, name: str, stdout_json: dict, marker: Path):
    """PATH 상의 가짜 `name` 실행파일 — 호출되면 marker를 만들고 고정 JSON을 stdout에
    낸다. 받은 프롬프트는 `<marker>.prompt`에 그대로 남긴다(REQ-022 E2E 검증용 —
    RUNNERS의 두 러너 모두 프롬프트가 $2에 온다: `claude -p <prompt>`,
    `kiro-cli chat <prompt> --no-interactive`)."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / name
    script.write_text(
        "#!/bin/sh\n"
        f"touch '{marker}'\n"
        f"printf '%s' \"$2\" > '{marker}.prompt'\n"
        "cat <<'EOF'\n"
        f"{json.dumps(stdout_json, ensure_ascii=False)}\n"
        "EOF\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _stub_env(bin_dir: Path) -> dict:
    """PATH를 스텁 디렉터리 + 시스템 최소 경로(`/usr/bin:/bin`)로 **완전히
    대체**한다(코드 리뷰 M-3) — 원래 PATH 뒤에 이어붙이면 이 머신에 실제로
    설치된 claude/kiro-cli가 여전히 발견돼, 러너 선택이 회귀했을 때 테스트가
    실패하는 대신 실 바이너리를 호출(과금 + 최대 300초 대기)할 수 있었다.
    사용자별 설치 경로(~/.local/bin 등)를 전부 제거하되, 스텁 스크립트 본문이
    쓰는 `touch`/`cat`은 `/usr/bin`·`/bin`에 있으므로 최소 경로만 남긴다."""
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin"
    return env


def _profile_with_schema(tmp_path) -> Path:
    p = tmp_path / "profile.toml"
    p.write_text(
        'name = "seg-test"\n\n'
        "[stage_schema]\n\n"
        '[[stage_schema.stages]]\n'
        'id = "plan"\n'
        'role = "계획"\n\n'
        '[[stage_schema.stages]]\n'
        'id = "build"\n'
        'role = "구현"\n')
    return p


def _profile_without_schema(tmp_path) -> Path:
    p = tmp_path / "profile_bare.toml"
    p.write_text('name = "no-schema"\n')
    return p


def _cc_run_dir(tmp_path, run_id: str) -> Path:
    """runs/<run_id>/transcript.jsonl 에 캐논 2턴(a×2) 생성. 반환값은 runs 부모."""
    runs = tmp_path / "runs"
    d = runs / run_id
    d.mkdir(parents=True)
    lines = [
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                    "message": {"id": "m1", "model": "claude-opus-4-8", "usage": {},
                                "content": [{"type": "text", "text": "plan 실행"}]}}),
        json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                    "message": {"id": "m2", "model": "claude-opus-4-8", "usage": {},
                                "content": [{"type": "text", "text": "build 실행"}]}}),
    ]
    (d / "transcript.jsonl").write_text("\n".join(lines) + "\n")
    return runs


def _kiro_db(tmp_path):
    """fixture SQLite 하나(plan_conv) + conversation_id."""
    conv = plan_conv()
    db = tmp_path / "kiro.sqlite3"
    build_sqlite(db, [("/proj", conv)])
    return db, conv["conversation_id"]


_VALID_STDOUT = {"segments": [
    {"stage": "plan", "start_turn": 1, "end_turn": 1, "evidence_quote": "plan 실행"},
    {"stage": "build", "start_turn": 2, "end_turn": 2, "evidence_quote": "build 실행"},
]}

# plan_conv() 캐논 턴 1은 "plan 실행"(a) — CC용 _VALID_STDOUT의 turn2 텍스트와
# 다르므로 Kiro 입력 테스트는 turn1 하나만 커버하는 별도 유효 스텁을 쓴다.
_KIRO_VALID_STDOUT = {"segments": [
    {"stage": "plan", "start_turn": 1, "end_turn": 1, "evidence_quote": "plan 실행"},
]}


def test_seg_req017_req019_cc_input_produces_boundaries(tmp_path):
    """CC run 디렉터리 + [stage_schema] 프로파일 + 유효 JSON 스텁 claude로 실행.
    단언: exit 0, boundaries.json에 target.platform=="cc"·target.id·target.n_turns·
    runner·profile·generated_at·segments 전부 존재."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_stub(bin_dir, "claude", _VALID_STDOUT, tmp_path / "claude.called")

    p = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    assert (tmp_path / "claude.called").exists()
    boundaries = json.loads(out.read_text())
    assert boundaries["target"] == {"platform": "cc", "id": "run1", "n_turns": 2}
    assert boundaries["runner"] == "claude"
    assert boundaries["profile"] == "seg-test"
    assert boundaries["generated_at"]
    assert boundaries["segments"] == _VALID_STDOUT["segments"]

    # REQ-022 E2E: 러너가 실제로 받은 프롬프트에 턴 전문·번호·선언 id가 그대로
    # 있다 — build_prompt() 유닛 테스트(tests/unit/test_segment_prompt.py)와
    # 별개로, CLI→run_runner→서브프로세스 배선을 통과한 프롬프트 자체를 검사한다.
    prompt = (tmp_path / "claude.called.prompt").read_text()
    assert "[턴 1]" in prompt and "[턴 2]" in prompt
    assert "plan 실행" in prompt and "build 실행" in prompt
    assert "plan" in prompt and "build" in prompt


def test_seg_req017_missing_stage_schema_exit2(tmp_path):
    """[stage_schema] 없는 프로파일 → exit 2 + '단계 어휘 미선언' stderr."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_without_schema(tmp_path)
    out = tmp_path / "boundaries.json"

    p = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True)

    assert p.returncode == 2
    assert "단계 어휘 미선언" in p.stderr
    assert not out.exists()


def test_seg_req017_bad_input_pair_exit2(tmp_path):
    """--runs만 / --runs+--db 양쪽 다 → 각각 exit 2 + 입력 쌍 사유."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_with_schema(tmp_path)
    db, _cid = _kiro_db(tmp_path)
    out = tmp_path / "boundaries.json"

    p_only_runs = subprocess.run(
        [str(BIN), "--runs", str(runs), "--profile", str(profile), "--out", str(out)],
        capture_output=True, text=True)
    assert p_only_runs.returncode == 2
    assert "--run-id" in p_only_runs.stderr

    p_both = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--db", str(db),
         "--profile", str(profile), "--out", str(out)],
        capture_output=True, text=True)
    assert p_both.returncode == 2
    assert "--runs" in p_both.stderr and "--db" in p_both.stderr
    assert not out.exists()


# REQ-018 수용기준의 위반 4종("스텁 러너 출력 4종") — CLI 전 구간(파싱→가드→
# exit 1→boundaries 미생성 배선)을 실제로 태운다(코드 리뷰 M-4: 이전엔 스키마
# 밖 stage 1종만 CLI 레벨이었고 나머지 3종은 verify()를 인프로세스로만 검사해
# 매트릭스의 E2E 커버리지 주장과 실제 테스트 레벨이 어긋났다).
@pytest.mark.parametrize("bad_segments", [
    pytest.param(
        [{"stage": "nope", "start_turn": 1, "end_turn": 1, "evidence_quote": "plan 실행"}],
        id="out_of_schema_stage"),
    pytest.param(
        [{"stage": "plan", "start_turn": 2, "end_turn": 1, "evidence_quote": "build 실행"}],
        id="reversed_turn_numbers"),
    pytest.param(
        [{"stage": "plan", "start_turn": 1, "end_turn": 2, "evidence_quote": "plan 실행"},
         {"stage": "build", "start_turn": 2, "end_turn": 2, "evidence_quote": "build 실행"}],
        id="overlap_with_monotonic_start"),
    pytest.param(
        [{"stage": "plan", "start_turn": 1, "end_turn": 1, "evidence_quote": "not-in-transcript"}],
        id="fabricated_evidence"),
])
def test_seg_req018_guard_violation_exit1_e2e(tmp_path, bad_segments):
    """스텁이 REQ-018 위반 4종 각각을 출력 → exit 1 + 가드 위반 stderr(boundaries.json 미생성)."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_stub(bin_dir, "claude", {"segments": bad_segments}, tmp_path / "claude.called")

    p = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 1
    assert "가드 위반" in p.stderr
    assert not out.exists()


def test_seg_req021_platform_default_runner(tmp_path):
    """kiro 입력 + PATH에 kiro-cli 스텁만 → kiro-cli 스텁이 호출됨(스텁이 호출
    마커 파일을 남기는 방식으로 확인); --runner claude 지정 시 claude 스텁 호출.

    kirocrew REQ-014 이후: 이 `_write_stub` 더미는 서브커맨드(acp/chat)를 분기
    하지 않고 항상 같은 응답을 내므로, ACP 프로토콜 왕복(initialize 응답 등)에
    실패해 `kiro ACP 불가` 폴백을 거쳐 결국 이 kiro-cli 스텁이 `chat` 서브커맨드로
    다시 호출된다 — "kiro 입력이면 kiro-cli 스텁이 선택된다"는 이 테스트의
    본래 취지(claude 스텁이 아니다)는 여전히 유지된다(ACP 성공 경로 자체는
    REQ-014의 acp_stub 기반 E2E test_kc_req014_*가 전담)."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)

    # 기본 러너: kiro 입력이면 PATH에 kiro-cli 스텁만 있어도 그 스텁이 선택된다
    # (ACP 실패→chat 폴백을 거치더라도 최종적으로 kiro-cli 스텁이 호출됨).
    out1 = tmp_path / "b1.json"
    bin_dir1 = tmp_path / "bin1"
    kiro_marker = tmp_path / "kiro-cli.called"
    _write_stub(bin_dir1, "kiro-cli", _KIRO_VALID_STDOUT, kiro_marker)
    p1 = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out1)],
        capture_output=True, text=True, env=_stub_env(bin_dir1))
    assert p1.returncode == 0, p1.stderr
    assert kiro_marker.exists()
    assert json.loads(out1.read_text())["runner"] == "kiro"

    # --runner claude 지정 시 claude 스텁이 선택된다 (두 스텁 다 PATH에 있어도).
    out2 = tmp_path / "b2.json"
    bin_dir2 = tmp_path / "bin2"
    claude_marker = tmp_path / "claude.called"
    kiro_marker2 = tmp_path / "kiro-cli2.called"
    _write_stub(bin_dir2, "claude", _KIRO_VALID_STDOUT, claude_marker)
    _write_stub(bin_dir2, "kiro-cli", _KIRO_VALID_STDOUT, kiro_marker2)
    p2 = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out2), "--runner", "claude"],
        capture_output=True, text=True, env=_stub_env(bin_dir2))
    assert p2.returncode == 0, p2.stderr
    assert claude_marker.exists()
    assert not kiro_marker2.exists()
    assert json.loads(out2.read_text())["runner"] == "claude"


def test_seg_req023_cost_separation_stderr(tmp_path):
    """stderr에 '측정 대상 비용과 무관하며 합산되지 않습니다' 문구 존재."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_stub(bin_dir, "claude", _VALID_STDOUT, tmp_path / "claude.called")

    p = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    assert "측정 대상 비용과 무관하며 합산되지 않습니다" in p.stderr


# ---------------------------------------------------------------- I-1: --db 오류 경로

def test_seg_i1_missing_db_exit2_no_file_created(tmp_path):
    """존재하지 않는 --db 경로 → exit 2 + 사유(sqlite3 트레이스백 아님), 그리고
    sqlite3.connect()가 부작용으로 0바이트 DB 파일을 만들지 않았음을 확인한다
    (수정 전: 존재 검사 없이 바로 연결 → OperationalError 트레이스백 + exit 1 +
    빈 --db 파일 생성)."""
    missing_db = tmp_path / "nope.sqlite3"
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"

    p = subprocess.run(
        [str(BIN), "--db", str(missing_db), "--conversation-id", "any-id",
         "--profile", str(profile), "--out", str(out)],
        capture_output=True, text=True)

    assert p.returncode == 2
    assert "--db" in p.stderr and str(missing_db) in p.stderr
    assert "Traceback" not in p.stderr
    assert not missing_db.exists(), "존재하지 않던 --db 경로에 파일이 생기면 안 된다"
    assert not out.exists()


def test_seg_i1_missing_conversation_id_exit2(tmp_path):
    """실존 --db + 존재하지 않는 --conversation-id → exit 2 + 사유(기존 동작
    확인 — --db 존재 검사 추가가 이 경로를 깨지 않았음을 못박는다)."""
    db, _cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"

    p = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", "no-such-conversation",
         "--profile", str(profile), "--out", str(out)],
        capture_output=True, text=True)

    assert p.returncode == 2
    assert "no-such-conversation" in p.stderr
    assert not out.exists()


# ══════════════════════════════════════════════════════════════════════════
# kirocrew REQ-014~017 — kiro 라벨링 ACP 디폴트 + chat 폴백 + labeling_cost
# (Task 5). Task 4의 tests/helpers/acp_stub.py를 재사용한다 — kiro 입력엔
# _kiro_db()/_KIRO_VALID_STDOUT(turn 1 "plan 실행")을 그대로 쓴다.
# ══════════════════════════════════════════════════════════════════════════

def _write_acp_stub_with_chat_json(bin_dir: Path, *, variant: str, chat_stdout: dict) -> Path:
    """`write_acp_stub`을 그대로 호출해 acp 서브커맨드는 Task 4 계약대로 두고,
    chat 서브커맨드가 찍는 고정 문구("stub chat 응답" — acp_stub.py는 Task 5를
    위해 수정하지 않는다는 계약)만 생성된 스크립트 아티팩트에서 유효 segments
    JSON으로 치환한다. REQ-015 "chat 폴백 성공" 경로가 CLI의 parse_output(JSON
    파싱)·verify() 가드까지 통과해 boundaries.json이 실제로 쓰여야
    labeling_cost를 검사할 수 있기 때문 — acp_stub.py 모듈 자체는 건드리지
    않는다."""
    script_path = write_acp_stub(bin_dir, variant=variant, chat_ok=True)
    content = script_path.read_text(encoding="utf-8")
    marker = 'print("stub chat 응답")'
    assert marker in content, "acp_stub.py의 chat 고정 문구가 바뀌면 이 패치가 깨진다"
    patched = content.replace(
        marker, f"print({json.dumps(chat_stdout, ensure_ascii=False)!r})")
    script_path.write_text(patched, encoding="utf-8")
    return script_path


def test_kc_req014_acp_default_for_kiro(tmp_path, monkeypatch):
    """kiro 입력 + ok 스텁: 러너 미지정과 --runner kiro 모두 ACP 경로 사용
    (스텁 acp 호출 마커) + boundaries에 labeling_cost.source=="acp_metering"."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)
    # ok 변형이 방출하는 응답 텍스트(ANSWER_TEXT)를 이 프로파일의 유효
    # segments JSON으로 몽키패치한다 — write_acp_stub의 _render_source가 이
    # 모듈 전역을 호출 시점에 참조하므로, 호출 전에 패치하면 생성된 스크립트에
    # 반영된다(REQ-014/017 공용, ANSWER_TEXT 원래 값은 JSON이 아니라 CLI의
    # parse_output을 통과할 수 없다).
    monkeypatch.setattr(acp_stub_mod, "ANSWER_TEXT",
                        json.dumps(_KIRO_VALID_STDOUT, ensure_ascii=False))

    for label, extra_args in [("default", []), ("explicit", ["--runner", "kiro"])]:
        out = tmp_path / f"boundaries_{label}.json"
        bin_dir = tmp_path / f"bin_{label}"
        acp_stub_mod.write_acp_stub(bin_dir, variant="ok")

        p = subprocess.run(
            [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
             "--out", str(out)] + extra_args,
            capture_output=True, text=True, env=_stub_env(bin_dir))

        assert p.returncode == 0, p.stderr
        # ACP 경로가 실제로 쓰였다는 마커 — REQ-017의 실측 비용 stderr 줄은
        # ACP 성공 시에만 찍힌다(chat 폴백은 이 줄을 내지 않는다).
        assert "라벨링 실측 비용:" in p.stderr
        boundaries = json.loads(out.read_text())
        # REQ-021: ACP 성공 시 5개 키(credits/turn_duration_ms/context_usage_pct/
        # source/acp_attempted) 전부 — 부분 키만 있는 상태로 조용히 통과하면 안 된다.
        assert set(boundaries["labeling_cost"]) == {
            "credits", "turn_duration_ms", "context_usage_pct", "source", "acp_attempted"}
        assert boundaries["labeling_cost"]["source"] == "acp_metering"
        assert boundaries["labeling_cost"]["acp_attempted"] is True


def test_kc_req015_chat_fallback(tmp_path):
    """acp_fails 스텁 → chat 폴백 성공 + stderr 폴백 공시 +
    labeling_cost.source=="unavailable"."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_acp_stub_with_chat_json(bin_dir, variant="acp_fails",
                                   chat_stdout=_KIRO_VALID_STDOUT)

    p = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    assert "kiro ACP 불가(" in p.stderr
    # REQ-021 개정 문구 — "라벨링 비용 실측 없음"(구 REQ-015 문구)을 대체한다.
    assert ("kiro-cli chat 폴백, 라벨링 비용 실측 불가(ACP 턴이 이미 과금됐을 수 있음)"
            in p.stderr)
    assert "라벨링 실측 비용:" not in p.stderr   # REQ-017: 폴백엔 실측 줄이 없다
    boundaries = json.loads(out.read_text())
    # REQ-021: 폴백 경로는 ACP 턴이 이미 과금됐을 수 있음을 acp_attempted=True로 보존한다.
    assert boundaries["labeling_cost"] == {"source": "unavailable", "acp_attempted": True}


def test_kc_req015_both_fail_exit3(tmp_path):
    """write_acp_stub(variant="acp_fails", chat_ok=False) → exit 3 (기존 외곽
    except가 폴백 재실패를 잡는다 — K-10)."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    write_acp_stub(bin_dir, variant="acp_fails", chat_ok=False)

    p = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 3
    assert "kiro ACP 불가(" in p.stderr   # 폴백 시도는 했다는 공시가 남는다
    assert not out.exists()


def test_kc_req016_labeling_cost_always_present(tmp_path):
    """claude 러너(CC 입력) → labeling_cost=={"source":"unavailable"}; 기존
    boundaries 키 불변(segmentation 소비 테스트 green 유지가 잠금)."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_stub(bin_dir, "claude", _VALID_STDOUT, tmp_path / "claude.called")

    p = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    boundaries = json.loads(out.read_text())
    # REQ-021: kiro 외 러너는 애초에 ACP를 시도하지 않으므로 acp_attempted=False.
    assert boundaries["labeling_cost"] == {"source": "unavailable", "acp_attempted": False}
    # 기존 키 불변 — labeling_cost 가산이 기존 소비 경로를 무파괴함을 못박는다.
    assert boundaries["target"] == {"platform": "cc", "id": "run1", "n_turns": 2}
    assert boundaries["runner"] == "claude"
    assert boundaries["profile"] == "seg-test"
    assert boundaries["generated_at"]
    assert boundaries["segments"] == _VALID_STDOUT["segments"]


def test_kc_req017_cost_notice_lines(tmp_path, monkeypatch):
    """ACP 성공: 기존 _COST_NOTICE 문구 + 별도 실측 줄. 폴백: 기존 문구만."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)

    # ACP 성공 경로 — 기존 문구 + 별도의 두 번째 실측 줄.
    monkeypatch.setattr(acp_stub_mod, "ANSWER_TEXT",
                        json.dumps(_KIRO_VALID_STDOUT, ensure_ascii=False))
    out_ok = tmp_path / "b_ok.json"
    bin_ok = tmp_path / "bin_ok"
    acp_stub_mod.write_acp_stub(bin_ok, variant="ok")
    p_ok = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out_ok)],
        capture_output=True, text=True, env=_stub_env(bin_ok))
    assert p_ok.returncode == 0, p_ok.stderr
    assert "측정 대상 비용과 무관하며 합산되지 않습니다" in p_ok.stderr   # 기존 REQ-023 문구
    assert "라벨링 실측 비용:" in p_ok.stderr and "credits — 측정 대상 비용과 무관" in p_ok.stderr

    # 폴백 경로 — 기존 문구만, 실측 줄 없음.
    out_fb = tmp_path / "b_fb.json"
    bin_fb = tmp_path / "bin_fb"
    _write_acp_stub_with_chat_json(bin_fb, variant="acp_fails",
                                   chat_stdout=_KIRO_VALID_STDOUT)
    p_fb = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out_fb)],
        capture_output=True, text=True, env=_stub_env(bin_fb))
    assert p_fb.returncode == 0, p_fb.stderr
    assert "측정 대상 비용과 무관하며 합산되지 않습니다" in p_fb.stderr
    assert "라벨링 실측 비용:" not in p_fb.stderr


# ══════════════════════════════════════════════════════════════════════════
# kirocrew REQ-021 (증분 1) — 이중 과금 회계: labeling_cost.acp_attempted.
# K-16~K-18은 위 test_kc_req014~016의 갱신 단언과 시나리오가 겹치지만,
# 요구사항명세 추적 매트릭스가 REQ-021 → test_kc_req021_* 대응을 명시하므로
# 전용 테스트로도 잠근다.
# ══════════════════════════════════════════════════════════════════════════

def test_kc_req021_fallback_marks_acp_attempted_true(tmp_path):
    """K-16: ACP 실패 → chat 폴백 성공 → labeling_cost ==
    {"source":"unavailable","acp_attempted":true} + 새 stderr 문구 — ACP 턴이
    이미 과금됐을 수 있음을 기계 판독 가능하게 보존한다."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_acp_stub_with_chat_json(bin_dir, variant="acp_fails",
                                   chat_stdout=_KIRO_VALID_STDOUT)

    p = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    assert "kiro ACP 불가(" in p.stderr
    assert ("kiro-cli chat 폴백, 라벨링 비용 실측 불가(ACP 턴이 이미 과금됐을 수 있음)"
            in p.stderr)
    boundaries = json.loads(out.read_text())
    assert boundaries["labeling_cost"] == {"source": "unavailable", "acp_attempted": True}


def test_kc_req021_non_kiro_runner_acp_attempted_false(tmp_path):
    """K-17: claude 러너(비-kiro)는 애초에 ACP를 시도하지 않으므로
    labeling_cost.acp_attempted == False."""
    runs = _cc_run_dir(tmp_path, "run1")
    profile = _profile_with_schema(tmp_path)
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    _write_stub(bin_dir, "claude", _VALID_STDOUT, tmp_path / "claude.called")

    p = subprocess.run(
        [str(BIN), "--runs", str(runs), "--run-id", "run1", "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    boundaries = json.loads(out.read_text())
    assert boundaries["labeling_cost"] == {"source": "unavailable", "acp_attempted": False}


def test_kc_req021_acp_success_attempted_true_existing_keys_unchanged(tmp_path, monkeypatch):
    """K-18: ACP 성공 → labeling_cost.acp_attempted == True + 기존 4키
    (credits/turn_duration_ms/context_usage_pct/source) 불변."""
    db, cid = _kiro_db(tmp_path)
    profile = _profile_with_schema(tmp_path)
    monkeypatch.setattr(acp_stub_mod, "ANSWER_TEXT",
                        json.dumps(_KIRO_VALID_STDOUT, ensure_ascii=False))
    out = tmp_path / "boundaries.json"
    bin_dir = tmp_path / "bin"
    acp_stub_mod.write_acp_stub(bin_dir, variant="ok")

    p = subprocess.run(
        [str(BIN), "--db", str(db), "--conversation-id", cid, "--profile", str(profile),
         "--out", str(out)],
        capture_output=True, text=True, env=_stub_env(bin_dir))

    assert p.returncode == 0, p.stderr
    boundaries = json.loads(out.read_text())
    assert set(boundaries["labeling_cost"]) == {
        "credits", "turn_duration_ms", "context_usage_pct", "source", "acp_attempted"}
    assert boundaries["labeling_cost"]["acp_attempted"] is True
    assert boundaries["labeling_cost"]["source"] == "acp_metering"
