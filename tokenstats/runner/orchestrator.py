"""암×endpoint_set×rep 매트릭스를 실행 모드에 따라 구동하고 원장 번들을 조립한다."""
import os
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
        built = build_prompt(arm, endpoints, run_id, exp.sut_hint)
        run = run_once(built, arm, cwd, run_id, endpoints, invoker=invoker,
                       timeout_s=exp.timeout_s, clock_ms=clock_ms, model=exp.model)
        link = linker.link_conversation(db_path, cwd, run_id)
        output_chars = output_chars_from_conversation(db_path, link.conversation_id)  # I2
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
    finally:
        if iso is not None:
            sut.teardown_sut(iso, sut_dir)      # 모든 종료 경로 teardown(sut_dir로, 리뷰 I5)
    return out


def _merge(bundle, part):
    for k in ("rows", "warnings", "failures"):
        bundle[k].extend(part[k])
