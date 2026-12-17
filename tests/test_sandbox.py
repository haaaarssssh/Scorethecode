"""Sandbox tests: every case runs a real container, so the isolation claims are actually exercised.
Requires Docker and the scorethecode-sandbox image.
"""
from app.sandbox import run_in_sandbox

ADD_TESTS = [{"input": [1, 2], "expected": 3}, {"input": [0, 0], "expected": 0}]


def run(code, tests=ADD_TESTS, timeout=5):
    return run_in_sandbox(code, "add", tests, timeout)


# Sahi code: saare tests pass hone chahiye
def test_correct_solution():
    r = run("def add(a, b):\n    return a + b")
    assert r["status"] == "completed"
    assert all(t["passed"] for t in r["results"])


# Galat code: 1-2=-1 galat hai, 0-0=0 sahi, isliye [False, True]
def test_wrong_answer():
    r = run("def add(a, b):\n    return a - b")
    assert r["status"] == "completed"
    assert [t["passed"] for t in r["results"]] == [False, True]  # 1-2=-1 wrong, 0-0=0 right
    assert r["results"][0]["actual"] == -1


# Syntax galat: status syntax_error aur line number batana chahiye
def test_syntax_error():
    r = run("def add(a, b)\n    return a + b")
    assert r["status"] == "syntax_error"
    assert "line 1" in r["error"]


# Ek test mein error aaye to baaki tests phir bhi chalne chahiye
def test_exception_in_one_test_does_not_kill_others():
    r = run("def add(a, b):\n    if a == 1: raise ValueError('boom')\n    return a + b")
    assert r["status"] == "completed"
    assert r["results"][0]["error"] == "ValueError: boom"
    assert r["results"][1]["passed"] is True


# User print karke fake RESULT line nahi bana sakta (nonce ki wajah se)
def test_user_print_cannot_forge_result():
    code = "def add(a, b):\n    print('RESULT:x:{}')\n    return 99"
    r = run(code)
    assert r["status"] == "completed" and r["results"][0]["actual"] == 99
