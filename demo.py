"""Demo: 7 scenarios ko chalte hue Scorethecode API par bhejta hai aur ek table print karta hai.
Pehle server chalao: uvicorn app.main:app --port 8000, phir: python demo.py
"""
import sys

import httpx

BASE_URL = "http://localhost:8000"
if len(sys.argv) > 1:
    BASE_URL = sys.argv[1]

# add() ke do simple tests. Sahi code dono pass karega.
ADD_TESTS = [{"input": [1, 2], "expected": 3}, {"input": [2, 2], "expected": 4}]

# Har scenario: (naam, code, timeout seconds)
SCENARIOS = [
    ("correct solution", "def add(a, b):\n    return a + b", 5),
    ("wrong answer", "def add(a, b):\n    return a * b", 5),
    ("syntax error", "def add(a, b)\n    return a + b", 5),
    ("exception", "def add(a, b):\n    raise ValueError('boom')", 5),
    ("infinite loop", "def add(a, b):\n    while True: pass", 2),
    ("memory bomb", "def add(a, b):\n    return len(b'x' * 10**9)", 5),
    ("network call", "import socket\ndef add(a, b):\n    socket.create_connection(('1.1.1.1', 53), timeout=2)\n    return a + b", 5),
]


def first_error(result):
    # Pehla error dhundo: ya to poore run ka error, ya kisi test ka error.
    if result["error"]:
        return result["error"]
    for test_result in result["results"]:
        if test_result["error"]:
            return test_result["error"]
    return ""


print("scenario           status          pass  reward     ms  first error")
for name, code, timeout in SCENARIOS:
    body = {"language": "python", "code": code, "function_name": "add",
            "test_cases": ADD_TESTS, "timeout_seconds": timeout}
    result = httpx.post(BASE_URL + "/run", json=body, timeout=30).json()

    total = result["tests_passed"] + result["tests_failed"]
    passed_text = str(result["tests_passed"]) + "/" + str(total)
    print(name.ljust(18), result["status"].ljust(14), passed_text.rjust(5),
          ("%.2f" % result["reward"]).rjust(7), str(result["execution_time_ms"]).rjust(6),
          " " + first_error(result))
