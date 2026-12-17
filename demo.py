"""Demo: sends the 7 required scenarios to a running CodeJudge API and prints a summary table.
Usage: uvicorn app.main:app --port 8000   then   python demo.py [base_url]
"""
import sys

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
ADD = [{"input": [1, 2], "expected": 3}, {"input": [2, 2], "expected": 4}]
# Each scenario: (name, function_name, code, tests, timeout)
SCENARIOS = [
    ("correct solution", "add", "def add(a, b):\n    return a + b", ADD, 5),
    ("wrong answer", "add", "def add(a, b):\n    return a * b", ADD, 5),
    ("syntax error", "add", "def add(a, b)\n    return a + b", ADD, 5),
    ("exception", "add", "def add(a, b):\n    raise ValueError('boom')", ADD, 5),
    ("infinite loop", "add", "def add(a, b):\n    while True: pass", ADD, 2),
    ("memory bomb", "add", "def add(a, b):\n    return len(b'x' * 10**9)", ADD, 5),
    ("network call", "add",
     "import socket\ndef add(a, b):\n    socket.create_connection(('1.1.1.1', 53), timeout=2)\n    return a + b", ADD, 5),
]


def main():
    print(f"{'scenario':18} {'status':14} {'pass':>5} {'reward':>7} {'ms':>6}  first error")
    for name, fn, code, tests, timeout in SCENARIOS:
        r = httpx.post(f"{BASE}/run", timeout=30, json={
            "language": "python", "code": code, "function_name": fn,
            "test_cases": tests, "timeout_seconds": timeout}).json()
        err = r["error"] or next((t["error"] for t in r["results"] if t["error"]), "")
        print(f"{name:18} {r['status']:14} {r['tests_passed']}/{r['tests_passed'] + r['tests_failed']:<3} "
              f"{r['reward']:>7.2f} {r['execution_time_ms']:>6}  {err}")


if __name__ == "__main__":
    main()
