# token-stats

실험 run 원장·트랜스크립트에서 단계별·산출물종류별·EP별 토큰 사용량을 추출하는 통계 도구.

**시작점: `README.md`** — 설치·실행·프로파일. 분리·개선 미션의 배경은 `HANDOFF.md`,
설계 근거는 `docs/superpowers/specs/2026-07-16-tokenstats-standalone-design.md`,
요구사항은 `docs/superpowers/requirements/2026-07-16-tokenstats-standalone-requirements.md`
참고.

- 실행은 `python3.12`(시스템 python3가 그보다 낮으면 설치 단계에서 바로 막힌다).
  테스트는 `.venv/bin/python -m pytest`.
- **골든 테스트(`tests/golden/`)가 이 저장소의 안전그물이다** — 커밋된 리포트를
  정답지로 삼아 회귀를 잡는다. 수치가 바뀌면 그건 회귀이거나 의도된 변경이며, 후자면
  사유를 커밋에 명시한다. (`tests/golden/token-stats.session1.md`가 "3 run 중앙값"을
  적어둔 채로 남아 있는 것도 의도된 것이다 — 실제 도구는 지금 "1 run 중앙값"을 정확히
  내는데, 골든은 산문이 빠지기 전 시점을 고정해 "수치는 그대로, 산문만 빠졌다"를
  증명하는 용도이므로 재생성하지 않는다.)
- 도구는 **수치·표만** 산출한다. 해석 산문은 `tokenstats-narrate`(옵셔널, 환각 가드
  포함)나 `docs/reports/`가 담당한다 — 도구 소스에 결론을 박아두면 다른 데이터셋에
  물렸을 때 거짓이 된다(실제로 그랬던 사례가 `docs/reports/2026-07-16-session1-token-stats-해설.md`
  머리말에 기록돼 있다).
- 계약 문서: `docs/stats-json-contract.md`(`--json` 산출물 스키마),
  `docs/profile-schema.md`(프로파일 TOML + 도메인 설정 섹션), `docs/kn-estimator-contract.md`
  (`build_slices` 인터페이스).
- 도메인 상수(가격표·분류표·마커·단계 체계·마커셋)의 정본은 `tokenstats/core/domain.py`
  기본값 + 프로파일 TOML 덮어쓰기다(범용화 ①·②, 2026-07-17 —
  `docs/superpowers/requirements/2026-07-17-generalization-p1-p2-requirements.md`).
  기본값은 legacy-exp 상수와 동일해야 한다(행위 보존).
