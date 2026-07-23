"""단계 마커 인식 — 기본값은 LEGACY_STAGE_BEGIN 프로토콜.

마커는 두 경로로 회수된다 (flat-n8-r4 포렌식으로 확정):
  1) Bash tool_use의 command 텍스트 (단독 echo)
  2) tool_result stdout (모델이 셸 루프로 echo한 경우 — command에는 $var만 남음)

범용화 ①·② 이후 마커 정규식·단계 체계의 정본은 `core/domain.py`의 기본값과
프로파일 TOML([markers]/[stage_schema])이다. 이 모듈의 상수들은 기본 체계에서
파생된 하위호환 별칭이다 — 프로파일을 받는 코드 경로는 `profile.marker_re`/
`profile.stage_schema`를 쓴다.
"""
from tokenstats.core.domain import (DEFAULT_MARKER_RE, DEFAULT_STAGE_SCHEMA)

STAGES = DEFAULT_STAGE_SCHEMA.ids

STAGE_ROLE = DEFAULT_STAGE_SCHEMA.role_map

MARKER_RE = DEFAULT_MARKER_RE

# 모델이 창작한 하위 라벨(step3a/3b 등)은 모 단계로 정규화
STAGE_ALIAS = DEFAULT_STAGE_SCHEMA.alias

SKILL_STAGE = DEFAULT_STAGE_SCHEMA.skill_stage


def norm_stage(s: str) -> str:
    return STAGE_ALIAS.get(s, s)
