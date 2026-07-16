"""log-log 탄성 회귀.

비용 ∝ w^alpha 를 가정하고 로그-로그 최소제곱으로 alpha를 추정한다.
alpha=1이면 '코드 2배 → 비용 2배', alpha=0이면 '코드 크기 무관'.
"""
import math


def loglog(pairs: list[tuple[float, float]]) -> tuple[float, float, int]:
    """(x, y) 쌍에서 (alpha, r, n)을 낸다. x·y는 양수여야 한다."""
    xs = [math.log(x) for x, _ in pairs]
    ys = [math.log(y) for _, y in pairs]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    var_x = sum((x - mean_x) ** 2 for x in xs)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    # legacy 동작 보존: 분모 0이면 1로 대체해 ZeroDivision을 피한다
    alpha = cov / (var_x or 1)
    r_den = math.sqrt(var_x * sum((y - mean_y) ** 2 for y in ys)) or 1
    return alpha, cov / r_den, len(pairs)
