"""경로 → 산출물 유형 분류.

규칙표는 주입받는다. 두 도구의 분류 규칙이 실제로 다르므로(특히 catch-all)
기계만 공유하고 규칙은 각 도구가 소유한다 — 통합하면 조용한 수치 변경이 난다.
"""
import re


class Classifier:
    def __init__(self, rules: list[tuple[str, re.Pattern]], fallback: str):
        self._rules = rules
        self._fallback = fallback

    def classify(self, path: str) -> str:
        for name, pattern in self._rules:
            if pattern.search(path):
                return name
        return self._fallback
