"""옵셔널 LLM 서술기 (REQ-017/018/019).

도구(cli_stage/cli_token)는 stats.json만 낸다. 이 패키지는 그 stats.json을 읽어
해설 산문을 쓰는 별도 3층을 이룬다 — 서술기가 죽거나 숫자를 지어내도 이미 낸
report.md/stats.json은 훼손되지 않는다(REQ-019).

- `runner.py`: 비대화형 LLM 서브프로세스 1회 실행 (claude/agy/cursor-agent/gemini).
- `verify.py`: 환각 가드 — 산문이 인용한 수치가 stats.json에 실재하는지 검증(REQ-018).
"""
