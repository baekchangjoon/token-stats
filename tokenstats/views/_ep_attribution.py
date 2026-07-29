"""엔드포인트별 비용 귀속 — 서브에이전트 meta의 E# 기준.

kn_estimator에 의존하지 않는다. 뷰 C(w 대비 분석)와 뷰 D(스텁 유무 비교)가
공유하므로, 여기가 kn_estimator에 묶이면 뷰 C 부재 시 뷰 D까지 죽는다.
legacy `token_stats.view_per_endpoint()`가 정확히 그 상태였다 — `import scan`이
함수 본문에 있어 kn_estimator가 없으면 per_ep 계산까지 함께 죽었다.
"""
import json
import warnings
from collections import defaultdict
from pathlib import Path

from tokenstats.core.domain import DEFAULT_EP_REF, DEFAULT_PRICING

# generalization REQ-007 이전의 모듈 상수 자리 — 이제 기본값은 domain.py의
# DEFAULT_EP_REF가 정본이다. 이 별칭은 하위호환(외부에서 _DESC_RE를 참조하는
# 코드가 있다면 깨지지 않도록)으로만 남긴다.
_DESC_RE = DEFAULT_EP_REF


def per_endpoint_costs(runs: Path, keys: list[str], run_ids: list[str],
                       pricing=DEFAULT_PRICING, ep_ref=None):
    """(per_ep, per_ep_out) — key -> run_id -> 비용/output 토큰.

    서브에이전트 meta의 description에서 `ep_ref`(캡처그룹 1개)로 엔드포인트
    인덱스를 뽑아 귀속한다. `ep_ref`가 None이면 프로파일의 [markers] ep_ref
    (기본 `E(\\d+)\\b`)와 동일한 기본값(domain.DEFAULT_EP_REF)을 쓴다
    (generalization REQ-007).
    """
    ep_ref = ep_ref or DEFAULT_EP_REF
    per_ep = defaultdict(lambda: defaultdict(float))
    per_ep_out = defaultdict(lambda: defaultdict(float))
    if not keys:  # --endpoints 미지정(REQ-038) — E# 인덱스를 귀속할 대상이 없다
        return per_ep, per_ep_out
    for run_id in run_ids:
        subagents = Path(runs) / run_id / "transcript" / "subagents"
        if not subagents.is_dir():
            continue
        for meta_f in subagents.glob("agent-*.meta.json"):
            meta = json.loads(meta_f.read_text())
            m = ep_ref.match(meta.get("description", ""))
            if not m:
                continue
            idx = int(m.group(1)) - 1
            if not 0 <= idx < len(keys):
                # 트랜스크립트가 참조하는 EP 번호가 --endpoints 목록 밖 —
                # 다른 데이터셋의 endpoints를 물린 경우다. 크래시 대신 귀속
                # 불가로 건너뛰되, 조용한 생략 금지 원칙대로 알린다
                # (usability REQ-024 계열: 불일치 입력 방어).
                warnings.warn(
                    f"{run_id}/{meta_f.name}: EP 인덱스 {idx + 1}이 --endpoints "
                    f"목록({len(keys)}건) 밖 — 귀속에서 제외. endpoints.json이 "
                    "이 데이터셋과 맞는지 확인하십시오.")
                continue
            key = keys[idx]
            agg_f = meta_f.with_name(meta_f.stem.replace(".meta", "") + ".jsonl")
            seen, cost, out_t = set(), 0.0, 0
            for line in agg_f.read_text().splitlines():
                rec = json.loads(line)
                if rec.get("type") != "assistant":
                    continue
                message = rec.get("message") or {}
                if message.get("id") in seen:
                    continue
                seen.add(message.get("id"))
                usage = message.get("usage") or {}
                # legacy 동작 보존: 'opus' 포함 여부만 보고 나머지는 sonnet으로 본다.
                # pricing.resolve와 미묘하게 다르다(haiku가 sonnet으로 falls back) —
                # 골든 보존이 일관성보다 우선이다. 커스텀 가격표에 그 키가 없으면
                # resolve로 폴백한다.
                model = "opus" if "opus" in (message.get("model") or "") else "sonnet"
                if model not in pricing.models:
                    model = pricing.resolve(message.get("model") or "")
                cost += pricing.msg_cost(usage, model)
                out_t += usage.get("output_tokens", 0)
            per_ep[key][run_id] += cost
            per_ep_out[key][run_id] += out_t
    return per_ep, per_ep_out
