# Scorethecode

A small HTTP service that runs **untrusted Python code against test cases inside a locked-down Docker container** and returns a
deterministic score. Think of it as a tiny LeetCode-style judge exposed as an API, so a pipeline or an AI evaluation can get a trustworthy
pass/fail result for any submitted function.

`reward = tests passed / total tests`, computed on the host and saved to SQLite.

> **Status:** a learning / portfolio project. The isolation is Docker-based and meant for demos and trusted use, **not** for hostile code on the
> public internet (see [Limitations](#limitations)).

## Contents
[Features](#features) · [Quick start](#quick-start) · [API](#api) · [How it works](#how-it-works) · [Sandbox flags](#sandbox-flags-and-what-each-one-stops) ·
[Demo output](#demo-output-real-run) · [Tests](#tests) · [Design choices](#design-choices) · [Limitations](#limitations) · [Project layout](#project-layout)

## Features
- `POST /run` grades a function against JSON test cases and returns per-test results.
- Every run is stored in SQLite; fetch it later with `GET /results/{id}` or list recent runs with `GET /history`.
- Distinguishes **wrong answer**, **syntax error**, **runtime exception**, **timeout**, **memory kill** and **output flood**.
- Input is validated before any container starts (code size, test count, function name, timeout cap).
- A plain HTML page at `/` to try it from a browser.
- Tests prove the security claims by attacking them: memory bomb, fork bomb, network call, output flood, infinite loop, filesystem write.

## Quick start

Requirements: Python 3.11+, Docker (running).

```bash
git clone https://github.com/haaaarssssh/Scorethecode.git scorethecode && cd scorethecode
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
docker build -f sandbox/Dockerfile -t scorethecode-sandbox .
.venv/bin/uvicorn app.main:app --port 8000
```

Open <http://localhost:8000> for the web page, or <http://localhost:8000/docs> for the auto-generated API docs.
Run the scripted demo from another terminal: `.venv/bin/python demo.py`.

If `docker info` fails, check `docker context ls`. On the development machine only the `default` context worked
(`export DOCKER_CONTEXT=default`).

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/run` | Run code against test cases, return the graded result |
| `GET` | `/results/{id}` | Fetch a stored result (404 if unknown) |
| `GET` | `/history?limit=50` | Most recent runs, newest first (limit is capped at 200) |
| `GET` | `/health` | API status and whether Docker is reachable |
| `GET` | `/` | HTML page |

### `POST /run`

Request body:

| Field | Type | Notes |
|---|---|---|
| `language` | `"python"` | only Python is supported |
| `code` | string | up to 20,000 characters |
| `function_name` | string | letters, digits, underscore; used only as a dictionary lookup, never `eval`ed |
| `test_cases` | list | 1 to 50 items: `{"input": [args...], "expected": value}` |
| `timeout_seconds` | number | default 5, maximum 10 |

Example (real output from a run where one test passes and one fails):

```bash
curl -s localhost:8000/run -H 'content-type: application/json' -d '{
  "language": "python", "function_name": "add",
  "code": "def add(a, b):\n    return a + b",
  "test_cases": [{"input": [1, 2], "expected": 3}, {"input": [2, 2], "expected": 5}],
  "timeout_seconds": 5 }'
```

```json
{
    "execution_id": "f7368d5bb2e94449848b0cf86b39799e",
    "status": "completed",
    "error": null,
    "tests_passed": 1,
    "tests_failed": 1,
    "reward": 0.5,
    "execution_time_ms": 680,
    "results": [
        {
            "test_id": 0,
            "passed": true,
            "actual": 3,
            "expected": 3,
            "error": null
        },
        {
            "test_id": 1,
            "passed": false,
            "actual": 4,
            "expected": 5,
            "error": null
        }
    ]
}
```

`status` is one of `completed`, `syntax_error`, `runtime_error`, `timeout`, `output_limit`. Invalid input is rejected with HTTP 422 before any
container runs. Tests that never ran (syntax error, kill) count as failed, so `reward` is always defined.

## How it works

```
POST /run -> Pydantic validation -> docker run (flags below), job sent on stdin
          -> runner.py inside the container runs each test -> prints one RESULT line
          -> host parses it, computes reward, saves to SQLite -> JSON response
```

1. **Validate.** `models.py` rejects bad input (HTTP 422) before any container starts.
2. **Start the sandbox.** `sandbox.py` runs `docker run` with the flags below and writes the job (code, tests, nonce) to the container's **stdin**.
   No file in the container holds the expected answers.
3. **Run the tests.** `runner.py` (inside the container) compiles the code, calls the function once per test with a per-test alarm, and prints a
   single line `RESULT:<random nonce>:<json>`. The random nonce means user code cannot fake the result by `print`ing a similar line.
4. **Two layers of timeout.** The in-container alarm stops one slow test so the others still run. A host-side `threading.Timer` kills the whole container
   with `docker kill` if the budget (+3 s startup grace) is exceeded. The host layer is the real guarantee, because user code can ignore the alarm.
5. **Cap the output.** The host reads at most 64 KB + 1 byte, so a program that floods stdout cannot fill host memory.
6. **Score and store.** `main.py` counts passed tests, computes the reward on the host (never trusting the sandbox for it), and writes the run to SQLite.

## Sandbox flags and what each one stops

| Flag | Threat |
|---|---|
| `--network none` | exfiltration, calling out |
| `--memory 128m --memory-swap 128m` | memory bombs (OOM-killed, exit 137, no swap thrash) |
| `--cpus 0.5` | CPU hogging |
| `--pids-limit 64` | fork bombs |
| `--read-only` + small `--tmpfs /tmp` | writing to the image filesystem |
| `--cap-drop ALL`, non-root user (uid 10001) | privilege use inside the container |
| `--rm`, hard timeout + `docker kill` by name | leftover containers, runaway code |
| stdout byte cap (64 KB) | output floods |

I verified several by removing the flag and watching the matching attack succeed (see `tests/test_hardening.py`).
`--security-opt no-new-privileges` was tried and dropped: on the development host (Ubuntu + AppArmor) it made `python` fail to start.

## Demo output (real run)

`demo.py` sends seven scenarios to a running server:

```
scenario           status          pass  reward     ms  first error
correct solution   completed        2/2    1.00    644  
wrong answer       completed        1/2    0.50    627  
syntax error       syntax_error     0/2    0.00    639  expected ':' (line 1)
exception          completed        0/2    0.00    589  ValueError: boom
infinite loop      timeout          0/2    0.00   2649  timeout
memory bomb        runtime_error    0/2    0.00    946  killed (exit 137): likely out of memory
network call       completed        0/2    0.00    759  OSError: [Errno 101] Network is unreachable
```

The infinite loop took about 2.6 s because the 2-second budget was exhausted and the container was killed. The memory bomb ended with exit code 137 (OOM kill).

## Tests

```bash
.venv/bin/python -m pytest -q tests      # needs Docker running and the image built; about 20 s
```

27 tests pass: 5 sandbox (correct, wrong answer, syntax error, per-test exception isolation, forged-result attempt), 8 hardening
(infinite loop, alarm-disabling code, memory bomb, network, fork bomb, output flood, read-only filesystem, non-root) and 14 API.

## Design choices
- **One container per submission**, one time budget shared by all its tests. Startup grace is not charged to the user.
- **Reward is computed on the host.** The sandbox only reports per-test booleans.
- **No startup hook:** the SQLite table is created (`IF NOT EXISTS`) whenever a connection opens; each call uses its own short-lived connection.
- **At most 4 concurrent containers** (a semaphore) to protect a shared Docker daemon.
- **Plain code on purpose:** simple loops and functions, and comments that explain *why*, so the whole thing can be read and explained.

## Limitations
- **Docker isolation is for demos, not hostile code.** Containers share the host kernel; a kernel or runtime escape is out of scope. Real untrusted
  workloads want gVisor or Firecracker.
- User code can disable the in-process timer (e.g. ignore `SIGALRM`); only the host kill stops it.
- User code in the same process could try to discover the result nonce and forge results. The nonce stops plain `print` forgery only.
- No authentication or rate limiting; keep it on localhost. `/run` blocks until grading is done (no queue). SQLite keeps all submitted code forever.
- Only function-call tests (JSON inputs and outputs): no stdin/stdout programs, no other languages, no third-party packages in the sandbox.
- The HTML page was exercised in Chrome with the default input only; error paths were not tested in a browser.

## Project layout

```
app/main.py          FastAPI routes: /run, /results/{id}, /history, /health, /
app/models.py        request/response schemas and input size limits
app/sandbox.py       builds docker run, Timer-based kill, output cap
app/runner.py        runs inside the container: compile, call function per test, emit result
app/db.py            SQLite persistence of every run
app/static/index.html  plain HTML page
sandbox/Dockerfile   python:3.11-slim, non-root user
demo.py              scripted demo of seven scenarios
tests/               sandbox, hardening and API tests
EXPLAIN.md           interview questions and answers about the design
```

Used by the companion repo **Streamline** to validate dataset solutions and grade model answers.
