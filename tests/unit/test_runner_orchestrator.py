import json
import re
import sqlite3
import threading
import time

from tokenstats.runner.experiment import Experiment, Arm
from tokenstats.runner.kiro_runner import InvokerResult
from tokenstats.runner.orchestrator import run_experiment

CRED = " ▸ Credits: 0.05 • Time: 1s"


def _seq_invoker(record):
    lock = threading.Lock(); active = {"n": 0, "max": 0}
    def inv(cmd, cwd, timeout_s):
        with lock:
            active["n"] += 1; active["max"] = max(active["max"], active["n"])
        # run_id는 프롬프트(cmd[2])에 LEGACY_RUN_ID로 들어있음 → 가짜 SQLite write
        record(cmd[2], cwd)
        time.sleep(0.02)
        with lock:
            active["n"] -= 1
        return InvokerResult("LEGACY work done", CRED, 0, False)
    inv.active = active
    return inv


class _FakeLinker:
    @staticmethod
    def link_conversation(db, key, run_id):
        from tokenstats.runner.linker import LinkResult
        return LinkResult(f"cid-{run_id}", False, None)


class _FakeSut:
    class SutError(Exception): pass
    @staticmethod
    def prune_orphans(sut_dir, work): pass
    @staticmethod
    def reset_sut(sut): pass
    @staticmethod
    def isolate_sut(sut, run_id, work): return f"{work}/iso-{run_id}"
    @staticmethod
    def teardown_sut(iso, sut_dir=None): pass


def _make_exp(execution, max_parallel=2):
    return Experiment("exp", [Arm("flat", "flat"), Arm("sub", "subagent_per_endpoint")],
                      execution=execution, max_parallel=max_parallel)


def _one_arm_exp(execution, max_parallel=2):
    return Experiment("exp", [Arm("flat", "flat")], execution=execution,
                      max_parallel=max_parallel)


def _empty_db(tmp_path, name="db.sqlite3"):
    # NOTE(구현자, 리뷰 I7 대응 — 브리프 원문 db_path="db" 버그 수정):
    # _one_cell은 (fake linker를 쓰더라도) 항상 실제 output_chars_from_conversation을
    # 호출해 db_path에서 conversations_v2 테이블을 조회한다. 브리프 Step 1 예시처럼
    # db_path에 테이블 없는 문자열("db")을 그대로 넘기면 sqlite3.OperationalError
    # (no such table)가 터널링 없이 전파돼 테스트가 죽는다(assert 실패가 아니라 크래시).
    # 동시성만 검증하려는 의도를 그대로 살리기 위해, "유효하지만 빈" conversations_v2
    # 테이블을 가진 실제 sqlite 파일을 만들어 db_path로 넘긴다 — 조회는 성공하고
    # (행 없음 → conversation_id 못 찾음 → output_chars=None) 크래시하지 않는다.
    p = tmp_path / name
    con = sqlite3.connect(str(p))
    con.execute("CREATE TABLE conversations_v2 (key, conversation_id, value, "
                "created_at, updated_at)")
    con.commit(); con.close()
    return str(p)


def _db_with_conversation(tmp_path, key, conversation_id, write_content, name="db.sqlite3"):
    """output_chars가 실제로 계산되는지 검증하기 위해, fs_write 산출물 하나를 담은
    Kiro 대화를 conversations_v2에 미리 심어둔다(가짜 invoker가 아니라 fixture DB로)."""
    p = tmp_path / name
    con = sqlite3.connect(str(p))
    con.execute("CREATE TABLE conversations_v2 (key, conversation_id, value, "
                "created_at, updated_at)")
    hist = [{"user": {"content": {"Prompt": {"prompt": "go"}}},
             "assistant": {"ToolUse": {"message_id": "m", "content": "c", "tool_uses": [
                 {"name": "fs_write", "orig_name": "fs_write",
                  "args": {"path": "a.sql", "file_text": write_content}, "orig_args": {}}]}},
             "request_metadata": {}}]
    con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                (key, conversation_id, json.dumps({"history": hist}), 1, 1))
    con.commit(); con.close()
    return str(p)


def test_run_experiment_sequential_one_at_a_time(tmp_path):
    inv = _seq_invoker(lambda p, c: None)
    run_experiment(_make_exp("sequential"), ["GET /e0"], _empty_db(tmp_path),
                   str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv, reps=2,
                   linker=_FakeLinker, sut=_FakeSut)
    assert inv.active["max"] == 1           # 순차: 동시 실행 수 항상 1


def test_run_experiment_parallel_caps_at_max(tmp_path):
    inv = _seq_invoker(lambda p, c: None)
    run_experiment(_make_exp("parallel", max_parallel=2), ["GET /e0"], _empty_db(tmp_path),
                   str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv, reps=2,
                   linker=_FakeLinker, sut=_FakeSut)
    assert 1 < inv.active["max"] <= 2       # 병렬: 여러 동시, 상한 2 준수


# ── NOTE(구현자, 리뷰 I7) 추가 매트릭스 명명 테스트 ──────────────────────────

def test_run_experiment_records_failed_run(tmp_path):
    # 비0 종료 invoker → failures[]에 기록되면서도 원장 행(rows)은 계속 생성돼야 한다
    # (정직성 게이트: 실패해도 조용히 버리지 않는다). fake invoker가 실제 fixture DB에
    # 쓰인 대화를 링크하도록 해 output_chars도 함께 검증한다.
    run_id = "flat-0-r0"
    db = _db_with_conversation(tmp_path, str((tmp_path / "sut").resolve()),
                               f"cid-{run_id}", "SELECT 1")
    def inv(cmd, cwd, timeout_s):
        return InvokerResult("work done", CRED, 1, False)   # 비0 종료
    bundle = run_experiment(_one_arm_exp("sequential"), ["GET /e0"], db,
                            str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv,
                            reps=1, linker=_FakeLinker, sut=_FakeSut)
    assert len(bundle["rows"]) == 1                          # 실패해도 원장 행은 남는다
    assert bundle["rows"][0]["output_chars"] == len("SELECT 1".encode("utf-8"))
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["run_id"] == run_id
    assert bundle["failures"][0]["reason"] == "exit:1"


def test_timeout_run_recorded(tmp_path):
    # timed_out invoker → failures[]에 "timeout" 사유로 기록, 원장 행도 유지
    def inv(cmd, cwd, timeout_s):
        return InvokerResult("", CRED, 124, True)
    bundle = run_experiment(_one_arm_exp("sequential"), ["GET /e0"], _empty_db(tmp_path),
                            str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv,
                            reps=1, linker=_FakeLinker, sut=_FakeSut)
    assert len(bundle["rows"]) == 1
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["reason"] == "timeout"


def test_sut_prep_failure_recorded(tmp_path):
    # sut.isolate_sut가 SutError를 던지면 그 셀은 시도조차 안 되고(invoker 호출 없음)
    # failures[]에만 기록된다 — 원장 행도 생성되지 않는다(런 자체가 없었으므로).
    calls = []
    class _FakeSutIsolateFails:
        class SutError(Exception): pass
        @staticmethod
        def prune_orphans(sut_dir, work): pass
        @staticmethod
        def reset_sut(sut): pass
        @staticmethod
        def isolate_sut(sut, run_id, work):
            raise _FakeSutIsolateFails.SutError(f"boom:{run_id}")
        @staticmethod
        def teardown_sut(iso, sut_dir=None): pass

    def inv(cmd, cwd, timeout_s):
        calls.append(cwd)
        return InvokerResult("ok", CRED, 0, False)

    bundle = run_experiment(_one_arm_exp("parallel", max_parallel=2), ["GET /e0"],
                            _empty_db(tmp_path), str(tmp_path / "sut"),
                            str(tmp_path / "work"), invoker=inv, reps=1,
                            linker=_FakeLinker, sut=_FakeSutIsolateFails)
    assert calls == []                       # run_once까지 도달하지 않음
    assert bundle["rows"] == []              # 시도 안 된 셀은 원장 행도 없음
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["run_id"] == "flat-0-r0"
    assert "sut_prep" in bundle["failures"][0]["reason"]


def test_parallel_runs_distinct_cwd(tmp_path):
    # 병렬 실행에서 각 런은 서로 다른 cwd(격리 사본)를 받아야 한다
    # (_FakeSut.isolate_sut가 run_id별 경로를 반환하는지 record로 확인).
    lock = threading.Lock()
    seen_cwds = []
    def inv(cmd, cwd, timeout_s):
        with lock:
            seen_cwds.append(cwd)
        return InvokerResult("ok", CRED, 0, False)
    run_experiment(_make_exp("parallel", max_parallel=2), ["GET /e0"], _empty_db(tmp_path),
                   str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv, reps=2,
                   linker=_FakeLinker, sut=_FakeSut)
    assert len(seen_cwds) == 4                       # 2 arms x 2 reps
    assert len(set(seen_cwds)) == len(seen_cwds)     # 모두 서로 다른 cwd


# ── NOTE(구현자, 리뷰 Critical) 셀 단위 장애 격리 + SQLite 락 재시도 테스트 ──────

def test_run_experiment_isolates_cell_exception_sequential(tmp_path):
    # 두 번째 셀(rep=1)의 invoker가 RuntimeError를 던져도, run_experiment는
    # 예외를 전파하지 않고 계속 진행해야 한다: 실패 셀은 failures[]에 기록되고
    # 첫 번째 셀의 rows는 bundle에 그대로 남아 있어야 한다(리뷰 Critical, REQ-018).
    run_id_fail = "flat-1-r1"
    db = _db_with_conversation(tmp_path, str((tmp_path / "sut").resolve()),
                               "cid-flat-0-r0", "SELECT 1")

    def inv(cmd, cwd, timeout_s):
        if run_id_fail in cmd[2]:
            raise RuntimeError("invoker exploded")
        return InvokerResult("ok", CRED, 0, False)

    bundle = run_experiment(_one_arm_exp("sequential"), ["GET /e0"], db,
                            str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv,
                            reps=2, linker=_FakeLinker, sut=_FakeSut)

    assert len(bundle["rows"]) == 1                     # 첫 셀 rows는 살아남는다
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["run_id"] == run_id_fail
    assert "cell_error:RuntimeError" in bundle["failures"][0]["reason"]


def test_run_experiment_isolates_cell_exception_parallel(tmp_path):
    # 병렬 모드에서도 한 셀의 예외가 다른 완료된 셀들의 결과를 지우면 안 된다.
    run_id_fail = "flat-1-r1"
    db = _db_with_conversation(tmp_path, str((tmp_path / "sut").resolve()),
                               "cid-flat-0-r0", "SELECT 1")

    def inv(cmd, cwd, timeout_s):
        if run_id_fail in cmd[2]:
            raise RuntimeError("invoker exploded")
        time.sleep(0.02)
        return InvokerResult("ok", CRED, 0, False)

    bundle = run_experiment(_one_arm_exp("parallel", max_parallel=2), ["GET /e0"], db,
                            str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv,
                            reps=2, linker=_FakeLinker, sut=_FakeSut)

    assert len(bundle["rows"]) == 1                     # 완료된 셀 rows는 살아남는다
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["run_id"] == run_id_fail
    assert "cell_error:RuntimeError" in bundle["failures"][0]["reason"]


def test_run_experiment_retries_on_sqlite_locked(tmp_path):
    # linker.link_conversation이 sqlite3.OperationalError("database is locked")를
    # N-1회 던진 뒤 성공하면, 재시도 끝에 셀은 성공해야 한다(design §206) —
    # 원장 행이 생성되고 failures[]에는 기록되지 않는다.
    run_id = "flat-0-r0"
    db = _db_with_conversation(tmp_path, str((tmp_path / "sut").resolve()),
                               f"cid-{run_id}", "SELECT 1")

    class _FlakyLockedLinker:
        calls = {"n": 0}
        @staticmethod
        def link_conversation(db, key, run_id):
            from tokenstats.runner.linker import LinkResult
            _FlakyLockedLinker.calls["n"] += 1
            if _FlakyLockedLinker.calls["n"] < 3:          # 첫 2회는 락 경합
                raise sqlite3.OperationalError("database is locked")
            return LinkResult(f"cid-{run_id}", False, None)

    def inv(cmd, cwd, timeout_s):
        return InvokerResult("ok", CRED, 0, False)

    bundle = run_experiment(_one_arm_exp("sequential"), ["GET /e0"], db,
                            str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv,
                            reps=1, linker=_FlakyLockedLinker, sut=_FakeSut)

    assert _FlakyLockedLinker.calls["n"] == 3
    assert len(bundle["rows"]) == 1
    assert bundle["failures"] == []


def test_run_experiment_records_failure_when_lock_persists(tmp_path):
    # linker.link_conversation이 항상 "database is locked"를 던지면, 재시도를
    # 소진한 뒤 예외를 전파하지 않고 failures[]에 기록해야 한다(bundle 유지).
    run_id = "flat-0-r0"
    db = _db_with_conversation(tmp_path, str((tmp_path / "sut").resolve()),
                               f"cid-{run_id}", "SELECT 1")

    class _AlwaysLockedLinker:
        calls = {"n": 0}
        @staticmethod
        def link_conversation(db, key, run_id):
            _AlwaysLockedLinker.calls["n"] += 1
            raise sqlite3.OperationalError("database is locked")

    def inv(cmd, cwd, timeout_s):
        return InvokerResult("ok", CRED, 0, False)

    bundle = run_experiment(_one_arm_exp("sequential"), ["GET /e0"], db,
                            str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv,
                            reps=1, linker=_AlwaysLockedLinker, sut=_FakeSut)

    assert _AlwaysLockedLinker.calls["n"] == 3        # 기본 retries=3 모두 소진
    assert bundle["rows"] == []
    assert len(bundle["failures"]) == 1
    assert bundle["failures"][0]["run_id"] == run_id
    assert "cell_error:OperationalError" in bundle["failures"][0]["reason"]
    assert "locked" in bundle["failures"][0]["reason"]


def test_isolated_copy_torn_down_on_failure(tmp_path):
    # 병렬 셀의 invoker가 예외를 던져 실패해도(REQ-018), 그 셀의 격리 사본은 finally에서
    # teardown돼야 한다(REQ-027 실패 경로) — 실제 sut 모듈(디렉터리 복사 격리)로 검증.
    from pathlib import Path
    from tokenstats.runner import sut as real_sut

    sut_dir = tmp_path / "sut"; sut_dir.mkdir()
    (sut_dir / "seed.txt").write_text("x")   # 비-git SUT → 디렉터리 복사 격리
    work = tmp_path / "work"; work.mkdir()

    captured = {}
    def inv(cmd, cwd, timeout_s):
        captured["cwd"] = cwd
        raise RuntimeError("invoker exploded")

    bundle = run_experiment(_one_arm_exp("parallel", max_parallel=1), ["GET /e0"],
                            _empty_db(tmp_path), str(sut_dir), str(work), invoker=inv,
                            reps=1, linker=_FakeLinker, sut=real_sut)

    assert len(bundle["failures"]) == 1
    assert "cell_error:RuntimeError" in bundle["failures"][0]["reason"]
    assert not Path(captured["cwd"]).exists()    # 실패해도 격리 사본은 teardown됨


def test_run_id_format_arm_n_rep(tmp_path):
    # reps>1에서 run_id는 f"{arm}-{n}-r{rep}" 형태이며 셀마다 유일해야 한다
    # (cell_index가 arm/rep 조합과 별개로 매겨지는지 확인, 리뷰 I4).
    lock = threading.Lock()
    seen_run_ids = []
    def inv(cmd, cwd, timeout_s):
        m = re.search(r"run_id=(\S+)", cmd[2])
        with lock:
            seen_run_ids.append(m.group(1))
        return InvokerResult("ok", CRED, 0, False)
    run_experiment(_make_exp("sequential"), ["GET /e0"], _empty_db(tmp_path),
                   str(tmp_path / "sut"), str(tmp_path / "work"), invoker=inv, reps=3,
                   linker=_FakeLinker, sut=_FakeSut)
    assert len(seen_run_ids) == 6                     # 2 arms x 3 reps
    assert len(set(seen_run_ids)) == 6                # 유일
    for rid in seen_run_ids:
        assert re.fullmatch(r"(flat|sub)-\d+-r\d+", rid), rid
