"""(호환 shim) 정의는 tokenstats/core/runner.py로 승격 — segmentation REQ-020."""
from tokenstats.core.runner import (RUNNERS, TIMEOUT_S,  # noqa: F401
                                    RunnerFailed, run_runner)
