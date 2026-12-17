# Scorethecode: interview Q&A

**1. Why Docker, and what does each flag buy you?**
Running untrusted code needs OS-level isolation. `--network none` blocks outbound calls, `--memory` (+ equal `--memory-swap`) turns a memory bomb into an OOM kill, `--pids-limit` caps fork bombs, `--read-only` + tmpfs limits writes, `--cap-drop ALL` plus non-root removes privileges. I verified several by removing the flag and watching the attack succeed (network connect worked, 1 GB allocated, 200 forks instead of 63).

**2. How is reward computed, and can the sandbox cheat it?**
`reward = passed / total`, computed on the host from per-test booleans. Tests that never ran (syntax error, kill) count as failed, so it is never undefined. The runner decides pass/fail by comparing JSON-normalized actual to expected, so it is deterministic. The sandbox could in principle lie (see Q4), but the host never takes a reward from it.

**3. How do you handle timeouts?**
Two layers. Inside the container, `setitimer` raises a `BaseException` subclass per test, so one infinite loop doesn't zero the rest. On the host, a `threading.Timer` (budget + 3 s grace) kills the container by name with `docker kill`, which ends the output stream and unblocks the host's `read()`. The second layer is the real guarantee because user code can ignore SIGALRM (I have a test for exactly that).

**4. How is cheating prevented, and where does it still work?**
Expected values go over stdin, so no file in the container contains them. The result line carries a random per-run nonce so `print("RESULT:...")` can't forge it. Limits: code in the same process could locate the nonce or the real stdout and forge a result. A stronger design runs the user code in a child process and keeps the grader in a separate process.

**5. What went wrong while building it?**
(a) `no-new-privileges` made python fail to exec on this AppArmor host; I bisected flags one at a time (my first all-at-once bisect blamed the wrong flag) and dropped it. (b) An output-flood test hung the whole suite: `docker kill` stalled behind an undrained stdout stream. Fix: stop the `docker run` CLI first, then kill the container by name (with a `docker rm -f` fallback and a timeout on every kill). In the simplified rewrite the host reads at most 64 KB + 1 byte, so a flood is detected and cut off immediately.

**6. Why one container per submission rather than per test?**
Startup is ~300 ms; per-test containers would multiply it. Cost: tests in a submission share a process, so state can leak between tests. Acceptable for grading one function; a stricter judge would isolate per test.

**7. What are the limits of this security model?**
Containers share the host kernel, so this stops accidents and casual abuse, not a determined attacker with a kernel exploit. No auth, no rate limiting, `/run` is synchronous, and SQLite stores everything forever. It is a demo-grade judge.

**8. What would you do with more time?**
Run on gVisor or Firecracker; split grader and user code into separate processes; add a job queue and workers with auth and rate limits; pre-warmed container pool for latency; per-test isolation option; stdin/stdout-style problems and more languages; retention policy for stored code; a browser test for the HTML page.
