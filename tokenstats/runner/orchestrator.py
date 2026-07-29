"""암×endpoint_set×rep 매트릭스를 실행 모드에 따라 구동하고 원장 번들을 조립한다."""
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from tokenstats.runner.prompt_builder import build_prompt
from tokenstats.runner.kiro_runner import run_once, output_chars_from_conversation
from tokenstats.runner import linker as _linker
from tokenstats.runner import sut as _sut
from tokenstats.runner.ledger_writer import rows_for


def run_experiment(exp, endpoints, db_path, sut_dir, work_root, *, invoker,
                   clock_ms=None, reps=1, linker=_linker, sut=_sut) -> dict:
    # 셀 = (cell_index, arm, rep). cell_index로 run_id의 <n> 슬롯을 채운다(리뷰 I4).
    cells = [(i, arm, rep) for i, (arm, rep)
             in enumerate((arm, rep) for rep in range(reps) for arm in exp.arms)]
    bundle = {"rows": [], "warnings": [], "failures": []}
    if exp.execution == "parallel":
        sut.prune_orphans(sut_dir, work_root)      # sut_dir 전달(리뷰 I5)
        with ThreadPoolExecutor(max_workers=exp.max_parallel) as pool:
            futs = [pool.submit(_one_cell, exp, i, arm, rep, endpoints, db_path, sut_dir,
                                work_root, invoker, clock_ms, linker, sut, True)
                    for i, arm, rep in cells]
            for f in as_completed(futs):
                _merge(bundle, f.result())
    else:
        for i, arm, rep in cells:
            _merge(bundle, _one_cell(exp, i, arm, rep, endpoints, db_path, sut_dir,
                                     work_root, invoker, clock_ms, linker, sut, False))
    return bundle


def _one_cell(exp, cell_index, arm, rep, endpoints, db_path, sut_dir, work_root, invoker,
              clock_ms, linker, sut, parallel):
    run_id = f"{arm.name}-{cell_index}-r{rep}"     # arm-<n>-r<rep> (리뷰 I4)
    out = {"rows": [], "warnings": [], "failures": []}
    cwd, iso = sut_dir, None
    try:
        if parallel:
            iso = sut.isolate_sut(sut_dir, run_id, work_root); cwd = iso
        else:
            sut.reset_sut(sut_dir)
    except sut.SutError as e:
        out["failures"].append({"run_id": run_id, "reason": f"sut_prep:{e}"})
        return out
    # kiro-cli가 cwd를 realpath 정규화해 SQLite key로 저장하므로(Task 1 프로브),
    # cwd를 realpath로 맞춰 run_once·linker·fixture가 같은 key를 쓰게 한다.
    cwd = os.path.realpath(cwd)
    try:
        built = build_prompt(arm, endpoints, run_id, exp.sut_hint, exp.markers)
        run = run_once(built, arm, cwd, run_id, endpoints, invoker=invoker,
                       timeout_s=exp.timeout_s, clock_ms=clock_ms, model=exp.model)
        link, output_chars = _link_with_retry(linker, db_path, cwd, run_id)  # I2, design §206
        subagents = ([(f"{run_id}-sa{i}", ep) for i, ep in enumerate(endpoints)]
                     if arm.topology == "subagent_per_endpoint" else None)
        out["rows"].extend(rows_for(run, link, arm, output_chars=output_chars,
                                    subagents=subagents))
        out["warnings"].extend(run.warnings)
        if link.warning:
            out["warnings"].append(link.warning)
        if run.timed_out or run.returncode != 0:
            out["failures"].append({"run_id": run_id,
                "reason": "timeout" if run.timed_out else f"exit:{run.returncode}"})
    except Exception as e:
        # 셀 단위 장애 격리(리뷰 Critical, REQ-018): SutError 외의 어떤 예외(SQLite
        # 경합 재시도 소진, invoker 결함, kiro-cli 부재 등)도 이 셀만 실패로 기록하고
        # bundle(다른 셀들의 rows/warnings)은 절대 버리지 않는다 — run_experiment가
        # 나머지 셀을 계속 진행한다.
        out["failures"].append({"run_id": run_id,
                                "reason": f"cell_error:{type(e).__name__}:{e}"})
    finally:
        if iso is not None:
            sut.teardown_sut(iso, sut_dir)      # 모든 종료 경로 teardown(sut_dir로, 리뷰 I5)
    return out


def _link_with_retry(linker, db_path, cwd, run_id, *, retries=3, backoff_s=0.05, sleep=None):
    """link_conversation + output_chars_from_conversation을 한 단위로 묶어, SQLite
    쓰기 경합으로 발생하는 sqlite3.OperationalError("database is locked")만 최대
    retries회까지 짧은 backoff로 재시도한다(design §206). "locked"가 아닌 다른
    OperationalError나 다른 예외 타입은 재시도 없이 즉시 위로 전파해 _one_cell의
    일반 예외 처리(cell_error)로 넘긴다.

    linker.link_conversation 자체도 "대화를 못 찾음"(flush 지연)에 대해 이미
    자체 재시도를 하지만, 그건 별개 상황이다 — 이 재시도는 sqlite 쿼리 실행 자체가
    락 경합으로 예외를 던지는 경우만 대상으로 한다.
    """
    sleep = sleep or (lambda s: time.sleep(s))
    for attempt in range(retries):
        try:
            link = linker.link_conversation(db_path, cwd, run_id)
            output_chars = output_chars_from_conversation(db_path, link.conversation_id)
            return link, output_chars
        except sqlite3.OperationalError as e:
            if "locked" not in str(e).lower() or attempt == retries - 1:
                raise
            sleep(backoff_s)


def _merge(bundle, part):
    for k in ("rows", "warnings", "failures"):
        bundle[k].extend(part[k])
