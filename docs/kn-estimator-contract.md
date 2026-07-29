# kn_estimator 인터페이스 계약

`token-stats`의 뷰 C(엔드포인트별 비용 · SUT 코드 사이즈 대비)만 이 의존성을 쓴다.
다른 뷰(A/B/D)와 `stage-stats`는 kn_estimator 없이도 완전히 동작한다.

## 뭘 가져다 쓰는가

`tokenstats/vendor/kn_estimator/scan.py`의 함수 하나:

```python
build_slices(root: str, eps: list[dict]) -> list[dict]
```

- `root` — SUT 소스 트리 경로(`--sut` 인자를 문자열로 바꾼 것)
- `eps` — `tokenstats/core/endpoints.py`의 `load_endpoints(path)`가 반환하는
  `(keys, eps)` 튜플의 두 번째 값. 각 원소는 `{"controller", "file", "method",
  "path", "handler", "json"}` 형태의 dict(엔드포인트 인벤토리 원본, `endpoints.json`의
  `"n8"` 배열에서 그대로 옴)

반환값은 `eps`와 같은 길이의 리스트다. 각 원소(형태 예시 — 값은 `examples/demo/sut` 기준):

```python
{
    "endpoint": {"controller": "ItemController", "file": "src/main/java/demo/ItemController.java",
                 "method": "GET", "path": "/items", "handler": "listItems", "json": True},
    "w_tokens": 7655,               # 이 엔드포인트를 처리할 때 LLM이 읽을 코드량 근사
    "handler_tokens": 443,          # 핸들러 메서드 본문만
    "controller_shared_tokens": 6497,  # 컨트롤러 파일 전체(핸들러 여럿이 공유)
    "files": [...],                 # w_tokens 계산에 실제로 포함된 파일 경로들
    "unresolved": [],               # 타입 해석에 실패한 의존성 이름들(있으면 w가 프로젝트 중앙값으로 보정됨)
    "external_call": False,         # RestTemplate/WebClient 주입이 있으면 True
}
```

`tokenstats/views/c_endpoint.py`는 `s["endpoint"]["method"] + " " + s["endpoint"]["path"]`로
키를 만들어 `w_tokens`(뷰 C 표의 "w" 열)와 `external_call`(뷰 D의 "정적 스캔
external_call 플래그")을 뽑아 쓴다 — 그 두 필드 외에는 소비하지 않는다.

## 왜 그냥 import하지 않고 어댑터가 필요한가

vendored `scan.py`는 이 저장소 소유가 아니다 — 이웃 세션(`../kn-estimator`)에서
독립적으로 관리되는 사본을 그대로 복사해온 것이고, 원본을 고치면 그 세션의
upstream과 갈라진다. 그런데 그 사본 15~16행은:

```python
sys.path.insert(0, str(HERE.parent.parent / "harness"))
import endpoints as _ep  # 경로 조인 수정판 스캐너 재사용
```

즉 **`../../harness/` 라는 저장소 레이아웃을 코드에 가정**하고 있다. `token-stats`가
독립화되면서 `harness/endpoints.py`는 `tokenstats/core/endpoints.py`로 이관되고
원래의 `harness/` 디렉터리는 삭제된다(E2E-5가 이 삭제 상태를 검증한다). 아무 조치
없이 vendored 사본을 그대로 옮기면, kn_estimator가 "없어서 뷰 C를 생략"하는 게
아니라 **`import endpoints`가 `ModuleNotFoundError`로 크래시**한다 — 이 저장소
자체에는 더 이상 `harness/`가 없기 때문이다.

해결책은 `tokenstats/views/c_endpoint.py`의 `load_build_slices()`다:

```python
def load_build_slices():
    try:
        import sys
        from tokenstats.core import endpoints as _core_ep
        sys.modules.setdefault("endpoints", _core_ep)   # vendored scan의 import를 충족시킨다
        from tokenstats.vendor.kn_estimator import scan
        return scan.build_slices, None
    except Exception as e:
        return None, f"kn_estimator 사용 불가: {e}"
```

`sys.modules.setdefault("endpoints", ...)`가 핵심이다 — vendored `scan.py`가
`import endpoints`를 실행하기 **전에**, 파이썬 import 시스템에 "`endpoints`라는
이름의 모듈은 이미 로드돼 있고 그게 바로 `tokenstats.core.endpoints`다"라고
먼저 알려준다. 그러면 `scan.py`의 `sys.path.insert` + `import endpoints`가 실행돼도
파이썬은 그 모듈을 새로 파일에서 찾지 않고 이미 등록된 것을 재사용한다. `scan.py`
자체는 한 글자도 고치지 않는다.

이 어댑터가 성립하려면 전제가 하나 있다: **`tokenstats.core.endpoints`가
vendored `scan.py`가 실제로 참조하는 API(`scan` — `inventory()`가 호출,
`_methods` — `_handler_span_tokens()`가 호출)를 그대로 제공해야 한다.**
`token-stats` 독립화 작업(P1)에서 이 모듈을 이관할 때 이 두 함수의 시그니처를
바꾸지 않은 이유가 이것이다 — 바꾸면 vendored `scan.py`가 그 함수를 못 찾아
조용히 깨진다. (`select_n8`/`N1`은 특정 실험 전용 N=8 선정 유틸이라 vendored
`scan.py`가 참조하지 않는다 — generalization Task 8에서 죽은 코드로 삭제됐다.)

## 실패 시 동작 — optional import

`load_build_slices()`는 성공/실패 양쪽 경로가 **같은 형태**(2-튜플)를 반환한다 —
`(build_slices 함수, None)` 또는 `(None, 사유 문자열)`. 호출부는 항상 이렇게
언패킹한다:

```python
fn, reason = load_build_slices()
if fn is None:
    skip_view("C", reason)  # 뷰 C 전체를 "생략 + 사유"로 렌더
```

kn_estimator가 없거나(패키지 자체 부재), `harness/` 삭제로 위 어댑터가 실패하거나,
그 밖의 어떤 이유로든 import에 실패하면 뷰 C는 **크래시하지 않고** 표 대신
`> **생략** — kn_estimator 사용 불가: <원인>` 한 줄을 낸다. `stats.json`에는
`{"rendered": false, "skipped_reason": "..."}`로 남는다(`docs/stats-json-contract.md`
참고).

## 뷰 C와 뷰 D의 의존 분리

과거 코드는 뷰 D(외부연동 유무별)가 뷰 C의 반환값을 그대로 받아썼다 —
`view_per_endpoint`가 함수 본문 안에서 `import scan`을 했고, kn_estimator가 없으면
`main()` 전체가 죽었다. 지금은 두 값을 분리한다:

| 데이터 | kn_estimator 의존 | 소속 |
|---|---|---|
| `per_ep`(엔드포인트별 비용/output 중앙값) | 없음 — 서브에이전트 메타의 `E#` 라벨에서만 나온다 | `tokenstats/views/_ep_attribution.py`. 뷰 C·D가 공유 |
| `pairs`/`w_tokens`(코드 크기) | 있음 | 뷰 C 전용 |
| `ext_flag`(외부 연동 정적 플래그) | 있음, 대체 출처 없음 | 뷰 C가 계산해 뷰 D에 넘김. kn_estimator가 없으면 이 **항목만** 생략된다 — 뷰 D의 나머지(스텁 유무 비교)는 정상 렌더 |

kn_estimator가 없어도 뷰 D의 "스텁 산출 엔드포인트 vs 비산출 비교"는 `per_ep`만으로
계산되므로 정상 렌더된다. `ext_flag`를 빈 값으로 두고 "0건/8"이라고 찍으면 "외부
연동이 없다"로 잘못 읽히는 조용한 왜곡이 되므로, `ext_flag`가 없을 때는 그 줄
자체를 생략하고 사유를 남긴다(`docs/stats-json-contract.md`의 뷰 D 절 참고).
