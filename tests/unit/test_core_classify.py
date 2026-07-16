import re

from tokenstats.core.classify import Classifier


def test_classifier_first_match_wins_and_falls_back():
    rules = [("SQL", re.compile(r"\.sql$")),
             ("TestCode", re.compile(r"Test\w*\.java$"))]
    c = Classifier(rules, fallback="기타")
    assert c.classify("a/b/schema.sql") == "SQL"
    assert c.classify("src/FooTest.java") == "TestCode"
    assert c.classify("README.md") == "기타"


def test_classifier_rules_are_not_shared_between_tools():
    """두 도구의 catch-all이 다르다 — Classifier는 규칙을 주입받을 뿐이다."""
    stage_like = Classifier([], fallback="환경/기타 파일")
    token_like = Classifier([], fallback="기타")
    assert stage_like.classify("x") == "환경/기타 파일"
    assert token_like.classify("x") == "기타"
