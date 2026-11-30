"""Coding-round contracts, defined now so the rest of the system can be built against them. The round itself is not
available yet (domain/policies.py marks it unavailable); see execution/coding_sandbox/README.md for the design."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TestCase(BaseModel):
    name: str
    stdin: str = ""
    expected_stdout: str
    hidden: bool = True  # hidden tests never reach the browser or the model


class Submission(BaseModel):
    language: Literal["python", "javascript", "java", "cpp"]
    source: str = Field(max_length=100_000)


class TestResult(BaseModel):
    name: str
    status: Literal["passed", "failed", "error", "timeout", "memory_limit"]
    runtime_ms: int = 0
    stdout_excerpt: str = ""  # only for visible tests


class ExecutionResult(BaseModel):
    submission_id: str
    status: Literal["completed", "compile_error", "rejected", "sandbox_unavailable"]
    tests: list[TestResult] = []
    compile_output: str = ""
