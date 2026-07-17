"""LEGACY_STAGE_BEGIN 마커 인식.

마커는 두 경로로 회수된다 (flat-n8-r4 포렌식으로 확정):
  1) Bash tool_use의 command 텍스트 (단독 echo)
  2) tool_result stdout (모델이 셸 루프로 echo한 경우 — command에는 $var만 남음)
"""
import re

STAGES = ["prestep", "step1", "step0", "step2", "step2b", "step3", "step4", "step5"]

STAGE_ROLE = {"prestep": "환경/스키마 파악", "step1": "스택 탐지", "step0": "사전 확인",
              "step2": "정상 케이스 설계", "step2b": "변조 케이스 설계",
              "step3": "분석(+SQL/스텁)", "step4": "코드/spec 생성+렌더", "step5": "검증"}

# 타깃은 모델에 따라 따옴표로 감싸거나(\"GET ...\") 그대로 emit — 둘 다 허용
MARKER_RE = re.compile(
    r'LEGACY_STAGE_BEGIN\s+(\w+)\s+\\?"?((?:GET|POST|PUT|DELETE|PATCH)\s+[^"\\\n]+|GLOBAL)')

# 모델이 창작한 하위 라벨(step3a/3b 등)은 모 단계로 정규화
STAGE_ALIAS = {"step3a": "step3", "step3b": "step3", "step3c": "step3", "step3d": "step3"}

SKILL_STAGE = {"setup-test-env": "prestep", "detect-dev-stack": "step1",
               "dependency-tree": "step0", "generate-test-plan": "step2",
               "generate-vtc-from-red-params": "step2b", "analyze-auth-flow": "step3",
               "detect-external-calls": "step3", "analyze-test-data": "step3",
               "validate-test-code": "step5", "template-render": "step4"}


def norm_stage(s: str) -> str:
    return STAGE_ALIAS.get(s, s)
