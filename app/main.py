"""FastAPI app: /run code ko sandbox mein grade karta hai, /results aur /history SQLite se padhte hain,
/health Docker check karta hai. Handlers normal `def` hain, isliye FastAPI unhe alag thread mein chalata hai.
"""
import subprocess
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import db, sandbox
from .models import RunRequest, RunResponse

app = FastAPI(title="Scorethecode")

# Ek saath maximum 4 containers. Docker daemon shared hai, bahut saare requests ek saath
# aaye to sab containers start karne se machine atak jaati hai.
slots = threading.Semaphore(4)


@app.get("/", include_in_schema=False)
def home_page():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.post("/run", response_model=RunResponse)
def run(request: RunRequest):
    # Pydantic objects ko plain dict mein badlo, sandbox ko wahi chahiye.
    tests = []
    for test_case in request.test_cases:
        tests.append(test_case.model_dump())

    # "with slots" ka matlab: slot lo, kaam karo, kaam khatam hone par slot wapas do.
    with slots:
        output = sandbox.run_in_sandbox(request.code, request.function_name, tests, request.timeout_seconds)

    results = output["results"]
    total_tests = len(tests)

    tests_passed = 0
    for result in results:
        if result["passed"]:
            tests_passed += 1

    # Jo tests chale hi nahi (syntax error, kill) woh failed gine jaate hain, isliye
    # failed = total - passed. Is wajah se syntax error ka reward 0.0 aata hai.
    response = RunResponse(
        execution_id=uuid.uuid4().hex,
        status=output["status"],
        error=output.get("error"),
        tests_passed=tests_passed,
        tests_failed=total_tests - tests_passed,
        reward=tests_passed / total_tests,
        execution_time_ms=output["execution_time_ms"],
        results=results,
    )
    db.save(response.execution_id, response.status, response.reward,
            request.model_dump_json(), response.model_dump_json())
    return response


@app.get("/results/{execution_id}", response_model=RunResponse)
def get_result(execution_id: str):
    saved = db.get(execution_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="unknown execution_id")
    return RunResponse.model_validate_json(saved)


@app.get("/history")
def get_history(limit: int = 50):
    # limit ko 1 se 200 ke beech rakho, warna koi bahut bada number bhej kar sab kuch maang sakta hai.
    limit = max(1, min(limit, 200))
    return db.history(limit)


@app.get("/health")
def health():
    docker_ok = False
    try:
        completed = subprocess.run(["docker", "info"], capture_output=True, timeout=5)
        docker_ok = (completed.returncode == 0)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        docker_ok = False

    if docker_ok:
        return {"api": "ok", "docker": "ok"}
    return {"api": "ok", "docker": "unavailable"}
