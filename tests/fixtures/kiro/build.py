"""스키마 충실 Kiro fixture 빌더 — plan은 토큰 null(정직 게이트 교정), bedrock만 채움.

`proof/kiro_fixture.py`(스파이크)의 메시지 형태(history[], {Prompt|ToolUseResults},
{Response|ToolUse}, tool_uses, 마커 echo, fs_write 산출물)는 실제 로컬
data.sqlite3 + 오픈소스 aws/amazon-q-developer-cli(message.rs)로 소스검증됐다 —
그 구조를 그대로 승격한다.

**유일한 교정(세 벤더 리뷰 만장일치)**: 스파이크는 plan_credit 모드에도 가짜 토큰을
채웠다. 그러면 `kiro.usage_or_none`이 실제로 `None`(미측정)을 반환해야 하는 지점이
fixture 단계에서부터 은폐돼 REQ-003/006이 지키려는 결함(null→0 뭉갬)을 테스트가
못 잡는다. 여기서는 plan 모드 `request_metadata`의 토큰 필드를 전부 `None`으로 둔다
— bedrock fixture만 토큰을 채운다.

**결정성(generalization REQ-017)**: uuid는 시드 고정 PRNG(`_uuid()`)로 만든다 —
`uuid.uuid4()`의 os.urandom 의존을 없애 재현 가능한 픽스처로 만든다. 모듈 전역
RNG는 그대로 두면 "이 프로세스에서 지금까지 몇 번 호출됐는가"에 값이 좌우돼
테스트 실행 순서 의존을 만들 수 있으므로, 순서 의존이 문제되는 호출부는
`reset_rng()`로 매번 알려진 시점으로 되돌릴 수 있다(기본 호출 흐름은 그대로 —
같은 대화 안에서 서로 다른 turn/도구 id가 여전히 서로 달라야 하므로 매 `_uuid()`
호출마다 리셋하지는 않는다).
"""
import json
import random
import sqlite3
import uuid
from pathlib import Path

_SEED = 20260729
_rng = random.Random(_SEED)


def reset_rng():
    """`_uuid()`가 쓰는 PRNG를 초기 시드로 되돌린다.

    호출 순서에 무관하게 동일 UUID 시퀀스가 필요한 소비처(예: 향후 골든 재현)를 위한
    탈출구다 — 평소 호출 흐름(한 대화 안에서 여러 `_uuid()` 호출이 서로 달라야 함)은
    그대로 두고, 필요한 지점에서만 명시적으로 리셋한다.
    """
    global _rng
    _rng = random.Random(_SEED)


def _uuid() -> str:
    """`uuid.uuid4().hex`의 시드 고정 대체 — 결정적 재현을 위해 os.urandom 대신 쓴다."""
    return uuid.UUID(int=_rng.getrandbits(128)).hex

# ── 저수준 메시지 빌더 (proof/kiro_fixture.py 구조 승격, 형태 무변경) ──────

def _tool_use(tool_id, kiro_name, args):
    return {"id": tool_id, "name": kiro_name, "orig_name": kiro_name,
            "args": args, "orig_args": args}


def _assistant_tooluse(mid, text, tool_uses):
    return {"ToolUse": {"message_id": mid, "content": text, "tool_uses": tool_uses}}


def _assistant_response(mid, text):
    return {"Response": {"message_id": mid, "content": text}}


def _user_prompt(prompt):
    return {"content": {"Prompt": {"prompt": prompt}}, "additional_context": "",
            "images": None}


def _user_toolresults(results):
    """results: [(tool_use_id, stdout_text), ...]."""
    trs = [{"tool_use_id": tid, "content": [{"Text": text}], "status": "Success"}
           for tid, text in results]
    return {"content": {"ToolUseResults": {"tool_use_results": trs}},
            "additional_context": "", "images": None}


def _rm(mode, model_id, inp, out, cr, cw):
    """request_metadata. mode=='plan_credit'면 토큰 필드 전부 None(실측대로 미측정).
    그 외(bedrock 등)는 정수로 채운다."""
    base = {"request_id": _uuid(), "message_id": _uuid(),
            "model_id": model_id}
    if mode == "plan_credit":                  # 실측: 토큰 전부 null
        base.update({"uncached_input_tokens": None, "output_tokens": None,
                     "cache_read_input_tokens": None, "cache_write_input_tokens": None})
    else:                                        # bedrock 등: 채움
        base.update({"input_tokens": inp, "output_tokens": out,
                     "cache_read_input_tokens": cr, "cache_write_input_tokens": cw})
    return base


def _model_info(model_id, rate_unit):
    return {"model_name": model_id, "model_id": model_id,
            "context_window_tokens": 1000000 if rate_unit == "Credit" else 200000,
            "rate_multiplier": 1.0, "rate_unit": rate_unit}


# 4단계(≥3 마커) + 산출물. plan/bedrock 공통 프로파일 — 토큰 채움 여부만 _rm이 결정.
# 단계명은 도메인 중립 3단계 체계(계획/구현/검증)를 쓴다 — generalization
# REQ-006/012/013의 기본 마커(STAGE_BEGIN)·기본 스키마(plan/build/verify)와 정합.
_STAGE_PLAN = [
    ("plan",   "GLOBAL",      [], (2000, 300, 0, 15000)),
    ("build",  "GET /items",  [("sql/items.sql", 800)], (3000, 1200, 500, 40000)),
    ("build",  "POST /items", [("src/test/ItemsTest.java", 4200)], (3500, 5000, 800, 60000)),
    ("verify", "GLOBAL",      [], (1500, 400, 200, 30000)),
]


def _build_history(mode, model_id, *, with_subagent_call=False, marker_name="STAGE_BEGIN"):
    """한 파이프라인 run을 Kiro history[]로. ≥3 마커 + fs_write 산출물.

    with_subagent_call이면 첫 단계의 assistant 턴에 use_subagent tool_use를 하나
    끼워 넣는다(서브에이전트 '중첩' 케이스용) — 나머지 흐름은 바꾸지 않는다.

    marker_name은 방출할 마커 리터럴(기본 도메인 중립 기본값 STAGE_BEGIN) —
    generalization REQ-013(커스텀 마커 kiro 분석)이 다른 이름(예: MYEXP_STAGE)으로
    만든 픽스처를 검증할 때 넘긴다.
    """
    history = []
    pending_results = []   # 직전 assistant 도구들의 결과 → 다음 user 턴에 실린다
    first = True
    for i, (stage, target, writes, (inp, out, cr, cw)) in enumerate(_STAGE_PLAN):
        if first:
            user = _user_prompt("파이프라인을 실행하라.")
            first = False
        else:
            user = _user_toolresults(pending_results)
        pending_results = []

        mid = _uuid()
        tool_uses = []
        marker_cmd = f'echo "{marker_name} {stage} {target}"'
        bash_id = _uuid()
        tool_uses.append(_tool_use(bash_id, "execute_bash", {"command": marker_cmd}))
        # 마커는 실행 결과(stdout)로도 echo된다 → 다음 user 턴 결과에 실림
        pending_results.append((bash_id, f"{marker_name} {stage} {target}"))
        if with_subagent_call and i == 0:
            sub_id = _uuid()
            tool_uses.append(_tool_use(sub_id, "use_subagent",
                                       {"prompt": "이 단계를 위임 실행하라."}))
            pending_results.append((sub_id, "서브에이전트 완료: 위임 결과 요약"))
        for path, clen in writes:
            wid = _uuid()
            tool_uses.append(_tool_use(wid, "fs_write",
                                       {"command": "create", "path": path,
                                        "file_text": "x" * clen}))
            pending_results.append((wid, f"Created {path}"))
        assistant = _assistant_tooluse(mid, f"{stage} 실행", tool_uses)
        rm = _rm(mode, model_id, inp, out, cr, cw)
        history.append({"user": user, "assistant": assistant, "request_metadata": rm})

    # 마지막: 남은 도구 결과 + 종료 응답
    history.append({
        "user": _user_toolresults(pending_results),
        "assistant": _assistant_response(_uuid(), "파이프라인 완료."),
        "request_metadata": _rm(mode, model_id, 800, 200, 100, 20000),
    })
    return history


def _conv(mode, model_id, rate_unit, *, with_subagent_call=False, marker_name="STAGE_BEGIN"):
    return {
        "conversation_id": _uuid(),
        "history": _build_history(mode, model_id, with_subagent_call=with_subagent_call,
                                  marker_name=marker_name),
        "model_info": _model_info(model_id, rate_unit),
        "transcript": [], "tools": {"native___": []},
    }


# ── 공개 생성기 ──────────────────────────────────────────────────────────

def plan_conv(with_null_tokens=True, *, marker_name="STAGE_BEGIN", context_usage=None):
    """plan_credit 모드 대화 (model_info.rate_unit="Credit", model_id="auto").

    with_null_tokens=True(기본, REQ-003 실측대로)면 request_metadata의 토큰
    필드가 전부 None — kiro.usage_or_none이 None(미측정)을 반환해야 한다.
    False는 스파이크의 결함(가짜 토큰 채움)을 재현하는 음성 대조용으로만 쓴다 —
    정상 fixture로 하류 테스트에 쓰지 않는다.

    marker_name: generalization REQ-013(커스텀 마커) 픽스처용 — 기본은 도메인
    중립 기본 마커(STAGE_BEGIN).

    segmentation REQ-003/004/026: 각 history entry의 request_metadata에 근사
    토큰 근거 필드를 결정적으로 부여한다 — k번째 entry(0-기준)에
    context_usage_percentage = 1.1 + 0.1*k, response_size = 40 + 10*k.
    context_usage 리스트를 주면 history를 그 길이로 절단하고 그 값들을 순서대로
    쓴다(음수 Δ 픽스처 등).
    """
    mode = "plan_credit" if with_null_tokens else "plan_credit_debug_filled"
    conv = _conv(mode, "auto", "Credit", marker_name=marker_name)
    hist = conv["history"]
    if context_usage is not None:
        del hist[len(context_usage):]
    for k, h in enumerate(hist):
        cup = context_usage[k] if context_usage is not None else 1.1 + 0.1 * k
        h["request_metadata"]["context_usage_percentage"] = cup
        h["request_metadata"]["response_size"] = 40 + 10 * k
    return conv


def bedrock_conv(*, marker_name="STAGE_BEGIN"):
    """bedrock_token 모드 대화 (구체 Anthropic/Bedrock model_id, USD 단가). 토큰 채움.

    marker_name: generalization REQ-013(커스텀 마커) 픽스처용 — 기본은 도메인
    중립 기본 마커(STAGE_BEGIN).
    """
    return _conv("bedrock_token", "anthropic.claude-sonnet-4-20250514", "USD",
                 marker_name=marker_name)


def unknown_conv():
    """과금모드 판정 불가(REQ-016) 대화 — rate_unit도 model_id도 알려진 신호가 아니다."""
    return _conv("bedrock_token", "mystery", "Foo")


def sparse_marker_conv():
    """마커 2개(<3) 대화 — usability REQ-004(빈 stages → 단계 표 생략) 트리거용.

    _STAGE_PLAN 4단계 중 앞 2단계 history 항목만 남긴다 → 마커 2개.
    marker_view 는 마커<3 대화를 파이프라인 run 으로 세지 않으므로 stages 가 빈다.

    ⚠️  마커 필터링 필수: parse_sequence는 각 마커를 (a) 명령 텍스트 리터럴과
    (b) 다음 턴의 echo stdout에서 이중 카운트하므로, history[:2]만으로는
    n_markers가 3이 되어 stages가 비지 않는다. 따라서 두 번째 단계의
    execute_bash를 제거해 n_markers=2로 낮춰 REQ-004를 성립시킨다.
    """
    conv = _conv("bedrock_token", "anthropic.claude-sonnet-4-20250514", "USD")
    conv["history"] = conv["history"][:2]
    # 마커 카운트 제한: 두 번째 단계의 마커 명령을 제거해 n_markers < 3이 되도록
    if conv["history"][1]["assistant"].get("ToolUse"):
        conv["history"][1]["assistant"]["ToolUse"]["tool_uses"] = [
            t for t in conv["history"][1]["assistant"]["ToolUse"]["tool_uses"]
            if t.get("name") != "execute_bash"
        ]
    return conv


def subagent_convs(nested: bool):
    """REQ-010 조인 카디널리티 두 케이스(§1.8 미확정 — 두 경우 모두 fixture로 지원).

    nested=False: 오케스트레이터/서브에이전트가 각자 고유 conversation_id를 갖는
      두 개의 독립 대화 → (orchestrator_conv, subagent_conv).
    nested=True: 서브에이전트가 별도 SQLite 행이 아니라 오케스트레이터 히스토리
      안의 use_subagent(→Task) tool_use 블록으로만 존재 → (orchestrator_conv, None).
    """
    if nested:
        orch = _conv("bedrock_token", "anthropic.claude-sonnet-4-20250514", "USD",
                     with_subagent_call=True)
        return orch, None
    orch = _conv("bedrock_token", "anthropic.claude-sonnet-4-20250514", "USD")
    sub = _conv("bedrock_token", "anthropic.claude-sonnet-4-20250514", "USD")
    return orch, sub


# ── 원장(run_ledger.jsonl) — design §4 정본 필드명 그대로 ─────────────────

def ledger_row(**kw):
    """design spec §4 `run_ledger.jsonl` 정본 스키마 + 조인/크레딧 확장 필드."""
    return {
        "schema_version": 1,
        "run_id": kw.get("run_id", "flat_opus-01"),
        "variant": kw.get("variant", "flat_opus"),
        "role": kw.get("role", "orchestrator"),
        "stage": kw.get("stage"),
        "agent_name": kw.get("agent_name", ""),
        "model_requested": kw.get("model_requested"),
        "model_resolved": kw.get("model_resolved"),
        "endpoints": kw.get("endpoints", []),
        "endpoint_count": kw.get("endpoint_count", 0),
        "ts_start_epoch": kw.get("ts_start_epoch"),
        "ts_end_epoch": kw.get("ts_end_epoch"),
        "context_shared_chars": kw.get("context_shared_chars"),
        "context_variable_chars": kw.get("context_variable_chars"),
        "output_chars": kw.get("output_chars"),
        "credits_reported": kw.get("credits_reported"),   # Layer B — 에이전트는 못 봄
        "input_tokens": None, "output_tokens": None,       # Layer B — 원장은 토큰 안 줌
        "cache_read_tokens": None, "cache_write_tokens": None,
        "notes": kw.get("notes", ""),
        # ── 서브프로젝트 1 확장 필드 ──
        "conversation_id": kw.get("conversation_id"),
        "credits": kw.get("credits"),
    }


def build_ledger(path, rows):
    Path(path).write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")


def build_sqlite(path, keyed_convs):
    """keyed_convs: [(key, conv), ...]. key는 conversations_v2.key(프로젝트 경로)."""
    p = Path(path)
    if p.exists():
        p.unlink()
    con = sqlite3.connect(str(p))
    con.execute(
        "CREATE TABLE conversations_v2 (key TEXT NOT NULL, conversation_id TEXT NOT NULL,"
        " value TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,"
        " PRIMARY KEY (key, conversation_id))")
    ts = 1780000000000
    for key, conv in keyed_convs:
        con.execute("INSERT INTO conversations_v2 VALUES (?,?,?,?,?)",
                    (key, conv["conversation_id"], json.dumps(conv, ensure_ascii=False), ts, ts))
        ts += 1000
    con.commit()
    con.close()
