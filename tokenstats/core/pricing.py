"""모델 가격표와 메시지 단위 비용 계산.

가격의 정본은 `core/domain.py`의 `DEFAULT_PRICING`(기본: Anthropic 단가,
cache_creation 2.0배 / cache_read 0.1배)이며, 프로파일 TOML의 [pricing] 섹션으로
데이터셋별 덮어쓰기가 가능하다 — 그 경로는 `profile.pricing`을 쓴다.
이 모듈의 함수들은 기본 가격표에 대한 하위호환 별칭이다.
"""
from tokenstats.core.domain import DEFAULT_PRICING

PRICING: dict[str, tuple[int, int]] = dict(DEFAULT_PRICING.models)

_FALLBACK_MODEL = DEFAULT_PRICING.fallback


def resolve_model(model_str: str) -> str:
    """모델 문자열에서 가격표 키를 고른다. 미매칭이면 sonnet으로 본다."""
    return DEFAULT_PRICING.resolve(model_str)


def msg_cost(usage: dict, model: str) -> float:
    """한 메시지의 USD 비용."""
    return DEFAULT_PRICING.msg_cost(usage, model)
