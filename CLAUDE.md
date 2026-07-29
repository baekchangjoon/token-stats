# token-stats

실험 run 원장·트랜스크립트에서 단계별·산출물종류별·EP별 토큰 사용량을 추출하는 통계 도구.

**시작점: `README.md`** — 설치·실행·프로파일. `docs/guide.md`가 사용자 가이드,
`docs/profile-schema.md`가 프로파일 TOML 스키마의 정본. 임의의 에이전트
실험/세션 데이터에 쓰는 범용 도구로, 도메인(마커·단계·분류·단가)은 코드가 아니라
프로파일 TOML로 선언한다 — 배경·설계 근거는
`docs/superpowers/specs/2026-07-29-full-generalization-design.md`, 요구사항은
`docs/superpowers/requirements/2026-07-29-full-generalization-requirements.md` 참고.

- 실행은 `python3.12`(시스템 python3가 그보다 낮으면 설치 단계에서 바로 막힌다).
  테스트는 `.venv/bin/python -m pytest`.
- **골든 테스트(`tests/golden/`)가 이 저장소의 안전그물이다** — 동봉 합성
  예제(`examples/demo/`) 산출을 정답지로 삼아 회귀를 잡는 **현행 출력의 회귀 앵커**다.
  수치가 바뀌면 그건 회귀이거나 의도된 변경이며, 의도된 변경이면 골든을
  재생성하고(실제 CLI를 재실행해 산출 — 별도 생성 스크립트가 아니라) 사유를
  커밋에 명시한다.
- 도구는 **수치·표만** 산출한다. 해석 산문은 `tokenstats-narrate`(옵셔널, 환각 가드
  포함)가 담당한다 — 도구 소스에 결론을 박아두면 다른 데이터셋에 물렸을 때
  거짓이 된다.
- 계약 문서: `docs/stats-json-contract.md`(`--json` 산출물 스키마),
  `docs/profile-schema.md`(프로파일 TOML + 도메인 설정 섹션), `docs/kn-estimator-contract.md`
  (`build_slices` 인터페이스), `docs/ledger-contract.md`(`run_ledger.jsonl` 입력 계약).
- 도메인 상수(가격표·분류표·마커·단계 체계·마커셋)의 정본은 `tokenstats/core/domain.py`
  기본값 + 프로파일 TOML 덮어쓰기다. 가격표·분류표는 범용 기본값을 갖지만,
  마커 이름·단계 체계·marker_sets는 **선언 없이는 아무 의미도 없는 빈 기본값**이다 —
  특정 실험의 규약을 다른 데이터셋에 강요하지 않는다(완전 범용화, 2026-07-29).
