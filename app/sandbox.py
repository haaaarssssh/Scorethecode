"""Host ki taraf ka sandbox code: docker run command banata hai, job bhejta hai, result padhta hai.
Timeout ya zyada output par container ko kill kar deta hai. API layer iska dict use karti hai.
"""
import json
import secrets
import subprocess
import threading
import time
import uuid

IMAGE = "scorethecode-sandbox"
MAX_OUTPUT_BYTES = 64 * 1024   # isse zyada output aaya to hum rok dete hain
EXTRA_WAIT_SECONDS = 3         # container start hone ka time user ke budget mein nahi gina jaata
KILL_WAIT_SECONDS = 10

# Har flag ek khatre se bachata hai (README mein table hai).
DOCKER_FLAGS = [
    "--rm",                              # kaam ke baad container apne aap delete
    "-i",                                # job stdin se bhejenge
    "--network", "none",                 # internet bilkul band
    "--memory", "128m",                  # RAM limit
    "--memory-swap", "128m",             # swap nahi, to memory bomb seedha kill ho jaata hai
    "--cpus", "0.5",                     # aadha CPU
    "--pids-limit", "64",                # fork bomb rokne ke liye
    "--read-only",                       # file system sirf padhne ke liye
    "--tmpfs", "/tmp:size=16m,noexec",   # chhoti si temp jagah, jahan Python ko zaroorat padti hai
    "--cap-drop", "ALL",                 # saari special powers hata di
    # Note: "--security-opt no-new-privileges" jaan-boojh kar nahi lagaya. Is machine
    # (Ubuntu + AppArmor) par us flag se python exec hi nahi hota tha.
]


def container_kill_karo(container_name):
    # Sirf "docker run" wale process ko maarna kaafi nahi, container chalta rehta hai.
    # Isliye naam se container ko kill karte hain.
    try:
        subprocess.run(["docker", "kill", container_name], capture_output=True, timeout=KILL_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, timeout=KILL_WAIT_SECONDS)


def failed_result(status, error, elapsed_ms):
    return {"status": status, "error": error, "results": [], "execution_time_ms": elapsed_ms}


def run_in_sandbox(code, function_name, tests, timeout_seconds):
    nonce = secrets.token_hex(8)                      # random code, result line pehchanne ke liye
    container_name = "cj-" + uuid.uuid4().hex[:12]
    job = json.dumps({"code": code, "function_name": function_name, "tests": tests,
                      "timeout_seconds": timeout_seconds, "nonce": nonce})
    command = ["docker", "run", "--name", container_name] + DOCKER_FLAGS + [IMAGE]

    start = time.time()
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    process.stdin.write(job.encode())
    process.stdin.close()

    # Timer: time poora hone par container kill kar dega. Container band hote hi neeche wala
    # read() khatam ho jaata hai (output ka end aa jaata hai).
    timed_out = []
    def time_khatam():
        timed_out.append(True)
        container_kill_karo(container_name)
    timer = threading.Timer(timeout_seconds + EXTRA_WAIT_SECONDS, time_khatam)
    timer.start()

    # Sirf MAX_OUTPUT_BYTES + 1 byte tak padhenge. Isse flood karne wala host ki memory nahi bhar sakta.
    output = process.stdout.read(MAX_OUTPUT_BYTES + 1)
    timer.cancel()

    output_zyada_tha = len(output) > MAX_OUTPUT_BYTES
    if output_zyada_tha:
        process.kill()                        # pehle docker CLI band (output ka reader hatao) ...
        container_kill_karo(container_name)   # ... phir container. Ulta karne par pehle hang hua tha.
    process.wait()
    elapsed_ms = int((time.time() - start) * 1000)

    if timed_out:
        return failed_result("timeout", "hard timeout: container killed", elapsed_ms)
    if output_zyada_tha:
        return failed_result("output_limit", "output exceeded " + str(MAX_OUTPUT_BYTES) + " bytes", elapsed_ms)

    # Output mein se apni RESULT line dhundo (user ke print wali lines ignore ho jaati hain).
    prefix = "RESULT:" + nonce + ":"
    for line in output.decode(errors="replace").splitlines():
        if line.startswith(prefix):
            result = json.loads(line[len(prefix):])
            result["execution_time_ms"] = elapsed_ms
            return result

    # Result line nahi mili: matlab program result dene se pehle hi mar gaya (jaise memory khatam).
    stderr_text = process.stderr.read().decode(errors="replace")[-500:]
    if process.returncode == 137:
        return failed_result("runtime_error", "killed (exit 137): likely out of memory", elapsed_ms)
    return failed_result("runtime_error", "no result (exit " + str(process.returncode) + "): " + stderr_text.strip(), elapsed_ms)
