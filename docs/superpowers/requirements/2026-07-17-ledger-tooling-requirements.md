# token-stats 원장 도구·사용성 요구사항 (2026-07-17, 2차)

> 미션 출처: 사용자 결정 — "사용자는 token-stats 내부를 몰라도 비용 통계를 얻을 수
> 있어야 하고, 사용 가이드가 필요하다." 번호는 REQ-035에 이어 잇는다.

## REQ-036 — 원장 입력 스키마가 계약으로 문서화된다
- Must / 문서. `docs/ledger-contract.md` — token-stats가 읽는 필드 10개와 의미,
  `tokenstats-ledger`의 회계 규칙(생성 측 정본), script 모드.
- 수용: 문서 존재 + 필드 목록이 실제 코드 사용처와 일치. 🟢

## REQ-037 — 트랜스크립트에서 원장을 생성한다 (`tokenstats-ledger`)
- Must / Functional. 하네스 없이 `runs/` 스캔 또는 `--run` 단건으로
  `run_ledger.jsonl` 생성. run_id 템플릿 역파싱(불가 시 `--arm/--n/--rep` 직접 지정),
  중복 run_id 거부(`--replace`로 교체), 프로파일 `[pricing]` 연동, script 모드
  (`<run_id>_<stage>.json`) 지원. 종료코드 0/2 규약 준수.
- **parity 게이트**: 커밋된 세션1 원장(하네스 산출)과 행 단위 전 필드 일치
  (transcript 모드 10/10행, script 모드 9/9행 — run_total 반올림만 의도된 차이).
  재생성 원장으로 돌린 token-stats가 골든 표 수치 순서열(298토큰)을 재현.
- 수용 테스트: `tests/test_ledger_gen.py` 8건. 🟢

## REQ-038 — --endpoints/--sut 없이도 동작한다
- Must / Functional. 두 입력은 코드크기 조인(뷰 C/C′)과 EP 귀속에만 필요하므로
  옵션으로 격하. 생략 시 의존 뷰만 사유와 함께 생략(본문+stderr+stats.json),
  뷰 A/B·A′/대사/B′는 정상. 지정했는데 없는 경로는 여전히 exit 2.
- 행위 보존: 두 입력을 준 경로는 종전과 동일(골든 게이트 겸함).
- 수용 테스트: `tests/test_optional_inputs.py` 3건. 🟢

## REQ-039 — 내부 지식 없이 끝까지 가는 사용자 가이드
- Must / 문서. `docs/guide.md` — 준비물(run 디렉터리 레이아웃), 원장 생성, 프로파일
  없는 첫 실행, 프로파일 작성(도메인 섹션 포함), 리포트 해석, 트러블슈팅 표, 한계.
  README가 가이드를 첫 진입점으로 안내. 🟢

## 추적

| REQ | 수용 근거 | Status |
|---|---|---|
| REQ-036 | docs/ledger-contract.md + 필드 대조 | 🟢 |
| REQ-037 | test_ledger_gen.py 8건 (parity·왕복·중복·직접지정·unknown·역파싱) | 🟢 |
| REQ-038 | test_optional_inputs.py 3건 + 기존 골든 전체 green | 🟢 |
| REQ-039 | docs/guide.md + README 진입점 | 🟢 |

2026-07-17 실측: `.venv/bin/python -m pytest tests -q` → **171 passed, 1 skipped**.
