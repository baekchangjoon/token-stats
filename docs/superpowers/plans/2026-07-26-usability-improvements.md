# token-stats 사용성 개선 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 다섯 사용자 표면(리포트 소비자·CLI 실행자·신규 온보딩·Claude Code 스킬·Kiro CLI 스킬)의 사용성 개선 — kiro MD 단계 표, `[paths]` 프로파일, `--version`, ledger 안내, 스킬 2종, 문서 동기화.

**Architecture:** 렌더/CLI 병합 계층만 수정하고 분석 로직·JSON 스키마는 불변. `[paths]`는 `Profile` 데이터클래스 확장 + `load_profile()` 단일 경로로 세 CLI가 공유. 정직 게이트(측정 안 된 값 렌더 금지)와 골든 byte-parity가 전 작업의 불변 조건.

**Tech Stack:** Python 3.12, argparse, tomllib, pytest(블랙박스 E2E는 `subprocess`로 `python -m tokenstats.cli_*` 구동 — `tests/e2e/test_kiro_stats.py` 관례).

**참조 문서:**
- spec: `docs/superpowers/specs/2026-07-26-usability-improvements-design.md`
- requirements: `docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md` (REQ-001~022 + 추적 매트릭스 — **각 task 완료 시 해당 REQ 상태를 🔴→🟡→🟢로 직접 갱신하고 같은 커밋에 포함한다**)

## Global Constraints

- Python `>=3.12`, 테스트는 `.venv/bin/python -m pytest tests` (worktree 루트에서).
- **골든 byte-parity 불변**: `tests/golden/` 대상 출력, token-stats 리포트 헤더의 `tools/token_stats.py` 문구, stage-stats 리포트 본문을 바꾸지 않는다.
- **정직 게이트**: plan/mixed/unknown 과금모드에서 `$`·`cost_usd`·토큰 열이 MD에 나타나면 안 된다(기존 음성통제 테스트가 잠근다).
- kiro-stats **JSON 스키마 무변경** — MD 렌더만 추가.
- 코드 주석에 REQ를 인용할 때는 반드시 `usability REQ-0xx`로 슬러그를 병기한다(`cli_kiro.py`에 kiro-analyzer 문서의 REQ-012/015 주석이 이미 있어 충돌 위험).
- 리포트에 해석 산문 추가 금지 — 수치·표·사유 한 줄만.
- 커밋 메시지 말미: `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>` + `Claude-Session: https://claude.ai/code/session_01YBFBchVGmhpN6fKM9ug8eg`

---

### Task 1: kiro-stats MD 단계 표 렌더

**REQ-IDs:** REQ-001, REQ-002, REQ-003, REQ-004

**Files:**
- Modify: `tokenstats/kiro/report.py`
- Modify: `tests/fixtures/kiro/build.py` (sparse fixture 추가)
- Create: `tests/e2e/test_usability.py`
- Modify: `tests/e2e/test_kiro_stats.py` (mixed 테스트에 단계 표 단언 추가)

**Interfaces:**
- Consumes: `stats["views"]["marker"]["stages"]` (기존 JSON — 무변경), `stats["billing"]["mode"]`, `domain.DEFAULT_STAGE_SCHEMA.ids` (property, `list[str]`)
- Produces: MD 리포트의 단계 표(비-bedrock: `| 단계 |` 단일 열, bedrock: `| 단계 | cost_usd | out_tokens |`), 빈 stages 시 `단계 표 생략` 앵커 문구. `build.sparse_marker_conv()` (마커 2개 대화 생성기)

- [ ] **Step 1: sparse fixture 생성기 추가**

`tests/fixtures/kiro/build.py` 맨 아래 `unknown_conv()` 다음에 추가:

```python
def sparse_marker_conv():
    """마커 2개(<3) 대화 — usability REQ-004(빈 stages → 단계 표 생략) 트리거용.

    _STAGE_PLAN 4단계 중 앞 2단계 history 항목만 남긴다 → LEGACY 마커 2개.
    marker_view 는 마커<3 대화를 파이프라인 run 으로 세지 않으므로 stages 가 빈다.
    """
    conv = _conv("bedrock_token", "anthropic.claude-sonnet-4-20250514", "USD")
    conv["history"] = conv["history"][:2]
    return conv
```

- [ ] **Step 2: 실패하는 E2E 테스트 작성**

`tests/e2e/test_usability.py` 신규 생성:

```python
"""usability-improvements 요구사항 E2E — REQ 정의는
docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md.
블랙박스: 설치된 모듈을 서브프로세스로 구동 (tests/e2e/test_kiro_stats.py 관례)."""
import json
import subprocess
from pathlib import Path

import pytest

from tests.fixtures.kiro import build

REPO = Path(__file__).resolve().parent.parent.parent
PY = str(REPO / ".venv" / "bin" / "python")
SESSION1 = REPO / "results" / "prior-e44fa24"


def _run(mod, args, cwd):
    return subprocess.run([PY, "-m", mod, *args], cwd=cwd,
                          capture_output=True, text=True)


def _kiro(tmp_path, conv):
    """conv 하나를 DB+원장으로 만들어 kiro-stats 실행 → (proc, md_path, json_path)."""
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    out, js = tmp_path / "r.md", tmp_path / "r.json"
    p = _run("tokenstats.cli_kiro",
             ["--db", str(db), "--ledger", str(led),
              "--out", str(out), "--json", str(js)], cwd=tmp_path)
    return p, out, js


def test_req001_stage_table_rendered(tmp_path):
    """usability REQ-001: 모든 모드에서 단계 이름 행을 가진 표 렌더."""
    p, out, _ = _kiro(tmp_path, build.plan_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 |" in md
    for stage in ("prestep", "step3", "step4", "step5"):
        assert f"| {stage} |" in md


def test_req002_bedrock_stage_cost_columns(tmp_path):
    """usability REQ-002: bedrock 모드만 cost_usd/out_tokens 열, 값은 JSON과 동일."""
    p, out, js = _kiro(tmp_path, build.bedrock_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 | cost_usd | out_tokens |" in md
    stages = json.loads(js.read_text())["views"]["marker"]["stages"]
    assert stages, "bedrock fixture 는 stages 를 채워야 한다"
    for stage, d in stages.items():
        assert f"| {stage} | {d['cost_usd']} | {d['out_tokens']} |" in md


def test_req003_plan_no_cost_columns(tmp_path):
    """usability REQ-003(a): plan 모드 — 단계 표는 있되 수치 열 부재(음성통제)."""
    p, out, js = _kiro(tmp_path, build.plan_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 |" in md
    assert "$" not in md and "cost_usd" not in md
    assert "cost_usd" not in str(json.loads(js.read_text())["views"]["marker"]["stages"])


def test_req004_empty_stages_omitted_with_reason(tmp_path):
    """usability REQ-004: 마커<3 만 있으면 단계 표 생략 + 사유 앵커, exit 0."""
    p, out, _ = _kiro(tmp_path, build.sparse_marker_conv())
    assert p.returncode == 0, p.stderr
    md = out.read_text()
    assert "| 단계 |" not in md
    assert "단계 표 생략" in md
```

- [ ] **Step 2b: 체계 밖 단계 정렬 unit 테스트 추가 (red)**

`tests/unit/test_kiro_report.py` 끝에 추가 (REQ-001 "체계 밖 단계는 뒤에 등장순" 검증):

```python
def test_req001_out_of_schema_stage_order():
    """usability REQ-001: 스키마 선언 순서 우선, 체계 밖 단계는 뒤에."""
    from tokenstats.kiro.report import _stage_table
    lines = _stage_table({"weird_stage": {}, "step3": {}}, "plan_credit")
    assert lines.index("| step3 |") < lines.index("| weird_stage |")
```

- [ ] **Step 3: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py tests/unit/test_kiro_report.py -v`
Expected: 신규 5건 모두 FAIL (`"| 단계 |" in md` 불성립 / `_stage_table` 부재)

- [ ] **Step 4: mixed 음성통제 테스트에 단계 표 단언 추가 (red)**

`tests/e2e/test_kiro_stats.py`의 `_mixed_report`를 쓰는 테스트(라인 ~175, order 루프에서 `assert "$" not in md, order` 하는 곳) 직후에 한 줄 추가:

```python
        assert "| 단계 |" in md, order   # usability REQ-003(b): 혼합 모드도 구조는 렌더
```

Run: `.venv/bin/python -m pytest tests/e2e/test_kiro_stats.py -v` → 해당 테스트 FAIL 확인.

- [ ] **Step 5: report.py 구현**

`tokenstats/kiro/report.py` — 모듈 상단 import 추가 및 `build()` 수정:

```python
"""kiro-stats 리포트 md — 표·수치·limits[]만. 인과 해석 산문 없음."""
from tokenstats.core import domain
```

`build()` 안에서 기존:

```python
    mv = stats["views"]["marker"]
    L += ["", "## 마커 분석 (단계·산출물유형)", "",
          f"- 파이프라인 run: {mv.get('n_runs', 0)}", "",
          "| 산출물유형 | 건수 | chars |", "|---|---|---|"]
```

를 다음으로 교체:

```python
    mv = stats["views"]["marker"]
    L += ["", "## 마커 분석 (단계·산출물유형)", "",
          f"- 파이프라인 run: {mv.get('n_runs', 0)}"]
    L += _stage_table(mv.get("stages", {}), stats["billing"].get("mode"))
    L += ["", "| 산출물유형 | 건수 | chars |", "|---|---|---|"]
```

그리고 모듈에 함수 추가 (`collect_limits` 아래):

```python
def _stage_table(stages: dict, mode) -> list[str]:
    """단계 구조 표 — usability REQ-001~004.

    행 순서는 기본 단계 체계 선언 순서, 체계 밖 단계는 뒤에 등장순(REQ-001).
    수치 열은 bedrock_token 모드에서만 만든다 — 다른 모드는 열 헤더 자체가
    생성되지 않아 정직 게이트(REQ-003)가 문자열 수준에서 성립한다.
    """
    if not stages:
        return ["", "- 단계 표 생략 — 마커 3개 이상인 파이프라인 대화가 없습니다"]
    schema_ids = domain.DEFAULT_STAGE_SCHEMA.ids
    ordered = [s for s in schema_ids if s in stages] + \
              [s for s in stages if s not in schema_ids]
    if mode == "bedrock_token":
        lines = ["", "| 단계 | cost_usd | out_tokens |", "|---|---|---|"]
        lines += [f"| {s} | {stages[s].get('cost_usd')} | {stages[s].get('out_tokens')} |"
                  for s in ordered]
        return lines
    return ["", "| 단계 |", "|---|"] + [f"| {s} |" for s in ordered]
```

- [ ] **Step 6: 통과 확인 + 기존 kiro 스위트 회귀 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py tests/e2e/test_kiro_stats.py tests/unit/test_kiro_report.py -v`
Expected: 전부 PASS (기존 음성통제 포함)

- [ ] **Step 7: 매트릭스 갱신 + 커밋**

requirements 문서에서 REQ-001~004 행을 `🟢 green`으로 갱신 후:

```bash
git add tokenstats/kiro/report.py tests/fixtures/kiro/build.py tests/e2e/test_usability.py tests/e2e/test_kiro_stats.py tests/unit/test_kiro_report.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(kiro): MD 리포트에 단계 표 렌더 (usability REQ-001~004)"
```

---

### Task 2: Profile.paths 필드 + name 옵셔널화

**REQ-IDs:** REQ-009, REQ-010, REQ-013(비문자열 값 AC)

**Files:**
- Modify: `tokenstats/core/profile.py`
- Create: `tests/unit/test_profile_paths.py`

**Interfaces:**
- Consumes: `tomllib`, 기존 `Profile`/`load_profile()`/`ProfileError`
- Produces: `Profile.paths: dict[str, Path]` (절대경로로 해석 완료), `name` 미지정 시 파일 stem 기본값. Task 3~4가 `profile.paths`를 소비한다.

- [ ] **Step 1: 실패하는 unit 테스트 작성**

`tests/unit/test_profile_paths.py` 신규:

```python
"""usability REQ-009/010 — [paths] 파싱, name 옵셔널화, 비문자열 값 진단."""
from pathlib import Path

import pytest

from tokenstats.core.profile import ProfileError, load_profile


def _write(tmp_path, body, name="p.toml"):
    f = tmp_path / name
    f.write_text(body)
    return f


def test_req009_paths_parsed(tmp_path):
    f = _write(tmp_path,
               'name = "x"\n[paths]\nledger = "sub/l.jsonl"\nout = "~/o.md"\n')
    prof = load_profile(str(f))
    assert prof.paths["ledger"] == (tmp_path / "sub/l.jsonl").resolve()
    assert prof.paths["out"] == Path("~/o.md").expanduser()


def test_req009_absent_paths_is_empty_dict(tmp_path):
    f = _write(tmp_path, 'name = "x"\n')
    assert load_profile(str(f)).paths == {}


def test_req009_existing_fields_unaffected(tmp_path):
    f = _write(tmp_path, 'name = "x"\ndefault_reps = [1]\n[paths]\nout = "o.md"\n')
    prof = load_profile(str(f))
    assert prof.name == "x" and prof.default_reps == [1]


def test_req010_name_optional_stem_default(tmp_path):
    f = _write(tmp_path, '[paths]\nledger = "l.jsonl"\n', name="mypaths.toml")
    prof = load_profile(str(f))
    assert prof.name == "mypaths"
    assert prof.cells == []


def test_req013_non_string_paths_value_profileerror(tmp_path):
    f = _write(tmp_path, '[paths]\nout = 123\n')
    with pytest.raises(ProfileError):
        load_profile(str(f))
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_profile_paths.py -v`
Expected: `paths` 속성 부재(AttributeError→ProfileError 랩) 및 `KeyError: 'name'` 계열로 FAIL

- [ ] **Step 3: profile.py 구현**

① `Profile` 데이터클래스에 필드 추가 (`view_groups` 줄 아래):

```python
    paths: dict = field(default_factory=dict)   # usability REQ-009 — [paths] 절대경로
```

② 모듈 함수 추가 (`builtin_names` 아래):

```python
def _paths_from_toml(raw_paths, base_dir: Path) -> dict:
    """[paths] → {key: 절대 Path}. 상대경로는 TOML 위치 기준, `~` 확장.

    usability REQ-013: 비문자열 값은 raw traceback 대신 ProfileError(exit 2 규약).
    """
    if raw_paths is None:
        return {}
    if not isinstance(raw_paths, dict):
        raise ProfileError(f"[paths] 는 테이블이어야 합니다: {raw_paths!r}")
    out = {}
    for key, value in raw_paths.items():
        if not isinstance(value, str):
            raise ProfileError(f"[paths].{key} 값이 문자열이 아닙니다: {value!r}")
        p = Path(value).expanduser()
        out[key] = p if p.is_absolute() else (base_dir / p).resolve()
    return out
```

③ `load_profile()`의 `return Profile(` 호출에서 두 곳 수정:

```python
            name=raw.get("name", path.stem), cells=cells,
```

및 `view_groups=` 줄 다음에:

```python
            paths=_paths_from_toml(raw.get("paths"), path.parent),
```

- [ ] **Step 4: 통과 확인 + 프로파일 기존 테스트 회귀**

Run: `.venv/bin/python -m pytest tests/unit/test_profile_paths.py tests/unit/test_profile.py -v`
Expected: 전부 PASS

- [ ] **Step 5: 매트릭스 갱신(REQ-009/010 🟢) + 커밋**

```bash
git add tokenstats/core/profile.py tests/unit/test_profile_paths.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(profile): [paths] 섹션 파싱 + name 옵셔널화 (usability REQ-009/010)"
```

---

### Task 3: token-stats [paths] 병합 + 빈 cells 명시

**REQ-IDs:** REQ-011, REQ-012, REQ-013

**Files:**
- Create: `tokenstats/core/cli_paths.py`
- Modify: `tokenstats/cli_token.py`
- Test: `tests/e2e/test_usability.py` (추가)

**Interfaces:**
- Consumes: `profile.paths` (Task 2), argparse `Namespace` (속성명 = paths 키: `ledger`/`runs`/`endpoints`/`sut`/`out`/`json`)
- Produces: `cli_paths.apply_profile_paths(args, profile, keys)`, `cli_paths.exit2_if_missing(args, required, prog) -> bool`. Task 4가 동일 함수를 소비한다.

- [ ] **Step 1: 실패하는 E2E 테스트 추가**

`tests/e2e/test_usability.py`에 추가:

```python
def _paths_profile(tmp_path, extra="", name="p.toml"):
    body = (f'[paths]\nledger = "{SESSION1}/run_ledger.jsonl"\n'
            f'runs = "{SESSION1}/runs"\n'
            'out = "out/r.md"\njson = "out/r.json"\n' + extra)
    f = tmp_path / name
    f.write_text(body)
    return f


def test_req011_paths_only_profile_runs(tmp_path):
    """usability REQ-011: [paths]만으로 실행 — 상대 out 은 TOML 위치 기준."""
    f = _paths_profile(tmp_path)
    p = _run("tokenstats.cli_token", ["--profile", str(f)], cwd=REPO)
    assert p.returncode == 0, p.stderr
    md = (tmp_path / "out" / "r.md").read_text()
    assert (tmp_path / "out" / "r.json").exists()
    # 빈 cells 프로파일 명시 — 조용한 생략 금지 (REQ-011 AC2)
    assert "[[cells]] 선언이 없습니다" in md
    assert "[[cells]]" in p.stderr


def test_req012_cli_args_override_paths(tmp_path):
    f = _paths_profile(tmp_path)
    cli_out = tmp_path / "cli.md"
    p = _run("tokenstats.cli_token",
             ["--profile", str(f), "--out", str(cli_out)], cwd=REPO)
    assert p.returncode == 0, p.stderr
    assert cli_out.exists()
    assert not (tmp_path / "out" / "r.md").exists()


@pytest.mark.parametrize("mod,missing", [
    ("tokenstats.cli_token", "--ledger"),
    ("tokenstats.cli_stage", "--runs"),
    ("tokenstats.cli_kiro", "--db"),
])
def test_req013_missing_paths_diagnostic_exit2(tmp_path, mod, missing):
    """usability REQ-013: 3-CLI 공통 — 누락 키 나열 + exit 2."""
    f = tmp_path / "empty.toml"
    f.write_text("[paths]\n")
    p = _run(mod, ["--profile", str(f)], cwd=tmp_path)
    assert p.returncode == 2
    assert missing in p.stderr


def test_req013_autodetect_regression(tmp_path):
    """usability REQ-013 AC2: --profile 생략 + 직접 인자 = 기존 자동탐지 그대로."""
    out = tmp_path / "r.md"
    p = _run("tokenstats.cli_token",
             ["--ledger", str(SESSION1 / "run_ledger.jsonl"),
              "--runs", str(SESSION1 / "runs"), "--out", str(out)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "자동탐지 모드" in out.read_text()
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k "req011 or req012 or req013" -v`
Expected: req011/req012/req013(cli_token·cli_stage·cli_kiro) FAIL (required 인자 에러 등). `test_req013_autodetect_regression`은 기존 동작이므로 PASS여도 정상.

- [ ] **Step 3: cli_paths.py 구현**

`tokenstats/core/cli_paths.py` 신규:

```python
"""프로파일 [paths] → argparse 병합 — usability REQ-011~015.

우선순위: CLI 인자 > [paths]. 병합·누락 검증은 자동탐지 분기 진입 이전에
수행한다 — None 경로가 autodetect 로 흘러들지 않게 (usability REQ-013).
"""
import sys


def apply_profile_paths(args, profile, keys) -> None:
    """args 의 None 인 키를 profile.paths 값으로 채운다 — CLI 인자가 우선."""
    for key in keys:
        if getattr(args, key, None) is None and key in profile.paths:
            setattr(args, key, profile.paths[key])


def exit2_if_missing(args, required, prog: str) -> bool:
    """병합 후에도 None 인 필수 키를 stderr 에 나열. True 면 호출자가 exit 2."""
    missing = [f"--{key}" for key in required if getattr(args, key) is None]
    if missing:
        print(f"{prog}: 필수 경로가 CLI 인자에도 프로파일 [paths]에도 없습니다: "
              f"{', '.join(missing)}", file=sys.stderr)
        return True
    return False
```

- [ ] **Step 4: cli_token.py 통합**

① `_parse_args`: `--ledger`/`--runs`/`--out`의 `required=True`를 삭제하고 `default=None` 유지(타입은 그대로 `type=Path`).

② import 추가:

```python
from tokenstats.core.cli_paths import apply_profile_paths, exit2_if_missing
```

③ 모듈 상수 추가 (`_AUTODETECT_NOTE` 아래):

```python
_EMPTY_CELLS_NOTE = (
    "> **프로파일에 [[cells]] 선언이 없습니다** — 셀 기반 뷰는 빈 표가 됩니다. "
    "[paths] 전용 프로파일이라면 의도된 상태이지만, 실 분석에는 [[cells]] 선언이 "
    "필요합니다.\n\n")
```

④ `main()` 재배치 — 기존 "경로 부재 for-루프"보다 **앞**에 프로파일 로드·병합·필수 검증을 둔다. 기존 `autodetect_mode = args.profile is None` 블록(경로 검사 뒤에 있던 것)을 다음으로 대체해 **경로 검사 앞으로 이동**:

```python
    # usability REQ-013: [paths] 병합·필수 검증은 경로 존재 검사·autodetect 이전.
    autodetect_mode = args.profile is None
    profile = None
    if not autodetect_mode:
        try:
            profile = load_profile(args.profile)
        except ProfileError as e:
            print(str(e), file=sys.stderr)
            return 2
        apply_profile_paths(args, profile,
                            ["ledger", "runs", "endpoints", "sut", "out", "json"])
    if exit2_if_missing(args, ["ledger", "runs", "out"], "token-stats"):
        return 2
```

그 다음 기존 경로 존재 검사 for-루프·`--runs is_dir` 검사·endpoints/ledger 파싱 검사(무변경)가 오고, 이어서 기존 프로파일 블록 자리에는 다음만 남긴다:

```python
    if autodetect_mode:
        profile = _autodetect_profile(args.runs, args.ledger)
    else:
        try:
            check_selection(profile, args.runs, profile.default_reps)
        except SelectionEmpty as e:
            print(e.diagnostic(), file=sys.stderr)
            return 2
```

⑤ 빈 cells 명시 — `if autodetect_mode: report = _AUTODETECT_NOTE + report` 직후에:

```python
    elif not profile.cells:
        # usability REQ-011: 명시 프로파일인데 셀 0건 — 조용한 빈 리포트 금지.
        report = _EMPTY_CELLS_NOTE + report
        print("프로파일에 [[cells]] 선언이 없습니다 — 셀 기반 뷰는 빈 표입니다.",
              file=sys.stderr)
```

- [ ] **Step 5: token-stats 대상 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k "req011 or req012 or (req013 and token)" -v`
Expected: PASS (stage/kiro 파라미터는 Task 4까지 FAIL — 정상)

- [ ] **Step 6: 기존 회귀 확인**

Run: `.venv/bin/python -m pytest tests -q`
Expected: Task 4 대상(req013의 stage/kiro 파라미터) 외 실패 0

- [ ] **Step 7: 매트릭스 갱신(REQ-011/012 🟢, REQ-013 🟡) + 커밋**

```bash
git add tokenstats/core/cli_paths.py tokenstats/cli_token.py tests/e2e/test_usability.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(cli): token-stats [paths] 병합 + 빈 cells 명시 (usability REQ-011~013)"
```

---

### Task 4: stage-stats·kiro-stats [paths] 적용

**REQ-IDs:** REQ-013, REQ-014, REQ-015

**Files:**
- Modify: `tokenstats/cli_stage.py`
- Modify: `tokenstats/cli_kiro.py`
- Test: `tests/e2e/test_usability.py` (추가)

**Interfaces:**
- Consumes: `cli_paths.apply_profile_paths` / `exit2_if_missing` (Task 3), `load_profile` (Task 2)
- Produces: `stage-stats` 병합 키 `runs/endpoints/sut/out/json`(필수 `runs/out`), `kiro-stats` 신규 `--profile` + 병합 키 `db/ledger/endpoints/out/json`(필수 `db/ledger/out`)

- [ ] **Step 1: 실패하는 E2E 테스트 추가**

`tests/e2e/test_usability.py`에 추가:

```python
def test_req014_stage_and_kiro_use_paths(tmp_path):
    """usability REQ-014: stage/kiro 가 자기 키만 쓰고 모르는 키는 무시."""
    conv = build.bedrock_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "kl.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    f = tmp_path / "mixed.toml"
    f.write_text(f'''[paths]
runs = "{REPO}/results/runs"
db = "{db}"
ledger = "{led}"
out = "out/r.md"
unknown_key = "ignored/anywhere"
''')
    p1 = _run("tokenstats.cli_stage",
              ["--profile", str(f), "--reps", "41", "42", "43"], cwd=tmp_path)
    assert p1.returncode == 0, p1.stderr
    assert (tmp_path / "out" / "r.md").exists()
    (tmp_path / "out" / "r.md").unlink()
    p2 = _run("tokenstats.cli_kiro", ["--profile", str(f)], cwd=tmp_path)
    assert p2.returncode == 0, p2.stderr
    assert (tmp_path / "out" / "r.md").exists()


def test_req015_kiro_profile_flag(tmp_path):
    """usability REQ-015: kiro-stats --profile 은 [paths] 해석 용도."""
    conv = build.plan_conv()
    db, led = tmp_path / "k.sqlite3", tmp_path / "l.jsonl"
    build.build_sqlite(db, [("/p/flat/rep1", conv)])
    build.build_ledger(led, [build.ledger_row(
        conversation_id=conv["conversation_id"])])
    f = tmp_path / "p.toml"
    f.write_text(f'[paths]\ndb = "{db}"\nledger = "{led}"\nout = "r.md"\n')
    p = _run("tokenstats.cli_kiro", ["--profile", str(f)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "r.md").exists()
```

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k "req014 or req015" -v` → FAIL 확인.

주의: `test_req014`의 stage-stats는 빈 cells 프로파일이라 `check_selection`이 트리비얼 통과하고 빈 표 리포트가 난다 — 이 테스트는 **[paths] 메커니즘 검증용**이며 그 사실을 테스트 독스트링이 이미 명시한다(요구사항명세 REQ-011 결정과 일관).

- [ ] **Step 2: cli_stage.py 통합**

① `--runs`/`--out` `required=True` 삭제. ② import: `from tokenstats.core.cli_paths import apply_profile_paths, exit2_if_missing`. ③ `main()` 첫 줄(`args = _parse_args(...)`) 직후에 삽입:

```python
    # usability REQ-013: [paths] 병합·필수 검증은 경로 존재 검사·autodetect 이전.
    autodetect_mode = args.profile is None
    profile = None
    if not autodetect_mode:
        try:
            profile = load_profile(args.profile)
        except ProfileError as e:
            print(str(e), file=sys.stderr)
            return 2
        apply_profile_paths(args, profile,
                            ["runs", "endpoints", "sut", "out", "json"])
    if exit2_if_missing(args, ["runs", "out"], "stage-stats"):
        return 2
```

④ 기존 경로 존재 검사 for-루프 ~ endpoints 파싱 검사는 무변경. ⑤ 그 뒤의 기존 블록(현재 라인 82~103, `autodetect_mode = args.profile is None`부터 `check_selection` except까지)을 **다음으로 통째로 교체** — `autodetect_mode`/`profile`은 ③에서 이미 계산했으므로 재선언·재로드하지 않는다:

```python
    if autodetect_mode:
        # REQ-008: --profile 없이도 동작해야 하지만, stage-stats는 어느 rep을 볼지
        # 알려줄 근거(프로파일의 default_reps)가 없다 — --reps로 명시받는다.
        if not args.reps:
            print("--profile 없이는 --reps가 필요합니다 "
                  "(자동탐지는 어느 rep을 볼지 판단할 근거가 없습니다).", file=sys.stderr)
            return 2
        profile = _autodetect_profile(args.runs, args.reps)
        reps = args.reps
    else:
        reps = args.reps or profile.default_reps
        try:
            check_selection(profile, args.runs, reps)
        except SelectionEmpty as e:
            print(e.diagnostic(), file=sys.stderr)
            return 2
```

- [ ] **Step 3: cli_kiro.py 통합**

① `_parse` — `--db`/`--ledger`/`--out`의 `required=True` 삭제, 인자 추가:

```python
    ap.add_argument("--profile", default=None,
                    help="프로파일 TOML — 이 CLI 에서는 [paths] 해석 용도만 (usability REQ-015)")
```

② import 추가:

```python
from tokenstats.core.cli_paths import apply_profile_paths, exit2_if_missing
from tokenstats.core.profile import ProfileError, load_profile
```

③ `main()` 시작부(기존 경로 검사 for-루프 앞)에:

```python
    # usability REQ-015: --profile 은 [paths] 해석 용도만 — 도메인 섹션 미적용.
    if args.profile is not None:
        try:
            profile = load_profile(args.profile)
        except ProfileError as e:
            print(str(e), file=sys.stderr)
            return 2
        apply_profile_paths(args, profile,
                            ["db", "ledger", "endpoints", "out", "json"])
    if exit2_if_missing(args, ["db", "ledger", "out"], "kiro-stats"):
        return 2
```

- [ ] **Step 4: 통과 확인 + 전체 회귀**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py tests/e2e/test_kiro_stats.py -v && .venv/bin/python -m pytest tests -q`
Expected: 전부 PASS (req013 3-CLI 파라미터 포함)

- [ ] **Step 5: 매트릭스 갱신(REQ-013/014/015 🟢) + 커밋**

```bash
git add tokenstats/cli_stage.py tokenstats/cli_kiro.py tests/e2e/test_usability.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(cli): stage/kiro [paths] 적용 + kiro --profile (usability REQ-013~015)"
```

---

### Task 5: 5개 CLI --version

**REQ-IDs:** REQ-016

**Files:**
- Create: `tokenstats/core/version.py`
- Modify: `tokenstats/cli_token.py`, `tokenstats/cli_stage.py`, `tokenstats/cli_kiro.py`, `tokenstats/cli_ledger.py`, `tokenstats/cli_narrate.py`
- Test: `tests/e2e/test_usability.py` (추가)

**Interfaces:**
- Produces: `tokenstats_version() -> str` (설치 메타데이터, 실패 시 `"unknown"`), 각 CLI `--version` → `"{prog} {version}"` 출력 후 exit 0

- [ ] **Step 1: 실패하는 테스트 추가**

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

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k req016 -v` → 5건 FAIL(exit 2) 확인.

- [ ] **Step 2: version.py + 5개 파서에 플래그**

`tokenstats/core/version.py` 신규:

```python
"""패키지 버전 조회 — usability REQ-016."""
from importlib.metadata import PackageNotFoundError, version


def tokenstats_version() -> str:
    """설치 메타데이터의 버전. 미설치 소스 실행이면 크래시 대신 'unknown'."""
    try:
        return version("tokenstats")
    except PackageNotFoundError:
        return "unknown"
```

5개 CLI 각각의 ArgumentParser 생성 직후에 동일하게 추가 (import 포함):

```python
from tokenstats.core.version import tokenstats_version
```

```python
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {tokenstats_version()}")
```

- [ ] **Step 3: 통과 확인 + 매트릭스(REQ-016 🟢) + 커밋**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k req016 -v`

```bash
git add tokenstats/core/version.py tokenstats/cli_*.py tests/e2e/test_usability.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(cli): 5개 CLI --version (usability REQ-016)"
```

---

### Task 6: tokenstats-ledger 정보손실 공존 안내

**REQ-IDs:** REQ-017, REQ-018

**Files:**
- Modify: `tokenstats/cli_ledger.py`
- Test: `tests/e2e/test_usability.py` (추가)

**Interfaces:**
- Consumes: 기존 `_collect_run_dirs`/`generate_rows` (무변경)
- Produces: 공존 감지 시 stderr 1줄(앵커 `main/total` 포함). 산출·종료코드 불변.

- [ ] **Step 1: 실패하는 테스트 추가**

```python
def _minimal_transcript_run(tmp_path, run_id):
    d = tmp_path / run_id
    d.mkdir()
    line = json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                       "message": {"id": "m1", "model": "claude-opus-4-8",
                                   "usage": {"output_tokens": 5}}})
    (d / "transcript.jsonl").write_text(line + "\n")
    return d


def test_req017_coexistence_notice(tmp_path):
    """usability REQ-017: transcript+스테이지 json 공존 → stderr 안내, 동작 불변."""
    d = _minimal_transcript_run(tmp_path, "arm-n1-r1")
    (d / "arm-n1-r1_seg00_x.json").write_text("{}")
    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--run", str(d), "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" in p.stderr
    assert led.exists()


def test_req018_transcript_only_no_notice(tmp_path):
    """usability REQ-018: 트랜스크립트형(공존 없음)은 안내 없음."""
    d = _minimal_transcript_run(tmp_path, "arm-n1-r2")
    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--run", str(d), "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" not in p.stderr


def test_req018_session1_parity_no_notice(tmp_path):
    """usability REQ-018: 세션1 계약 안 run 도 안내 없음 (parity 불변은 기존 REQ-037 테스트가 잠금)."""
    led = tmp_path / "l.jsonl"
    p = _run("tokenstats.cli_ledger",
             ["--run", str(SESSION1 / "runs" / "batched-n1-r1"),
              "--out", str(led)], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "main/total" not in p.stderr
```

Run: `-k "req017 or req018"` → req017 FAIL 확인 (req018 두 건은 처음부터 PASS여도 정상 — 음성 통제).

- [ ] **Step 2: cli_ledger.py 구현**

`main()`의 run 루프에서 `run_id = d.name` 직후에 삽입:

```python
            # usability REQ-017: transcript 와 스테이지 결과가 공존하면 transcript 를
            # 우선해 세그먼트 분해가 사라진다 — 조용히 넘기지 않고 알린다(동작 불변).
            if (d / "transcript.jsonl").exists() and list(d.glob(f"{run_id}_*.json")):
                print(f"주의: {run_id}: transcript.jsonl 과 스테이지 결과 json 이 "
                      "공존합니다 — 트랜스크립트를 우선하므로 재생성 원장은 "
                      "main/total 구조가 되고 스테이지 파일의 세그먼트 분해는 "
                      "반영되지 않습니다.", file=sys.stderr)
```

- [ ] **Step 3: 통과 + parity 회귀 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k "req017 or req018" tests/test_ledger_gen.py -v`
Expected: 전부 PASS

- [ ] **Step 4: 매트릭스 갱신(REQ-017/018 🟢) + 커밋**

```bash
git add tokenstats/cli_ledger.py tests/e2e/test_usability.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(ledger): transcript+스테이지 공존 시 정보손실 안내 (usability REQ-017/018)"
```

---

### Task 7: kiro-stats 스킬 신설 + /token-stats 스킬 갱신

**REQ-IDs:** REQ-005, REQ-019

**Files:**
- Create: `.claude/skills/kiro-stats/SKILL.md`
- Modify: `.claude/skills/token-stats/SKILL.md`
- Test: `tests/e2e/test_usability.py` (docs check 추가)

**Interfaces:**
- Produces: 에이전트 무관 kiro-stats 스킬(4단계 흐름), /token-stats의 kiro 라우팅 분기

- [ ] **Step 1: 실패하는 docs-check 테스트 추가**

```python
def test_req005_kiro_skill_exists_agent_agnostic():
    """usability REQ-005: 스킬 존재 + 프론트매터 + Claude 전용 도구명 부재."""
    text = (REPO / ".claude" / "skills" / "kiro-stats" / "SKILL.md").read_text()
    assert text.startswith("---") and "name: kiro-stats" in text
    assert "description:" in text
    for claude_only in ("AskUserQuestion", "TodoWrite", "Task tool"):
        assert claude_only not in text
    assert "macOS" in text          # DB 기본 경로의 플랫폼 한정 명시


def test_req019_token_stats_skill_updated():
    """usability REQ-019: 5종 반영 + kiro 라우팅 + [paths] 언급."""
    text = (REPO / ".claude" / "skills" / "token-stats" / "SKILL.md").read_text()
    assert "4종" not in text
    assert "kiro-stats" in text and "[paths]" in text
```

Run: `-k "req005 or req019"` → FAIL 확인.

- [ ] **Step 2: kiro-stats SKILL.md 작성**

`.claude/skills/kiro-stats/SKILL.md` 신규 — 아래 내용 그대로:

```markdown
---
name: kiro-stats
description: >
  AWS Kiro CLI 대화(SQLite)의 단계/과금/산출물 토큰·크레딧 분석. 사용자가
  "Kiro 비용 분석", "kiro-stats 돌려줘", "Kiro 대화 얼마 썼어?"라고 하면 이
  스킬을 쓴다. 어떤 스킬 호환 에이전트(Claude, Kiro, Antigravity, …)에서도
  동작하는 산문 지시서다 — 특정 에이전트 전용 도구를 요구하지 않는다.
---

# kiro-stats 분석 스킬

너는 `kiro-stats` CLI의 대화형 프런트엔드다. 원칙: 수치를 지어내지 않는다 —
CLI 산출물(md/stats.json)이 정본이고, 생략·억제된 값은 그 사유(limits)를
그대로 전달한다.

## 0. 엔진 준비

저장소 루트에서 `.venv/bin/kiro-stats --help`가 되는지 확인한다. 안 되면
README "설치" 절대로: `uv venv .venv --python 3.12 && uv pip install --python
.venv/bin/python -e ".[dev]"` (uv가 없으면 `python3.12 -m venv .venv &&
.venv/bin/pip install -e .`).

## 1. Kiro DB 위치

기본 경로는 `~/Library/Application Support/kiro-cli/data.sqlite3` — **macOS
기준**이다. 파일이 있으면 그대로 쓰고, 없거나 다른 OS라면 경로를 추측하지
말고 사용자에게 묻는다(다른 OS의 위치는 Kiro CLI 자체 설정/문서에서 확인).

## 2. 원장(run_ledger.jsonl)

분석은 원장과 대화의 조인이다. 원장이 이미 있으면 그 경로를 받는다. 없으면
사용자와 함께 분석 대상 대화의 `conversation_id`를 정해 최소 원장을 만들어
준다 — run당 한 줄, 필수 키는 `schema_version`(1), `run_id`, `variant`,
`role`("orchestrator"), `conversation_id`:

    {"schema_version": 1, "run_id": "myrun-01", "variant": "myarm",
     "role": "orchestrator", "conversation_id": "<대화 id>"}

`conversation_id` 후보는 DB에서 조회해 보여준다:
`sqlite3 <db> "SELECT conversation_id, key FROM conversations_v2 ORDER BY updated_at DESC LIMIT 10"`.

## 3. 실행

    .venv/bin/kiro-stats --db <db> --ledger <ledger> \
      --out <out.md> --json <out.json> [--endpoints <endpoints.json>]

반복 분석이면 `[paths]` 프로파일 TOML(README/docs/profile-schema.md 참고)에
경로를 넣고 `--profile`만으로 실행할 수 있다. exit 2가 나오면 stderr 진단을
그대로 보여주고 경로를 고친다.

## 4. 결과 전달

- 리포트의 **과금모드**를 먼저 알린다: `plan_credit`(토큰 미저장 — $·토큰
  열이 원래 없음), `bedrock_token`(단계별 USD 렌더), `mixed`/`unknown`(비용
  억제). 없는 열을 "0"이라고 말하지 않는다 — 그건 미측정이다.
- 단계 표·산출물 표를 2~4문장으로 요약하고 리포트 파일을 전달한다.
- `limits` 항목(EP 교차보정 비활성, 리전 서차지 미반영 등)을 한 줄씩 전달한다.
```

- [ ] **Step 3: /token-stats SKILL.md 갱신**

`.claude/skills/token-stats/SKILL.md` 세 곳 수정:

① `너는 token-stats 엔진(CLI 4종)의 대화형 프런트엔드다.` → `너는 token-stats 엔진(CLI 5종 — token-stats/stage-stats/tokenstats-ledger/tokenstats-narrate/kiro-stats)의 대화형 프런트엔드다.`

② "## 1. 대상 확인 (질문 1)" 절의 목록 끝에 항목 추가:

```markdown
- **Kiro CLI 대화** — 분석 대상이 Claude Code 트랜스크립트가 아니라 AWS Kiro
  CLI의 SQLite 대화라면, 이 스킬 대신 `.claude/skills/kiro-stats/SKILL.md`
  절차를 따른다(kiro-stats CLI 사용).
```

③ "## 4. 실행 규칙" 절 끝에 한 줄 추가:

```markdown
- 같은 데이터셋을 반복 분석하면 프로파일 TOML `[paths]` 섹션에 경로를 넣어
  `--profile`만으로 실행하게 해준다 (`docs/profile-schema.md` 참고).
```

- [ ] **Step 4: 통과 확인 + 커밋 (REQ-005는 🟡 유지 — 워크스루는 Task 9)**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -k "req005 or req019" -v`

```bash
git add .claude/skills/kiro-stats/SKILL.md .claude/skills/token-stats/SKILL.md tests/e2e/test_usability.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "feat(skills): kiro-stats 스킬 신설 + /token-stats 5종·kiro 라우팅 (usability REQ-005/019)"
```

---

### Task 8: 문서 동기화 (README·guide·profile-schema·contract)

**REQ-IDs:** REQ-006, REQ-007, REQ-008, REQ-020

**Files:**
- Modify: `README.md`, `docs/guide.md`, `docs/profile-schema.md`, `docs/stats-json-contract.md`, `.gitignore`
- Test: `tests/e2e/test_usability.py` (docs check + README 명령 재현)

**Interfaces:**
- Consumes: Task 1~7의 실제 구현 행위(문서는 구현과 일치해야 한다)
- Produces: 복붙 실행 가능한 README 첫 실행 절(출력은 미커밋 `out/` 경로), guide/스키마/계약 문서 갱신

- [ ] **Step 1: 실패하는 docs-check + 명령 재현 테스트 추가**

```python
def _bash_blocks(text, section):
    """마크다운 text 에서 `## section` 절 안의 ```bash 블록들을 반환."""
    seg = text.split(f"## {section}")[1].split("\n## ")[0]
    return [b.split("```")[0] for b in seg.split("```bash")[1:]]


def test_req007_readme_first_run_copy_pastable():
    """usability REQ-007: 첫 실행 기본 명령 2개(--sut 없음)가 그대로 exit 0.

    실 저장소 루트의 out/ 에 산출하므로 테스트가 스스로 정리한다(try/finally —
    수동 rm 에 의존하지 않는 자동 teardown).
    """
    import shutil
    blocks = _bash_blocks((REPO / "README.md").read_text(), "첫 실행")
    base = [b for b in blocks if "--sut" not in b]
    assert len(base) >= 2, "SUT 없는 기본 명령이 stage/token 각 1개 있어야 한다"
    try:
        for cmd in base[:2]:
            p = subprocess.run(["bash", "-c", cmd], cwd=REPO,
                               capture_output=True, text=True)
            assert p.returncode == 0, f"{cmd}\n{p.stderr}"
        assert (REPO / "out").exists(), "기본 명령은 미커밋 out/ 아래에 산출해야 한다"
    finally:
        shutil.rmtree(REPO / "out", ignore_errors=True)


def test_req006_guide_other_agents_and_sqlite_fix():
    text = (REPO / "docs" / "guide.md").read_text()
    assert "다른 에이전트 로그는 못 읽는다" not in text
    assert "kiro-stats" in text and "SQLite" in text
    assert "다른 에이전트" in text          # 타 에이전트에서 스킬 쓰기 절


def test_req008_guide_ledger_contract_notes():
    text = (REPO / "docs" / "guide.md").read_text()
    assert "main/total" in text             # 재생성 계약 밖(세그먼트형) 설명
    assert "동시" in text                    # 동시 실행 비안전 주의


def test_req020_docs_synced():
    assert "[paths]" in (REPO / "docs" / "profile-schema.md").read_text()
    assert ".local.toml" in (REPO / "docs" / "profile-schema.md").read_text()
    assert "kiro-stats" in (REPO / "docs" / "stats-json-contract.md").read_text()
    readme = (REPO / "README.md").read_text()
    assert "--version" in readme and "[paths]" in readme
    guide = (REPO / "docs" / "guide.md").read_text()
    assert "[paths]" in guide and "--version" in guide
```

Run: `-k "req006 or req007 or req008 or req020"` → FAIL 확인.

- [ ] **Step 2: .gitignore + README 첫 실행 절 개편**

`.gitignore`에 `out/` 추가. README "## 첫 실행" 절을 다음 구조로 재작성 — 기본 명령 2개는 `--sut` 없이 미커밋 `out/`에 산출(그대로 복붙 → exit 0), 그 아래 "SUT까지 재현" 소절에 기존 `--sut` 포함 명령(출력 `results/…`)을 이동:

````markdown
## 첫 실행

이 저장소에는 두 데이터셋의 샘플이 이미 들어 있다 — `results/`(rv3 실험)와
`results/prior-e44fa24/`(세션1 실험). 아래 두 명령은 클론 직후 그대로 복붙해
돌아간다(산출물은 미커밋 `out/` 아래):

```bash
.venv/bin/stage-stats \
  --runs results/runs \
  --endpoints results/endpoints.json \
  --profile rv3 --reps 41 42 43 \
  --out out/stage-stats.md
```

```bash
.venv/bin/token-stats \
  --ledger results/prior-e44fa24/run_ledger.jsonl \
  --runs results/prior-e44fa24/runs \
  --endpoints results/prior-e44fa24/endpoints.json \
  --profile session1 \
  --out out/token-stats.md --json out/token-stats.json
```

표준에러의 `WARNING missing: [...]`(stage-stats)은 정상이다 — 측정하지 않은
셀을 조용히 넘기지 않고 보고하는 것이다. `--sut`가 없으므로 코드크기 대비
뷰(C/C′)는 사유와 함께 생략된다(REQ-038) — 나머지는 전부 나온다.

### SUT까지 재현 (선택)

코드크기 대비 뷰까지 원문 리포트(`results/*.md`)와 동일하게 재현하려면
legacy-sut 클론(HANDOFF §2)을 준비해 아래를 실행한다:

```bash
.venv/bin/stage-stats \
  --runs results/runs \
  --endpoints results/endpoints.json \
  --sut /path/to/legacy-sut \
  --profile rv3 --reps 41 42 43 \
  --out results/stage-stats.md
.venv/bin/token-stats \
  --ledger results/prior-e44fa24/run_ledger.jsonl \
  --runs results/prior-e44fa24/runs \
  --endpoints results/prior-e44fa24/endpoints.json \
  --sut /path/to/legacy-sut \
  --profile session1 \
  --out results/token-stats.md --json results/token-stats.json
```
````

(기존 "전제조건"의 SUT 설명·종료코드 절 등 다른 절은 무변경. "첫 실행" 절의 산문 중 유지할 문장은 위 재작성에 이미 흡수돼 있다.)

- [ ] **Step 3: README 나머지 갱신**

① "## 설치" 절 끝에 한 줄: `설치 확인은 아무 CLI나 \`--version\`을 지원한다 — 예: \`.venv/bin/token-stats --version\`.`
② kiro-stats 절(“과금모드 자동 인지” 앞)에 한 줄 추가: `단계 구조 표는 MD 리포트에도 렌더되며, 비용(cost_usd)·출력토큰 열은 bedrock_token 모드에서만 붙는다.`
③ "## 새 데이터셋 쓰기" 절 끝에 추가:

```markdown
반복 실행이 잦으면 프로파일 TOML에 `[paths]` 섹션으로 경로 기본값을 선언해
`--profile`만으로 실행할 수 있다(CLI 인자가 우선, 상대경로는 TOML 위치 기준
— `docs/profile-schema.md` 참고). 로컬 경로가 담기므로 그런 프로파일은
`*.local.toml`로 두고 커밋하지 않는 것을 권장한다.
```

④ 첫머리 스킬 안내 문장에 kiro 스킬 추가: `Claude Code 안이면 /token-stats 스킬` 문장 뒤에 `(Kiro CLI 데이터는 .claude/skills/kiro-stats/SKILL.md — Kiro 등 다른 스킬 호환 에이전트에서도 쓸 수 있는 산문 지시서)` 를 덧붙인다.

- [ ] **Step 4: guide.md 갱신**

① §7 "한계"의 `- 트랜스크립트는 **Claude Code 세션 JSONL** 전용이다 — 다른 에이전트 로그는 못 읽는다.` 를 다음으로 교체:

```markdown
- `token-stats`/`stage-stats`의 트랜스크립트 입력은 **Claude Code 세션 JSONL**
  전용이다. 예외: `kiro-stats`는 AWS Kiro CLI의 **SQLite** 대화를 읽는다 —
  그 외 에이전트 로그는 못 읽는다.
```

② §2(`tokenstats-ledger`) 끝에 추가:

```markdown
> **계약 범위**: 재생성 parity 의 정본은 트랜스크립트형 run(세션1 스타일)이다.
> 하네스가 세그먼트 단위로 직접 쓴 원장(rv3 스타일 — transcript.jsonl 과
> `{run_id}_*.json` 스테이지 파일이 공존)은 재생성 계약 밖이다: 도구는
> 트랜스크립트를 우선해 main/total 구조로 낸다(실행 시 stderr 로 알려준다).
> 또한 이 도구의 원장 쓰기는 read-modify-write 라 **동시 실행에 안전하지
> 않다** — 같은 원장 파일에 병렬로 쓰지 말 것.
```

③ §4(프로파일) 끝에 추가:

```markdown
반복 분석이면 프로파일에 `[paths]` 섹션으로 경로 기본값을 선언해 `--profile`
하나로 실행할 수 있다(CLI 인자가 우선) — `docs/profile-schema.md` 참고.
```

④ 도입부(§0 앞 인용 블록 뒤)에 한 줄: `설치 확인: 다섯 CLI 모두 \`--version\`을 지원한다.`
⑤ 새 절 추가(§7 뒤):

```markdown
## 8. 다른 에이전트(Kiro 등)에서 스킬 쓰기

`.claude/skills/kiro-stats/SKILL.md`는 특정 에이전트 전용 문법이 없는 산문
지시서다. Claude Code 는 자동 발견하고, Kiro CLI 등 다른 스킬 호환
에이전트에서는 그 파일을 컨텍스트로 로드해(파일 첨부/컨텍스트 추가 등 그
제품의 방식) 같은 절차를 따르면 된다 — 구체적 로드 명령은 각 제품 문서를
따른다.
```

- [ ] **Step 5: profile-schema.md + stats-json-contract.md 갱신**

profile-schema.md — "## 도메인 설정 섹션" 앞에 새 절:

```markdown
## `[paths]` — 경로 기본값 (usability, 2026-07-26)

CLI 경로 인자의 기본값. **CLI 인자가 항상 우선**하고, 상대경로는 TOML 파일
위치 기준으로 해석하며 `~`를 확장한다. 각 CLI는 자기가 아는 키만 쓴다 —
token-stats: `ledger`/`runs`/`endpoints`/`sut`/`out`/`json`, stage-stats:
`runs`/`endpoints`/`sut`/`out`/`json`, kiro-stats: `db`/`ledger`/`endpoints`/
`out`/`json`. 값은 문자열이어야 하며 아니면 로드가 exit 2로 실패한다.

```toml
[paths]
ledger = "results/prior-e44fa24/run_ledger.jsonl"
runs   = "results/prior-e44fa24/runs"
out    = "out/token-stats.md"
```

로컬 경로가 담기므로 이 섹션이 있는 프로파일은 `*.local.toml` 이름으로 두고
커밋하지 않는 것을 권장한다. `name`은 이제 옵셔널이다 — 없으면 파일명
stem 을 쓴다. 내장 프로파일(rv3/session1)에는 `[paths]`를 넣지 않는다.
```

또한 profile-schema.md의 "## 최상위 필드" 표에서 `name` 행의 "뜻" 설명에
`(옵셔널 — 없으면 TOML 파일명 stem)` 을 덧붙인다 — `[paths]` 절만 읽지 않는
독자도 옵셔널화를 알 수 있게.

stats-json-contract.md — 문서 끝에 새 절(현행 스키마 기록 — 값 예시는 Task 1 이후의 실제 산출로 검증):

```markdown
## kiro-stats stats.json (tool="kiro-stats")

`kiro-stats --json`의 산출물. 최상위: `schema_version`(1), `tool`,
`dataset{db, ledger}`, `billing{mode, model_id?, rate_unit?, rate_multiplier?,
inferred, cost_basis}`, `views{ledger, marker}`, `warnings[]`,
`limits[{code, message}]`.

- `views.ledger.by_arm.<arm>`: `credit_median`(null 가능), `roles{}`,
  `stages{}`, `endpoints[]`, `shared_chars`, `variable_chars`, `output_chars`.
- `views.marker`: `n_runs`, `stages{<stage>: {}}` — **bedrock_token 모드에서만**
  각 단계에 `cost_usd`/`out_tokens`가 채워진다(plan_credit 은 빈 객체 — 토큰
  미저장을 0으로 뭉개지 않는 정직 게이트). `artifact_types{<kind>: {count,
  chars}}`.
- MD 리포트의 단계 표는 이 `views.marker.stages`의 렌더다(bedrock 모드에서만
  수치 열).
```

- [ ] **Step 6: 통과 확인 + out/ 정리 + 전체 회귀**

Run: `.venv/bin/python -m pytest tests/e2e/test_usability.py -v && .venv/bin/python -m pytest tests -q`
Expected: 전부 PASS (out/ 은 req007 테스트의 finally 가 스스로 정리한다)

- [ ] **Step 7: 매트릭스 갱신(REQ-006/007/008/020 🟢) + 커밋**

```bash
git add README.md docs/guide.md docs/profile-schema.md docs/stats-json-contract.md .gitignore tests/e2e/test_usability.py docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md
git commit -m "docs: 사용성 개선 문서 동기화 (usability REQ-006~008/020)"
```

---

### Task 9: 스킬 워크스루 + 전체 회귀 + 매트릭스 마감

**REQ-IDs:** REQ-005, REQ-021, REQ-022

**Files:**
- Modify: `docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md` (상태 마감 + 워크스루 기록)

**Interfaces:**
- Consumes: Task 1~8 전부

- [ ] **Step 1: 신선한 서브에이전트 워크스루 (REQ-005/022)**

프로젝트 컨텍스트를 주지 않은 새 general-purpose 서브에이전트에 다음 프롬프트로 위임하고, REQ-005의 4항목 체크리스트(① DB 경로 확인 ② 원장 확인/생성 ③ CLI 실행 exit 0 ④ 과금모드·limits 요약)로 결과를 판정한다:

> 작업 디렉터리: <worktree 경로>. 너는 이 저장소를 모른다. 먼저 아래 **한 번의** 셸 호출로 픽스처를 만들어라(셸 환경변수는 호출 사이에 유지되지 않으므로 반드시 한 호출 안에서 — 출력된 경로를 기억해 둘 것):
>
> ```bash
> bash -c 'SCRATCH=$(mktemp -d); .venv/bin/python -c "import sys; sys.path.insert(0,\"tests/fixtures/kiro\"); import build as B; import pathlib, os; S=pathlib.Path(os.environ[\"SCRATCH\"]); c=B.bedrock_conv(); B.build_sqlite(S/\"k.sqlite3\",[(\"/p\",c)]); B.build_ledger(S/\"l.jsonl\",[B.ledger_row(conversation_id=c[\"conversation_id\"])])"; echo "DB=$SCRATCH/k.sqlite3 LEDGER=$SCRATCH/l.jsonl"'
> ```
>
> 그다음은 `.claude/skills/kiro-stats/SKILL.md`만 읽고 그 절차대로, 방금 출력된 DB와 원장 경로를 분석해 리포트를 산출하고, 과금모드와 limits를 요약해 보고하라.

막히면 SKILL.md를 고치고 재시도 1회 — 수정 내용은 커밋에 포함한다.

- [ ] **Step 2: 전체 회귀 + 골든 (REQ-021)**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 실패 0 (스킵은 SUT/LLM 사유만). 이어서 기존 197개 기준 대비 실패가 없음을 확인하고, 리포트 byte-parity는 골든 테스트 통과로 갈음한다.

- [ ] **Step 3: 매트릭스 마감 + Coverage 줄 갱신 + 커밋**

REQ-005/021/022를 🟢로, Coverage 줄을 `22/22 green (100%)`으로 갱신(실측과 대조 — 불일치 시 테스트 결과가 정답).

```bash
git add docs/superpowers/requirements/2026-07-26-usability-improvements-requirements.md .claude/skills/kiro-stats/SKILL.md
git commit -m "test: 스킬 워크스루 + 회귀 green — 매트릭스 100% (usability REQ-005/021/022)"
```

---

## 완료 정의

- 요구사항명세 추적 매트릭스가 대상(Must 21 + Should 1) 기준 **100% green**이고, 각 green REQ가 실제 통과 테스트와 이름으로 대응한다.
- 전체 스위트 실패 0 (스킵 사유는 SUT 부재·LLM E2E 뿐 — 기존과 동일).
- 스킬 REQ(005/022)는 자동 E2E 불가 → 워크스루+lint 대체(요구사항명세 커버리지 규칙에 명시된 대로).
- PR 게이트(스펙 준수 리뷰 → 코드 품질 리뷰, 문서 동기화)는 이 plan 완료 후 별도로 수행한다.
