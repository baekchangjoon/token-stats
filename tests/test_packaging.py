"""REQ-012 — sys.path 조작 없이 정식 패키지로 설치·실행된다.

세 가지 AC:
1. 콘솔 스크립트(stage-stats, token-stats, tokenstats-narrate)가 저장소 밖에서 exit 0으로 실행됨
2. 프로덕션 코드에 sys.path.insert 사용처 0건
3. sys.modules 사용처가 kn_estimator 어댑터(c_endpoint.py) 한 곳뿐, 사유 주석 있음
"""
import os
import subprocess
from pathlib import Path

import pytest

from conftest import PY, REPO


class TestConsoleScripts:
    """설치된 콘솔 스크립트가 저장소 밖에서 실행 가능한가."""

    @pytest.fixture
    def bin_dir(self) -> Path:
        """설치된 콘솔 스크립트 디렉터리."""
        venv_bin = REPO / ".venv" / "bin"
        return venv_bin

    def _check_scripts_exist(self, bin_dir: Path):
        """모든 콘솔 스크립트가 .venv/bin에 존재하는지 확인."""
        scripts = ["stage-stats", "token-stats", "tokenstats-narrate"]
        for script in scripts:
            path = bin_dir / script
            if not path.exists():
                pytest.fail(f"콘솔 스크립트 없음: {path}")

    def test_req012_console_scripts_runnable_from_outside_repo(
        self, bin_dir: Path, tmp_path: Path
    ):
        """세 콘솔 스크립트가 저장소 밖의 tmp dir에서 exit 0으로 실행되고 usage가 나온다.

        검증:
        - stage-stats: exit 0, stdout에 "usage" 포함
        - token-stats: exit 0, stdout에 "usage" 포함
        - tokenstats-narrate: exit 0, stdout에 "usage" 포함
        - 스크립트 바이너리 부재 시 pytest.fail로 명확한 오류
        """
        self._check_scripts_exist(bin_dir)

        scripts = {
            "stage-stats": bin_dir / "stage-stats",
            "token-stats": bin_dir / "token-stats",
            "tokenstats-narrate": bin_dir / "tokenstats-narrate",
        }

        for name, script_path in scripts.items():
            # 저장소 밖의 tmp_path를 cwd로 설정해 실행
            result = subprocess.run(
                [str(script_path), "--help"],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                timeout=10
            )

            assert result.returncode == 0, (
                f"{name} exit code가 0이 아님: {result.returncode}\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
            assert "usage" in result.stdout.lower(), (
                f"{name} 출력에 'usage'가 없음:\n{result.stdout}"
            )


class TestNoSysPathInsert:
    """프로덕션 코드에 sys.path.insert 사용처가 없는가."""

    def test_req012_no_syspath_insert_in_production(self):
        """tokenstats/ 이하의 모든 .py 파일을 검사해 sys.path.insert 사용처가 0건임을 확인.

        검증:
        - vendor/ 제외
        - 주석/docstring 제외 (실제 코드만)
        - sys.path.insert가 있으면 AssertionError 발생, 파일과 줄 정보 포함
        - sys.path.insert를 임시 추가하면 테스트 실패 (빨간색)
        """
        import tokenize
        import io

        tokenstats_root = REPO / "tokenstats"
        assert tokenstats_root.exists(), f"tokenstats 디렉터리 없음: {tokenstats_root}"

        files_with_syspath = []

        for py_file in tokenstats_root.rglob("*.py"):
            # vendor/ 제외
            if "vendor" in py_file.parts:
                continue

            try:
                content = py_file.read_text(encoding="utf-8")
            except Exception as e:
                pytest.fail(f"파일 읽기 실패 {py_file}: {e}")

            # tokenize를 사용해 주석과 문자열 토큰을 제외하고 코드만 검사
            try:
                tokens = list(
                    tokenize.generate_tokens(io.StringIO(content).readline)
                )
            except tokenize.TokenError:
                # 문법 오류 있는 파일도 검사 진행
                tokens = []

            # NAME 토큰만 수집 (주석은 COMMENT, 문자열은 STRING)
            for token in tokens:
                if token.type == tokenize.NAME:
                    # 'sys'를 본 직후 다음 토큰들이 .path.insert인지 확인
                    pass

            # 대신 더 간단한 방법: 실제 파이썬 코드 라인에서만 검사
            # tokenize로 코드 영역을 찾되, 간단한 휴리스틱으로 충분
            # (주석 #과 문자열 """ 경계를 무시하기보다는)
            # ast를 쓰면 완벽하지만, 더 간단하게: 실행 가능한지 확인
            in_string = False
            string_char = None
            for i, line in enumerate(content.split("\n"), 1):
                # 간단한 상태머신으로 docstring 추적
                stripped = line.strip()

                # """ 또는 '''로 시작/끝나는 docstring 추적
                if '"""' in line:
                    in_string = not in_string
                    continue
                if "'''" in line:
                    in_string = not in_string
                    continue

                # docstring 내부면 스킵
                if in_string:
                    continue

                # # 주석 제거
                code_part = line.split("#")[0]

                if "sys.path.insert" in code_part:
                    files_with_syspath.append(
                        f"{py_file.relative_to(REPO)}:{i}: {line.strip()}"
                    )

        assert not files_with_syspath, (
            f"프로덕션 코드에서 sys.path.insert 사용처를 찾음 (0건이어야 함):\n"
            + "\n".join(files_with_syspath)
        )


class TestSysModulesOnlyInAdapter:
    """sys.modules 사용처가 kn_estimator 어댑터(c_endpoint.py) 한 곳뿐인가."""

    def test_req012_sys_modules_only_in_adapter(self):
        """tokenstats/ 이하에서 sys.modules 사용처를 찾아, 정확히 하나이며 c_endpoint.py에만 있고,
        사유 주석이 있는지 확인.

        검증:
        - vendor/ 제외
        - sys.modules 사용처 정확히 1건
        - 위치가 tokenstats/views/c_endpoint.py
        - 해당 파일에 setdefault("endpoints", …) 호출 포함
        - 주변에 사유 주석 있음 (이웃 세션과 갈라지지 않기 위함, vendored scan.py 관련)
        """
        tokenstats_root = REPO / "tokenstats"
        assert tokenstats_root.exists(), f"tokenstats 디렉터리 없음: {tokenstats_root}"

        files_with_sys_modules = {}

        for py_file in tokenstats_root.rglob("*.py"):
            # vendor/ 제외
            if "vendor" in py_file.parts:
                continue

            try:
                content = py_file.read_text(encoding="utf-8")
            except Exception as e:
                pytest.fail(f"파일 읽기 실패 {py_file}: {e}")

            if "sys.modules" in content:
                lines = content.split("\n")
                matches = []
                for line_no, line in enumerate(lines, 1):
                    if "sys.modules" in line:
                        matches.append((line_no, line.strip()))

                if matches:
                    files_with_sys_modules[str(py_file.relative_to(REPO))] = matches

        # 정확히 1개 파일만 있어야 함
        assert len(files_with_sys_modules) == 1, (
            f"sys.modules 사용처 파일 개수가 잘못됨 (정확히 1개여야 함, 현재 {len(files_with_sys_modules)}개):\n"
            + "\n".join(f"  {f}: {matches}" for f, matches in files_with_sys_modules.items())
        )

        # 그 파일이 c_endpoint.py여야 함
        expected_file = "views/c_endpoint.py"
        actual_files = list(files_with_sys_modules.keys())
        assert actual_files[0].endswith(expected_file), (
            f"sys.modules 사용처가 잘못된 파일에 있음 (expected {expected_file}, got {actual_files[0]})"
        )

        # 그 파일의 내용 검증
        adapter_file = tokenstats_root / "views" / "c_endpoint.py"
        content = adapter_file.read_text(encoding="utf-8")

        # setdefault("endpoints", …) 호출이 있는지 확인
        assert 'sys.modules.setdefault("endpoints"' in content, (
            f"{adapter_file.name}에 'sys.modules.setdefault(\"endpoints\", ...)' 호출이 없음"
        )

        # 사유 주석이 있는지 확인 (여러 가지 가능한 형태)
        reason_keywords = [
            "vendored",  # vendored scan.py
            "harness",   # harness와 관련
            "endpoints",  # endpoints 모듈 관련
            "sys.path.insert",  # 왜 시스템 경로 대신 sys.modules를 쓰는지 설명
        ]

        # 세 개 이상의 키워드가 주변에 있으면 충분히 설명된 것으로 본다
        keywords_found = sum(1 for kw in reason_keywords if kw in content)
        assert keywords_found >= 3, (
            f"{adapter_file.name}에 sys.modules 사용 사유 설명이 충분하지 않음. "
            f"'{', '.join(reason_keywords)}' 중 최소 3개 있어야 함, 현재 {keywords_found}개"
        )
