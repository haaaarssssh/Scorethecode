"""FastAPI app: /run grades code in the sandbox, /results and /history read SQLite, /health checks Docker.
Handlers are plain `def` so FastAPI runs the blocking Docker calls in its thread pool.
"""
import subprocess
import threading
import uuid
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import db, sandbox
from .models import RunRequest, RunResponse



@asynccontextmanager
async def lifespan(app):
    db.init()  # create the table once at startup
    yield


app = FastAPI(title="CodeJudge", lifespan=lifespan)
# Cap concurrent containers: the Docker daemon is shared, and unbounded bursts would starve it.
_slots = threading.Semaphore(4)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.post("/run", response_model=RunResponse)
def run(req: RunRequest):
    tests = [t.model_dump() for t in req.test_cases]
    with _slots:
        out = sandbox.run_in_sandbox(req.code, req.function_name, tests, req.timeout_seconds)

    results = out["results"]
    total = len(tests)
    passed = sum(r["passed"] for r in results)
    resp = RunResponse(
        execution_id=uuid.uuid4().hex,
        status=out["status"],
        error=out.get("error"),
        tests_passed=passed,
        tests_failed=total - passed,  # tests that never ran (syntax error, kill) count as failed
        reward=passed / total,
        execution_time_ms=out["execution_time_ms"],
        results=results,
    )
    db.save(resp.execution_id, resp.status, resp.reward, req.model_dump_json(), resp.model_dump_json())
    return resp


@app.get("/results/{execution_id}", response_model=RunResponse)
def get_result(execution_id: str):
    raw = db.get(execution_id)
    if raw is None:
        raise HTTPException(404, "unknown execution_id")
    return RunResponse.model_validate_json(raw)


@app.get("/history")
def get_history(limit: int = 50):
    return db.history(min(max(limit, 1), 200))


@app.get("/health")
def health():
    try:
        ok = subprocess.run(["docker", "info"], capture_output=True, timeout=5).returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        ok = False
    return {"api": "ok", "docker": "ok" if ok else "unavailable"}
