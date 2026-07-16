import math

import pytest

from tokenstats.core.elasticity import loglog


def test_loglog_perfect_linear_gives_alpha_one():
    pairs = [(1.0, 2.0), (2.0, 4.0), (4.0, 8.0), (8.0, 16.0)]
    alpha, r, n = loglog(pairs)
    assert alpha == pytest.approx(1.0)
    assert r == pytest.approx(1.0)
    assert n == 4


def test_loglog_flat_gives_alpha_zero():
    """비용이 w와 무관하면 alpha=0 — 이 SUT의 실측 결론이 이 형태다."""
    pairs = [(1.0, 5.0), (2.0, 5.0), (4.0, 5.0), (8.0, 5.0)]
    alpha, r, n = loglog(pairs)
    assert alpha == pytest.approx(0.0)
    assert n == 4


def test_loglog_zero_variance_x_does_not_raise():
    """legacy는 분모에 `or 1`을 둬 ZeroDivision을 피한다 — 그 동작 보존."""
    pairs = [(2.0, 1.0), (2.0, 3.0)]
    alpha, r, n = loglog(pairs)
    # var_x=0이므로 alpha와 r 모두 0이 된다 (두 `or 1` 가드 모두 발동).
    assert alpha == pytest.approx(0.0)
    assert r == pytest.approx(0.0)
    assert n == 2
