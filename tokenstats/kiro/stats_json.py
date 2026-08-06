"""kiro-stats stats.json 봉투 (docs/stats-json-contract.md 확장)."""


def build(dataset, billing, ledger_v, marker_v, warnings, limits, approx=None,
          segmentation=None, kirocrew=None, kiro_calibration=None) -> dict:
    """kiro-stats 분석 결과를 stats.json 봉투로 패킹한다.

    Args:
        dataset: 데이터셋 메타데이터
        billing: 과금모드 정보
        ledger_v: ledger_view.build() 결과
        marker_v: marker_view.build() 결과
        warnings: 경고 리스트
        limits: 한계(제약) 리스트
        approx: approx_view.build() 결과(segmentation REQ-003~009/REQ-009). None이면
            최상위 "approx" 키 자체를 만들지 않는다 — bedrock-only 데이터셋(REQ-006).
            measured 키 공간(views.*)과 분리된 최상위 블록으로만 넣는다.
        segmentation: {"mode", "attribution"}(segmentation REQ-028). None이면
            `[segmentation]` 미선언 기본값({"mode": "markers", "attribution":
            "measured"})으로 채운다 — approx와 달리 최상위 "segmentation" 키는
            언제나 존재한다.
        kirocrew: crew_view.build() 결과(kirocrew REQ-010). None이면 최상위
            "kirocrew" 키 자체를 만들지 않는다 — 미선언+소스 부재/자동탐지 미발동
            (kirocrew REQ-007, 하위호환 byte 동일 잠금). approx·views.*와 분리된
            독립 최상위 블록으로만 넣는다(design spec §1 범위 한정).
        kiro_calibration: `calibration.to_json_block()` 결과(kcal REQ-009).
            None이면 최상위 "kiro_calibration" 키 자체를 만들지 않는다 —
            `--acp-sessions` 미활성(하위호환 byte 동일 잠금, kcal REQ-011).

    Returns:
        dict: 봉투 {schema_version, tool, dataset, billing, views, warnings, limits,
            segmentation[, approx][, kirocrew][, kiro_calibration]}
    """
    out = {"schema_version": 1, "tool": "kiro-stats", "dataset": dataset,
           "billing": billing,
           "views": {"ledger": ledger_v, "marker": marker_v},
           "warnings": warnings, "limits": limits,
           "segmentation": segmentation or {"mode": "markers", "attribution": "measured"}}
    if approx is not None:
        out["approx"] = approx
    if kirocrew is not None:
        out["kirocrew"] = kirocrew
    if kiro_calibration is not None:
        out["kiro_calibration"] = kiro_calibration
    return out
