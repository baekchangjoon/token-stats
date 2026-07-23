"""원장 run_id로 SQLite 대화를 내용 매칭 링크. 타임스탬프만 신뢰하지 않는다.

SQLite created_at/updated_at은 epoch ms. 이 모듈은 시간 비교를 하지 않고 run_id 문자열
포함으로 매칭하므로 단위 이슈에 영향받지 않는다(ledger_writer가 ms를 그대로 기록)."""
import sqlite3
import time
from collections import namedtuple

LinkResult = namedtuple("LinkResult", "conversation_id ambiguous warning")


def link_conversation(db_path, project_key, run_id, *, retries=5, backoff_s=0.5,
                      sleep=None) -> LinkResult:
    sleep = sleep or (lambda s: time.sleep(s))
    for attempt in range(retries):
        matches = _find(db_path, project_key, run_id)
        if len(matches) == 1:
            return LinkResult(matches[0], False, None)
        if len(matches) > 1:
            return LinkResult(matches[-1], True,
                              f"ambiguous: run_id '{run_id}' 포함 대화 {len(matches)}건")
        if attempt < retries - 1:
            sleep(backoff_s)
    return LinkResult(None, False,
                      f"link_missing: run_id '{run_id}' 대화 못 찾음(재시도 {retries})")


def _find(db_path, project_key, run_id):
    # kiro-cli는 cwd를 realpath로 정규화해 key로 저장한다(Task 1 프로브 실측:
    # /var/... → /private/var/...). project_key도 realpath로 맞춰야 매칭된다.
    #
    # run_id는 f"{arm.name}-{cell_index}-r{rep}" 형태이고 arm 이름은 snake_case라
    # '_'를 포함할 수 있다. SQL LIKE에서 '_'는 단일문자 와일드카드이므로
    # `LIKE '%run_id%'`로 매칭하면 '_' 자리에 임의의 한 글자가 와도 매칭되는
    # 오탐(false positive)이 생긴다. 이를 막기 위해 key로만 필터링해 전량 조회한
    # 뒤 Python `in` 리터럴 부분 문자열 검사로 필터링한다(와일드카드 해석 없음).
    import os
    key = os.path.realpath(project_key)
    con = sqlite3.connect(str(db_path))
    try:
        rows = con.execute(
            "SELECT conversation_id, value FROM conversations_v2 "
            "WHERE key=? ORDER BY updated_at ASC", (key,)).fetchall()
    finally:
        con.close()
    return [cid for cid, value in rows if run_id in (value or "")]
