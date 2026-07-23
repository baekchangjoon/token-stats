# kiro-runner Task 1: use_subagent 헤드리스 프로브 결과

**실행 시각:** 2026-07-23 13:10 KST
**명령:** `kiro-cli chat "<프롬프트>" --no-interactive --trust-all-tools --model auto`
**프롬프트:** "Use the use_subagent tool to delegate this exact task to one subagent:
'echo hello from subagent'. Then report what the subagent returned."
**비용:** 0.07 크레딧 (kiro-cli 자체 출력 `Credits: 0.07 • Time: 11s`)
**프로세스 exit code:** 0

## 결론

- **use_subagent 헤드리스 동작: YES.** `--no-interactive` 모드에서 `use_subagent` 툴이
  정상 호출되고, subagent가 실제로 실행되어 결과를 반환하고, 오케스트레이터가 그 결과를
  최종 응답에 반영했다.
- **카디널리티: NESTED (단일 conversation_id 내부).** subagent 위임은 오케스트레이터의
  단일 대화 히스토리 안에 `tool_uses` 블록(`name: "use_subagent"`)으로 나타났다. 별도의
  `conversation_id` row가 SQLite에 새로 생기지 **않았다** — 이 실행 시간대(`created_at >
  1784779790000`)를 통틀어 `conversations_v2`에 생성된 conversation_id는 정확히 1개뿐이었다.

## 근거 (raw evidence)

### 1. 실제 SQLite 대화 내용에서 확인된 use_subagent 호출/응답

`conversations_v2.key = "/private/var/folders/.../T/kiro_subagent_probe_9chlpnu2"`,
`conversation_id = "3b6791ba-deab-4887-b25c-70a7c926557a"`의 `history` 필드(JSON)에서:

```json
"assistant": {
  "ToolUse": {
    "tool_uses": [
      {
        "name": "use_subagent",
        "orig_name": "use_subagent",
        "args": {
          "command": "InvokeSubagents",
          "content": { "subagents": [ { "query": "echo hello from subagent" } ] }
        }
      }
    ]
  }
}
```

다음 turn의 `ToolUseResults`:

```json
{
  "tool_use_id": "tooluse_9duQY3v0GNC3RmExPdCI0s",
  "content": [
    { "Json": { "summaries": [
      { "taskDescription": "Echo \"hello from subagent\" as requested by the user.",
        "taskResult": "hello from subagent", "resultType": null }
    ] } }
  ],
  "status": "Success"
}
```

최종 어시스턴트 응답: `"The subagent returned: **hello from subagent**"`.

→ subagent가 실제로 태스크를 수행하고 정확한 결과("hello from subagent")를 리턴했으며,
`status: "Success"`로 성공 처리되었다.

### 2. 카디널리티: 동일 시간대에 생성된 conversation_id는 1개뿐

```
SELECT key, conversation_id, created_at FROM conversations_v2
WHERE created_at > 1784779790000 ORDER BY created_at;

('/private/var/folders/.../T/kiro_subagent_probe_9chlpnu2',
 '3b6791ba-deab-4887-b25c-70a7c926557a', 1784779806203, ...)
```

distinct conversation_id count = 1. 즉 subagent를 위한 별도 `conversation_id` row가
`conversations_v2`에 생성되지 않았고, `use_subagent` 호출은 오케스트레이터 대화의
`tool_uses`/`ToolUseResults` 블록으로만 기록됐다.

## 부수 발견: 브리프의 프로브 스크립트 자체에 탐지 버그가 있었음

`proof/kiro_subagent_probe.py`(브리프에 명시된 그대로 작성·실행)를 그대로 돌리면 stdout에
`use_subagent 헤드리스 동작: False`가 출력된다 — 그러나 위 raw evidence가 보여주듯 실제로는
동작했다. 원인은 macOS의 `/var` → `/private/var` 심볼릭 링크 해석 차이다.

- `tempfile.mkdtemp()`는 `/var/folders/.../T/kiro_subagent_probe_XXXX`를 반환한다(심볼릭
  링크가 풀리지 않은 경로).
- kiro-cli는 서브프로세스의 실제 cwd를 realpath로 해석해 `/private/var/folders/.../T/
  kiro_subagent_probe_XXXX`를 `conversations_v2.key`로 저장한다.
- 프로브 스크립트의 `_cids(cwd)`는 `tempfile.mkdtemp()`가 반환한 (심볼릭 링크 안 풀린)
  경로로 조회하므로 `before`/`after` 둘 다 빈 리스트가 되고, `new`가 항상 비어 `used`가
  절대 True가 될 수 없다 — **환경(macOS) 의존적인 false negative**다.
- 검증: `python3 -c "import tempfile, os; d = tempfile.mkdtemp(); print(d, os.path.realpath(d), d == os.path.realpath(d))"`
  → `d == os.path.realpath(d)`가 `False`로 나옴 (경로 불일치 재현).

이 버그는 브리프 원문 그대로 구현한 결과이며, 수정하지 않았다(브리프가 "정확히 이 코드"를
요구했고, 이 task의 목적은 실측이지 스크립트 리팩터가 아니기 때문). 대신 raw SQLite를
`os.path.realpath()`로 직접 조회해 실측 결론을 위에서 별도로 검증했다. **후속 task에서 이
프로브 스크립트나 유사 cwd-key 조회 로직을 재사용할 경우, `os.path.realpath(cwd)`로
정규화해야 한다.**

## design/요구사항에 대한 함의

use_subagent가 헤드리스에서 동작하므로 REQ-003/007/015의 subagent 경로 전제는 **유지**된다
(flat 전용으로 축소할 필요 없음). 단, 카디널리티가 NESTED이므로 Task 6(ledger_writer)의
subagent 행 생성 규칙은 "별도 conversation_id를 조회해서 합산"하는 방식이 아니라, **오케스트
레이터의 단일 conversation_id 안에서 `tool_uses`/`ToolUseResults` 중 `name == "use_subagent"`
블록을 파싱해 subagent별 사용량을 추출**하는 방식으로 설계해야 한다.
