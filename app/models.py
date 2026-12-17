"""Pydantic request/response schemas. Input size limits live here so oversized jobs are
rejected (HTTP 422) before any container is started.
"""
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

MAX_CODE_CHARS = 20_000
MAX_TESTS = 50
MAX_TESTS_JSON_BYTES = 100_000
MAX_TIMEOUT_S = 10


class TestCase(BaseModel):
    __test__ = False  # stop pytest mistaking this class for a test class
    input: list[Any]
    expected: Any


class RunRequest(BaseModel):
    language: Literal["python"]
    code: str = Field(max_length=MAX_CODE_CHARS)
    # Must be a plain identifier: it is only ever used as a dict key lookup, never evaluated.
    function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    test_cases: list[TestCase] = Field(min_length=1, max_length=MAX_TESTS)
    timeout_seconds: float = Field(default=5, gt=0, le=MAX_TIMEOUT_S)

    @model_validator(mode="after")
    def _tests_not_huge(self):
        if len(json.dumps([t.model_dump() for t in self.test_cases])) > MAX_TESTS_JSON_BYTES:
            raise ValueError(f"test_cases larger than {MAX_TESTS_JSON_BYTES} bytes")
        return self


class TestResult(BaseModel):
    __test__ = False
    test_id: int
    passed: bool
    actual: Any = None
    expected: Any = None
    error: str | None = None


class RunResponse(BaseModel):
    execution_id: str
    # completed | syntax_error | runtime_error | timeout | output_limit
    status: str
    error: str | None = None
    tests_passed: int
    tests_failed: int
    reward: float  # passed / total, always computed on the host
    execution_time_ms: int
    results: list[TestResult]
