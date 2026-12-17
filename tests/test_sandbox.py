"""Sandbox tests: every case runs a real container, so the isolation claims are actually exercised.
Requires Docker and the codejudge-sandbox image.
"""
from app.sandbox import run_in_sandbox

ADD_TESTS = [{"input": [1, 2], "expected": 3}, {"input": [0, 0], "expected": 0}]


def run(code, tests=ADD_TESTS, timeout=5):
    return run_in_sandbox(code, "add", tests, timeout)


def test_correct_solution():
    r = run("def add(a, b):\n    return a + b")
    assert r["status"] == "completed"
    assert all(t["passed"] for t in r["results"])


def test_wrong_answer():
    r = run("def add(a, b):\n    return a - b")
    assert r["status"] == "completed"
    assert [t["passed"] for t in r["results"]] == [False, True]  # 1-2=-1 wrong, 0-0=0 right
    assert r["results"][0]["actual"] == -1


def test_syntax_error():
    r = run("def add(a, b)\n    return a + b")
    assert r["status"] == "syntax_error"
    assert "line 1" in r["error"]


def test_exception_in_one_test_does_not_kill_others():
    r = run("def add(a, b):\n    if a == 1: raise ValueError('boom')\n    return a + b")
    assert r["status"] == "completed"
    assert r["results"][0]["error"] == "ValueError: boom"
    assert r["results"][1]["passed"] is True


def test_user_print_cannot_forge_result():
    code = "def add(a, b):\n    print('RESULT:x:{}')\n    return 99"
    r = run(code)
    assert r["status"] == "completed" and r["results"][0]["actual"] == 99
