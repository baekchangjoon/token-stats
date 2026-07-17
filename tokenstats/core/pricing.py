"""모델 가격표와 메시지 단위 비용 계산.

가격은 (input $/M, output $/M). cache_creation은 입력가의 2.0배,
cache_read는 0.1배로 과금된다.
"""

PRICING: dict[str, tuple[int, int]] = {
    "opus": (5, 25),
    "sonnet": (3, 15),
    "haiku": (1, 5),
}

_FALLBACK_MODEL = "sonnet"


def resolve_model(model_str: str) -> str:
    """모델 문자열에서 가격표 키를 고른다. 미매칭이면 sonnet으로 본다."""
    for key in PRICING:
        if key in (model_str or ""):
            return key
    return _FALLBACK_MODEL


def msg_cost(usage: dict, model: str) -> float:
    """한 메시지의 USD 비용."""
    price_in, price_out = PRICING[model]
    return (usage.get("input_tokens", 0) * price_in
            + usage.get("output_tokens", 0) * price_out
            + usage.get("cache_creation_input_tokens", 0) * price_in * 2.0
            + usage.get("cache_read_input_tokens", 0) * price_in * 0.1) / 1e6
