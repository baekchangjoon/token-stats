"""reconcile()이 pack_based만 읽고 template_like는 읽지 않음을 고정한다.

배경: Cell의 두 술어(profile.py 참고) — template_like(넓음)와 pack_based(좁음) —
는 rv3 10개 셀 중 flat_template / flat_template_sonnet에서만 갈린다
(template_like=True, pack_based=False). reconcile()의 판정 분기는

    if not mk and ev and cell.pack_based and stage in analysis_stages:
        "△ 프리번들 수행(정상)"

로 pack_based만 읽어야 한다. 그런데 여기서 pack_based를 template_like로
바꿔치기(mutate)해도 golden(byte-identical) 테스트 36개는 전부 green으로
남는다 — golden이 이 오류를 구조적으로 탐지하지 못하기 때문이다:

  - flat_template_sonnet은 rv3에 run이 없어 애초에 대사(reconcile) 대상이
    아니다.
  - flat_template-n8-r41은 8개 스테이지 마커가 [1,1,8,8,8,7,8,8]로 전부
    0이 아니므로 `not mk`가 항상 거짓이 되어, pack_based/template_like가
    갈리는 분기 자체에 도달하지 않는다(단락 평가로 절대 읽히지 않는다).

tests/unit/test_profile.py도 이 오류를 못 잡는다 — 그 파일은 Cell의 선언
(FIELDS) 값만 고정할 뿐, reconcile()이 그 필드를 실제로 어떻게 '쓰는지'는
검증하지 않는다.

그래서 이 테스트는 reconcile()에서 추출한 순수 판정 헬퍼 _verdict_for_stage()를
마커=0, 증거>0인 분석 단계에서 직접 호출해, 판정이 pack_based로만 갈리고
template_like와는 무관함을 못박는다. test_profile.py와 중복이라 여겨 지우지
말 것 — 검증 대상(선언 vs 사용)이 다르다.
"""
import pytest

from tokenstats.core.profile import Cell
from tokenstats.stage.reconcile import ANALYSIS_STAGES, _verdict_for_stage

# flat_template류: template_like=True, pack_based=False (rv3 profile.toml과 동일 모양)
_FLAT_TEMPLATE_CELL = Cell(
    label="flat+template/opus", arm="flat_template", model="opus",
    topology="flat", template_like=True, pack_based=False,
)

# prebundled류: template_like=True, pack_based=True
_PREBUNDLED_CELL = Cell(
    label="prebundled/opus", arm="prebundled", model="opus",
    topology="prebundled", template_like=True, pack_based=True,
)


@pytest.mark.parametrize("stage", sorted(ANALYSIS_STAGES))
def test_pack_based_false_with_zero_marker_and_evidence_is_evidence_only(stage):
    """template_like=True, pack_based=False (flat_template류): 마커 0 + 증거>0
    → '△ 증거만 — 마커 누락'. pack_based가 template_like로 바뀌면 이 케이스가
    '△ 프리번들 수행(정상)'으로 오판정된다."""
    verdict = _verdict_for_stage(mk=0, ev=1, cell=_FLAT_TEMPLATE_CELL,
                                  stage=stage, analysis_stages=ANALYSIS_STAGES)
    assert verdict == "△ 증거만 — 마커 누락"


@pytest.mark.parametrize("stage", sorted(ANALYSIS_STAGES))
def test_pack_based_true_with_zero_marker_and_evidence_is_prebundled_ok(stage):
    """template_like=True, pack_based=True (prebundled류): 마커 0 + 증거>0
    → '△ 프리번들 수행(정상)'. 두 predicate가 이 조합에서는 같은 값이므로
    이 케이스만으로는 mutation을 못 잡는다 — 위 evidence-only 케이스와
    짝을 이뤄야 pack_based 단독 사용을 못박는다."""
    verdict = _verdict_for_stage(mk=0, ev=1, cell=_PREBUNDLED_CELL,
                                  stage=stage, analysis_stages=ANALYSIS_STAGES)
    assert verdict == "△ 프리번들 수행(정상)"
