"""실험 설정 + 런 파라미터 → kiro-cli에 먹일 프롬프트. LEGACY 마커 프로토콜 내장.

BuiltPrompt은 프롬프트 텍스트와 함께 context chars(공통/가변부 UTF-8 바이트)를 실측 반환한다
— 원장 context_shared_chars/context_variable_chars의 근거(0 하드코딩 금지, 리뷰 I1)."""
from dataclasses import dataclass

from tokenstats.runner.experiment import Arm

_STAGES = "prestep | step1 | step0 | step2 | step2b | step3 | step4 | step5"


@dataclass(frozen=True)
class BuiltPrompt:
    text: str
    shared_chars: int       # 암 공통(머리말+계측+토폴로지) UTF-8 바이트
    variable_chars: int     # 엔드포인트 표 부분 UTF-8 바이트


def build_prompt(arm: Arm, endpoints, run_id: str, sut_hint: str = "") -> BuiltPrompt:
    ep_lines = "\n".join(f"- {e}" for e in endpoints)
    text = _compose(arm, ep_lines, run_id, sut_hint)
    variable_chars = len(ep_lines.encode("utf-8"))
    shared_chars = len(text.encode("utf-8")) - variable_chars
    return BuiltPrompt(text=text, shared_chars=shared_chars, variable_chars=variable_chars)


def _compose(arm: Arm, ep_lines: str, run_id: str, sut_hint: str) -> str:
    topo = _topology_rule(arm.topology)
    return f"""# LEGACY 실행 지시 — arm={arm.name} / run_id={run_id}

대상 프로젝트: 현재 디렉토리 ({sut_hint or 'Java/Spring — 빌드 체계는 스스로 탐지하라'}).

대상 엔드포인트:
{ep_lines}

산출물 요구: 엔드포인트별 RestAssured 블랙박스 통합 테스트 + 전처리 SQL + WireMock 스텁.

## 계측 (반드시 준수)

- 런 시작 직후, Bash로 정확히 아래 한 줄을 실행하라(대화 식별용):

```
echo "LEGACY_RUN_ID {run_id}"
```

- 각 단계 작업을 시작하기 직전, Bash로 정확히 아래 한 줄을 실행하라:

```
echo "LEGACY_STAGE_BEGIN <단계> <대상>"
```

- `<단계>` ∈ `{_STAGES}`
- `<대상>`: 프로젝트 전역 단계는 `GLOBAL`, 엔드포인트 단위 단계는 `"<METHOD> <path>"`.
- 최초 저작(테스트/spec 파일 write)은 반드시 `step4` 마커로 시작하라.

## 토폴로지 규칙

{topo}
"""


def _topology_rule(topology: str) -> str:
    if topology == "flat":
        return ("- **서브에이전트 위임 툴(use_subagent/Task)을 사용하지 마라.** 위임 금지.\n"
                "- 전 단계를 네가 직접 순서대로 수행하라.")
    if topology == "subagent_per_endpoint":
        return ("- 각 엔드포인트의 단계 작업을 **use_subagent로 엔드포인트당 하나의 서브에이전트에**\n"
                "  위임하라. 오케스트레이터는 위임·수합만 한다.")
    raise ValueError(f"알 수 없는 topology: {topology}")
