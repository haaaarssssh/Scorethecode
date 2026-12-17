# Scorethecode

**A sandboxed code-grading service.** You send it a piece of Python code and a list of test cases; it runs the code inside a locked-down Docker
container and tells you which tests passed. The result is a score between 0 and 1.

If you have used LeetCode or HackerRank, you already know the idea: submit a function, get "3 of 5 tests passed". Scorethecode is that judge, built as a small
web API so that **programs** (data pipelines, AI evaluations) can use it, plus a plain web page so that **people** can try it.

> **Status:** a learning / portfolio project. The isolation is Docker-based and meant for demos and trusted use, **not** for hostile code on the public
> internet. Read [Security model and limitations](#security-model-and-limitations) before exposing it to anyone.

## Table of contents
1. [What it does and why it exists](#what-it-does-and-why-it-exists)
2. [Key concepts](#key-concepts)
3. [Architecture and workflows](#architecture-and-workflows)
4. [Prerequisites](#prerequisites)
5. [Installation](#installation)
6. [Using it](#using-it) (web page, curl, Python, writing test cases, reading results)
7. [API reference](#api-reference)
8. [Configuration and limits](#configuration-and-limits)
9. [Demo and tests](#demo-and-tests)
10. [How it works inside](#how-it-works-inside)
11. [Sandbox flags and what each one stops](#sandbox-flags-and-what-each-one-stops)
12. [Security model and limitations](#security-model-and-limitations)
13. [Troubleshooting](#troubleshooting)
14. [FAQ](#faq)
15. [Project layout](#project-layout)

---

## What it does and why it exists

Imagine you must check 1,000 programming answers automatically. You cannot just `exec()` them on your own machine, because an answer might:
loop forever, eat all your memory, spawn thousands of processes, read your files, or call out to the internet. And you need a **fair, repeatable score**
so the same code always gets the same result.

Scorethecode solves both problems:

| Problem | How it is handled |
|---|---|
| Untrusted code could damage the machine | every submission runs in a fresh Docker container with no network, limited memory/CPU/processes, a read-only filesystem and no special privileges |
| Code might never finish | a hard timeout kills the whole container |
| Code might print endlessly | output is cut off at 64 KB |
| Scores must be trustworthy | the pass/fail comparison and the reward are decided on the host, from the test cases you supplied; the code cannot see the expected answers |
| You want a history | every run is stored in SQLite and can be fetched again |

**Typical uses:** grading answers written by AI models, validating the solutions in a dataset, building a coding-practice site, computing the "reward"
number for a reinforcement-learning-style environment.

**What it is not:** it does not provide problems, user accounts, rankings, other languages, or programs that read standard input. See [Limitations](#security-model-and-limitations).

## Key concepts

| Term | Meaning |
|---|---|
| **Submission** | the code, the function name to call, and the test cases, sent in one `POST /run` request |
| **Test case** | `{"input": [arguments...], "expected": value}`: call the function with these arguments, the answer must equal `expected` |
| **Reward** | `tests passed / total tests`, a number from 0.0 to 1.0. Tests that never ran count as failed |
| **Sandbox** | the Docker container the code runs in, with strict limits |
| **Status** | how the run as a whole ended: `completed`, `syntax_error`, `runtime_error`, `timeout`, `output_limit` |
| **Execution id** | a unique id of every run, used to fetch the stored result later |

## Architecture and workflows

These diagrams use Mermaid, which GitHub renders automatically. They show the system, one request from start to finish, and how a run gets its final status.

### System architecture

Who talks to whom. Everything that touches untrusted code happens inside the container.

```mermaid
flowchart LR
    subgraph Clients
        B["Browser<br/>HTML page"]
        C["curl / Python<br/>script"]
        S["Streamline<br/>pipeline"]
    end
    subgraph Host["Host machine"]
        API["FastAPI app<br/>main.py"]
        V["Input validation<br/>models.py"]
        Q["Slots: max 4<br/>containers at once"]
        SB["Sandbox driver<br/>sandbox.py"]
        DB[("SQLite<br/>every run saved")]
    end
    subgraph Box["Docker container (locked down)"]
        R["runner.py<br/>runs user code + tests"]
    end
    B --> API
    C --> API
    S --> API
    API --> V --> Q --> SB
    SB -- "docker run + job on stdin" --> R
    R -- "one RESULT line on stdout" --> SB
    SB --> API
    API --> DB
```

### Request workflow: what happens on POST /run

One submission from request to stored result. The reward is computed on the host, never inside the container.

```mermaid
sequenceDiagram
    autonumber
    participant Client
    participant API as FastAPI (main.py)
    participant SB as sandbox.py
    participant Ctr as Container (runner.py)
    participant DB as SQLite
    Client->>API: POST /run (code, function_name, test_cases)
    API->>API: Validate input, reject with 422 if invalid
    API->>SB: run_in_sandbox (waits for a free slot)
    SB->>Ctr: docker run with safety flags, job sent on stdin
    SB->>SB: start Timer (timeout + 3 s grace)
    Ctr->>Ctr: compile code, run each test with an alarm
    Ctr-->>SB: RESULT line with random nonce and per-test results
    SB-->>API: result dict
    API->>API: count passed, reward = passed / total
    API->>DB: save request and response
    API-->>Client: JSON with status, reward, per-test results
```

### How a run ends: status decision

The host decides the final status. The first matching branch wins.

```mermaid
flowchart TD
    A["docker run started<br/>host reads at most 64 KB + 1 byte"] --> T{"Timer fired<br/>first?"}
    T -- yes --> TO["container killed<br/>status: timeout"]
    T -- no --> O{"Output larger<br/>than 64 KB?"}
    O -- yes --> OL["docker client stopped,<br/>container killed<br/>status: output_limit"]
    O -- no --> L{"RESULT line with<br/>our nonce found?"}
    L -- no --> RE["status: runtime_error<br/>e.g. exit 137 = out of memory"]
    L -- yes --> P{"Code inside the line"}
    P -- "does not compile" --> SE["status: syntax_error"]
    P -- "function missing<br/>or import failed" --> RE2["status: runtime_error"]
    P -- "tests ran" --> OK["status: completed<br/>per-test PASS / FAIL"]
```

## Prerequisites

| Requirement | Notes |
|---|---|
| **Python** | developed and tested with Python 3.14. The code uses only common features and should work on 3.11+, but only 3.14 has been tested |
| **Docker** | must be installed **and running**. Tested with Docker 29.8 on Linux (Ubuntu). macOS/Windows with Docker Desktop should work but were not tested |
| **git** | to clone the repository |
| **A browser** | optional, for the web page |

Check what you have:
```bash
python3 --version
docker --version
docker info          # must print server information, not an error
```
Install Docker from <https://docs.docker.com/get-docker/>. On Linux you must be allowed to talk to the Docker daemon: either add your user to the `docker` group
(`sudo usermod -aG docker $USER`, then log out and in) or prefix commands with `sudo`.

## Installation

```bash
# 1. get the code
git clone https://github.com/haaaarssssh/Scorethecode.git
cd Scorethecode

# 2. create an isolated Python environment and install dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. build the sandbox image (the container that runs submitted code), takes about a minute the first time
docker build -f sandbox/Dockerfile -t scorethecode-sandbox .

# 4. start the service
.venv/bin/uvicorn app.main:app --port 8000
```

On the dev machine Docker only worked with the `default` context, so commands there were prefixed with `export DOCKER_CONTEXT=default`. You only need this if
`docker info` fails but `docker context ls` shows another working context.

**Verify it works.** In another terminal:
```bash
curl http://localhost:8000/health
# {"api":"ok","docker":"ok"}
```
`"docker":"ok"` means the service can reach Docker. If it says `unavailable`, see [Troubleshooting](#troubleshooting).

Stop the service with `Ctrl+C`.

## Using it

### 1. The web page
Open <http://localhost:8000>.

1. **Python code**: your solution, for example `def add(a, b): return a + b`.
2. **Function name**: the function the judge should call (`add`).
3. **Test cases (JSON)**: a list such as `[{"input": [1, 2], "expected": 3}, {"input": [2, 2], "expected": 5}]`.
4. **Timeout seconds**: 1 to 10.
5. Click **Run**. A summary line (`status | passed x/y | reward | time`) and a table of PASS/FAIL rows appear.

The default example is deliberately half-wrong (the second test expects 5), so you can see one PASS and one FAIL. If the test cases box is not valid JSON, the page tells you so
without calling the server. The same server also serves interactive API docs at <http://localhost:8000/docs>.

### 2. curl
```bash
curl -s localhost:8000/run -H 'content-type: application/json' -d '{
  "language": "python",
  "function_name": "add",
  "code": "def add(a, b):\n    return a + b",
  "test_cases": [{"input": [1, 2], "expected": 3}, {"input": [2, 2], "expected": 5}],
  "timeout_seconds": 5
}'
```
Real response (one test passes, one fails):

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

### 3. From Python
```python
import httpx

body = {
    "language": "python",
    "function_name": "shout",
    "code": "def shout(s):\n    return s.upper() + '!'",
    "test_cases": [{"input": ["hi"], "expected": "HI!"}, {"input": [""], "expected": "!"}],
    "timeout_seconds": 5,
}
result = httpx.post("http://localhost:8000/run", json=body, timeout=30).json()
print(result["status"], result["tests_passed"], "of", result["tests_passed"] + result["tests_failed"], "reward", result["reward"])
# completed 2 of 2 reward 1.0
```

### 4. Writing test cases
- `input` is the **list of positional arguments**. `shout("hi")` is `"input": ["hi"]`. A function taking one list argument needs a list inside the list: `"input": [["a", "b", "a"]]`.
- `expected` is any JSON value: number, string, list, object, `true`/`false`, `null`.
- Answers are compared **after a JSON round trip**, so a tuple `(1, 2)` equals `[1, 2]`, and dictionary answers compare by content. Floats are compared exactly (no tolerance).
- Anything the code `print`s is discarded. Only the function's return value counts.
- All tests of one submission run in the same container, one after another, and **share one time budget** (`timeout_seconds`).

Real examples:

| Submission | Result |
|---|---|
| `shout` returning `s.upper() + '!'`, 2 tests | `completed`, 2/2, reward 1.0 |
| `count_words(words)` returning a dict, test `[["a","b","a"]]` expecting `{"a": 2, "b": 1}` | `completed`, 1/1, reward 1.0 |
| `inv(x)` returning `10 / x`, tests `[2]→5.0` and `[0]→0` | `completed`, 1/2, reward 0.5. Test 1 fails with `ZeroDivisionError: division by zero`; the other test is unaffected |
| function name `nope` that the code does not define | `runtime_error`, 0/1, error `function 'nope' not defined` |

### 5. Reading the result
| Field | Meaning |
|---|---|
| `execution_id` | unique id; use it with `GET /results/{id}` |
| `status` | how the whole run ended (table below) |
| `error` | a run-level message (syntax error text, "killed (exit 137)", "hard timeout", ...) or `null` |
| `tests_passed`, `tests_failed` | counts; tests that did not run count as failed |
| `reward` | `tests_passed / total`, always between 0 and 1 |
| `execution_time_ms` | wall time including container start-up (about 0.6 s) |
| `results[]` | per test: `test_id`, `passed`, `actual`, `expected`, `error` |

| `status` | What happened |
|---|---|
| `completed` | the code loaded and the tests ran (some may still have failed; check `results`) |
| `syntax_error` | the code does not compile; `error` has the message and line, e.g. `expected ':' (line 1)` |
| `runtime_error` | the code could not run: the function is missing, the import failed, or the container died (for example out of memory, exit 137) |
| `timeout` | the time budget ran out and the container was killed |
| `output_limit` | the code printed more than 64 KB |

## API reference

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/run` | run code against test cases and return the graded result |
| `GET` | `/results/{id}` | fetch a stored result; 404 `unknown execution_id` if the id does not exist |
| `GET` | `/history?limit=50` | most recent runs (id, time, status, reward), newest first; `limit` is clamped to 1 to 200 |
| `GET` | `/health` | `{"api": "ok", "docker": "ok" or "unavailable"}` |
| `GET` | `/` | the HTML page |
| `GET` | `/docs` | interactive API documentation generated by FastAPI |

`POST /run` request fields:

| Field | Type | Rules |
|---|---|---|
| `language` | string | must be `"python"` |
| `code` | string | at most 20,000 characters |
| `function_name` | string | letters, digits and underscore only, at most 64 characters, not starting with a digit. It is only used to look the function up, never `eval`ed |
| `test_cases` | list | 1 to 50 items, total size at most 100,000 bytes |
| `timeout_seconds` | number | greater than 0 and at most 10; default 5 |

Invalid input is rejected with **HTTP 422** and an explanation **before any container starts**. Real examples:
```
function_name "a b"   -> 422 ... "String should match pattern '^[A-Za-z_][A-Za-z0-9_]{0,63}$'"
timeout_seconds 99    -> 422 ... "Input should be less than or equal to 10"
```

## Configuration and limits

| Setting | Where | Default |
|---|---|---|
| Port | `uvicorn ... --port` | 8000 (the examples assume it) |
| Database file | env `SCORETHECODE_DB` | `scorethecode.db` in the current folder (git-ignored) |
| Docker image | `IMAGE` in `app/sandbox.py` | `scorethecode-sandbox` |
| Memory / CPU / processes | `DOCKER_FLAGS` in `app/sandbox.py` | 128 MB, 0.5 CPU, 64 processes |
| Output cap | `MAX_OUTPUT_BYTES` in `app/sandbox.py` | 64 KB |
| Start-up grace added to the timeout | `EXTRA_WAIT_SECONDS` | 3 s (not charged to the user's budget) |
| Concurrent containers | semaphore in `app/main.py` | 4 |
| Input size limits | top of `app/models.py` | see the table above |

Example: `SCORETHECODE_DB=/tmp/runs.db .venv/bin/uvicorn app.main:app --port 8001`.

## Demo and tests

**Demo.** With the service running, in another terminal:
```bash
.venv/bin/python demo.py          # optional argument: a different base URL
```
It sends seven scenarios and prints a table. Real output:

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

The infinite loop took about 2.6 s because its 2-second budget ran out and the container was killed. The memory bomb ended with exit code 137, the OOM-kill signal.
The network call failed with "Network is unreachable" because the container has no network.

**Tests.**
```bash
.venv/bin/python -m pytest -q tests      # needs Docker running and the image built; about 20 s
```
27 tests pass: 5 sandbox (correct, wrong answer, syntax error, one failing test does not stop the others, a forged result line is ignored), 8 hardening (infinite loop,
code that disables the alarm, memory bomb, network, fork bomb, output flood, read-only filesystem, non-root user) and 14 API (reward, partial credit, storage, 404, history order, input rejection, health).
The hardening tests prove the security claims by actually attacking them.

## How it works inside

```
POST /run -> Pydantic validation -> docker run (flags below), job sent on stdin
          -> runner.py inside the container runs each test -> prints one RESULT line
          -> host parses it, computes reward, saves to SQLite -> JSON response
```

1. **Validate.** `app/models.py` rejects bad input (HTTP 422) before anything runs.
2. **Wait for a slot.** `app/main.py` allows at most 4 containers at once, to protect a shared Docker daemon.
3. **Start the sandbox.** `app/sandbox.py` runs `docker run` with the safety flags and writes the job (code, function name, tests, a random nonce, the timeout) to the container's **stdin**.
   The container has no file containing the expected answers.
4. **Run the tests.** `app/runner.py` (the only file inside the image) compiles the code, defines the function, then for each test sets an alarm, calls the function and records
   the result. Finally it prints a single line: `RESULT:<random nonce>:<json>`. The nonce is random for every run, so code that `print`s a fake `RESULT:` line cannot be mistaken for the real one.
5. **Two layers of timeout.** Inside the container the alarm stops one slow test so the others still run. On the host a timer kills the whole container with `docker kill` once the budget plus 3 s grace is used up.
   The host layer is the real guarantee, because submitted code can switch the alarm off (there is a test for that).
6. **Cap the output.** The host reads at most 64 KB + 1 byte, so a program that floods its output cannot fill the host's memory. If the cap is exceeded, the docker client is stopped first and then the container is killed.
7. **Score and store.** `app/main.py` counts passed tests, computes `reward = passed / total` on the host (the sandbox is never trusted for it), and `app/db.py` saves request and response in SQLite.

## Sandbox flags and what each one stops

| Flag | Threat |
|---|---|
| `--network none` | exfiltration, calling out |
| `--memory 128m --memory-swap 128m` | memory bombs (OOM-killed, exit 137, no swap thrashing) |
| `--cpus 0.5` | CPU hogging |
| `--pids-limit 64` | fork bombs |
| `--read-only` + small `--tmpfs /tmp` | writing to the image filesystem |
| `--cap-drop ALL`, non-root user (uid 10001) | privilege use inside the container |
| `--rm`, hard timeout + `docker kill` by name | leftover containers, runaway code |
| stdout byte cap (64 KB) | output floods |

I verified several of these by removing the flag and watching the matching attack succeed (see `tests/test_hardening.py`).
`--security-opt no-new-privileges` was tried and dropped: on the development host (Ubuntu + AppArmor) it made `python` fail to start.

## Security model and limitations

- **Docker isolation is for demos and trusted use, not hostile code.** Containers share the host kernel, so a kernel or runtime escape is out of scope. Truly untrusted workloads call for gVisor or Firecracker.
- Submitted code can disable the in-container timer (for example by ignoring `SIGALRM`); only the host-side kill stops it. A test covers this.
- Submitted code runs in the same process as the result printer, so it could in principle discover the nonce and forge a result. The nonce only stops plain `print` forgery.
- **No authentication and no rate limiting.** Keep the service on localhost. `/run` blocks until grading finishes (no job queue). SQLite keeps every submitted program forever.
- Only function-call tests with JSON inputs and outputs. No stdin/stdout programs, no other languages, no third-party packages in the sandbox.
- The web page was exercised in Chrome with the default input only; its error paths were not tested in a browser.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `/health` shows `"docker":"unavailable"` | Docker is not running, or your user cannot reach it. Run `docker info`. On Linux add yourself to the `docker` group, or try `export DOCKER_CONTEXT=default` |
| `permission denied ... /var/run/docker.sock` | your user is not in the `docker` group (see Prerequisites) |
| `error: ... no result (exit 125): Unable to find image 'scorethecode-sandbox:latest' locally` | the sandbox image is not built: run the `docker build` command from Installation |
| `Address already in use` | another program uses port 8000; start with `--port 8001` and use that port in the URL |
| HTTP 422 on `/run` | the input broke a rule (see the API reference); the response says which field |
| A run takes about 0.6 s even for trivial code | normal: starting a container costs that. The time is included in `execution_time_ms` |
| Old results are missing after a restart | the database file is relative to the folder you started the server in; set `SCORETHECODE_DB` to a fixed path |
| Containers named `cj-...` linger after a crash | remove them with `docker rm -f $(docker ps -aq --filter name=cj-)` |

## FAQ

**Is it safe to run strangers' code with this?** Not on the open internet. It is safe enough for code you generate or review yourself (for example AI answers on your own machine). See the limitations above.

**Why is the reward computed on the host?** So the code under test can never influence its own score. The sandbox only reports per-test answers.

**Why one container per submission and not per test?** Start-up costs about 0.6 s, so one container per test would multiply that. The cost: tests in one submission share a process, so state can leak between tests.

**Can I add other languages?** Not currently. You would need another sandbox image and runner, and a `language` branch in the API.

**Can it run tests that read stdin or print output?** No. Only "call this function with these arguments and compare the return value".

**Where does the data live?** In `scorethecode.db` (SQLite). Each row holds the full request and response as JSON.

**How do I reset the history?** Stop the server and delete the database file.

## Project layout

```
app/main.py            FastAPI routes: /run, /results/{id}, /history, /health, /
app/models.py          request/response schemas and input size limits
app/sandbox.py         builds docker run, timer-based kill, output cap
app/runner.py          runs inside the container: compile, call function per test, emit result
app/db.py              SQLite persistence of every run
app/static/index.html  the plain HTML page
sandbox/Dockerfile     python:3.11-slim, non-root user, runs runner.py
demo.py                scripted demo of seven scenarios
tests/                 sandbox, hardening and API tests
EXPLAIN.md             interview-style questions and answers about the design
```

This service is used by the companion project **Streamline** (a data-quality pipeline) to validate dataset solutions and grade model answers.
