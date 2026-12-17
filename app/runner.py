"""Runs INSIDE the sandbox container: loads submitted code, runs test cases, prints one result line.
Not imported by the API; copied into the image by sandbox/Dockerfile.
"""
import contextlib
import json
import os
import signal
import sys
import time


class _Timeout(BaseException):
    # BaseException so user code's `except Exception:` cannot swallow the timeout.
    pass


def _on_alarm(signum, frame):
    raise _Timeout()


def _normalize(value):
    # Round-trip through JSON so tuple vs list, int-keyed dicts etc. compare the way
    # the test author (who wrote expected as JSON) intended.
    return json.loads(json.dumps(value, default=repr))


def main():
    # Read everything from stdin up front: after this, no file in the container
    # contains the expected values, so submitted code cannot go read them.
    cfg = json.loads(sys.stdin.read())
    real_stdout = sys.stdout
    nonce = cfg["nonce"]

    def emit(payload):
        # Nonce prefix: user prints can't forge a result line without knowing it.
        real_stdout.write(f"RESULT:{nonce}:{json.dumps(payload)}\n")
        real_stdout.flush()

    try:
        compiled = compile(cfg["code"], "solution.py", "exec")
    except SyntaxError as e:
        return emit({"status": "syntax_error", "error": f"{e.msg} (line {e.lineno})", "results": []})

    namespace = {"__name__": "solution"}
    devnull = open(os.devnull, "w")
    try:
        with contextlib.redirect_stdout(devnull):  # user print() must not pollute our output
            exec(compiled, namespace)
    except BaseException as e:
        return emit({"status": "runtime_error", "error": f"import failed: {type(e).__name__}: {e}", "results": []})

    func = namespace.get(cfg["function_name"])
    if not callable(func):
        return emit({"status": "runtime_error", "error": f"function '{cfg['function_name']}' not defined", "results": []})

    signal.signal(signal.SIGALRM, _on_alarm)
    deadline = time.monotonic() + cfg["timeout_seconds"]  # one budget shared by all tests
    status, results = "completed", []
    for i, test in enumerate(cfg["tests"]):
        remaining = deadline - time.monotonic()
        entry = {"test_id": i, "passed": False, "actual": None, "expected": test["expected"], "error": None}
        if remaining <= 0:
            entry["error"] = "not run: time budget exhausted"
            status = "timeout"
        else:
            signal.setitimer(signal.ITIMER_REAL, remaining)
            try:
                with contextlib.redirect_stdout(devnull):
                    actual = _normalize(func(*test["input"]))
                entry["actual"] = actual
                entry["passed"] = actual == test["expected"]
            except _Timeout:
                entry["error"] = "timeout"
                status = "timeout"
            except Exception as e:
                entry["error"] = f"{type(e).__name__}: {e}"
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
        results.append(entry)
    emit({"status": status, "error": None, "results": results})


if __name__ == "__main__":
    main()
