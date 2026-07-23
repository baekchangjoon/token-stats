"""Task 11 E2E 전용 가짜 kiro-cli invoker + fixture SQLite 빌더.

기존 `tests/fixtures/kiro/build.py`(서브프로젝트 1 분석기 fixture)와는 목적이 다르다 —
이쪽은 **러너(오케스트레이터)를 실제로 구동**해 (a) 프롬프트의 LEGACY_RUN_ID를 회수,
(b) `▸ Credits` stderr 방출, (c) 그 run_id를 담은 대화를 fixture SQLite에 write 하는
크레딧 0 가짜 invoker다. 이 세 가지가 갖춰져야 orchestrator→ledger_writer가 만든
`kiro_run_ledger.jsonl`을 서브프로젝트 1 `kiro-stats`가 그대로 소비할 수 있다(E2E-1).

대화 형태(history[]의 user/assistant/request_metadata, tool_uses의 id/name/orig_name/
args/orig_args)는 `tokenstats/core/kiro.py`가 기대하는 스키마 그대로다 — execute_bash의
command 안 리터럴 마커(`LEGACY_STAGE_BEGIN <단계> <대상>`)를 `stage/parse.parse_sequence`가
Bash tool_use에서 직접 카운트하므로(리뷰: to_sequence→_map_tool_args→Bash), 별도로
ToolUseResults를 통한 echo 왕복을 흉내 낼 필요는 없다 — 마커≥3 게이트는 스테이지 수(기본 3)로
그대로 채워진다.
"""
import json
import re
import sqlite3

from tokenstats.runner.kiro_runner import InvokerResult


def make_fixture_db(path):
    """conversations_v2(+무해한 model_info_probe) 빈 테이블만 있는 fixture SQLite 생성."""
    con = sqlite3.connect(str(path))
    con.execute("CREATE TABLE conversations_v2 (key TEXT, conversation_id TEXT, "
                "value TEXT, created_at INTEGER, updated_at INTEGER)")
    con.execute("CREATE TABLE model_info_probe (x)")  # 무해
    con.commit()
    con.close()


def fake_invoker(db_path, *, credits="0.05", markers=3, with_write=True, rc=0):
    """프롬프트의 run_id를 회수해 fixture SQLite에 마커≥3 대화를 write하는 가짜 kiro-cli.

    credits: stderr에 실을 크레딧 값(문자열). None 또는 빈 문자열이면 크레딧 라인 자체를
      생략(부재 케이스, REQ-006). 숫자로 파싱 불가한 문자열("N/A" 등)을 주면 손상 케이스.
    markers: 방출할 LEGACY_STAGE_BEGIN 단계 수(기본 3 = 마커≥3 게이트를 정확히 채움).
    with_write: True면 각 단계에 fs_write 산출물 tool_use를 동반(REQ-008 output_chars 근거).
    rc: invoker의 반환 종료코드(REQ-018 실패 케이스 시뮬레이션용).
    """
    counter = {"n": 0}

    def inv(cmd, cwd, timeout_s):
        prompt = cmd[2]
        # NOTE(구현자 교정 — 브리프 원문 정규식 버그): 브리프의 r"LEGACY_RUN_ID (\S+)"는
        # 실제 build_prompt 산출물(`echo "LEGACY_RUN_ID <run_id>"` — run_id 뒤에 공백 없이
        # 바로 닫는 큰따옴표)에 대해 \S+가 그 닫는 따옴표까지 욕심껏 삼켜
        # run_id가 `flat-0-r0"`처럼 오염된다(대화 키/링크는 부분문자열 포함검사라 우연히
        # 동작하지만, echo/검증에는 오염된 값이 그대로 샌다). run_id 문자집합
        # ([A-Za-z0-9_-]+, prompt_builder의 `{arm}-{n}-r{rep}` 형식)으로 제한해 교정한다.
        run_id = re.search(r"LEGACY_RUN_ID\s+([A-Za-z0-9_-]+)", prompt).group(1)
        # 마커 echo + fs_write를 담은 캐논 대화(서브프로젝트 1 리더가 파싱)
        hist = []
        stages = [("prestep", "GLOBAL", None), ("step3", "GET /e0", "a.sql"),
                  ("step4", "GET /e0", "FooTest.java")][:markers]
        for stage, target, art in stages:
            tus = [{"id": "b", "name": "execute_bash", "orig_name": "execute_bash",
                    "args": {"command": f'echo "LEGACY_STAGE_BEGIN {stage} {target}"'},
                    "orig_args": {}}]
            if art and with_write:
                tus.append({"id": "w", "name": "fs_write", "orig_name": "fs_write",
                            "args": {"command": "create", "path": art, "file_text": "x" * 100},
                            "orig_args": {}})
            hist.append({"user": {"content": {"Prompt": {"prompt": "go"}}},
                "assistant": {"ToolUse": {"message_id": "m", "content": stage, "tool_uses": tus}},
                "request_metadata": {"input_tokens": None, "output_tokens": None,
                    "cache_read_input_tokens": None, "cache_write_input_tokens": None,
                    "model_id": "auto"}})
        value = json.dumps({"model_info": {"model_id": "auto", "rate_unit": "Credit"},
                            "history": hist, "run_marker": f"LEGACY_RUN_ID {run_id}"})
        counter["n"] += 1
        con = sqlite3.connect(str(db_path))
        con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                    (cwd, f"cid-{run_id}", value, 1000 + counter["n"], 1000 + counter["n"]))
        con.commit()
        con.close()
        stdout = f'LEGACY_RUN_ID {run_id}\n' + "".join(
            f'LEGACY_STAGE_BEGIN {s} {t}\n' for s, t, _ in stages)
        stderr = f" ▸ Credits: {credits} • Time: 1s" if credits else ""
        return InvokerResult(stdout, stderr, rc, False)
    return inv
