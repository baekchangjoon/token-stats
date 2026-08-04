"""LLM 러너 — 비대화형 서브프로세스 1회 실행 (REQ-017).

인증은 각 CLI의 기존 로그인 세션을 그대로 쓴다. 이 도구는 API 키를 읽지도,
저장하지도 않는다 — 표준 라이브러리(subprocess)만으로 이미 설치된 CLI를 1회
호출할 뿐이다.

러너는 교체 가능하다(`--runner`). 어느 러너든 "죽거나, 없거나, 응답이 없거나"는
전부 `RunnerFailed`로 통일해 exit 3(러너 실패)로 이어지게 한다 — exit 1(가드
위반, 프롬프트·모델 문제)과 exit 3(러너 실패, 환경 문제)을 구분해야 대응이
갈리기 때문이다(REQ-019).

narrate와 tokenstats-segment가 공유(segmentation REQ-020). `tokenstats/runner/`
(실험 오케스트레이터 invoker)와 별개 모듈이다 — 혼동 주의.
"""
import shutil
import subprocess

RUNNERS = {
    "claude": lambda prompt: ["claude", "-p", prompt],
    "agy": lambda prompt: ["agy", "-p", prompt],
    "cursor-agent": lambda prompt: ["cursor-agent", "-p", prompt, "--model", "auto"],
    "gemini": lambda prompt: ["gemini", "-p", prompt],
    "kiro": lambda prompt: ["kiro-cli", "chat", prompt, "--no-interactive"],
}

TIMEOUT_S = 300


class RunnerFailed(Exception):
    """러너가 없거나, 비0 종료했거나, 타임아웃했거나, 빈 출력을 냈거나, OS 호출에
    실패했을 때(예: 프롬프트가 너무 길어 ARG_MAX를 넘는 Errno 7)."""


def run_runner(name: str, prompt: str) -> str:
    """`name` 러너를 1회 실행해 stdout(산문)을 반환한다. 실패 시 RunnerFailed."""
    if name not in RUNNERS:
        raise RunnerFailed(f"알 수 없는 러너 '{name}'. 가능: {', '.join(sorted(RUNNERS))}")
    if shutil.which(RUNNERS[name]("x")[0]) is None:
        raise RunnerFailed(f"러너 '{name}' 가 이 머신에 없습니다 (PATH에서 못 찾음)")
    try:
        p = subprocess.run(RUNNERS[name](prompt), capture_output=True, text=True,
                           timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise RunnerFailed(f"러너 '{name}' 타임아웃 ({TIMEOUT_S}s)")
    except OSError as e:
        raise RunnerFailed(f"러너 '{name}' 실행 실패(OS): {e}")
    if p.returncode != 0:
        raise RunnerFailed(f"러너 '{name}' 비0 종료({p.returncode}): {p.stderr[:400]}")
    if not p.stdout.strip():
        raise RunnerFailed(f"러너 '{name}' 가 빈 출력을 냈습니다")
    return p.stdout
