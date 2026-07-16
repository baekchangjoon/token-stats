"""프로파일 — 측정 매트릭스의 선언.

왜 자동탐지가 아니라 선언인가: rv3의 CELLS 10개 중 5개(sonnet 계열)는 원장에도
runs/에도 없지만 골든은 그 열을 빈 값으로 렌더한다. '측정하려 했으나 미측정'이라는
사실은 데이터의 부재로부터 유도할 수 없다 — 실험 설계자만 아는 정보다.

두 술어(template_like / pack_based)는 독립 필드다. 하나에서 파생시키면 안 된다:
  - template_like (넓음): spec JSON의 VTC_ 케이스를 step2b 증거에 가산
  - pack_based   (좁음): 마커 부재 + 증거 존재 = 정상 판정
차이는 flat_template 계열 — template_like=True 이지만 pack_based=False 다.
"""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

_BUILTIN_DIR = Path(__file__).resolve().parent.parent / "profiles"


class ProfileNotFound(Exception):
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

    def run_id(self, cell: Cell, rep: int) -> str:
        return self.run_id_template.format(arm=cell.arm, n=self.n, rep=rep)


def builtin_names() -> list[str]:
    return sorted(p.stem for p in _BUILTIN_DIR.glob("*.toml"))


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
    raw = tomllib.loads(path.read_text())
    cells = [Cell(label=c["label"], arm=c["arm"], model=c["model"],
                  topology=c["topology"],
                  template_like=c["template_like"], pack_based=c["pack_based"])
             for c in raw.get("cells", [])]
    return Profile(name=raw["name"], cells=cells,
                   default_reps=raw.get("default_reps", []),
                   n=raw.get("n", 8),
                   run_id_template=raw.get("run_id_template", "{arm}-n{n}-r{rep}"),
                   view_groups=raw.get("view_groups", {}))
