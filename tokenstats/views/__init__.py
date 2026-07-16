"""token-stats의 뷰들.

각 뷰는 순수 렌더 함수다 — 입력은 이미 로드된 데이터와 프로파일, 출력은 md 줄 목록.
IO는 cli_token이 담당한다 (cli_stage/stage.render와 같은 규약).
"""
