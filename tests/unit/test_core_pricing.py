import pytest

from tokenstats.core.pricing import PRICING, msg_cost, resolve_model


def test_pricing_table_matches_legacy():
    assert PRICING == {"opus": (5, 25), "sonnet": (3, 15), "haiku": (1, 5)}


@pytest.mark.parametrize("raw,expected", [
    ("claude-opus-4-8", "opus"),
    ("claude-sonnet-5", "sonnet"),
    ("claude-haiku-4-5-20251001", "haiku"),
    ("", "sonnet"),              # 미매칭 폴백 — legacy 동작 보존
    ("unknown-model", "sonnet"),
])
def test_resolve_model(raw, expected):
    assert resolve_model(raw) == expected


def test_msg_cost_applies_cache_multipliers():
    """cache_creation은 입력가 ×2.0, cache_read는 ×0.1 — legacy 공식 그대로."""
    usage = {"input_tokens": 1_000_000, "output_tokens": 0,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    assert msg_cost(usage, "opus") == pytest.approx(5.0)

    usage = {"input_tokens": 0, "output_tokens": 1_000_000,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    assert msg_cost(usage, "opus") == pytest.approx(25.0)

    usage = {"input_tokens": 0, "output_tokens": 0,
             "cache_creation_input_tokens": 1_000_000, "cache_read_input_tokens": 0}
    assert msg_cost(usage, "opus") == pytest.approx(10.0)   # 5 * 2.0

    usage = {"input_tokens": 0, "output_tokens": 0,
             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000}
    assert msg_cost(usage, "opus") == pytest.approx(0.5)    # 5 * 0.1


def test_msg_cost_missing_keys_default_to_zero():
    assert msg_cost({}, "sonnet") == 0.0
