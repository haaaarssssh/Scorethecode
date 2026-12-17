"""Attack tests: each one targets a specific sandbox defence (see DOCKER_FLAGS / runner).
Requires Docker and the scorethecode-sandbox image.
"""
import subprocess
import time

from app.sandbox import run_in_sandbox

ONE = [{"input": [], "expected": 0}]


def run(code, timeout=3):
    return run_in_sandbox(code, "f", ONE, timeout)


# Infinite loop: time khatam hote hi timeout aana chahiye, hang nahi
def test_infinite_loop_times_out():
    t0 = time.monotonic()
    r = run("def f():\n    while True: pass", timeout=2)
    assert r["status"] == "timeout"
    assert r["results"][0]["error"] == "timeout"
    assert time.monotonic() - t0 < 6


# User alarm band kar de tab bhi host container ko kill kar deta hai
def test_code_that_disables_the_alarm_is_killed_by_host():
    # User code can switch off the runner's in-process timer by ignoring SIGALRM, so only the
    # host-side hard kill can stop it. (Swallowing the timeout with `except BaseException`
    # behaved inconsistently on CPython 3.11, so it is not a reliable test of the backstop.)
    code = ("import signal\n"
            "def f():\n"
            "    signal.signal(signal.SIGALRM, signal.SIG_IGN)\n"
            "    while True: pass\n")
    r = run(code, timeout=2)
    assert r["status"] == "timeout"
    assert "container killed" in r["error"]
    # the container must really be gone, not just the docker CLI process
    ps = subprocess.run(["docker", "ps", "-q", "--filter", "name=cj-"], capture_output=True, text=True)
    assert ps.stdout.strip() == ""


# 1 GB memory maange, limit 128 MB: container kill hona chahiye (exit 137)
def test_memory_bomb_is_oom_killed():
    r = run("def f():\n    x = b'x' * (10**9)\n    return 0")  # 1 GB, limit is 128 MB
    assert r["status"] == "runtime_error"
    assert "137" in r["error"]


# Internet band hai, isliye connection fail hona chahiye
def test_network_is_blocked():
    code = ("import socket\n"
            "def f():\n"
            "    socket.create_connection(('1.1.1.1', 53), timeout=2)\n"
            "    return 0")
    r = run(code)
    assert r["status"] == "completed"
    assert r["results"][0]["passed"] is False
    assert r["results"][0]["error"].startswith("OSError")  # e.g. Network is unreachable


# Fork bomb: 64 process ki limit ke baad fork fail hona chahiye
def test_fork_bomb_is_capped_by_pids_limit():
    code = ("import os, time\n"
            "def f():\n"
            "    n = 0\n"
            "    for _ in range(200):\n"
            "        try:\n"
            "            if os.fork() == 0:\n"
            "                time.sleep(10); os._exit(0)\n"
            "            n += 1\n"
            "        except OSError:\n"
            "            break\n"
            "    return n")
    r = run(code, timeout=5)
    assert r["status"] == "completed"
    assert r["results"][0]["actual"] < 64  # fork was refused before 200


# Bahut zyada output: 64 KB par rok dena chahiye, host hang nahi hona chahiye
def test_output_flood_is_capped():
    code = ("import os\n"
            "def f():\n"
            "    while True: os.write(1, b'x' * 4096)")  # bypasses print redirection on purpose
    r = run(code)
    assert r["status"] == "output_limit"


# File system read-only hai, /etc mein likhna fail hona chahiye
def test_filesystem_is_read_only():
    code = "def f():\n    open('/etc/pwned', 'w').write('x')\n    return 0"
    r = run(code)
    assert r["results"][0]["error"].startswith("OSError")  # Read-only file system


# Code root nahi, normal user (uid 10001) se chalna chahiye
def test_runs_as_non_root():
    r = run_in_sandbox("import os\ndef f():\n    return os.getuid()", "f", [{"input": [], "expected": 10001}], 3)
    assert r["results"][0]["passed"] is True
