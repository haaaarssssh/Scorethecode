"""Yeh file container ke ANDAR chalti hai: user ka code load karke har test case chalati hai.
Host ka sandbox.py isko docker se start karta hai aur result ki ek line padhta hai.
"""
import json
import os
import signal
import sys
import time


class TimeoutHua(BaseException):
    # BaseException isliye: agar user apne code mein "except Exception" likhe, tab bhi
    # hamara timeout pakda na jaaye.
    pass


def alarm_aaya(signum, frame):
    raise TimeoutHua()


def value_ko_json_jaisa_banao(value):
    # Test ka expected JSON se aata hai, to function ka answer bhi JSON jaisa hona chahiye.
    # Warna tuple (1, 2) aur list [1, 2] alag maane jaate. Isse dono barabar ho jaate hain.
    return json.loads(json.dumps(value, default=repr))


def main():
    # Sab kuch stdin se ek baar mein padh lete hain. Uske baad container mein koi file
    # nahi hoti jisme expected answers hon, to user ka code unhe chura nahi sakta.
    job = json.loads(sys.stdin.read())
    nonce = job["nonce"]

    # Asli stdout alag rakh lete hain, aur user ke print() ko devnull (kachra) mein bhej dete hain.
    asli_stdout = sys.stdout
    sys.stdout = open(os.devnull, "w")

    def result_bhejo(data):
        # Nonce ek random code hai. Iske bina user print karke fake result nahi bana sakta.
        asli_stdout.write("RESULT:" + nonce + ":" + json.dumps(data) + "\n")
        asli_stdout.flush()

    # Step 1: code compile karo. Syntax galat hai to yahin pata chal jaata hai.
    try:
        compiled = compile(job["code"], "solution.py", "exec")
    except SyntaxError as e:
        result_bhejo({"status": "syntax_error", "error": e.msg + " (line " + str(e.lineno) + ")", "results": []})
        return

    # Step 2: code ko ek baar chalao taaki function define ho jaaye.
    namespace = {"__name__": "solution"}
    try:
        exec(compiled, namespace)
    except BaseException as e:
        result_bhejo({"status": "runtime_error", "error": "import failed: " + type(e).__name__ + ": " + str(e), "results": []})
        return

    function = namespace.get(job["function_name"])
    if not callable(function):
        result_bhejo({"status": "runtime_error", "error": "function '" + job["function_name"] + "' not defined", "results": []})
        return

    # Step 3: har test chalao. Poore kaam ke liye ek hi time budget hai (timeout_seconds).
    signal.signal(signal.SIGALRM, alarm_aaya)
    deadline = time.monotonic() + job["timeout_seconds"]
    status = "completed"
    results = []

    for test_number, test in enumerate(job["tests"]):
        entry = {"test_id": test_number, "passed": False, "actual": None, "expected": test["expected"], "error": None}
        time_bacha = deadline - time.monotonic()

        if time_bacha <= 0:
            # Budget khatam ho gaya, ab is test ko chalane ka time nahi hai.
            entry["error"] = "not run: time budget exhausted"
            status = "timeout"
        else:
            signal.setitimer(signal.ITIMER_REAL, time_bacha)  # itne second baad alarm bajega
            try:
                answer = value_ko_json_jaisa_banao(function(*test["input"]))
                entry["actual"] = answer
                entry["passed"] = (answer == test["expected"])
            except TimeoutHua:
                entry["error"] = "timeout"
                status = "timeout"
            except Exception as e:
                entry["error"] = type(e).__name__ + ": " + str(e)
            signal.setitimer(signal.ITIMER_REAL, 0)  # alarm band karo

        results.append(entry)

    result_bhejo({"status": status, "error": None, "results": results})


if __name__ == "__main__":
    main()
