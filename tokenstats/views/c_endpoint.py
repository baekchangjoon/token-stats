"""뷰 C — 엔드포인트별 비용 · SUT 코드 사이즈(w) 대비.

이 뷰만 kn_estimator(정적 슬라이스 w)에 의존한다. EP별 비용 귀속 자체는
`_ep_attribution`이 담당하며 kn_estimator와 무관하다 — 뷰 D가 그것을 공유한다.

출력 문자열은 legacy `tools/token_stats.py`와 byte-identical 해야 한다.
"""
from pathlib import Path

from tokenstats.core.elasticity import loglog
from tokenstats.core.stats import med


def load_build_slices():
    """kn_estimator.scan.build_slices를 가져온다.

    vendored scan.py는 `sys.path.insert(..., "harness")` 후 `import endpoints`를 한다
    (저장소 레이아웃 가정). harness/ 는 core/endpoints.py로 이관돼 사라졌으므로,
    같은 이름의 모듈을 sys.modules에 미리 넣어 그 import를 충족시킨다.
    사본 자체는 고치지 않는다 — 이웃 세션의 upstream과 갈라지지 않기 위해서다.

    반환: (build_slices | None, reason | None) — 양 경로 동일 arity.
    """
    try:
        import sys

        from tokenstats.core import endpoints as _core_ep
        sys.modules.setdefault("endpoints", _core_ep)
        from tokenstats.vendor.kn_estimator import scan
        return scan.build_slices, None
    except Exception as e:
        return None, f"kn_estimator 사용 불가: {e}"


_HEADER = ["## C. 엔드포인트별 비용 · SUT 코드 사이즈(w) 대비", "",
           "**무엇을 보여주나**: \"코드가 큰 엔드포인트일수록 토큰이 많이 드는가?\"에 대한",
           "실측 답. per_endpoint 암은 엔드포인트×스테이지마다 서브에이전트를 따로 스폰하므로,",
           "각 서브에이전트의 메타(E1~E8)를 통해 **비용을 엔드포인트 단위로 정확히 귀속**할 수",
           "있다 (3 run 중앙값, 프로젝트 공통 단계 prestep/step1 제외).", "",
           "**w란**: kn-estimator의 정적 슬라이스 — 그 엔드포인트를 처리할 때 LLM이 읽게 될",
           "코드량 근사 (핸들러 본문 + 주입된 서비스/DAO 추적 + MyBatis XML, bytes/4).", "",
           "**읽는 법**: 'w 배수'와 '비용 배수'는 각 열의 최솟값을 1로 잡은 상대값이다. 두",
           "배수가 비례하면 \"코드 크기가 비용을 결정\", 무관하면 \"고정 오버헤드가 지배\"다.", "",
           "| Endpoint | w (tokens) | **w 배수** | EP당 비용 | **비용 배수** | $/1K·w | output |",
           "|---|---|---|---|---|---|---|"]


def _slices(build_slices, sut: Path, eps: list[dict]):
    """kn_estimator 정적 슬라이스 → (w, external_call) 맵.

    build_slices는 load_build_slices()로 얻은 kn_estimator.scan.build_slices다.
    """
    slices = build_slices(str(sut), eps)
    w = {f"{s['endpoint']['method']} {s['endpoint']['path']}": s["w_tokens"] for s in slices}
    ext = {f"{s['endpoint']['method']} {s['endpoint']['path']}": s["external_call"] for s in slices}
    return w, ext


def render(sut: Path, keys: list[str], eps: list[dict], per_ep, per_ep_out):
    """(md 줄 목록, view_data).

    표가 생략되면 view_data는 `{"rendered": False, "skipped_reason": <사유>, "ext_flag":
    None}`이다 — ext_flag가 None인 두 원인(① kn_estimator 자체가 없음 ② kn_estimator는
    있지만 EP 귀속 표본이 0건)을 뷰 D가 구분해서 밝힐 수 있도록 사유를 함께 낸다. 사유
    없이 ext_flag=None만 보이면 뷰 D가 "kn_estimator 없음"이라고 잘못 단정하게 된다
    (HANDOFF §3-2 개선 1호 — rv3는 kn_estimator가 멀쩡히 있고 EP 귀속 표본만 0건).
    """
    build_slices, reason = load_build_slices()
    if build_slices is None:
        return ([_HEADER[0], "", f"> **생략** — {reason}", ""],
                {"rendered": False, "skipped_reason": reason, "ext_flag": None})
    w, ext = _slices(build_slices, sut, eps)
    out = list(_HEADER)
    pairs = []
    rows_c = []
    for key in keys:
        costs = list(per_ep[key].values())
        outs = list(per_ep_out[key].values())
        if not costs:
            continue
        c, o = med(costs), med(outs)
        pairs.append((w[key], c))
        rows_c.append((key, w[key], c, o))
    if not rows_c:
        # HANDOFF §3-2 개선 1호: per_endpoint 토폴로지 arm이 데이터셋에 없으면(예: rv3)
        # per_ep가 전 엔드포인트에서 비어 rows_c가 0건 — min()이 ValueError로 죽는다.
        # kn_estimator는 있지만(build_slices 성공) EP 귀속 표본이 없는 경우다.
        empty_reason = "EP 귀속 표본 0건 — per_endpoint 토폴로지 arm이 이 데이터셋에 없습니다"
        return ([_HEADER[0], "", f"> **생략** — {empty_reason}", ""],
                {"rendered": False, "skipped_reason": empty_reason, "ext_flag": None})
    w_min = min(r[1] for r in rows_c) or 1
    c_min = min(r[2] for r in rows_c) or 1
    rows_data = []
    for key, wv, c, o in rows_c:
        out.append(f"| {key} | {wv:,} | {wv/w_min:.1f}x | ${c:.2f} | {c/c_min:.2f}x "
                   f"| ${c/(wv/1000):.2f} | {o/1000:.1f}K |")
        rows_data.append({"endpoint": key, "w_tokens": wv, "w_ratio": wv / w_min,
                          "cost_usd": c, "cost_ratio": c / c_min,
                          "cost_per_1k_w": c / (wv / 1000), "output_tokens": o})
    elasticity = None
    # log-log 탄성 (α 실측)
    if len(pairs) >= 4:
        beta, r, n = loglog(pairs)
        w_span = max(p[0] for p in pairs) / min(p[0] for p in pairs)
        c_span = max(p[1] for p in pairs) / min(p[1] for p in pairs)
        elasticity = {"alpha": beta, "r": r, "n": n, "w_span": w_span, "c_span": c_span}
        out += ["", "### 해설: 코드 크기와 비용은 거의 무관하다", "",
                f"위 표에서 w 배수는 최대 **{w_span:.0f}x**까지 벌어지지만 비용 배수는"
                f" **{c_span:.1f}x** 안에 머문다. 이를 정량화한 것이 log-log 탄성 α다:", "",
                "```",
                "비용 ∝ w^α 로 가정하고 로그-로그 회귀하면",
                f"  α(실측) = {beta:.2f},  상관계수 r = {r:.2f}  (n={n})",
                "  α=1이면 '코드 2배 → 비용 2배', α=0이면 '코드 크기 무관'",
                "```", "",
                f"α≈{beta:.2f}, r≈{r:.2f}은 사실상 **무상관**이다. 왜 그런가:", "",
                "1. **고정 턴 오버헤드가 지배** — 엔드포인트 하나를 처리하려면 코드가 크든 작든"
                " 스폰→지침 로드→파일 열기→산출물 작성→보고의 기본 턴 세트가 돈다. 이 고정분이"
                " EP당 $5~6이고, 코드 크기가 더하는 변동분은 그 위의 ±$3 수준이다.",
                "2. **LLM은 파일 전체를 읽지 않는다** — w는 '읽을 수 있는 코드량'의 상한이지"
                " 실제 읽는 양이 아니다. 큰 서비스 파일도 핸들러 관련 부분만 Grep/부분 Read로"
                " 접근하는 패턴이 트랜스크립트에서 관찰된다.",
                "3. 예외가 규칙을 증명한다 — 표에서 비용 배수 상위(traffic excel, history excel)는"
                " w가 아니라 **산출물 요구가 복잡한**(엑셀 생성 검증, 다단계 전처리) 엔드포인트다.",
                "", "**kn-estimator 함의**: 기본 α=0.5는 이 SUT에서 w의 영향을 과대평가한다 —"
                " 민감도 밴드 하한(α=0)이 실측에 가깝다. 단 n=8 단일 프로젝트 관측이므로 기본값"
                " 변경 대신 밴드를 유지하고, w의 역할은 비용 예측보다 **청크 균형 배치**"
                "(무거운 EP가 한 청크에 몰리지 않게)로 이해하는 것이 안전하다."]
    return out, {"rendered": True, "ext_flag": {k: ext.get(k) for k in keys},
                "rows": rows_data, "elasticity": elasticity}
