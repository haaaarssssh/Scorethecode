"""API tests: validation, grading/reward, persistence. /run tests use the real Docker sandbox."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app

ADD = {"language": "python", "function_name": "add", "timeout_seconds": 5,
       "code": "def add(a, b):\n    return a + b",
       "test_cases": [{"input": [1, 2], "expected": 3}, {"input": [2, 2], "expected": 4}]}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))  # isolated DB per test
    with TestClient(app) as c:
        yield c


# Sahi code: dono tests pass, reward 1.0
def test_run_correct_gets_full_reward(client):
    r = client.post("/run", json=ADD)
    body = r.json()
    assert r.status_code == 200
    assert (body["status"], body["tests_passed"], body["tests_failed"], body["reward"]) == ("completed", 2, 0, 1.0)


# Code sirf test 0 ke liye sahi hai, to reward 0.5
def test_partial_reward(client):
    bad = {**ADD, "code": "def add(a, b):\n    return 3"}  # right for test 0 only
    body = client.post("/run", json=bad).json()
    assert body["reward"] == 0.5 and body["tests_failed"] == 1


# Syntax error: koi test chala hi nahi, isliye saare failed aur reward 0.0
def test_syntax_error_counts_all_tests_failed(client):
    body = client.post("/run", json={**ADD, "code": "def add(:"}).json()
    assert body["status"] == "syntax_error"
    assert (body["tests_passed"], body["tests_failed"], body["reward"]) == (0, 2, 0.0)


# Run SQLite mein save hota hai aur /results/{id} se wapas mil jaata hai
def test_result_is_saved_and_retrievable(client):
    run_body = client.post("/run", json=ADD).json()
    got = client.get(f"/results/{run_body['execution_id']}")
    assert got.status_code == 200 and got.json() == run_body
    with sqlite3.connect(db.DB_PATH) as c:  # really in SQLite, with the original request kept
        (req_json,) = c.execute("SELECT request_json FROM runs WHERE id = ?", (run_body["execution_id"],)).fetchone()
    assert json.loads(req_json)["function_name"] == "add"


# Galat id par 404 aana chahiye
def test_unknown_result_is_404(client):
    assert client.get("/results/nope").status_code == 404


# History mein sabse naya run sabse upar
def test_history_lists_newest_first(client):
    ids = [client.post("/run", json=ADD).json()["execution_id"] for _ in range(2)]
    hist = client.get("/history").json()
    assert [h["id"] for h in hist] == ids[::-1]
    assert set(hist[0]) == {"id", "created_at", "status", "reward"}


@pytest.mark.parametrize("patch", [
    {"language": "ruby"},
    {"function_name": "add(); import os"},
    {"code": "x" * 20_001},
    {"timeout_seconds": 999},
    {"test_cases": []},
    {"test_cases": [{"input": [1], "expected": 1}] * 51},
    {"test_cases": [{"input": ["x" * 120_000], "expected": 1}]},
])
# Galat ya bahut bada input 422 se reject ho, container start hone se pehle
def test_invalid_input_rejected_before_any_container_runs(client, patch):
    assert client.post("/run", json={**ADD, **patch}).status_code == 422
    assert client.get("/history").json() == []  # nothing was run or saved


# /health Docker ka status batata hai
def test_health(client):
    assert client.get("/health").json() == {"api": "ok", "docker": "ok"}
