"""kiro-stats stats.json 봉투 (docs/stats-json-contract.md 확장)."""


def build(dataset, billing, ledger_v, marker_v, warnings, limits) -> dict:
    """kiro-stats 분석 결과를 stats.json 봉투로 패킹한다.

    Args:
        dataset: 데이터셋 메타데이터
        billing: 과금모드 정보
        ledger_v: ledger_view.build() 결과
        marker_v: marker_view.build() 결과
        warnings: 경고 리스트
        limits: 한계(제약) 리스트

    Returns:
        dict: 봉투 {schema_version, tool, dataset, billing, views, warnings, limits}
    """
    return {"schema_version": 1, "tool": "kiro-stats", "dataset": dataset,
            "billing": billing,
            "views": {"ledger": ledger_v, "marker": marker_v},
            "warnings": warnings, "limits": limits}
