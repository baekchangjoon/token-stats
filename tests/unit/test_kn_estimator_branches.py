"""generalization REQ-016 — kn_estimator 5분기, 합성 SUT 상시 실행.

주의: scan.py는 `import endpoints`(구 harness 경로) 의존이라 직접 import하면
ModuleNotFoundError — 기존 어댑터를 쓴다(c_endpoint.load_build_slices와 동일 shim).

5분기 각각의 단언은 하드코딩 절대값이 아니라 **관계**로 세운다(SUT 크기가 바뀌어도
설계 의도가 성립하는 한 깨지지 않도록):

- 분기① 인터페이스→Impl 폴백: Impl 해석 후 w_tokens가 핸들러 span 단독(handler_tokens)
  보다 커야 한다 — controller_shared_tokens(컨트롤러 파일 전체 크기)와 비교하지
  않는다(그 값과의 대소관계는 설계상 보장되지 않는다).
- 분기② MyBatis 네임스페이스 조인: files에 매퍼 XML이 포함돼야 한다.
- 분기③ depth-2 감쇠 + depth-3 컷오프: AuditService(depth 2)는 포함되고
  CryptoUtil(depth 3)은 제외돼야 한다.
- 분기④ 미해결 → 중앙값 보정: unresolved가 비어있지 않고, 보정 후 w_tokens가
  (다른 EP들로 계산한) 해석된 슬라이스 중앙값과 같아야 한다. 이 분기가 성립하려면
  미해석 핸들러 자체 코드 크기가 해석된 다른 EP들의 중앙값보다 작아야 한다는
  전제가 있는데, examples/demo/sut는 그렇게 설계돼 있다(Task 1).
- 분기⑤ external_call 플래그: RestTemplate 필드가 있는 엔드포인트는 ext_flag=True.
"""
import json
from pathlib import Path

from tokenstats.views.c_endpoint import load_build_slices

build_slices, _reason = load_build_slices()
assert build_slices is not None, _reason

REPO = Path(__file__).resolve().parent.parent.parent
SUT = REPO / "examples" / "demo" / "sut"
EPS = json.loads((REPO / "examples" / "demo" / "endpoints.json").read_text())["n8"]


def _slices_by_handler() -> dict:
    slices = build_slices(str(SUT), EPS)
    return {s["endpoint"]["handler"]: s for s in slices}


def test_branch1_interface_impl_fallback():
    """ItemController→ItemService(interface)→ItemServiceImpl 폴백."""
    slices = _slices_by_handler()
    get_items = slices["listItems"]
    assert any(f.endswith("ItemServiceImpl.java") for f in get_items["files"])
    # Impl 해석 후 크기가 핸들러 span 단독보다 커야 한다 (controller_shared_tokens와는 비교 안 함).
    assert get_items["w_tokens"] > get_items["handler_tokens"]


def test_branch2_mybatis_namespace_join():
    """ItemServiceImpl→ItemMapper(interface)+ItemMapper.xml 네임스페이스 조인."""
    slices = _slices_by_handler()
    get_items = slices["listItems"]
    assert any(f.endswith("ItemMapper.java") for f in get_items["files"])
    assert any(f.endswith("ItemMapper.xml") for f in get_items["files"])


def test_branch3_depth2_decay():
    """ItemServiceImpl→AuditService(depth2, 0.5 감쇠)→CryptoUtil(depth3, 컷오프로 미포함)."""
    slices = _slices_by_handler()
    get_items = slices["listItems"]
    assert any(f.endswith("AuditService.java") for f in get_items["files"])
    assert not any(f.endswith("CryptoUtil.java") for f in get_items["files"])


def test_branch4_unresolved_median():
    """ItemAdminController→ItemValidationService(파일 없음)→unresolved+중앙값 보정."""
    slices = _slices_by_handler()
    create_item = slices["createItem"]
    assert "ItemValidationService" in create_item["unresolved"]
    assert create_item.get("w_prior_applied") is True

    resolved_ws = sorted(s["w_tokens"] for s in slices.values() if not s["unresolved"])
    med = resolved_ws[len(resolved_ws) // 2]
    assert create_item["w_tokens"] == med
    # 보정이 실제로 값을 끌어올렸다는 전제 확인 — 미해석 핸들러 자체 크기가
    # 다른 EP 중앙값보다 작게 SUT가 설계돼 있어야 이 분기가 발화한다.
    assert create_item["handler_tokens"] < med


def test_branch5_external_call_flag():
    """ItemExportController의 RestTemplate 필드 → external_call=True."""
    slices = _slices_by_handler()
    get_item = slices["getItem"]
    assert get_item["external_call"] is True
