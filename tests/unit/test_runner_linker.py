import sqlite3, json
from tokenstats.runner.linker import link_conversation

def _db(tmp_path, rows):
    p = tmp_path / "data.sqlite3"
    con = sqlite3.connect(str(p))
    con.execute("CREATE TABLE conversations_v2 (key TEXT, conversation_id TEXT, "
                "value TEXT, created_at INTEGER, updated_at INTEGER)")
    for key, cid, value, ts in rows:
        con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                    (key, cid, value, ts, ts))
    con.commit(); con.close(); return p

def test_link_by_run_id_content_not_timestamp(tmp_path):
    # 같은 cwd, run_id 다른 대화 2건 — 최신이 아니라 run_id 포함 대화를 골라야
    db = _db(tmp_path, [
        ("/sut", "c-old", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 1000),
        ("/sut", "c-new", json.dumps({"x": "LEGACY_RUN_ID flat-1-r0"}), 2000)])
    assert link_conversation(db, "/sut", "flat-0-r0").conversation_id == "c-old"

def test_link_scoped_by_project_key(tmp_path):
    db = _db(tmp_path, [
        ("/sutA", "a", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 1000),
        ("/sutB", "b", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 2000)])
    assert link_conversation(db, "/sutA", "flat-0-r0").conversation_id == "a"

def test_link_missing_none_warns(tmp_path):
    db = _db(tmp_path, [])
    r = link_conversation(db, "/sut", "flat-0-r0", retries=1, sleep=lambda s: None)
    assert r.conversation_id is None and r.warning

def test_link_ambiguous_warns(tmp_path):
    db = _db(tmp_path, [
        ("/sut", "a", json.dumps({"x": "LEGACY_RUN_ID flat-0-r0"}), 1000),
        ("/sut", "b", json.dumps({"y": "LEGACY_RUN_ID flat-0-r0"}), 2000)])
    r = link_conversation(db, "/sut", "flat-0-r0")
    assert r.ambiguous is True and r.warning

def test_link_run_id_underscore_is_literal_not_wildcard(tmp_path):
    # run_id의 '_'는 SQL LIKE에서 단일문자 와일드카드가 아니라 리터럴이어야 한다.
    # "subXagent-0-r0"(X는 임의의 문자)는 "sub_agent-0-r0"과 다른 문자열이므로
    # 매칭돼선 안 되고, 리터럴로 일치하는 대화 하나만 반환돼야 한다.
    db = _db(tmp_path, [
        ("/sut", "literal", json.dumps({"x": "LEGACY_RUN_ID sub_agent-0-r0"}), 1000),
        ("/sut", "wildcard-lookalike",
         json.dumps({"x": "LEGACY_RUN_ID subXagent-0-r0"}), 2000)])
    r = link_conversation(db, "/sut", "sub_agent-0-r0")
    assert r.conversation_id == "literal"
    assert r.ambiguous is False

def test_link_retries_until_present(tmp_path):
    db = _db(tmp_path, [])
    calls = {"n": 0}
    def _insert_on_2nd(_):
        calls["n"] += 1
        if calls["n"] == 1:
            con = sqlite3.connect(str(db))
            con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                        ("/sut", "late", json.dumps({"x": "LEGACY_RUN_ID r"}), 5, 5))
            con.commit(); con.close()
    r = link_conversation(db, "/sut", "r", retries=3, sleep=_insert_on_2nd)
    assert r.conversation_id == "late"
