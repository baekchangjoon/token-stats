# examples/demo

`tokenstats/profiles/demo.toml`(`--profile demo`)이 소비하는 동봉 합성 데이터셋이다 —
`examples/demo/generate.py`가 시드 고정 PRNG로 결정적으로 만든 것이며(재실행 결과는
커밋본과 byte 동일), 단일 세션 arm(`solo-n3-r1`/`solo-n3-r2`)과 서브에이전트 arm
(`team-n3-r1`)의 트랜스크립트, `endpoints.json`(Item API 3개 엔드포인트), 그 엔드포인트를
구현하는 최소 Java SUT(`sut/`), 그리고 그 트랜스크립트에서 뽑은 `run_ledger.jsonl`을 담는다 —
실제 실험 기록이 아니라 도구 자체의 회귀 앵커·첫 실행 예제 용도다.
