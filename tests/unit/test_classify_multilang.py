"""TestCode 분류 기본 다국어 확장 (generalization REQ-011).

DEFAULT_TOKEN_CLASSIFY/DEFAULT_STAGE_CLASSIFY의 TestCode 패턴이 Java 외
Python/TypeScript/JavaScript/Go의 흔한 테스트 파일명 관례도 잡아내는지
검증한다. 계약 정본(패턴 문자열)은
`(Test\\w*\\.java|\\w*Test\\.java|src/(test|integrationtest)/.*\\.java|(^|/)test_[^/]+\\.py|[^/]+_test\\.py|[^/]+\\.spec\\.(ts|js)|[^/]+_test\\.go)$`
(F1: `test_` 접두는 경로 시작 또는 `/` 뒤에서만 매칭 — `latest_snapshot.py`/`contest_runner.py`
같은 부분문자열 오탐을 막는다).
"""
import pytest

from tokenstats.core.domain import DEFAULT_STAGE_CLASSIFY, DEFAULT_TOKEN_CLASSIFY

CLASSIFIERS = [DEFAULT_TOKEN_CLASSIFY, DEFAULT_STAGE_CLASSIFY]

POSITIVE_PATHS = [
    "src/test/java/com/example/FooTest.java",       # Java: FooTest.java (기존)
    "src/main/java/com/example/TestFoo.java",       # Java: Test*.java (기존)
    "src/integrationtest/java/com/example/Bar.java",  # Java: integrationtest 경로 (기존)
    "app/tests/test_foo.py",                        # Python: test_foo.py
    "app/tests/foo_test.py",                        # Python: foo_test.py
    "src/foo.spec.ts",                               # TypeScript: foo.spec.ts
    "src/foo.spec.js",                               # JavaScript: foo.spec.js
    "pkg/foo_test.go",                               # Go: foo_test.go
]

NEGATIVE_PATHS = [
    "app/foo.py",       # 일반 Python 소스 — 테스트 아님
    "src/foo.ts",       # 일반 TS 소스 — 테스트 아님
    "src/contest.java",  # "test"를 포함하지만 테스트 파일명 관례가 아님
    "src/main/python/latest_snapshot.py",  # "latest_snapshot.py"가 "test_...py"로
                                            # 부분매칭되는 오분류 (F1, 3벤더 리뷰)
    "app/contest_runner.py",               # "contest_runner.py"가 "test_runner.py"로
                                            # 부분매칭되는 오분류 (F1, 3벤더 리뷰)
]


@pytest.mark.parametrize("path", POSITIVE_PATHS)
@pytest.mark.parametrize("classifier", CLASSIFIERS, ids=["token_classify", "stage_classify"])
def test_testcode_positive_multilang(classifier, path):
    assert classifier.classify(path) == "TestCode"


@pytest.mark.parametrize("path", NEGATIVE_PATHS)
@pytest.mark.parametrize("classifier", CLASSIFIERS, ids=["token_classify", "stage_classify"])
def test_testcode_negative_controls(classifier, path):
    assert classifier.classify(path) != "TestCode"
