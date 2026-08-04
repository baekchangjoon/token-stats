# 세그먼테이션 3모드 + Kiro plan 근사 토큰 구현 플랜

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 세그먼테이션을 3모드(markers/rules/llm)로 일반화하고 kiro-stats에 plan 모드
근사 토큰 층(approx)을 신설한다.

**Architecture:** 새 `tokenstats/segment/` 패키지가 캐논 구간(`[{stage, start_turn,
end_turn}]`)·rules 라벨링·llm boundaries 소비를 담당하고, `tokenstats/kiro/approx_view.py`
가 approx 층을 만든다. 프로파일 `[segmentation]` 섹션이 모드를 선언하며, 새 CLI
`tokenstats-segment`가 LLM 라벨링(narrate식 기계 검증 가드)을 수행한다.

**Tech Stack:** Python 3.12 표준 라이브러리만(기존 관례). 테스트 `pytest`
(`.venv/bin/python -m pytest`).

**정본 문서:**
- design spec: `docs/superpowers/specs/2026-08-04-segmentation-design.md`
- 요구사항명세: `docs/superpowers/requirements/2026-08-04-segmentation-requirements.md`
  — 각 task의 REQ-IDs가 이 매트릭스를 가리킨다. **구현자는 두 문서를 먼저 읽는다.**

## Global Constraints

- **워크트리 고정**: 첫 행동으로 `pwd` + `git branch --show-current` 확인 —
  `worktree-segmentation` 브랜치가 아니면 STOP. `git add`는 명시 경로만. 커밋 전
  `git log -1 --format=%H`로 부모 해시 확인.
- **REQ 인용 관례**: 테스트명 `test_seg_reqNNN_*`, 주석·docstring `segmentation
  REQ-NNN` (기존 REQ-ID와 전역 충돌 방지 — requirements 문서 헤더 참조).
- **정직 게이트**: approx/llm 수치를 measured처럼 렌더 금지. approx에 `$` 환산 금지.
- **금지 토큰**: 과거 코드네임 3종(`tests/e2e/test_generalization.py`의 조합식
  denylist)을 어떤 파일에도 쓰지 않는다.
- **골든**: 의도 변경은 kiro-stats demo 골든뿐. 재생성은 실제 CLI 재실행으로 하고
  커밋 메시지에 사유 명시. 그 외 골든 diff 0.
- **exit 규약**: 설정 오류 2, 가드 위반 1, 러너 실패 3 (narrate 관례).
- 각 task 완료 시 요구사항명세 추적 매트릭스의 해당 REQ 상태를 🔴→🟡→🟢로 갱신해
  같은 커밋에 포함한다.
- **테스트 스케치 정책**: 일부 E2E 테스트는 기존 헬퍼 보일러플레이트(트랜스크립트/
  DB 생성 — `tests/e2e/test_usability.py`·`tests/e2e/test_kiro_stats.py` 관례)를
  반복하지 않기 위해 **스케치**로 제시한다. 스케치는 유효한 파이썬이다 — 시그니처는
  실제 파라미터, 본문은 docstring(단언 계약의 정본) + `raise NotImplementedError`.
  구현자는 그 파일의 기존 헬퍼 관례로 본문을 완성한다(단언 계약 변경 금지). 완전한
  코드가 제시된 테스트·모듈은 그대로 사용한다.

---

### Task 1: 캐논 구간 구조 + parse_sequence 인덱스 확장

**REQ-IDs:** REQ-001, REQ-002

**Files:**
- Create: `tokenstats/segment/__init__.py` (빈 파일)
- Create: `tokenstats/segment/canon.py`
- Modify: `tokenstats/stage/parse.py` (`parse_sequence`에 `with_indices` 옵트인)
- Test: `tests/unit/test_segment_turns.py`, `tests/unit/test_segment_canon.py`

**Interfaces:**
- Consumes: `tokenstats/stage/parse.py::parse_sequence(seq, ep_keys, profile=None)`
  — 기존 5-튜플 `(stage, target, cost, out_tokens, writes)` 리스트.
- Produces:
  - `Segment` dataclass: `stage: str`, `start_turn: int`, `end_turn: int` (1-기준,
    양끝 포함).
  - `rle_segments(labels: list) -> list[Segment]` — `labels[i]`는 캐논 시퀀스
    1-기준 턴 `i+1`의 stage(str) 또는 `None`(미귀속). 연속 동일 stage를 한 구간으로.
  - `parse_sequence(..., with_indices=True)` → 6-튜플
    `(stage, target, cost, out_tokens, writes, turn_idx)` — `turn_idx`는 그 `a`
    엔트리의 캐논 시퀀스 1-기준 인덱스(`kind:"r"` 포함해 센다, segmentation REQ-001).

- [ ] **Step 1: 실패 테스트 작성 (RLE)**

`tests/unit/test_segment_canon.py`:

```python
"""segmentation REQ-002 — 캐논 구간 구조와 RLE 어댑터."""
from tokenstats.segment.canon import Segment, rle_segments


def test_seg_req002_rle_merges_consecutive_equal_stages():
    labels = [None, "plan", "plan", "build", "build", "plan"]
    assert rle_segments(labels) == [
        Segment("plan", 2, 3), Segment("build", 4, 5), Segment("plan", 6, 6)]


def test_seg_req002_rle_all_none_is_empty():
    assert rle_segments([None, None]) == []


def test_seg_req002_rle_segments_are_monotonic_non_overlapping():
    segs = rle_segments(["a", None, "a", "b"])
    for prev, cur in zip(segs, segs[1:]):
        assert prev.end_turn < cur.start_turn
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_segment_canon.py -v`
Expected: FAIL (`ModuleNotFoundError: tokenstats.segment`)

- [ ] **Step 3: canon.py 구현**

```python
"""캐논 구간 — 세 세그먼테이션 모드의 공통 수렴 구조 (segmentation REQ-002).

턴 번호는 캐논 시퀀스(load_sequence/to_sequence 출력)의 1-기준 인덱스이며
kind:"a"/"r" 엔트리를 모두 포함해 센다 (segmentation REQ-001 — 정본은 design
spec "공유 개념" 절).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Segment:
    stage: str
    start_turn: int   # 1-기준, 포함
    end_turn: int     # 1-기준, 포함


def rle_segments(labels: list) -> list[Segment]:
    """턴별 stage 라벨 스트림(None=미귀속) → 겹침 없는 단조 구간 목록."""
    segments: list[Segment] = []
    for i, stage in enumerate(labels, start=1):
        if stage is None:
            continue
        if segments and segments[-1].stage == stage and segments[-1].end_turn == i - 1:
            segments[-1] = Segment(stage, segments[-1].start_turn, i)
        else:
            segments.append(Segment(stage, i, i))
    return segments
```

- [ ] **Step 4: 통과 확인 후 parse_sequence 인덱스 테스트 작성**

`tests/unit/test_segment_turns.py`:

```python
"""segmentation REQ-001 — 턴 번호 정본(캐논 시퀀스 1-기준, a/r 포함)."""
from tokenstats.stage.parse import parse_sequence

MARKER = 'STAGE_BEGIN plan "GLOBAL"'
SEQ = [
    {"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet",
     "blocks": [{"type": "tool_use", "name": "Bash",
                 "input": {"command": f"echo {MARKER}"}}]},          # 턴 1
    {"kind": "r", "text": MARKER},                                    # 턴 2
    {"kind": "a", "usage": {"output_tokens": 2}, "model": "sonnet",
     "blocks": []},                                                   # 턴 3
    {"kind": "r", "text": MARKER},                                    # 턴 4
    {"kind": "a", "usage": {"output_tokens": 3}, "model": "sonnet",
     "blocks": []},                                                   # 턴 5
]


def test_seg_req001_with_indices_counts_a_and_r_entries():
    turns = parse_sequence(SEQ, [], with_indices=True)
    assert [t[5] for t in turns] == [1, 3, 5]   # a 엔트리의 캐논 인덱스


def test_seg_req001_default_shape_unchanged():
    turns = parse_sequence(SEQ, [])
    assert all(len(t) == 5 for t in turns)      # 기존 호출부 무파괴
```

- [ ] **Step 5: parse_sequence 확장 구현**

`tokenstats/stage/parse.py`의 `parse_sequence`에 `with_indices: bool = False`
파라미터 추가. 루프를 `for turn_idx, e in enumerate(seq, start=1):`로 바꾸고,
`turns.append(...)` 지점에서:

```python
        row = (stage, t_target, pricing.msg_cost(e["usage"], model),
               e["usage"].get("output_tokens", 0), writes)
        turns.append(row + (turn_idx,) if with_indices else row)
```

docstring에 "segmentation REQ-001/002: with_indices=True면 각 튜플 끝에 캐논
시퀀스 1-기준 인덱스(kind:'r' 포함해 센 위치)를 덧붙인다(옵트인 — 기존 호출부
무파괴)" 한 줄 추가.

- [ ] **Step 6: 두 테스트 파일 + 기존 골든 무회귀 확인**

Run: `.venv/bin/python -m pytest tests/unit/test_segment_canon.py tests/unit/test_segment_turns.py tests/test_golden.py -v`
Expected: 전부 PASS

- [ ] **Step 7: 매트릭스 갱신(REQ-001·002 🟢) + 커밋**

```bash
git add tokenstats/segment/ tokenstats/stage/parse.py tests/unit/test_segment_canon.py tests/unit/test_segment_turns.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(segment): 캐논 구간 RLE 어댑터 + parse_sequence 인덱스 옵트인 (segmentation REQ-001/002)"
```

---

### Task 2: `[segmentation]` 프로파일 섹션 + 검증

**REQ-IDs:** REQ-010, REQ-011

**Files:**
- Modify: `tokenstats/core/domain.py` (Segmentation dataclass + from_toml)
- Modify: `tokenstats/core/profile.py` (Profile 필드 + load_profile 배선·교차 검증)
- Test: `tests/e2e/test_segmentation.py` (신설)

**Interfaces:**
- Produces:
  - `domain.Segmentation` dataclass: `mode: str = "markers"`,
    `marker_set: str | None = None`, `boundaries: Path | None = None`.
  - `domain.segmentation_from_toml(raw: dict | None, base_dir: Path) -> Segmentation`
    — 모르는 키/모순 시 `DomainConfigError`(→ exit 2). `boundaries` 상대경로는
    `base_dir`(TOML 위치) 기준 절대화.
  - `Profile.segmentation: Segmentation` 필드(기본 `Segmentation()` = markers).
  - load_profile 교차 검증: `mode=="rules"`인데 `marker_set`이
    `profile.marker_sets`에 없으면 `ProfileError`.

- [ ] **Step 1: 실패 테스트 작성**

`tests/e2e/test_segmentation.py` (CLI는 뒤 task에서 붙는다 — 여기선 로드 계약):

```python
"""segmentation REQ-010/011 — [segmentation] 선언 검증·하위호환."""
import textwrap
import pytest
from tokenstats.core.profile import ProfileError, load_profile

BASE = textwrap.dedent("""\
    n = 1
    default_reps = [1]
    [marker_sets.ms]
    rules = [{stage = "plan", cmd_contains = ["run-plan"]}]
    """)


def _write(tmp_path, body):
    p = tmp_path / "p.toml"
    p.write_text(BASE + body)
    return p


def test_seg_req011_omitted_section_defaults_to_markers(tmp_path):
    prof = load_profile(str(_write(tmp_path, "")))
    assert prof.segmentation.mode == "markers"
    assert prof.segmentation.boundaries is None


def test_seg_req010_unknown_key_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'rules'\nmarker_set = 'ms'\nbogus = 1\n")
    with pytest.raises(ProfileError, match="모르는 키"):
        load_profile(str(p))


def test_seg_req010_rules_without_marker_set_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'rules'\n")
    with pytest.raises(ProfileError, match="marker_set"):
        load_profile(str(p))


def test_seg_req010_rules_with_undefined_marker_set_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'rules'\nmarker_set = 'nope'\n")
    with pytest.raises(ProfileError, match="nope"):
        load_profile(str(p))


def test_seg_req010_llm_without_boundaries_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'llm'\n")
    with pytest.raises(ProfileError, match="boundaries"):
        load_profile(str(p))


def test_seg_req010_boundaries_resolved_relative_to_toml(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'llm'\nboundaries = 'b.json'\n")
    prof = load_profile(str(p))
    assert prof.segmentation.boundaries == (tmp_path / "b.json").resolve()


def test_seg_req010_bad_mode_exit2(tmp_path):
    p = _write(tmp_path, "[segmentation]\nmode = 'auto'\n")
    with pytest.raises(ProfileError, match="mode"):
        load_profile(str(p))
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_segmentation.py -v`
Expected: FAIL (`Profile has no attribute 'segmentation'` 계열)

- [ ] **Step 3: domain.py 구현**

`tokenstats/core/domain.py` 끝(마커셋 절 아래)에 추가:

```python
# ---------------------------------------------------------------- 세그먼테이션 (③)

_SEGMENTATION_ALLOWED_KEYS = {"mode", "marker_set", "boundaries"}
_SEGMENTATION_MODES = ("markers", "rules", "llm")


@dataclass(frozen=True)
class Segmentation:
    """단계 귀속 모드 선언 (segmentation REQ-010) — 생략 시 markers(현행)."""
    mode: str = "markers"
    marker_set: str | None = None
    boundaries: "Path | None" = None


def segmentation_from_toml(raw: dict | None, base_dir) -> Segmentation:
    from pathlib import Path
    if not raw:
        return Segmentation()
    unknown = sorted(set(raw) - _SEGMENTATION_ALLOWED_KEYS)
    if unknown:
        raise DomainConfigError(
            f"[segmentation] 모르는 키: {unknown} — 허용: {sorted(_SEGMENTATION_ALLOWED_KEYS)}")
    mode = raw.get("mode", "markers")
    if mode not in _SEGMENTATION_MODES:
        raise DomainConfigError(
            f"[segmentation] mode '{mode}' — 허용: {_SEGMENTATION_MODES}")
    marker_set = raw.get("marker_set")
    boundaries = raw.get("boundaries")
    if mode == "rules" and not marker_set:
        raise DomainConfigError("[segmentation] mode='rules'는 marker_set이 필수입니다")
    if mode == "llm" and not boundaries:
        raise DomainConfigError("[segmentation] mode='llm'은 boundaries가 필수입니다")
    bpath = None
    if boundaries is not None:
        if not isinstance(boundaries, str):
            raise DomainConfigError(f"[segmentation] boundaries는 문자열: {boundaries!r}")
        p = Path(boundaries).expanduser()
        bpath = p if p.is_absolute() else (Path(base_dir) / p).resolve()
    return Segmentation(mode=mode, marker_set=marker_set, boundaries=bpath)
```

(파일 상단에 `from pathlib import Path`를 이미 안 쓰고 있으므로 함수 내 지역
import 대신 상단 import를 추가해도 된다 — 스타일은 파일 관례를 따른다.)

- [ ] **Step 4: profile.py 배선**

`Profile`에 `segmentation: domain.Segmentation = domain.Segmentation()` 필드 추가.
`load_profile`의 Profile 생성에
`segmentation=domain.segmentation_from_toml(raw.get("segmentation"), path.parent)`
추가하고, 생성 직후 교차 검증:

```python
        prof = Profile(...)
        seg = prof.segmentation
        if seg.mode == "rules" and seg.marker_set not in prof.marker_sets:
            raise ProfileError(
                f"[segmentation] marker_set '{seg.marker_set}' 이 [marker_sets]에 "
                f"없습니다 (사용 가능: {sorted(prof.marker_sets)})")
        return prof
```

- [ ] **Step 5: 통과 + 전체 무회귀 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_segmentation.py tests/test_golden.py -q`
Expected: PASS (REQ-011 하위호환은 기존 골든 green이 잠근다)

- [ ] **Step 6: 매트릭스 갱신(REQ-010·011 🟢) + 커밋**

```bash
git add tokenstats/core/domain.py tokenstats/core/profile.py tests/e2e/test_segmentation.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(profile): [segmentation] 섹션 선언·검증 (segmentation REQ-010/011)"
```

---

### Task 3: MarkerRule 확장 어휘 + 뷰 A 캐논 통일

**REQ-IDs:** REQ-012, REQ-013, REQ-015 (+ REQ-001의 뷰 A 소비자 통일)

**Files:**
- Modify: `tokenstats/core/domain.py` (`MarkerRule` 필드·`matches` 시그니처,
  `marker_sets_from_toml` 파싱·검증)
- Modify: `tokenstats/views/a_stage.py` (`_segment_session` — include_tool_results
  통일 + 새 시그니처 호출)
- Test: `tests/e2e/test_segmentation.py` (추가), 기존 골든

**Interfaces:**
- Produces: `MarkerRule` 확장 필드 `tool_names: tuple = ()`,
  `cmd_regex: str | None = None`, `subagent_boundary: bool = False`,
  `after_turn: int | None = None`. 새 시그니처:
  `matches(self, cmd: str, path: str, tool_name: str = "", turn_idx: int = 0) -> bool`
  — 경계 술어 의미: `subagent_boundary`는 `tool_name == "Task"`에서,
  `after_turn=N`은 `turn_idx == N + 1`에서만 참(구간 여는 트리거, 재매칭 없음).
- Consumes: Task 1의 캐논 인덱스 정의.

- [ ] **Step 1: 실패 테스트 작성**

`tests/e2e/test_segmentation.py`에 추가:

```python
from tokenstats.core.domain import MarkerRule, marker_sets_from_toml


def test_seg_req012_tool_names_and_cmd_regex_match():
    r1 = MarkerRule(stage="s", tool_names=("Task",))
    assert r1.matches("", "", tool_name="Task", turn_idx=5)
    assert not r1.matches("", "", tool_name="Bash", turn_idx=5)
    r2 = MarkerRule(stage="s", cmd_regex=r"pytest\s+-k")
    assert r2.matches("pytest -k foo", "", tool_name="Bash", turn_idx=1)
    assert not r2.matches("pytest", "", tool_name="Bash", turn_idx=1)


def test_seg_req013_boundary_predicates_fire_once():
    r = MarkerRule(stage="verify", after_turn=4)
    assert not r.matches("", "", turn_idx=4)
    assert r.matches("", "", turn_idx=5)          # N+1에서 1회
    assert not r.matches("", "", turn_idx=6)      # 이후 재매칭 없음
    sb = MarkerRule(stage="delegate", subagent_boundary=True)
    assert sb.matches("", "", tool_name="Task", turn_idx=9)
    assert not sb.matches("", "", tool_name="Write", turn_idx=9)


def test_seg_req012_toml_parsing_and_validation(tmp_path):
    sets = marker_sets_from_toml({"m": {"rules": [
        {"stage": "a", "tool_names": ["Task"]},
        {"stage": "b", "cmd_regex": "x+", "after_turn": 3},
    ]}})
    assert sets["m"].rules[0].tool_names == ("Task",)
    assert sets["m"].rules[1].after_turn == 3
    import pytest as _pytest
    from tokenstats.core.domain import DomainConfigError
    with _pytest.raises(DomainConfigError, match="cmd_regex"):
        marker_sets_from_toml({"m": {"rules": [{"stage": "a", "cmd_regex": "("}]}})
    with _pytest.raises(DomainConfigError, match="after_turn"):
        marker_sets_from_toml({"m": {"rules": [{"stage": "a", "after_turn": -1}]}})
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_segmentation.py -v -k "req012 or req013"
`
Expected: FAIL (unexpected keyword `tool_names` 계열)

- [ ] **Step 3: MarkerRule 확장 구현**

`domain.py`의 `MarkerRule`을 다음으로 교체:

```python
@dataclass(frozen=True)
class MarkerRule:
    """도구 호출 → 구간 귀속 규칙 (segmentation REQ-012/013).

    멤버십 술어(cmd_contains/path_contains/path_suffix/path_regex/tool_names/
    cmd_regex)는 턴 내용, 경계 술어(subagent_boundary/after_turn)는 턴 위치·
    이벤트가 근거다. 경계 술어는 경계 턴에서만 참(구간 여는 트리거 — "이후
    전부"가 아니다). 나열된 술어 중 하나라도 맞으면 매칭(기존 OR 의미 유지)."""
    stage: str
    cmd_contains: tuple = ()
    path_contains: tuple = ()
    path_suffix: tuple = ()
    path_regex: str | None = None
    tool_names: tuple = ()
    cmd_regex: str | None = None
    subagent_boundary: bool = False
    after_turn: int | None = None

    def matches(self, cmd: str, path: str, tool_name: str = "",
                turn_idx: int = 0) -> bool:
        return (any(s in cmd for s in self.cmd_contains)
                or any(s in path for s in self.path_contains)
                or any(path.endswith(s) for s in self.path_suffix)
                or bool(self.path_regex and re.search(self.path_regex, path))
                or tool_name in self.tool_names
                or bool(self.cmd_regex and re.search(self.cmd_regex, cmd))
                or (self.subagent_boundary and tool_name == "Task")
                or (self.after_turn is not None and turn_idx == self.after_turn + 1))
```

`marker_sets_from_toml`의 rule 생성에 새 키 파싱·검증 추가:

```python
            if r.get("cmd_regex"):
                try:
                    re.compile(r["cmd_regex"])
                except re.error as e:
                    raise DomainConfigError(
                        f"[marker_sets.{name}] cmd_regex 컴파일 실패: {e}") from e
            after_turn = r.get("after_turn")
            if after_turn is not None and (
                    not isinstance(after_turn, int) or isinstance(after_turn, bool)
                    or after_turn < 0):
                raise DomainConfigError(
                    f"[marker_sets.{name}] after_turn은 0 이상 정수: {after_turn!r}")
            rules.append(MarkerRule(
                stage=r["stage"],
                cmd_contains=_str_list(r.get("cmd_contains", []), f"{ctx}.cmd_contains"),
                path_contains=_str_list(r.get("path_contains", []), f"{ctx}.path_contains"),
                path_suffix=_str_list(r.get("path_suffix", []), f"{ctx}.path_suffix"),
                path_regex=r.get("path_regex"),
                tool_names=_str_list(r.get("tool_names", []), f"{ctx}.tool_names"),
                cmd_regex=r.get("cmd_regex"),
                subagent_boundary=bool(r.get("subagent_boundary", False)),
                after_turn=after_turn))
```

- [ ] **Step 4: 뷰 A 캐논 통일 (a_stage.py)**

`_segment_session`을 수정 — 로드를 `include_tool_results=True`로 바꾸고, 캐논
인덱스로 순회하되 `kind:"r"` 엔트리는 라벨 탐지·집계에서 건너뛴다(집계 행위
불변, 턴 번호만 캐논 통일 — segmentation REQ-001/015):

```python
def _segment_session(runs: Path, run_id: str, rules, pricing,
                     initial="탐색/분석(마커 이전)"):
    """단일 세션 트랜스크립트를 마커 기반으로 구간 귀속. stage -> [cost, out_tokens].

    segmentation REQ-001: 시퀀스를 include_tool_results=True(캐논)로 로드해 턴
    번호가 stage CLI 경로와 같은 물리적 턴을 가리키게 한다. r 엔트리는 집계에서
    제외한다(기존 행위 불변 — 골든 잠금)."""
    per = defaultdict(lambda: [0.0, 0])
    seq = load_sequence(Path(runs) / run_id / "transcript.jsonl", include_tool_results=True)
    if seq is None:
        return None
    marked = []
    for turn_idx, entry in enumerate(seq, start=1):
        # 매 턴 최소 1회 규칙 평가 — tool_use 없는 a 턴·r 턴에서도 경계 술어
        # (after_turn/subagent_boundary)가 평가돼야 한다. Task 4 label_turns와
        # 동일 패턴(안 그러면 경계 턴이 r 턴일 때 조용히 미매칭 — 리뷰 F-I1).
        stage = None
        calls = [("", "", "")]
        if entry["kind"] == "a":
            tool_calls = [(b.get("input", {}).get("command", "") or "",
                           b.get("input", {}).get("file_path", "") or "",
                           b.get("name", "") or "")
                          for b in entry["blocks"] if b.get("type") == "tool_use"]
            calls = tool_calls or calls
        for rule in rules:
            if any(rule.matches(cmd, path, tool_name=tool, turn_idx=turn_idx)
                   for cmd, path, tool in calls):
                stage = rule.stage
                break
        marked.append(stage)
    resolved, nxt = [None] * len(seq), None
    for i in range(len(seq) - 1, -1, -1):
        nxt = marked[i] or nxt
        resolved[i] = nxt
    last = initial
    for i in range(len(seq)):
        resolved[i] = resolved[i] or last
        last = resolved[i]
    for entry, stage in zip(seq, resolved):
        if entry["kind"] != "a":
            continue
        model = pricing.resolve(entry["model"])
        per[stage][0] += pricing.msg_cost(entry["usage"], model)
        per[stage][1] += entry["usage"].get("output_tokens", 0)
    return per
```

- [ ] **Step 5: 교차 경로 테스트 추가 (REQ-015 3번째 GWT)**

`tests/e2e/test_segmentation.py`에 — demo 데이터의 한 run에 대해
`after_turn=N` 규칙이 `_segment_session`과 `parse_sequence(..., with_indices=True)`
양쪽에서 같은 물리적 턴을 가리키는지:

```python
def test_seg_req015_after_turn_boundary_on_r_turn_same_across_paths(tmp_path):
    """경계 턴이 r(도구 결과) 턴이어도 뷰 A와 rules 경로가 같은 물리적 턴에서 구간을 연다.

    단언 계약(스케치 — Global Constraints 정책 참조):
    ① tests/e2e/test_usability.py의 트랜스크립트 생성 헬퍼 관례로 tmp_path에
       a(tool_use)–r–a 3턴 transcript.jsonl run을 만든다(캐논 턴 1·2·3).
    ② after_turn=1 규칙(→ 경계 턴 2 = r 턴)으로:
       (a) views.a_stage._segment_session 결과 dict에 그 stage 키가 존재하고
       (b) segment.rules.label_turns가 같은 캐논 시퀀스에서 턴 2에 그 stage
           라벨을 연다(labels[1] == stage)
    를 단언한다 — 두 경로의 물리적 턴 일치(REQ-001/015)와 'tool_use 없는 턴에서도
    규칙 평가' 회귀를 함께 잠근다.
    """
    raise NotImplementedError("스케치 — 위 단언 계약대로 기존 헬퍼로 완성")
```

- [ ] **Step 6: 통과 + 골든 무회귀 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_segmentation.py tests/test_golden.py tests/test_stats_json.py -q`
Expected: PASS (뷰 A 행위 불변 — 골든이 잠금)

- [ ] **Step 7: 매트릭스 갱신(REQ-012·013·015 🟢) + 커밋**

```bash
git add tokenstats/core/domain.py tokenstats/views/a_stage.py tests/e2e/test_segmentation.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(marker-sets): 확장 어휘(멤버십·경계 술어) + 뷰 A 캐논 턴 통일 (segmentation REQ-012/013/015)"
```

---

### Task 4: rules 평가 알고리즘 + stage CLI 소비

**REQ-IDs:** REQ-014

**Files:**
- Create: `tokenstats/segment/rules.py`
- Modify: `tokenstats/stage/parse.py` (rules 모드 진입점 `parse_sequence_rules` +
  `parse_run` 내부 mode 분기)
- Modify: `tokenstats/kiro/marker_view.py` (mode=rules 분기)
- 참고(편집 없음): `tokenstats/stage/render.py:46` — `parse_run` 유일 호출부.
  분기는 parse.py의 `parse_run` 안에 들어가므로 render.py는 건드리지 않는다.
- Test: `tests/e2e/test_segmentation.py` (추가)

**Interfaces:**
- Produces:
  - `tokenstats/segment/rules.py::label_turns(seq, marker_set) -> list`
    — 캐논 시퀀스 전체(len(seq) 길이)의 턴별 stage 라벨(None=미귀속). 알고리즘:
    턴마다 규칙을 **선언 순서**로 평가해 첫 매칭 stage를 라벨로; `a` 엔트리는
    blocks의 각 tool_use에 대해 `(cmd, path, tool_name, turn_idx)`로, `r` 엔트리는
    `("", "", "", turn_idx)`로 평가(경계 술어 after_turn이 r 턴에도 걸릴 수 있음).
    무매칭 턴은 직전 라벨 전방 귀속, 첫 라벨 이전은 None.
  - `parse.py::parse_sequence_rules(seq, ep_keys, profile) -> list` — label_turns +
    기존 5-튜플 형태(`(stage, target, cost, out_tokens, writes)`, target은 write
    슬러그 보정만, 마커 없음)로 `a` 엔트리만 산출. **마커≥3 임계 없음**(rules
    모드는 마커 불요). 미귀속(None) 턴 stage는 `"미귀속"`.
- Consumes: Task 1 `rle_segments`, Task 3 `MarkerRule.matches`.

- [ ] **Step 1: 실패 테스트 작성**

```python
def _mk_seq():
    def a(tool=None, cmd="", path=""):
        blocks = ([{"type": "tool_use", "name": tool,
                    "input": {"command": cmd, "file_path": path}}] if tool else [])
        return {"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet",
                "blocks": blocks}
    return [a(),                                  # 1: 미귀속(첫 라벨 전)
            a("Bash", cmd="run-plan"),            # 2: plan (cmd_contains)
            a(),                                  # 3: 전방 귀속 plan
            a("Task"),                            # 4: delegate (subagent_boundary)
            a("Write", path="src/x.java"),        # 5: build (path_suffix)
            a()]                                  # 6: 전방 귀속 build


def test_seg_req014_declaration_order_first_match_and_forward_fill():
    from tokenstats.core.domain import MarkerRule, MarkerSet
    from tokenstats.segment.rules import label_turns
    ms = MarkerSet(rules=(
        MarkerRule(stage="plan", cmd_contains=("run-plan",)),
        MarkerRule(stage="delegate", subagent_boundary=True),
        MarkerRule(stage="build", path_suffix=(".java",)),
    ), order=("plan", "delegate", "build"))
    assert label_turns(_mk_seq(), ms) == \
        [None, "plan", "plan", "delegate", "build", "build"]


def test_seg_req014_declaration_order_wins_on_conflict():
    from tokenstats.core.domain import MarkerRule, MarkerSet
    from tokenstats.segment.rules import label_turns
    # 턴 4(Task)에 경계 술어와 멤버십 술어가 동시에 맞음 — 선언 순서가 우선
    ms = MarkerSet(rules=(
        MarkerRule(stage="first", tool_names=("Task",)),
        MarkerRule(stage="second", subagent_boundary=True),
    ), order=("first", "second"))
    labels = label_turns(_mk_seq(), ms)
    assert labels[3] == "first"
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_segmentation.py -k req014 -v`
Expected: FAIL (모듈 없음)

- [ ] **Step 3: rules.py 구현**

```python
"""rules 모드 — 선언 규칙의 결정적 턴 라벨링 (segmentation REQ-014).

알고리즘: 턴마다 규칙을 선언 순서로 평가, 첫 매칭 stage가 라벨(멤버십·경계 동시
매칭도 선언 순서가 유일한 우선순위). 무매칭 턴은 직전 라벨 전방 귀속, 첫 라벨
이전은 None(미귀속). 결과 스트림은 canon.rle_segments로 캐논 구간이 된다.
"""


def label_turns(seq, marker_set) -> list:
    labels = []
    for turn_idx, e in enumerate(seq, start=1):
        stage = None
        calls = [("", "", "")]
        if e["kind"] == "a":
            tool_calls = [(b.get("input", {}).get("command", "") or "",
                           b.get("input", {}).get("file_path", "") or "",
                           b.get("name", "") or "")
                          for b in e["blocks"] if b.get("type") == "tool_use"]
            calls = tool_calls or calls
        for rule in marker_set.rules:
            if any(rule.matches(cmd, path, tool_name=tool, turn_idx=turn_idx)
                   for cmd, path, tool in calls):
                stage = rule.stage
                break
        labels.append(stage)
    resolved, last = [], None
    for s in labels:
        last = s or last
        resolved.append(last)
    return resolved
```

- [ ] **Step 4: parse_sequence_rules + CLI 배선**

`tokenstats/stage/parse.py`에 추가:

```python
def parse_sequence_rules(seq, ep_keys, profile):
    """rules 모드 턴 목록 — 마커 대신 [marker_sets] 규칙 라벨 (segmentation REQ-014).

    반환 형태는 parse_sequence와 동일한 5-튜플 리스트(하류 렌더 재사용). 마커≥3
    임계는 적용하지 않는다 — rules 모드는 마커가 없는 데이터가 전제다."""
    from tokenstats.segment.rules import label_turns
    marker_set = profile.marker_sets[profile.segmentation.marker_set]
    labels = label_turns(seq, marker_set)
    classify_stage, pricing = profile.classify_stage, profile.pricing
    turns = []
    for e, stage in zip(seq, labels):
        if e["kind"] != "a":
            continue
        writes = []
        for b in e["blocks"]:
            if b.get("type") == "tool_use" and b.get("name") in ("Write", "Edit"):
                inp = b.get("input", {})
                p = inp.get("file_path", "")
                sz = len(inp.get("content") or inp.get("new_string") or "")
                writes.append((classify_stage.classify(p), sz, p))
        t_target = "GLOBAL"
        for kind, _, p in writes:
            if kind in ("SQL", "TestCode", "Spec(template)"):
                m = match_ep_by_slug(p, ep_keys)
                if m:
                    t_target = m
                    break
        model = pricing.resolve(e["model"])
        turns.append((stage or "미귀속", t_target,
                      pricing.msg_cost(e["usage"], model),
                      e["usage"].get("output_tokens", 0), writes))
    return turns
```

`parse_run`이 `profile.segmentation.mode == "rules"`면 `parse_sequence_rules`를
쓰도록 분기(profile이 None이 아닐 때만 — 분기는 parse.py 안, render.py 편집
없음). `kiro/marker_view.py::build`도 동일 분기 — mode=rules면 `parse_sequence`
대신 `parse_sequence_rules(seq, ep_keys, kiro_profile)` 사용(마커 임계·
schema_mismatch 재파싱 로직은 rules 모드에서 건너뜀).

**리포트/JSON의 모드·라벨 병기는 이 task 범위가 아니다** — Task 10 Step 1이
전담한다(골든 재생성과 함께). 여기서는 분기·함수만 넣는다.

- [ ] **Step 5: E2E — 확장 어휘 4종이 얽힌 rules 모드 픽스처**

`tests/e2e/test_segmentation.py`에 tmp run 디렉터리를 만들어 stage-stats를
서브프로세스로 실행하는 테스트(기존 E2E 관례 — `tests/e2e/test_usability.py`의
서브프로세스 패턴 참조). 프로파일: `[segmentation] mode="rules"` + 4종 어휘
규칙. 단언: 리포트에 규칙이 예측한 단계 행 존재 + exit 0:

```python
def test_seg_req014_rules_mode_e2e_stage_stats(tmp_path):
    """rules 모드 E2E (스케치 — Global Constraints 정책 참조).

    단언 계약: run-plan(Bash) → Task → .java write 순의 3턴 transcript.jsonl run과
    [segmentation] mode="rules" 프로파일(TOML)을 tmp_path에 만들고 stage-stats를
    서브프로세스로 실행 — exit 0이며 리포트에 plan·delegate·build 단계 행이
    알고리즘 예측 순서로 존재함을 단언한다. 보일러플레이트는
    tests/e2e/test_usability.py의 run 디렉터리 생성 헬퍼 관례를 재사용한다.
    """
    raise NotImplementedError("스케치 — 위 단언 계약대로 기존 헬퍼로 완성")
```

- [ ] **Step 6: 통과 + 전체 무회귀**

Run: `.venv/bin/python -m pytest tests/e2e/test_segmentation.py tests/test_golden.py -q`
Expected: PASS

- [ ] **Step 7: 매트릭스 갱신(REQ-014 🟢) + 커밋**

```bash
git add tokenstats/segment/rules.py tokenstats/stage/parse.py tokenstats/kiro/marker_view.py tests/e2e/test_segmentation.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(segment): rules 모드 결정적 라벨링 + stage/kiro 소비 (segmentation REQ-014)"
```

---

### Task 5: Kiro approx 층 (픽스처 확장 → 계산 → 렌더·JSON)

**REQ-IDs:** REQ-003, REQ-004, REQ-005, REQ-006, REQ-007, REQ-008, REQ-009, REQ-026(픽스처 절반)

**Files:**
- Modify: `tokenstats/core/kiro_cost.py` (`KIRO_CONTEXT_WINDOW = 1_000_000`)
- Create: `tokenstats/kiro/approx_view.py`
- Modify: `tokenstats/kiro/stats_json.py` (approx 파라미터), `tokenstats/kiro/report.py`
  (approx 절 렌더), `tokenstats/cli_kiro.py` (배선 + stderr 생략 사유)
- Modify: `tests/fixtures/kiro/build.py` (`plan_conv()` 가산 확장)
- Modify: `tokenstats/core/kiro.py` (모듈 docstring 필드 인벤토리 — REQ-025 일부 선반영)
- Test: `tests/e2e/test_kiro_stats.py` (추가)

**Interfaces:**
- Produces: `approx_view.build(conversations, profile=None, ep_keys=()) -> dict`:
  - 렌더 가능 시: `{"rendered": True, "attribution": "approx", "assumptions":
    {"basis": [...], "window_sources": {"model_info": n, "fallback_constant": n},
    "fallback_window": 1000000}, "n_conversations": n, "stages": {stage: ROW},
    "unattributed": ROW, "total": ROW}` — ROW =
    `{"approx_context_tokens_delta": int, "response_size_sum": int,
    "n_turns": int, "n_context_shrink": int}`.
  - 근거 필드 전무 시: `{"rendered": False, "reason": "..."}`.
- 계산(REQ-004): `ctx_k = round(cup_k / 100 * W)`, `Δ_i = ctx_i − ctx_{i−1}`,
  `ctx_0 = 0`; 양수 Δ만 합산, 음수 건수는 n_context_shrink.
- W(REQ-003): 대화별 `model_info.context_window_tokens`(양의 int) 우선, 아니면
  `KIRO_CONTEXT_WINDOW`.
- 적용 범위(REQ-006): `usage_or_none(rm) is None`인 턴만.
- 단계 귀속(REQ-007): 대화별 캐논 구간 — mode=markers면
  `parse_sequence(seq, ep_keys, profile, with_indices=True)` 결과에서 턴별 stage
  라벨 스트림 구성(캐논 길이만큼, a 턴 위치에 stage) → `rle_segments`;
  mode=rules면 `label_turns`; mode=llm이면 Task 8의 소비 경로. 구간 밖 턴은
  `unattributed`.

- [ ] **Step 1: plan_conv() 가산 확장 (REQ-026 전반부)**

`tests/fixtures/kiro/build.py`의 `plan_conv()`를 다음으로 교체 — `_conv`/`_rm`/
`_build_history`는 **건드리지 않고** 반환된 conv를 후처리한다(스레딩 불요,
가산 안전):

```python
def plan_conv(with_null_tokens=True, *, marker_name="STAGE_BEGIN",
              context_usage=None):
    """plan_credit 모드 대화 (model_info.rate_unit="Credit", model_id="auto").

    (기존 docstring 유지) + segmentation REQ-003/004/026: 각 history entry의
    request_metadata에 근사 토큰 근거 필드를 결정적으로 부여한다 —
    k번째 entry(0-기준)에 context_usage_percentage = 1.1 + 0.1*k,
    response_size = 40 + 10*k. context_usage 리스트를 주면 history를 그 길이로
    절단하고 그 값들을 순서대로 쓴다(음수 Δ 픽스처 등).
    """
    mode = "plan_credit" if with_null_tokens else "plan_credit_debug_filled"
    conv = _conv(mode, "auto", "Credit", marker_name=marker_name)
    hist = conv["history"]
    if context_usage is not None:
        del hist[len(context_usage):]
    for k, h in enumerate(hist):
        cup = context_usage[k] if context_usage is not None else 1.1 + 0.1 * k
        h["request_metadata"]["context_usage_percentage"] = cup
        h["request_metadata"]["response_size"] = 40 + 10 * k
    return conv
```

(주: 기본 히스토리는 `_STAGE_PLAN` 4단계 + 종료 턴 = **5 entry**다.
`context_usage=[1.1, 1.2, 1.3]`처럼 3원소를 주면 3 entry로 절단된다 — REQ-003/
004 테스트의 "3턴" 전제는 이 절단으로 만든다.) 실행 후 **전체 스위트로 가산
안전성 확인**:

Run: `.venv/bin/python -m pytest -q`
Expected: 403 passed 유지 (기존 소비자는 특정 키만 읽으므로)

- [ ] **Step 2: 실패 테스트 작성 (approx 핵심 계약)**

`tests/e2e/test_kiro_stats.py`에 추가 (기존 파일의 kiro-stats 서브프로세스 실행
헬퍼·픽스처 DB 생성 패턴 재사용):

```python
# 아래 8개는 스케치다(Global Constraints 정책) — docstring의 단언 계약이 정본이고,
# DB/원장 보일러플레이트는 test_kiro_stats.py의 기존 헬퍼 관례를 재사용한다.

def test_seg_req003_req004_window_source_and_delta_math(tmp_path):
    """plan_conv(context_usage=[1.1, 1.2, 1.3]) 1개로 kiro-stats --json 실행.
    W=1_000_000(model_info) → ctx=[11000,12000,13000], Δ=[11000,1000,1000].
    단언: approx.total.approx_context_tokens_delta == 13000,
    assumptions.window_sources == {"model_info": 1, "fallback_constant": 0}."""
    raise NotImplementedError

def test_seg_req004_negative_delta_shrink(tmp_path):
    """context_usage=[2.0, 1.0, 1.5] → Δ=[20000, -10000, +5000].
    단언: total.approx_context_tokens_delta == 25000, total.n_context_shrink == 1."""
    raise NotImplementedError

def test_seg_req005_response_size_raw_sum_no_token_conversion(tmp_path):
    """단언: approx.total.response_size_sum == 픽스처 합(40+50+60=150, 3턴 절단 시),
    JSON 전체에 response_size의 토큰 환산 파생 키("*_tokens" 형태) 없음."""
    raise NotImplementedError

def test_seg_req006_bedrock_only_no_approx_block(tmp_path):
    """bedrock_conv만 → stats.json에 "approx" 키 자체가 없음 + 리포트에 근사 절 없음."""
    raise NotImplementedError

def test_seg_req006_mixed_dataset_no_cross_contamination(tmp_path):
    """bedrock 1 + plan 1 혼재(S-17): measured 층 수치는 bedrock-only 실행과 동일,
    approx 층 수치는 plan-only 실행과 동일 — 상호 혼입 0."""
    raise NotImplementedError

def test_seg_req008_render_and_omission_3faces(tmp_path):
    """(a) plan: 리포트에 근사 토큰 절 + 절 안 "$" 0건 + 라벨·창 소스 문구.
    (b) cup 전부 부재 plan(직접 조립한 conv): exit 0 + 리포트·stderr·JSON 3면 사유."""
    raise NotImplementedError

def test_seg_req009_json_separation_and_attribution(tmp_path):
    """단언: 최상위 approx 블록, approx["attribution"] == "approx",
    views.marker/views.ledger 서브트리에 approx_* 키 0건."""
    raise NotImplementedError

def test_seg_req007_stage_rows_follow_markers_and_unattributed(tmp_path):
    """plan_conv는 마커 echo 포함 → markers 경계 기준 단계 행(plan/build/verify)
    생성 + 마커 이전 턴의 approx가 unattributed 행에 합산됨(S-16 기본 경로)."""
    raise NotImplementedError
```

- [ ] **Step 3: 실패 확인**

Run: `.venv/bin/python -m pytest tests/e2e/test_kiro_stats.py -k seg_req -v`
Expected: FAIL

- [ ] **Step 4: approx_view.py 구현**

```python
"""approx 층 — plan 모드 근사 토큰 (segmentation REQ-003~009).

정직 게이트: 여기 수치는 측정이 아니라 근사다. measured 키 공간(views.*)과
분리된 최상위 approx 블록에만 담고, $ 환산을 절대 만들지 않는다.
"""
from collections import defaultdict

from tokenstats.core.kiro import to_sequence, usage_or_none
from tokenstats.core.kiro_cost import KIRO_CONTEXT_WINDOW
from tokenstats.segment.canon import rle_segments
from tokenstats.stage.parse import parse_sequence

_BASIS = ["context_usage_percentage", "response_size"]


def _window(conv) -> tuple[int, str]:
    w = (conv.get("model_info") or {}).get("context_window_tokens")
    if isinstance(w, int) and not isinstance(w, bool) and w > 0:
        return w, "model_info"
    return KIRO_CONTEXT_WINDOW, "fallback_constant"


def _labels_for(conv, seq, ep_keys, profile):
    """대화의 캐논 턴별 stage 라벨(길이 = len(seq)) — [segmentation] 모드 소비."""
    mode = profile.segmentation.mode if profile is not None else "markers"
    if mode == "rules":
        from tokenstats.segment.rules import label_turns
        return label_turns(seq, profile.marker_sets[profile.segmentation.marker_set])
    # markers(기본): with_indices 턴에서 라벨 스트림 복원(마커<3이면 전부 미귀속).
    # r 턴 위치는 직전 stage로 전방 귀속한다 — 마커 의미론(마커는 등장부터 상태
    # 전환)과 일치하고, 안 하면 rle_segments가 같은 stage 연속 구간을 r 턴마다
    # 1턴 구간으로 조각내 REQ-002 계약을 어긴다(리뷰 G-I1/F-I3).
    turns = parse_sequence(seq, ep_keys, profile=profile, with_indices=True)
    labels = [None] * len(seq)
    for stage, _t, _c, _o, _w, idx in (turns or []):
        # parse_sequence의 마커 이전 sentinel("초기(마커 이전)")은 선언된 단계가
        # 아니다 — approx에서는 미귀속(None)으로 매핑한다(REQ-007 unattributed).
        labels[idx - 1] = None if stage == "초기(마커 이전)" else stage
    resolved, last = [], None
    for s in labels:
        last = s or last
        resolved.append(last)
    return resolved


def build(conversations, profile=None, ep_keys=()) -> dict:
    rows = defaultdict(lambda: {"approx_context_tokens_delta": 0,
                                "response_size_sum": 0, "n_turns": 0,
                                "n_context_shrink": 0})
    sources = {"model_info": 0, "fallback_constant": 0}
    n_convs, any_basis = 0, False
    for conv in conversations:
        hist = conv.get("history") or []
        rms = [h.get("request_metadata") or {} for h in hist]
        # REQ-006: 실측 토큰이 있는 대화는 approx를 만들지 않는다
        if not rms or not all(usage_or_none(rm) is None for rm in rms):
            continue
        cups = [rm.get("context_usage_percentage") for rm in rms]
        if not any(isinstance(c, (int, float)) for c in cups):
            continue                     # 구버전 스키마 — 생략 사유는 호출부가
        any_basis = True
        n_convs += 1
        w, src = _window(conv)
        sources[src] += 1
        seq = to_sequence(conv)
        labels = _labels_for(conv, seq, ep_keys, profile)
        # a 엔트리 k번째 ↔ hist[k] ↔ 캐논 인덱스 매핑
        a_indices = [i + 1 for i, e in enumerate(seq) if e["kind"] == "a"]
        seg_of = {}
        for s in rle_segments(labels):
            for t in range(s.start_turn, s.end_turn + 1):
                seg_of[t] = s.stage
        prev_ctx = 0
        for k, rm in enumerate(rms):
            cup = rm.get("context_usage_percentage")
            if not isinstance(cup, (int, float)):
                continue
            ctx = round(cup / 100 * w)
            delta = ctx - prev_ctx
            prev_ctx = ctx
            stage = seg_of.get(a_indices[k]) if k < len(a_indices) else None
            row = rows[stage if stage is not None else "__unattributed__"]
            row["n_turns"] += 1
            rs = rm.get("response_size")
            if isinstance(rs, (int, float)):
                row["response_size_sum"] += int(rs)
            if delta >= 0:
                row["approx_context_tokens_delta"] += delta
            else:
                row["n_context_shrink"] += 1
    if not any_basis:
        return {"rendered": False,
                "reason": "plan 대화에 context_usage_percentage가 없어 approx 층을 "
                          "만들 수 없습니다(구버전 스키마 또는 실측 대화만 존재)"}
    unattributed = rows.pop("__unattributed__", None)
    total = {"approx_context_tokens_delta": 0, "response_size_sum": 0,
             "n_turns": 0, "n_context_shrink": 0}
    for row in list(rows.values()) + ([unattributed] if unattributed else []):
        for key in total:
            total[key] += row[key]
    out = {"rendered": True, "attribution": "approx",
           "assumptions": {"basis": list(_BASIS), "window_sources": sources,
                           "fallback_window": KIRO_CONTEXT_WINDOW},
           "n_conversations": n_convs, "stages": dict(rows), "total": total}
    if unattributed:
        out["unattributed"] = unattributed
    return out
```

주의(구현자): plan 대화가 하나도 없으면(전부 bedrock) approx 블록 자체를 만들지
않는다 — 호출부(cli_kiro)에서 `billing`/대화 구성으로 판단해 `build`를 아예
호출하지 않거나, 반환이 `rendered False`여도 **bedrock-only일 땐 JSON에 approx
키를 넣지 않는다**(REQ-006). `rendered False` + 사유 3면 노출은 "plan 대화는
있는데 cup이 없는" 경우에만(REQ-008).

- [ ] **Step 5: cli_kiro/report/stats_json 배선**

- `stats_json.build(..., approx=None)`: `approx`가 None이 아니면 최상위
  `"approx"` 키로 넣는다.
- `report.build`: `stats.get("approx")`가 있고 `rendered`면 "## 근사 토큰(plan
  모드 — approx)" 절 — 머리말 3줄(근사 라벨, 창 소스
  `window_sources`, "$ 환산 불가 — 크레딧은 stderr footer만") + 표
  `| 단계 | Δctx(근사) | response_size 합 | 턴 | shrink |` (stages 선언 순 정렬
  기준은 `_stage_table`과 동일하게 profile 스키마 우선·등장순 폴백,
  unattributed·total 행 마지막). `rendered False`면
  `- 근사 토큰 절 생략 — {reason}` 한 줄.
- `cli_kiro.main`: plan 대화가 하나라도 있으면 `av = approx_view.build(convs,
  profile, ep_keys)` 호출해 `stats_json.build(..., approx=av)`. `rendered
  False`면 stderr에도 `print(f"근사 토큰 생략: {av['reason']}", file=sys.stderr)`
  (3면 노출: 리포트·stderr·JSON).
- `core/kiro.py` 모듈 docstring의 request_metadata 나열에
  `context_usage_percentage, response_size` 추가 + `model_info` 줄에
  `context_window_tokens` 추가.

- [ ] **Step 6: 통과 + 전체 스위트**

Run: `.venv/bin/python -m pytest tests/e2e/test_kiro_stats.py -q && .venv/bin/python -m pytest -q`
Expected: 전부 PASS. **사전 확정 사실**(리뷰 M-I6 그라운딩): kiro-stats 골든
테스트는 `bedrock_conv()`만 쓰므로 approx 절이 생기지 않아 이 task로 red가 되지
않는다. `tests/golden/`에 stats.json 골든은 존재하지 않는다(.md만). 골든 재생성
필요 여부는 Task 10의 리포트 헤더 변경(모드 병기)에서만 발생한다.

- [ ] **Step 7: 매트릭스 갱신(REQ-003~009 🟢, REQ-026 🟡) + 커밋**

```bash
git add tokenstats/kiro/approx_view.py tokenstats/kiro/stats_json.py tokenstats/kiro/report.py tokenstats/cli_kiro.py tokenstats/core/kiro_cost.py tokenstats/core/kiro.py tests/fixtures/kiro/build.py tests/e2e/test_kiro_stats.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(kiro): plan 모드 approx 근사 토큰 층 (segmentation REQ-003~009)"
```

---

### Task 6: 러너 공유 모듈 승격 + kiro 러너

**REQ-IDs:** REQ-020

**Files:**
- Create: `tokenstats/core/runner.py` (narrate/runner.py 내용 이동 + kiro 엔트리)
- Modify: `tokenstats/narrate/runner.py` (호환 shim), `tokenstats/cli_narrate.py`
  (import 경로)
- Test: `tests/e2e/test_segment_cli.py` (신설 — 러너 표 계약), 기존
  `tests/test_narrate.py` (무회귀)

**Interfaces:**
- Produces: `tokenstats/core/runner.py` — 기존 `RUNNERS`/`TIMEOUT_S`/`RunnerFailed`/
  `run_runner` 그대로 + `"kiro": lambda prompt: ["kiro-cli", "chat", prompt,
  "--no-interactive"]` (기존 `tokenstats/runner/kiro_runner.py`의 검증된 패턴 —
  그 모듈은 실험 오케스트레이터 invoker로 **별개**, 혼동 금지. `run_runner`의
  `shutil.which(name)` 검사는 명령 배열의 첫 원소(`RUNNERS[name](…)[0]`) 기준으로
  바꾼다 — `kiro` 러너의 실행 파일명은 `kiro-cli`라 이름과 다르다).

- [ ] **Step 1: 실패 테스트**

`tests/e2e/test_segment_cli.py`:

```python
"""segmentation REQ-020/021 — 러너 공유 모듈·플랫폼 매칭."""
from tokenstats.core.runner import RUNNERS, RunnerFailed, run_runner


def test_seg_req020_kiro_runner_command_shape():
    cmd = RUNNERS["kiro"]("hello")
    assert cmd == ["kiro-cli", "chat", "hello", "--no-interactive"]


def test_seg_req020_narrate_shim_reexports():
    from tokenstats.narrate.runner import RUNNERS as legacy
    assert legacy is RUNNERS
```

- [ ] **Step 2: 실패 확인 → 구현 → narrate 무회귀**

`core/runner.py` = 기존 `narrate/runner.py` 전문 이동(모듈 docstring에 "narrate와
tokenstats-segment가 공유(segmentation REQ-020). tokenstats/runner/(실험
오케스트레이터)와 별개" 문구). kiro 엔트리 추가, `run_runner`의 which 검사를
`shutil.which(RUNNERS[name]("x")[0])`로. 또한 `subprocess.run` 감싸는 try를
`except (subprocess.TimeoutExpired, OSError) as e:`로 확장해 긴 프롬프트의
ARG_MAX 초과(`Errno 7`) 등 OS 호출 실패도 `RunnerFailed`(exit 3)로 매핑한다
(리뷰 G-I3 — REQ-022 원문 전문 프롬프트가 argv로 전달되므로 실제 발생 가능).
`narrate/runner.py`는:

```python
"""(호환 shim) 정의는 tokenstats/core/runner.py로 승격 — segmentation REQ-020."""
from tokenstats.core.runner import (RUNNERS, TIMEOUT_S,  # noqa: F401
                                    RunnerFailed, run_runner)
```

`cli_narrate.py`의 import를 `from tokenstats.core.runner import ...`로 변경.

Run: `.venv/bin/python -m pytest tests/e2e/test_segment_cli.py tests/test_narrate.py -q`
Expected: PASS

- [ ] **Step 3: 매트릭스 갱신(REQ-020 🟢) + 커밋**

```bash
git add tokenstats/core/runner.py tokenstats/narrate/runner.py tokenstats/cli_narrate.py tests/e2e/test_segment_cli.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(runner): RUNNERS를 core로 승격 + kiro 러너 (segmentation REQ-020)"
```

---

### Task 7: `tokenstats-segment` CLI (라벨러 + 가드 + boundaries)

**REQ-IDs:** REQ-017, REQ-018, REQ-019, REQ-021, REQ-022, REQ-023

**Files:**
- Create: `tokenstats/segment/labeler.py` (프롬프트·파싱·가드)
- Create: `tokenstats/cli_segment.py`
- Modify: `pyproject.toml` (`tokenstats-segment = "tokenstats.cli_segment:main"`)
- Test: `tests/e2e/test_segment_cli.py` (추가), `tests/unit/test_segment_prompt.py`

**Interfaces:**
- Produces:
  - `labeler.build_prompt(seq, schema) -> str` — 턴 원문 **전문**(각 캐논 턴을
    `[턴 N] (kind)` 헤더 + 원문으로 나열; a 턴은 text 블록·tool_use
    name/command/file_path, r 턴은 text) + 선언 단계 id·role 목록 + JSON 출력
    지시("선언된 id만", `evidence_quote`는 "그 구간 내 턴 원문에서 그대로 40자
    이내 인용").
  - `labeler.parse_output(stdout) -> list[dict]` — LLM 출력에서 첫 JSON 객체를
    추출해 `segments` 리스트 반환(파싱 불가 시 `GuardViolation`).
  - `labeler.verify(segments, seq, schema_ids) -> list[str]` — 위반 메시지 목록
    (빈 리스트 = 통과). 검사: ① stage ∈ schema_ids ② 1 ≤ start ≤ end ≤ len(seq),
    구간 겹침 없음·start 단조 증가 ③ evidence_quote가 해당 구간 내 어느 턴
    원문의 정확한 부분 문자열.
  - `cli_segment.main(argv) -> int` — 입력: `--runs`+`--run-id`(CC) 또는
    `--db`+`--conversation-id`(Kiro) 중 한 쌍(양쪽/어느 쪽도 아니면 exit 2);
    `--profile` 필수([stage_schema] 없으면 exit 2 "단계 어휘 미선언");
    `--out`(boundaries.json 경로, 필수); `--runner`(기본: 플랫폼 매칭 —
    CC→`claude`, Kiro→`kiro`). exit: 성공 0 / 가드 위반 1 / 설정 오류 2 /
    러너 실패 3.
  - boundaries.json 스키마(REQ-019):
    `{"target": {"platform": "cc"|"kiro", "id": run_id|conversation_id,
    "n_turns": int}, "profile": name, "runner": name,
    "generated_at": iso8601, "segments": [{"stage", "start_turn", "end_turn",
    "evidence_quote"}]}`.
  - 비용 분리(REQ-023): 실행 시 stderr에 정확히
    `"주의: 이 라벨링 실행의 비용(토큰/크레딧)은 측정 대상 비용과 무관하며 합산되지 않습니다."`

- [ ] **Step 1: 실패 테스트 — 가드 4종 + 프롬프트 계약**

`tests/unit/test_segment_prompt.py`:

```python
"""segmentation REQ-022 — 프롬프트: 턴 원문 전문·선언 어휘 한정."""
from tokenstats.core.domain import StageDef, StageSchema
from tokenstats.segment.labeler import build_prompt

SCHEMA = StageSchema(stages=(StageDef(id="plan", unit="plan", role="계획"),
                             StageDef(id="build", unit="build", role="구현")))
SEQ = [{"kind": "a", "usage": {}, "model": "m",
        "blocks": [{"type": "text", "text": "긴 본문 원문입니다"},
                   {"type": "tool_use", "name": "Bash",
                    "input": {"command": "echo hi"}}]},
       {"kind": "r", "text": "도구 결과 원문"}]


def test_seg_req022_prompt_contains_full_turn_text_and_numbers():
    p = build_prompt(SEQ, SCHEMA)
    assert "[턴 1]" in p and "[턴 2]" in p
    assert "긴 본문 원문입니다" in p and "echo hi" in p and "도구 결과 원문" in p


def test_seg_req022_prompt_lists_declared_ids_only():
    p = build_prompt(SEQ, SCHEMA)
    assert "plan" in p and "build" in p
    assert "선언된" in p and "evidence_quote" in p
```

`tests/e2e/test_segment_cli.py`에 가드 테스트 추가:

```python
from tokenstats.segment.labeler import verify

_SEQ = [{"kind": "a", "usage": {}, "model": "m",
         "blocks": [{"type": "text", "text": "alpha bravo"}]},
        {"kind": "r", "text": "charlie delta"},
        {"kind": "a", "usage": {}, "model": "m",
         "blocks": [{"type": "text", "text": "echo foxtrot"}]}]
_IDS = ["plan", "build"]


def _seg(stage, s, e, q):
    return {"stage": stage, "start_turn": s, "end_turn": e, "evidence_quote": q}


def test_seg_req018_guard_out_of_schema_stage():
    assert verify([_seg("nope", 1, 1, "alpha")], _SEQ, _IDS)


def test_seg_req018_guard_bad_turn_numbers():
    assert verify([_seg("plan", 3, 2, "echo")], _SEQ, _IDS)      # 역행
    assert verify([_seg("plan", 1, 9, "alpha")], _SEQ, _IDS)     # 부재 턴


def test_seg_req018_guard_overlap_with_monotonic_start():
    segs = [_seg("plan", 1, 2, "alpha"), _seg("build", 2, 3, "echo")]
    assert verify(segs, _SEQ, _IDS)                              # 겹침([1,2]∩[2,3])


def test_seg_req018_guard_fabricated_evidence():
    assert verify([_seg("plan", 1, 1, "not-in-transcript")], _SEQ, _IDS)


def test_seg_req018_all_guards_pass_on_valid():
    segs = [_seg("plan", 1, 2, "charlie"), _seg("build", 3, 3, "foxtrot")]
    assert verify(segs, _SEQ, _IDS) == []
```

- [ ] **Step 2: 실패 확인 → labeler.py 구현**

`verify` 핵심(전문 — 보수적 실패):

```python
def _turn_texts(e) -> list[str]:
    if e["kind"] == "r":
        return [e.get("text", "")]
    parts = []
    for b in e.get("blocks", []):
        if b.get("type") == "text":
            parts.append(b.get("text", ""))
        elif b.get("type") == "tool_use":
            inp = b.get("input", {})
            parts += [b.get("name", ""), inp.get("command", "") or "",
                      inp.get("file_path", "") or ""]
    return parts


def verify(segments, seq, schema_ids) -> list[str]:
    violations, prev_end = [], 0
    id_set = set(schema_ids)
    for i, s in enumerate(segments):
        stage, st, en = s.get("stage"), s.get("start_turn"), s.get("end_turn")
        q = s.get("evidence_quote", "")
        if stage not in id_set:
            violations.append(f"segments[{i}]: stage '{stage}' 는 선언된 "
                              f"[stage_schema] id가 아닙니다 ({sorted(id_set)})")
            continue
        if not (isinstance(st, int) and isinstance(en, int)
                and 1 <= st <= en <= len(seq)):
            violations.append(f"segments[{i}]: 턴 구간 [{st},{en}] 이 유효하지 "
                              f"않습니다 (캐논 턴 1..{len(seq)})")
            continue
        if st <= prev_end:
            violations.append(f"segments[{i}]: 구간이 겹치거나 역행합니다 "
                              f"(이전 end={prev_end}, start={st})")
            continue
        prev_end = en
        if not q or not any(q in t for k in range(st - 1, en)
                            for t in _turn_texts(seq[k])):
            violations.append(f"segments[{i}]: evidence_quote {q!r} 가 구간 "
                              f"[{st},{en}] 턴 원문의 부분 문자열이 아닙니다")
    return violations
```

`build_prompt`: 각 턴을 `[턴 N] (a|r)` + `_turn_texts` 원문 그대로 나열, 스키마
id·role 목록, "위 선언된 id만 사용, 어휘 창작 금지", JSON 형식 지시,
evidence_quote 40자 이내 원문 그대로. `parse_output`: `re.search(r"\{.*\}",
stdout, re.S)` → `json.loads` → `segments` 키(실패는 위반 취급).

- [ ] **Step 3: cli_segment.py 구현**

argparse 구성(위 인터페이스), 흐름:
① 입력 쌍 검증(exit 2) ② `load_profile`(ProfileError→exit 2; `stage_schema.ids`
비면 exit 2 "단계 어휘 미선언 — 프로파일 [stage_schema] 필요") ③ 시퀀스 로드 —
CC: `load_sequence(Path(runs)/run_id/"transcript.jsonl", include_tool_results=True)`
(없으면 exit 2), Kiro: `load_conversation(db, conversation_id)` → `to_sequence`
(없으면 exit 2) ④ 러너 결정: `args.runner or ("claude" if CC입력 else "kiro")`
⑤ REQ-023 stderr 문구 출력 ⑥ `run_runner(runner, build_prompt(seq, schema))`
(`RunnerFailed`→stderr+exit 3) ⑦ `parse_output`→`verify` — 위반 있으면 각 위반
stderr 출력 + exit 1 ⑧ boundaries.json 기록(`generated_at`은
`datetime.now(timezone.utc).isoformat()`) + `print(f"written: {args.out}")` +
exit 0. pyproject `[project.scripts]`에 엔트리 추가.

- [ ] **Step 4: E2E — 스텁 러너로 CLI 전 구간**

`tests/e2e/test_segment_cli.py`에: 스텁은 **PATH에 가짜 `claude`/`kiro-cli` 셸
스크립트를 만들어**(tmp_path/bin, 실행권한, `#!/bin/sh` + `cat <<'EOF'`로 고정
JSON 출력) 서브프로세스 환경 `PATH`를 덮어쓰는 방식(기존 E2E의 서브프로세스
관례와 합치, 러너 코드는 실경로 그대로 탄다):

```python
# 스케치 6종(Global Constraints 정책) — docstring 단언 계약이 정본.

def test_seg_req017_req019_cc_input_produces_boundaries(tmp_path):
    """CC run 디렉터리 + [stage_schema] 프로파일 + 유효 JSON 스텁 claude로 실행.
    단언: exit 0, boundaries.json에 target.platform=="cc"·target.id·target.n_turns·
    runner·profile·generated_at·segments 전부 존재."""
    raise NotImplementedError

def test_seg_req017_missing_stage_schema_exit2(tmp_path):
    """[stage_schema] 없는 프로파일 → exit 2 + '단계 어휘 미선언' stderr."""
    raise NotImplementedError

def test_seg_req017_bad_input_pair_exit2(tmp_path):
    """--runs만 / --runs+--db 양쪽 다 → 각각 exit 2 + 입력 쌍 사유."""
    raise NotImplementedError

def test_seg_req018_guard_violation_exit1_e2e(tmp_path):
    """스텁이 스키마 밖 stage를 출력 → exit 1 + 가드 위반 stderr."""
    raise NotImplementedError

def test_seg_req021_platform_default_runner(tmp_path):
    """kiro 입력 + PATH에 kiro-cli 스텁만 → kiro-cli 스텁이 호출됨(스텁이 호출
    마커 파일을 남기는 방식으로 확인); --runner claude 지정 시 claude 스텁 호출."""
    raise NotImplementedError

def test_seg_req023_cost_separation_stderr(tmp_path):
    """stderr에 '측정 대상 비용과 무관하며 합산되지 않습니다' 문구 존재."""
    raise NotImplementedError
```

- [ ] **Step 5: 통과 확인 후 재설치(콘솔 스크립트) + 전체 스위트**

Run: `.venv/bin/pip install -q -e . && .venv/bin/python -m pytest tests/e2e/test_segment_cli.py tests/unit/test_segment_prompt.py -q && .venv/bin/python -m pytest -q`
Expected: PASS

- [ ] **Step 6: 매트릭스 갱신(REQ-017·018·019·021·022·023 🟢) + 커밋**

```bash
git add tokenstats/segment/labeler.py tokenstats/cli_segment.py pyproject.toml tests/e2e/test_segment_cli.py tests/unit/test_segment_prompt.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(segment): tokenstats-segment CLI — LLM 라벨러 + 기계 검증 가드 (segmentation REQ-017~019/021~023)"
```

---

### Task 8: llm 모드 소비 (boundaries 재검증)

**REQ-IDs:** REQ-016

**Files:**
- Create: `tokenstats/segment/consume.py`
- Modify: `tokenstats/stage/parse.py` (`parse_run_ex` 신설 + mode=llm 분기)
- Modify: `tokenstats/stage/render.py` (`aggregate`가 parse_run_ex 소비 +
  `**생략**` 줄 렌더 — 이 task의 의도된 유일한 render.py 편집)
- Modify: `tokenstats/kiro/marker_view.py` (skipped 리스트),
  `tokenstats/kiro/report.py`(skipped 렌더), `tokenstats/cli_kiro.py`(stderr 1줄)
- Test: `tests/e2e/test_segmentation.py` (추가)

**Interfaces:**
- Produces: `consume.load_boundaries(path, seq, target_id, schema_ids)
  -> list[Segment] | BoundariesError` —
  `BoundariesError(Exception)` (호출부에서 stderr + exit 1). 재검증: ① 파일
  존재·JSON 파싱 ② `target.id == target_id` ③ `target.n_turns == len(seq)`
  ④ 모든 stage ∈ **현행** schema_ids(드리프트) ⑤ Task 7 `verify` 재실행(구간
  겹침·evidence 재확인). 통과 시 `Segment` 리스트.
- 소비 배선(구체 배관 — 리뷰 M-I2: 기존 코드엔 per-run 생략 사유 채널이 없어
  신설한다):
  - `parse.py`에 `parse_run_ex(runs, run_id, ep_keys, profile) ->
    tuple[list | None, str | None]` 신설 — `(turns, skip_reason)`. markers/rules
    모드는 기존 경로 위임(`(parse_run(...), None)`). mode=llm이면 boundaries의
    `target.id`를 비교해 불일치면 `(None, f"boundaries 대상 아님(target={tid})")`,
    일치면 `load_boundaries` 재검증 후 구간→턴 목록 변환(구간 lookup으로 stage
    부여 — `parse_sequence_rules`와 같은 5-튜플 조립, 구간 밖 턴은 `"미귀속"`).
    `BoundariesError`는 전파해 CLI에서 stderr + exit 1.
  - `render.py::aggregate`(parse_run 유일 소비자)가 `parse_run_ex`를 쓰고
    `skip_reason`을 수집, 리포트 본문에 `- **생략** — {run_id}: {reason}` 줄로
    렌더한다 — cli_stage의 기존 3면 반향(`**생략**` 줄 스캔 → stderr·JSON)이
    그대로 집어간다(신규 채널은 aggregate→리포트 본문 구간뿐).
  - `kiro/marker_view.py::build`는 mode=llm일 때 대화별 `conversation_id`를
    `target.id`와 비교, 불일치 대화는 `skipped: [{"conversation_id", "reason"}]`
    리스트로 반환에 추가(기존 반환 dict 확장). `report.build`가 skipped를
    `- **생략** — {cid}: {reason}` 줄로 렌더(kiro-stats의 stderr·JSON 노출은
    stats.json에 skipped가 실리는 것 + cli_kiro가 skipped 존재 시 stderr 1줄).

- [ ] **Step 1: 실패 테스트**

```python
# 스케치 4종(Global Constraints 정책) — docstring 단언 계약이 정본.

def test_seg_req016_valid_boundaries_consumed_with_llm_label(tmp_path):
    """boundaries.json(Task 7 산출물 형식)을 손으로 작성 → stage-stats mode=llm.
    단언: exit 0 + 단계 표가 boundaries 구간대로 렌더."""
    raise NotImplementedError

def test_seg_req016_turn_count_mismatch_exit1(tmp_path):
    """target.n_turns를 실제와 다르게 변조 → exit 1 + '턴 수 불일치' stderr."""
    raise NotImplementedError

def test_seg_req016_schema_drift_exit1(tmp_path):
    """boundaries의 stage를 현행 프로파일 [stage_schema]에서 제거 → exit 1 + 사유."""
    raise NotImplementedError

def test_seg_req016_non_target_runs_skipped_with_reason(tmp_path):
    """2 run 분석, boundaries는 run1만 대상 → run2는 '**생략** — boundaries 대상
    아님' 사유(리포트 본문·stderr·stats.json 3면), exit 0."""
    raise NotImplementedError
```

- [ ] **Step 2: 실패 확인 → consume.py 구현**

```python
"""llm 모드 소비 — boundaries.json 재검증 (segmentation REQ-016).

생성 시 가드를 통과했어도 소비 시점엔 파일 변조·트랜스크립트 교체·[stage_schema]
드리프트가 있을 수 있다 — 보수적으로 전부 재검증하고 위반은 exit 1로 이어진다.
"""
import json
from pathlib import Path

from tokenstats.segment.canon import Segment
from tokenstats.segment.labeler import verify


class BoundariesError(Exception):
    """boundaries 재검증 실패 — 사유를 담아 exit 1로 이어진다."""


def load_boundaries(path, seq, target_id: str, schema_ids) -> list[Segment]:
    p = Path(path)
    if not p.exists():
        raise BoundariesError(f"boundaries 파일이 없습니다: {p}")
    try:
        doc = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise BoundariesError(f"boundaries JSON 파싱 실패: {p} ({e})") from e
    target = doc.get("target") or {}
    if target.get("id") != target_id:
        raise BoundariesError(
            f"boundaries 대상 불일치: target={target.get('id')!r}, 분석 대상={target_id!r}")
    if target.get("n_turns") != len(seq):
        raise BoundariesError(
            f"턴 수 불일치: boundaries n_turns={target.get('n_turns')}, "
            f"현재 트랜스크립트 {len(seq)}턴 — 트랜스크립트가 바뀌었습니다")
    segments = doc.get("segments") or []
    violations = verify(segments, seq, schema_ids)
    if violations:
        raise BoundariesError("; ".join(violations))
    return [Segment(s["stage"], s["start_turn"], s["end_turn"]) for s in segments]
```

배선: stage-stats/kiro-stats에서 mode=llm이면 각 run/대화에 대해
`target.id` 일치 검사(파일을 먼저 한 번 읽어 target.id만 확인 — 불일치 run은
생략 사유 기록) 후 일치 run만 `load_boundaries` 정식 재검증. `BoundariesError`
는 CLI에서 stderr + return 1.

- [ ] **Step 3: 통과 + 전체 스위트 → 매트릭스(REQ-016 🟢) + 커밋**

```bash
git add tokenstats/segment/consume.py tokenstats/stage/parse.py tokenstats/stage/render.py tokenstats/kiro/marker_view.py tokenstats/kiro/report.py tokenstats/cli_kiro.py tests/e2e/test_segmentation.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(segment): llm 모드 boundaries 소비·재검증 (segmentation REQ-016)"
```

---

### Task 9: 하이브리드 결정성 E2E + narrate PROMPT 확장

**REQ-IDs:** REQ-024, REQ-027

**Files:**
- Modify: `tokenstats/cli_narrate.py` (PROMPT attribution 지침)
- Test: `tests/e2e/test_segmentation.py` (REQ-024), `tests/test_narrate.py` (REQ-027)

- [ ] **Step 1: REQ-027 실패 테스트 → 구현**

```python
def test_seg_req027_prompt_covers_approx_and_llm_attribution():
    from tokenstats.cli_narrate import PROMPT
    assert "approx" in PROMPT and "llm" in PROMPT
    assert "근사" in PROMPT      # approx 서술 규칙
```

`cli_narrate.py` PROMPT의 attribution 줄 아래에 추가:

```
- attribution이 "approx"인 수치는 근사치다 — '근사'임을 명시하고 $로 환산해 서술하지 마라.
- attribution이 "llm"인 구간은 LLM이 추정한 경계다 — 'LLM 추정'임을 명시하고 measured와 뒤섞지 마라.
```

- [ ] **Step 2: REQ-024 하이브리드 결정성 E2E**

```python
def test_seg_req024_hybrid_llm_to_rules_deterministic(tmp_path):
    """하이브리드 결정성(S-13) 스케치 — 단언 계약:
    ① 동일 내용 transcript 2 rep 생성 ② rep1을 스텁 러너로 tokenstats-segment
    → boundaries.json ③ 그 경계 턴 idx에서 유도한 after_turn 규칙으로 rules
    프로파일 작성(수동 굳힘 재현) ④ rep1·rep2를 mode=rules로 stage-stats 실행 —
    두 리포트의 단계 귀속 표가 동일하고, 같은 명령 재실행 결과가 byte 동일."""
    raise NotImplementedError
```

- [ ] **Step 3: 통과 → 매트릭스(REQ-024·027 🟢) + 커밋**

```bash
git add tokenstats/cli_narrate.py tests/e2e/test_segmentation.py tests/test_narrate.py docs/superpowers/requirements/2026-08-04-segmentation-requirements.md
git commit -m "feat(narrate)+test: attribution 어휘 확장 + 하이브리드 결정성 (segmentation REQ-024/027)"
```

---

### Task 10: 문서·계약 동기화 + 리포트/JSON 모드 병기 + 골든 재생성

**REQ-IDs:** REQ-025, REQ-026(골든 절반), REQ-028(모드·라벨 항상 병기)

**Files:**
- Modify: `docs/profile-schema.md`, `docs/stats-json-contract.md`, `docs/guide.md`,
  `README.md`, `.claude/skills/token-stats/SKILL.md`,
  `.claude/skills/kiro-stats/SKILL.md`, `.claude/skills/token-stats-instrument/SKILL.md`,
  `CLAUDE.md`(계약 문서 목록에 변화 있으면)
- Modify: `tokenstats/kiro/report.py`·`tokenstats/kiro/stats_json.py`·
  `tokenstats/cli_stage.py`(Task 4에서 미룬 모드·라벨 병기)
- Modify: `tests/golden/*.demo.md` (kiro-stats 골든 재생성 — 실제 CLI 재실행)
- Test: `tests/e2e/test_segmentation.py::test_seg_req025_docs_*`

- [ ] **Step 1: 모드·라벨 병기 배선 (REQ-028)**

stats.json 최상위 `"segmentation": {"mode": ..., "attribution": ...}`
(markers→measured, rules→heuristic, llm→llm; `[segmentation]` 미선언 시에도
`{"mode": "markers", "attribution": "measured"}` — 항상 존재), kiro 리포트
머리말·stage-stats 리포트 머리말에 `- 세그먼테이션: mode=… (라벨: …)` 한 줄.
stage-stats는 stats_json 배선 지점(`cli_stage.py`)과 리포트 헤더 생성부에,
kiro는 `stats_json.build`(파라미터 `segmentation` 추가)와 `report.build`에.
런타임 잠금 테스트:

```python
def test_seg_req028_segmentation_field_always_present(tmp_path):
    """[segmentation] 미선언 demo 실행 → stats.json에 segmentation ==
    {"mode": "markers", "attribution": "measured"} + 리포트 머리말에
    '세그먼테이션: mode=markers' 줄. rules 프로파일 실행 → mode=rules/heuristic."""
    raise NotImplementedError
```

- [ ] **Step 2: 문서 갱신**

- profile-schema.md: `[segmentation]` 절(키 3종·모순 exit 2·boundaries 경로
  해석 규칙), `[marker_sets]` 확장 어휘 표(멤버십/경계 술어·평가 알고리즘·선언
  순서 우선·전방 귀속·RLE), kiro-stats approx 적용 설명.
- stats-json-contract.md: 최상위 `approx` 블록 스키마(design spec 스케치 전문),
  `segmentation` 필드, attribution 값 4종.
- guide.md: 하이브리드 워크플로 절(① 1 rep llm 라벨링 ② 경계 확인·rules 굳힘
  ③ 나머지 rep rules 적용 — 라벨링 비용 분리·라벨링은 분석 대상 프로젝트 key
  밖 실행 권장), tokenstats-segment 사용 예.
- README: CLI 목록에 `tokenstats-segment` 1줄.
- SKILL.md 3종: 관련 절에 3모드·approx 층 언급 갱신.

- [ ] **Step 3: 문서 게이트 테스트 (REQ-025)**

```python
def test_seg_req025_docs_mention_new_contracts():
    from pathlib import Path
    R = Path(__file__).resolve().parents[2]
    ps = (R / "docs/profile-schema.md").read_text()
    assert "[segmentation]" in ps and "after_turn" in ps and "subagent_boundary" in ps
    sc = (R / "docs/stats-json-contract.md").read_text()
    assert '"approx"' in sc or "approx" in sc
    assert "llm" in sc and "heuristic" in sc
    gd = (R / "docs/guide.md").read_text()
    assert "tokenstats-segment" in gd and "하이브리드" in gd
    assert "tokenstats-segment" in (R / "README.md").read_text()
    for sk in ("token-stats", "kiro-stats", "token-stats-instrument"):
        text = (R / f".claude/skills/{sk}/SKILL.md").read_text()
        assert "segment" in text or "approx" in text, sk
    kiro_doc = (R / "tokenstats/core/kiro.py").read_text()
    assert "context_usage_percentage" in kiro_doc and "context_window_tokens" in kiro_doc
```

- [ ] **Step 4: 골든 재생성 (REQ-026 잔여)**

**사전 확정 사실**(리뷰 M-I6): stats.json 골든은 존재하지 않고(.md만), 골든
수치 비교(`extract_table_numbers`)는 표 숫자만 보므로 숫자 없는 머리말 한 줄은
골든 테스트를 깨지 않는다. 그래도 골든 .md 파일 자체는 현행 출력의 회귀
앵커이므로, Step 1의 머리말 줄이 들어간 새 출력으로 **골든 3종을 실제 CLI
재실행으로 재생성**해 파일과 현행 출력을 일치시킨다(diff가 머리말 줄 추가뿐인지
확인 — 그 외 diff는 회귀).

Run: `.venv/bin/python -m pytest -q`
Expected: 전체 green (스킵은 LLM 환경 1건만)

- [ ] **Step 5: 매트릭스 마감 — 28/28 🟢 확인 + 커밋**

요구사항명세 매트릭스가 대상 기준 100% green인지, 각 green REQ가 실제 통과
테스트명과 대응하는지 대조(`pytest --collect-only -q | grep seg_req` 결과와
매트릭스 테스트명 비교).

```bash
git add docs/ README.md .claude/skills/ tokenstats/ tests/
git commit -m "docs+golden: 신 계약 동기화·모드 병기·골든 재생성 (segmentation REQ-025/026/028) — 골든 변경 사유: 세그먼테이션 머리말 줄 추가"
```

---

## 리뷰 기록 (2026-08-04, 3-벤더)

Sonnet(본)·Gemini·Sonnet(Cursor 인증 실패 폴백) 3자 리뷰. 판정: 1건 기각(폴백
I5 — load_profile 기계적 diff 요청, 리뷰어 스스로 위험 낮음 표기), 나머지 전부
채택·반영: ① `_segment_session` 턴당 최소 1회 규칙 평가(경계 술어가 r 턴에서
침묵 실패하던 critical — 교차 경로 테스트도 r 턴 경계 픽스처로 교체) ② 테스트
스케치 전부 유효 파이썬화 + 스케치 정책 명문화 ③ `_labels_for` 전방 귀속(RLE
조각화 방지) + sentinel 미귀속 매핑 + 미사용 임포트 제거 ④ Task 4/10 라벨 병기
일원화·render.py 편집 제거 ⑤ Task 8 생략 사유 배관 구체화(parse_run_ex·aggregate
수집·marker_view skipped) ⑥ plan_conv 후처리 구체 코드(절단 규칙 포함) ⑦
run_runner OSError→RunnerFailed ⑧ 골든 영향 사실 확정(bedrock-only·stats.json
골든 부재) ⑨ REQ-028 신설(모드·라벨 항상 병기 런타임 잠금 — 요구사항명세 역전파).

## 마감 게이트 (플랜 밖 파이프라인 — 참고)

전 태스크 완료 후: 전체 스위트 green 확인 → 스펙 준수 리뷰 → 코드 품질 리뷰
(pr-review-toolkit:code-reviewer) → 수정 웨이브 → PR → CI green → 리베이스 머지.
(dev-workflow PR 3게이트 — 이 플랜의 범위 밖, 오케스트레이터가 수행.)
