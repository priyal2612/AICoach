"""How a coding round will run candidate code: always in an isolated sandbox process, never in the API or agent
worker. Only the interface exists today; NotConfiguredSandbox answers until execution/coding_sandbox/ is built."""

from __future__ import annotations

from typing import Protocol

from ai_interview.modes.coding.schemas import ExecutionResult, Submission, TestCase


class SandboxClient(Protocol):
    def run(self, submission_id: str, submission: Submission, tests: list[TestCase], *, time_limit_ms: int,
            memory_limit_mb: int) -> ExecutionResult: ...


class NotConfiguredSandbox:
    def run(self, submission_id: str, submission: Submission, tests: list[TestCase], *, time_limit_ms: int,
            memory_limit_mb: int) -> ExecutionResult:
        return ExecutionResult(submission_id=submission_id, status="sandbox_unavailable")
