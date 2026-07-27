"""뷰 C — 엔드포인트별 비용 · SUT 코드 사이즈(w) 대비.

이 뷰만 kn_estimator(정적 슬라이스 w)에 의존한다. EP별 비용 귀속 자체는
`_ep_attribution`이 담당하며 kn_estimator와 무관하다 — 뷰 D가 그것을 공유한다.

표의 **수치**는 legacy `tools/token_stats.py`와 동일해야 한다(tests/test_golden.py의
표 수치 순서열 게이트). 정적 해석 산문은 P3에서 제거됐으므로 byte-identical은 더 이상
성립하지 않는다 — 계산되지 않는 결론을 이 모듈에 다시 넣지 않는다.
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


_TITLE = "## C. 엔드포인트별 비용 · SUT 코드 사이즈(w) 대비"


def _header(n_runs: int) -> list[str]:
    """표 헤더. run 수는 실제로 귀속에 기여한 run 수에서 계산한다.

    legacy는 "3 run 중앙값"을 소스에 박아뒀는데, 세션1에서조차 거짓이었다:
    EP 귀속은 서브에이전트 meta의 description이 `E#`로 시작하는 것만 집계하는데
    per_endpoint-n8-r1/-r2는 그 형식이 아니어서 0/50건이 매치했고(-r3만 48/50건),
    정규식에 걸리지 않은 r1·r2는 조용히 탈락해 실제로는 단일 run 수치였다.
    귀속 계산 자체는 건드리지 않는다 — 바꾸면 표의 수치가 움직인다. 여기서는
    수치가 실제로 몇 run에서 나왔는지를 사실대로 밝히기만 한다.
    """
    return [_TITLE, "",
            "**무엇을 보여주나**: \"코드가 큰 엔드포인트일수록 토큰이 많이 드는가?\"에 대한",
            "실측 답. per_endpoint 암은 엔드포인트×스테이지마다 서브에이전트를 따로 스폰하므로,",
            "각 서브에이전트의 메타(E1~E8)를 통해 **비용을 엔드포인트 단위로 정확히 귀속**할 수",
            f"있다 ({n_runs} run 중앙값, 프로젝트 공통 단계 prestep/step1 제외).", "",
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
    if sut is None or not eps:
        # REQ-038: --sut/--endpoints 미지정이면 SUT 코드 크기 조인이 정의되지 않는다.
        reason = ("--sut/--endpoints 미지정 — SUT 코드 크기 w 조인을 할 수 없습니다. "
                  "뷰 A·B에는 필요하지 않은 입력입니다")
        return ([_TITLE, "", f"> **생략** — {reason}", ""],
                {"rendered": False, "skipped_reason": reason, "ext_flag": None})
    build_slices, reason = load_build_slices()
    if build_slices is None:
        return ([_TITLE, "", f"> **생략** — {reason}", ""],
                {"rendered": False, "skipped_reason": reason, "ext_flag": None})
    try:
        w, ext = _slices(build_slices, sut, eps)
    except KeyError as e:
        # 원인은 SUT가 아니라 endpoints.json — 뷰 C가 요구하는 file/handler 필드
        # 누락. SUT 탓으로 오진단하지 않는다 (품질 리뷰 I1).
        reason = f"endpoints.json 항목에 뷰 C 필수 필드가 없습니다: {e}"
        return ([_TITLE, "", f"> **생략** — {reason}", ""],
                {"rendered": False, "skipped_reason": reason, "ext_flag": None})
    except (FileNotFoundError, NotADirectoryError) as e:
        # usability REQ-024: --sut가 존재해도 기대 소스가 없으면(불완전 클론)
        # raw 트레이스백 대신 기존 '사유와 함께 생략' 계약으로 격하한다.
        reason = f"SUT 불완전 — 코드 스캔 실패: {type(e).__name__}: {e}"
        return ([_TITLE, "", f"> **생략** — {reason}", ""],
                {"rendered": False, "skipped_reason": reason, "ext_flag": None})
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
        return ([_TITLE, "", f"> **생략** — {empty_reason}", ""],
                {"rendered": False, "skipped_reason": empty_reason, "ext_flag": None})
    # 귀속에 실제로 기여한 run 수 — 헤더의 'N run 중앙값'이 이 값에서 나온다.
    #
    # Finding 3 (task-11 리뷰 라운드 1): 모든 엔드포인트의 run_id를 합집합하면 과대
    # 계상된다 — median은 EP마다 별도로 잡히는데(위 costs = per_ep[key].values()),
    # E1이 r1에서만, E2가 r3에서만 나왔다면 실제로는 EP당 단일 run median인데도
    # 합집합 크기(2)가 "2 run 중앙값"이라고 주장하게 된다. 대신 EP별 기여 run 수의
    # 최댓값을 쓴다 — 어떤 median도 실제 표본 수 이상으로 부풀려 보이지 않는다.
    # session1은 EP 귀속이 사실상 단일 run(r3)에서만 나와(§_header 문서 참고) 이
    # 값이 여전히 1이다 — 즉 이 변경으로 골든의 수치는 움직이지 않는다.
    contributing_runs = max((len(per_ep[key]) for key in keys if per_ep[key]), default=0)
    out = _header(contributing_runs)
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
        # 아래는 전부 실측값 보간이거나 α의 정의다 — 데이터가 바뀌면 값도 바뀐다.
        # 여기 있던 고정 결론("사실상 **무상관**이다", 1·2·3 항목, kn-estimator 함의)은
        # 세션1 데이터의 해석을 소스에 타이핑한 것이라 제거했다. 그 해석은
        # docs/reports/2026-07-16-session1-token-stats-해설.md 에 보존돼 있다.
        out += ["", "### 코드 크기(w) 대비 비용 탄성", "",
                f"위 표에서 w 배수는 최대 **{w_span:.0f}x**까지 벌어지지만 비용 배수는"
                f" **{c_span:.1f}x** 안에 머문다. 이를 정량화한 것이 log-log 탄성 α다:", "",
                "```",
                "비용 ∝ w^α 로 가정하고 로그-로그 회귀하면",
                f"  α(실측) = {beta:.2f},  상관계수 r = {r:.2f}  (n={n})",
                "  α=1이면 '코드 2배 → 비용 2배', α=0이면 '코드 크기 무관'",
                "```", ""]
    return out, {"rendered": True, "ext_flag": {k: ext.get(k) for k in keys},
                "rows": rows_data, "elasticity": elasticity}
