# Task 5 실행 리포트: 5개 CLI --version (usability REQ-016)

## 완료 현황

✅ **완료**

- 커밋: 67b6055
- 테스트: 5/5 PASSED (test_req016_version_flag_all_clis)
- 회귀: 0 (전체 스위트 220 passed, 32 skipped)
- 요구사항: REQ-016 🟢 green, Coverage 12/22 (54.5%) 갱신

## 구현 내용

### 1. tokenstats/core/version.py (신규)
- `tokenstats_version()` 함수: `importlib.metadata.version()` 기반
- PackageNotFoundError 시 "unknown" 폴백
- 파일 크기: 11줄

### 2. 5개 CLI 수정 (일괄 패턴)
각 CLI의 ArgumentParser 생성 직후에:
```python
from tokenstats.core.version import tokenstats_version

ap.add_argument("--version", action="version",
                version=f"%(prog)s {tokenstats_version()}")
```

파일:
- `cli_token.py`: line 15 (import), line 85-86 (flag)
- `cli_stage.py`: line 8 (import), line 50-51 (flag)
- `cli_kiro.py`: line 7 (import), line 27-28 (flag)
- `cli_ledger.py`: line 15 (import), line 23-24 (flag)
- `cli_narrate.py`: line 16 (import), line 52-53 (flag)

### 3. tests/e2e/test_usability.py (신규 테스트)
```python
@pytest.mark.parametrize("script", [
    "token-stats", "stage-stats", "kiro-stats", "tokenstats-ledger",
    "tokenstats-narrate"])
def test_req016_version_flag_all_clis(tmp_path, script):
    """usability REQ-016: --version → exit 0 + 프로그램명과 버전 문자열."""
    binp = REPO / ".venv" / "bin" / script
    p = subprocess.run([str(binp), "--version"], cwd=tmp_path,
                       capture_output=True, text=True)
    assert p.returncode == 0
    assert script in p.stdout and len(p.stdout.split()) >= 2
```

실행 결과: 5개 스크립트 모두 exit 0 + 버전 포맷 검증 성공

### 4. requirements 문서 업데이트
- REQ-016 행: 🔴 planned → 🟢 green
- Coverage: 11/22 (50%) → 12/22 (54.5%)

## 코드 리뷰 결과 (pr-review-toolkit:code-reviewer)

### Important (신뢰도 85)

1. **테스트가 실제 버전 조회를 검증하지 않음**
   - 현재 테스트: 폴백 출력도 통과 (`token-stats unknown` 통과)
   - 리스크: 버전 조회 로직 결합도 깨져도 테스트는 green
   - 제안: `assert p.stdout.split() == [script, version("tokenstats")]`로 실제 버전 일치 검증
   - 영향: 중간 — 폴백이 의도된 동작이므로 즉시 수정 필수는 아니나, 테스트 정확도 개선 권장

2. **폴백 분기(PackageNotFoundError)에 유닛 테스트 부재**
   - 현재: 수동 확인만 함 (실제 동작함)
   - 제안: `monkeypatch`로 `version()` 실패 시뮬레이션 후 `"unknown"` 반환 검증 (3줄)
   - 영향: 저 — E2E는 설치된 경로만 밟으므로 폴백 분기 자동 검증 불가

### Reference (신뢰도 60-80)

- 임포트 정렬 위반: `cli_paths` 뒤에 `version` 삽입 (기존 패턴은 알파벳 순서)
- 코드 중복: `add_argument("--version", ...)` 2줄을 5곳에 반복 (cli_paths에 헬퍼 추가 권장)
- 테스트 assert 메시지: 179줄의 `assert p.returncode == 0`이 `, p.stderr` 누락 (같은 파일 다른 12개 테스트와 일관성 낮음)

### 확인된 이슈 없음

- `action="version"`이 `cli_ledger`/`cli_narrate`의 required 그룹과 순서 무관함 (테스트됨)
- 배포 이름 "tokenstats"가 pyproject.toml과 일치
- `-v`/`--version` 플래그 충돌 없음
- 임포트 비용 무시 가능

## 테스트 결과

```
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[token-stats] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[stage-stats] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[kiro-stats] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[tokenstats-ledger] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[tokenstats-narrate] PASSED

============================== 전체 회귀: 220 passed, 32 skipped ==============================
```

## 우려사항 & 추후 개선

1. **테스트 정확도** (우선순위: 중간)
   - 폴백까지 포함해서 통과하므로, 실제 버전 조회 성공 검증 필요
   - 해결: 위의 Important #1 제안 적용

2. **폴백 분기 검증** (우선순위: 낮음)
   - PackageNotFoundError 유닛 테스트 부재
   - 해결: tests/unit/test_version.py 추가 (monkeypatch 활용)

3. **코드 중복 & 정렬** (우선순위: 낮음)
   - 추후 유지보수 시 버전 포맷 변경이 5곳을 고쳐야 함
   - 해결: cli_paths에 `add_version_flag(ap)` 헬퍼 추가 (미해야)

## 결론

REQ-016은 기능상 완전히 구현되었으며, E2E 테스트도 5개 CLI 모두 통과합니다. 회귀도 0입니다. 코드 리뷰에서 지적한 Important 항목들은 추후 개선으로 정리되어야 하나, 현재 구현이 요구사항을 만족하고 회귀가 없으므로 즉시 조치는 필수가 아닙니다.

---

## 강화 (Coordinator 지적사항 반영)

**요청:** test_req016의 느슨한 단언을 강화하고, 폴백 분기 테스트 추가.

### 1. test_req016_version_flag_all_clis 강화

**Before:**
```python
assert p.returncode == 0
assert script in p.stdout and len(p.stdout.split()) >= 2
```

**After:**
```python
from importlib.metadata import version

assert p.returncode == 0, f"{script} --version exit non-zero: {p.stderr}"
expected = f"{script} {version('tokenstats')}"
assert p.stdout.strip() == expected, f"Expected '{expected}', got '{p.stdout.strip()}'"
```

효과: 폴백 "unknown"도 통과하던 문제 해결. 이제 정확한 버전 문자열 일치만 통과.

### 2. tests/unit/test_version.py 신설

```python
def test_tokenstats_version_returns_unknown_on_package_not_found(monkeypatch):
    """usability REQ-016: PackageNotFoundError 시 "unknown" 폴백."""
    def mock_version(name):
        if name == "tokenstats":
            raise PackageNotFoundError(f"No package named {name}")
        raise AssertionError(f"unexpected package lookup: {name}")

    monkeypatch.setattr(version_module, "version", mock_version)
    result = version_module.tokenstats_version()
    assert result == "unknown"
```

효과: 폴백 분기의 자동 검증. E2E는 설치된 경로만 밟으므로 필요한 유닛 테스트.

### 강화 후 테스트 결과

```
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[token-stats] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[stage-stats] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[kiro-stats] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[tokenstats-ledger] PASSED
tests/e2e/test_usability.py::test_req016_version_flag_all_clis[tokenstats-narrate] PASSED
tests/unit/test_version.py::test_tokenstats_version_returns_unknown_on_package_not_found PASSED

======================= 전체 회귀: 221 passed, 32 skipped =======================
```

---

작성: 2026-07-27
강화: 2026-07-27
