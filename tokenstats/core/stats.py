"""통계 헬퍼."""
import statistics


def med(values) -> float:
    """중앙값. 빈 입력은 0 — 미측정 셀을 표에서 '—'로 렌더하기 위한 legacy 동작."""
    return statistics.median(values) if values else 0
