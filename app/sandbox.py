"""Host side of the sandbox: builds the `docker run` command, feeds input, enforces timeout and output cap.
Returns plain dicts; the API layer turns them into Pydantic responses.
"""
import json
import secrets
import select
import subprocess
import time
import uuid

IMAGE = "codejudge-sandbox"
MAX_OUTPUT_BYTES = 64 * 1024
KILL_TIMEOUT_S = 10
STARTUP_GRACE_S = 3  # container start + python boot are not charged to the user's budget

# Each flag removes one attack surface; see README for the threat each one covers.
DOCKER_FLAGS = [
    "--rm",
    "-i",                               # we pass the job on stdin
    "--network", "none",                # no network at all
    "--memory", "128m",
    "--memory-swap", "128m",            # swap == memory, so no swap: a memory bomb is OOM-killed, not slowed
    "--cpus", "0.5",
    "--pids-limit", "64",               # fork-bomb cap
    "--read-only",                      # immutable root fs
    "--tmpfs", "/tmp:size=16m,noexec",  # small scratch space Python may need
    "--cap-drop", "ALL",
    # Deliberately NOT using --security-opt no-new-privileges: on the dev host (Ubuntu 24 +
    # AppArmor) it makes exec of /usr/local/bin/python fail with "operation not permitted".
]


def run_in_sandbox(code: str, function_name: str, tests: list[dict], timeout_seconds: float) -> dict:
    nonce = secrets.token_hex(8)
    name = f"cj-{uuid.uuid4().hex[:12]}"
    job = json.dumps({"code": code, "function_name": function_name, "tests": tests,
                      "timeout_seconds": timeout_seconds, "nonce": nonce})
    cmd = ["docker", "run", "--name", name, *DOCKER_FLAGS, IMAGE]

    start = time.monotonic()
    hard_deadline = start + timeout_seconds + STARTUP_GRACE_S
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    try:
        proc.stdin.write(job.encode())
        proc.stdin.close()
    except BrokenPipeError:
        pass  # container died before reading; handled by the exit-code path below

    out, killed_reason = _read_capped(proc, hard_deadline)
    if killed_reason:
        _kill_container(name, proc)
    proc.wait()
    elapsed_ms = int((time.monotonic() - start) * 1000)

    if killed_reason == "timeout":
        return _fail("timeout", "hard timeout: container killed", elapsed_ms)
    if killed_reason == "output_limit":
        return _fail("output_limit", f"output exceeded {MAX_OUTPUT_BYTES} bytes", elapsed_ms)

    prefix = f"RESULT:{nonce}:"
    for line in out.decode(errors="replace").splitlines():
        if line.startswith(prefix):
            payload = json.loads(line[len(prefix):])
            payload["execution_time_ms"] = elapsed_ms
            return payload

    # No result line: the process died before reporting (OOM kill, crash, docker error).
    stderr = proc.stderr.read().decode(errors="replace")[-500:]
    if proc.returncode == 137:
        return _fail("runtime_error", "killed (exit 137): likely out of memory", elapsed_ms)
    return _fail("runtime_error", f"no result (exit {proc.returncode}): {stderr.strip()}", elapsed_ms)


def _read_capped(proc, hard_deadline):
    """Read stdout until EOF, enforcing the wall-clock deadline and the byte cap."""
    buf = b""
    while True:
        remaining = hard_deadline - time.monotonic()
        if remaining <= 0:
            return buf, "timeout"
        ready, _, _ = select.select([proc.stdout], [], [], min(remaining, 0.2))
        if not ready:
            continue
        chunk = proc.stdout.read1(4096)
        if not chunk:  # EOF: container exited
            return buf, None
        buf += chunk
        if len(buf) > MAX_OUTPUT_BYTES:
            return buf, "output_limit"


def _kill_container(name, proc):
    """Kill by name (killing the docker CLI alone leaves the container running).

    Keep draining stdout while killing: a flooding container backs up the daemon's stream
    if nobody reads it, and `docker kill` then stalls behind it. Every step has a timeout
    so one hostile submission can never hang the API.
    """
    killer = subprocess.Popen(["docker", "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    give_up = time.monotonic() + KILL_TIMEOUT_S
    while time.monotonic() < give_up:
        ready, _, _ = select.select([proc.stdout], [], [], 0.2)
        if ready and not proc.stdout.read1(65536):
            break  # EOF: container is gone
    killer.kill()  # no-op if it already finished
    if proc.poll() is None:  # still alive: last resort
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=KILL_TIMEOUT_S)
        proc.kill()


def _fail(status, error, elapsed_ms):
    return {"status": status, "error": error, "results": [], "execution_time_ms": elapsed_ms}
