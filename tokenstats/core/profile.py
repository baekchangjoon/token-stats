"""프로파일 — 측정 매트릭스의 선언.

왜 자동탐지가 아니라 선언인가: rv3의 CELLS 10개 중 5개(sonnet 계열)는 원장에도
runs/에도 없지만 골든은 그 열을 빈 값으로 렌더한다. '측정하려 했으나 미측정'이라는
사실은 데이터의 부재로부터 유도할 수 없다 — 실험 설계자만 아는 정보다.

두 술어(template_like / pack_based)는 독립 필드다. 하나에서 파생시키면 안 된다:
  - template_like (넓음): 선언 전용 필드 — 현재 어떤 판정에도 쓰이지 않는다(spec
    JSON의 VTC_ 케이스를 step2b 증거에 가산하던 옛 legacy 동작은 REQ-010으로
    계약이 소멸했다). 존치 여부는 후속 REQ 대상.
  - pack_based   (좁음): 마커 부재 + 증거 존재 = 정상 판정 — reconcile()이 실제로
    읽는 유일한 술어.
차이는 flat_template 계열 — template_like=True 이지만 pack_based=False 다.
"""
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from tokenstats.core import domain
from tokenstats.core.classify import Classifier
from tokenstats.core.domain import DomainConfigError

_BUILTIN_DIR = Path(__file__).resolve().parent.parent / "profiles"


class ProfileError(Exception):
    """프로파일 로드 실패 — CLI는 사유를 stderr에 내고 exit 2 한다."""


class ProfileNotFound(ProfileError):
    pass


@dataclass(frozen=True)
class Cell:
    label: str
    arm: str
    model: str
    topology: str
    template_like: bool
    pack_based: bool


@dataclass(frozen=True)
class Profile:
    name: str
    cells: list[Cell]
    default_reps: list[int]
    n: int
    run_id_template: str
    view_groups: dict = field(default_factory=dict)
    paths: dict = field(default_factory=dict)   # usability REQ-009 — [paths] 절대경로
    # ---- 도메인 설정 (범용화 ①·②) — 생략 시 기본값. 가격표·분류표는 범용 기본값을
    # 쓰고, 마커·단계 체계·marker_sets는 빈 기본값이다(선언 없이는 그 데이터셋
    # 전용 뷰가 정직하게 생략된다 — generalization REQ-004b/005) ----
    pricing: domain.Pricing = domain.DEFAULT_PRICING
    marker_re: re.Pattern = domain.DEFAULT_MARKER_RE
    marker_name: str = domain.DEFAULT_MARKER_NAME
    ep_ref: re.Pattern = domain.DEFAULT_EP_REF
    classify_token: Classifier = domain.DEFAULT_TOKEN_CLASSIFY
    classify_stage: Classifier = domain.DEFAULT_STAGE_CLASSIFY
    stage_schema: domain.StageSchema = domain.DEFAULT_STAGE_SCHEMA
    marker_sets: dict = field(default_factory=lambda: dict(domain.DEFAULT_MARKER_SETS))
    segmentation: domain.Segmentation = domain.Segmentation()

    def run_id(self, cell: Cell, rep: int) -> str:
        return self.run_id_template.format(arm=cell.arm, n=self.n, rep=rep)


def builtin_names() -> list[str]:
    return sorted(p.stem for p in _BUILTIN_DIR.glob("*.toml"))


def _reps_from_toml(raw_reps) -> list:
    """default_reps 는 정수 배열이어야 한다 (usability REQ-028).

    문자열을 넣으면 글자 단위로 순회돼 무의미한 run_id 진단이 나온다 — 타입을
    여기서 막아 정직한 실패로 바꾼다. bool은 int의 서브클래스라 별도 배제.
    """
    if not isinstance(raw_reps, list) or not all(
            isinstance(r, int) and not isinstance(r, bool) for r in raw_reps):
        raise ProfileError(f"default_reps 는 정수 배열이어야 합니다: {raw_reps!r}")
    return raw_reps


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


def load_profile(name_or_path: str) -> Profile:
    """내장 이름이면 패키지 내 TOML, 아니면 파일 경로로 본다."""
    builtin = _BUILTIN_DIR / f"{name_or_path}.toml"
    if builtin.exists():
        path = builtin
    else:
        path = Path(name_or_path)
        if not path.exists():
            raise ProfileNotFound(
                f"프로파일 '{name_or_path}' 을 찾을 수 없습니다. "
                f"내장 프로파일: {', '.join(builtin_names())}. "
                f"또는 TOML 파일 경로를 주십시오.")
    try:
        raw = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ProfileError(f"프로파일 TOML 파싱 실패: {path} ({e})") from e
    cells = [Cell(label=c["label"], arm=c["arm"], model=c["model"],
                  topology=c["topology"],
                  template_like=c["template_like"], pack_based=c["pack_based"])
             for c in raw.get("cells", [])]
    try:
        marker_re, marker_name, ep_ref = domain.marker_from_toml(raw.get("markers"))
        classify = raw.get("classify") or {}
        marker_sets = domain.marker_sets_from_toml(raw.get("marker_sets"))
        prof = Profile(
            name=raw.get("name", path.stem), cells=cells,
            default_reps=_reps_from_toml(raw.get("default_reps", [])),
            n=raw.get("n", 8),
            run_id_template=raw.get("run_id_template", "{arm}-n{n}-r{rep}"),
            view_groups=raw.get("view_groups", {}),
            paths=_paths_from_toml(raw.get("paths"), path.parent),
            pricing=domain.pricing_from_toml(raw.get("pricing")),
            marker_re=marker_re, marker_name=marker_name, ep_ref=ep_ref,
            classify_token=domain.classifier_from_toml(
                classify.get("token_stats"), domain.DEFAULT_TOKEN_CLASSIFY),
            classify_stage=domain.classifier_from_toml(
                classify.get("stage_stats"), domain.DEFAULT_STAGE_CLASSIFY),
            stage_schema=domain.stage_schema_from_toml(raw.get("stage_schema")),
            marker_sets=marker_sets,
            segmentation=domain.segmentation_from_toml(raw.get("segmentation"), path.parent))
        seg = prof.segmentation
        if seg.mode == "rules" and seg.marker_set not in prof.marker_sets:
            raise ProfileError(
                f"[segmentation] marker_set '{seg.marker_set}' 이 [marker_sets]에 "
                f"없습니다 (사용 가능: {sorted(prof.marker_sets)})")
        if seg.acp_marker_set is not None:
            if not isinstance(seg.acp_marker_set, str):
                raise ProfileError(
                    f"[segmentation] acp_marker_set은 문자열이어야 합니다: "
                    f"{seg.acp_marker_set!r}")
            if seg.acp_marker_set not in prof.marker_sets:
                raise ProfileError(
                    f"[segmentation] acp_marker_set '{seg.acp_marker_set}' 이 "
                    f"[marker_sets]에 없습니다 (사용 가능: {sorted(prof.marker_sets)})")
        return prof
    except DomainConfigError as e:
        raise ProfileError(f"프로파일 '{path}' 의 도메인 섹션이 잘못됐습니다 — {e}") from e
    except (TypeError, ValueError, KeyError, IndexError, AttributeError) as e:
        # 도메인 섹션의 타입 오류(스칼라 가격, dict 아닌 rule 등)가 traceback으로
        # 새면 exit 2 규약이 깨진다 — 정직한 실패로 변환한다 (3벤더 리뷰 C3/A2).
        raise ProfileError(
            f"프로파일 '{path}' 파싱 실패 — {type(e).__name__}: {e}") from e
