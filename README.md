# CodeJudge

A small HTTP API that runs untrusted Python against test cases inside a locked-down Docker
container and returns a deterministic score (`reward = tests passed / total`).
Built as the grading backend for later RL-style agent evaluation work.

## How it works

```
POST /run -> Pydantic validation -> docker run (flags below), job sent on stdin
          -> runner.py inside container runs each test -> one RESULT line on stdout
          -> host parses it, computes reward, saves to SQLite -> JSON response
```

| File | Role |
|---|---|
| `app/main.py` | FastAPI routes: `/run`, `/results/{id}`, `/history`, `/health`, `/` (HTML page) |
| `app/models.py` | Request/response schemas and input size limits |
| `app/sandbox.py` | Builds `docker run`, enforces hard timeout, output cap, kill |
| `app/runner.py` | Runs inside the container: compile, call function per test, emit JSON |
| `app/db.py` | SQLite persistence of every run |
| `sandbox/Dockerfile` | python:3.11-slim, non-root user |

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
docker build -f sandbox/Dockerfile -t codejudge-sandbox .
.venv/bin/uvicorn app.main:app --port 8000      # open http://localhost:8000
.venv/bin/python demo.py                        # in another terminal
.venv/bin/python -m pytest -q tests             # needs Docker; ~14 s
```

If `docker info` fails, check `docker context ls`; on the dev machine the working engine was the
`default` context (`export DOCKER_CONTEXT=default`), not Docker Desktop's.

## Sandbox flags and what each one stops

| Flag | Threat |
|---|---|
| `--network none` | exfiltration, calling out |
| `--memory 128m --memory-swap 128m` | memory bombs (OOM-killed, no swap thrash) |
| `--cpus 0.5` | CPU hogging |
| `--pids-limit 64` | fork bombs |
| `--read-only` + small `--tmpfs /tmp` | writing to the image filesystem |
| `--cap-drop ALL`, non-root user | privilege use inside the container |
| `--rm`, hard timeout + `docker kill` by name | leftover containers, runaway code |
| stdout byte cap (64 KB) | output floods |

Tests are sent over stdin, so no file in the container holds the expected values.
Verified by removing flags: with `--network`, `--memory` or `--pids-limit` removed, the matching
attack succeeds (see `tests/test_hardening.py`).

## Demo output (real run)

```
scenario           status          pass  reward     ms  first error
correct solution   completed      2/2      1.00    349  
wrong answer       completed      1/2      0.50    334  
syntax error       syntax_error   0/2      0.00    306  expected ':' (line 1)
exception          completed      0/2      0.00    317  ValueError: boom
infinite loop      timeout        0/2      0.00   2345  timeout
memory bomb        runtime_error  0/2      0.00    470  killed (exit 137): likely out of memory
network call       completed      0/2      0.00    365  OSError: [Errno 101] Network is unreachable
```

Test suite: 27 passed (5 sandbox, 8 hardening, 14 API).

## Design choices
- One container per submission, one time budget shared by all its tests; startup grace is not charged to the user.
- Reward is computed on the host. Tests that never ran count as failed.
- Per-test timeout runs in-process (`setitimer`) so one looping test doesn't zero the others; the host hard kill is the real backstop.
- Max 4 concurrent containers (semaphore) to protect a shared Docker daemon.

## Limitations (honest)
- **Docker isolation is for demo, not hostile code.** Containers share the host kernel; a kernel or runtime escape is out of scope. Real untrusted workloads want gVisor/Firecracker.
- User code can disable the in-process timer (e.g. ignore SIGALRM); only the host kill stops it.
- User code in the same process can try to discover the result nonce and forge results (the nonce stops plain `print` forgery only).
- `--security-opt no-new-privileges` was tried and dropped: on the dev host (Ubuntu 24, AppArmor) it made exec of python fail.
- No authentication or rate limiting; keep it on localhost. `/run` blocks until done (no queue). SQLite keeps all submitted code forever.
- Only function-call tests (JSON inputs/outputs); no stdin/stdout programs, no other languages, no third-party packages in the sandbox.
- The HTML page was only checked at the HTTP level (served, 200), not exercised in a browser.
