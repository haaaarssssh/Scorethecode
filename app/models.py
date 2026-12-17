"""Request aur response ke Pydantic models. Input ki size limits yahin lagti hain, taaki bahut
bada input container start hone se PEHLE hi reject (HTTP 422) ho jaaye.
"""
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

MAX_CODE_CHARS = 20_000
MAX_TESTS = 50
MAX_TESTS_JSON_BYTES = 100_000
MAX_TIMEOUT_SECONDS = 10


class TestCase(BaseModel):
    __test__ = False  # pytest ko confuse na ho ki yeh test class hai
    input: list[Any]
    expected: Any


class RunRequest(BaseModel):
    language: Literal["python"]
    code: str = Field(max_length=MAX_CODE_CHARS)
    # function_name sirf simple naam ho sakta hai (letters, numbers, underscore).
    # Hum ise sirf dictionary lookup mein use karte hain, kabhi eval nahi karte.
    function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    test_cases: list[TestCase] = Field(min_length=1, max_length=MAX_TESTS)
    timeout_seconds: float = Field(default=5, gt=0, le=MAX_TIMEOUT_SECONDS)

    @model_validator(mode="after")
    def check_tests_size(self):
        # Poore test cases ka total size bhi limit mein hona chahiye.
        tests_as_text = json.dumps([t.model_dump() for t in self.test_cases])
        if len(tests_as_text) > MAX_TESTS_JSON_BYTES:
            raise ValueError("test_cases bahut bade hain (limit " + str(MAX_TESTS_JSON_BYTES) + " bytes)")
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
    status: str  # completed / syntax_error / runtime_error / timeout / output_limit
    error: str | None = None
    tests_passed: int
    tests_failed: int
    reward: float  # passed / total, hamesha host par calculate hota hai (sandbox par bharosa nahi)
    execution_time_ms: int
    results: list[TestResult]
