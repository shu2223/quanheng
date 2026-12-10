"""HTTP service tests for the allocation model routes and shared storage (design 11.1)."""

import json
from pathlib import Path
from typing import Any

import pytest
from allocation_support import MONTHLY_NO_CHOICE, raw
from fastapi.testclient import TestClient

from quanheng import zh
from quanheng.allocation.explain import AllocationExplanation
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.solve import solve_allocation
from quanheng.io import load_decision
from quanheng.server.app import Settings, create_app

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "budget-two-homes.json"
RENT = ROOT / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
RENT_PROBLEM = (RENT / "rent-one-room-tokyo.problem.json").read_bytes()
RENT_HASH = "d1da9bc91bf13b4758bcd7f63d2ba74f9c9e13927135bad2c4774b209b0349ad"
TOKEN = "test-token-123"
BASE = "http://127.0.0.1:8765"
ORIGINS = frozenset({BASE, "http://localhost:8765"})
SAMPLES = 300


def budget() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return data


def unconfirmed() -> dict[str, Any]:
    d = raw(MONTHLY_NO_CHOICE)
    d["total"] = {
        "value": {"kind": "exact", "value": 100000},
        "source": {"type": "llm_inferred", "reason": "guess"},
        "confirmed": False,
    }
    return d


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(tmp_path: Path, data_dir: Path) -> TestClient:
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<div></div>", encoding="utf-8")
    settings = Settings(data_dir=data_dir, token=TOKEN, allowed_origins=ORIGINS, static_dir=static)
    c = TestClient(create_app(settings), base_url=BASE)
    c.headers["X-Quanheng-Token"] = TOKEN
    return c


def test_allocation_example_returns_bundled_budget(client: TestClient) -> None:
    assert client.get("/api/allocation/example").json() == budget()


def test_allocation_solve_returns_result_and_explanation(client: TestClient) -> None:
    r = client.post(
        "/api/allocation/solve", json={"model": budget(), "samples": SAMPLES, "seed": 7}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["kind"] == "allocation_result"
    assert body["result"]["meta"]["samples"] == SAMPLES
    assert body["result"]["meta"]["seed"] == 7
    ex = AllocationExplanation.model_validate(body["explanation"])
    assert ex.title == budget()["title"]
    assert ex.headline_plan is not None


def test_allocation_solve_rejects_bad_samples_and_invalid_model(client: TestClient) -> None:
    for bad in ({"samples": 50}, {"samples": 2_000_000}, {"seed": -1}):
        r = client.post("/api/allocation/solve", json={"model": budget(), **bad})
        assert r.status_code == 422 and r.json()["code"] == "invalid"

    r_bad = client.post("/api/allocation/solve", json={"model": raw(MONTHLY_NO_CHOICE, total=0)})
    assert r_bad.status_code == 422 and r_bad.json()["issues"]


def test_allocation_unconfirmed_409_for_solve_and_whatif(client: TestClient) -> None:
    for path, extra in (
        ("/api/allocation/solve", {}),
        ("/api/allocation/whatif", {"ops": [{"target": "total", "op": "shift", "value": 100}]}),
    ):
        r = client.post(path, json={"model": unconfirmed(), "samples": SAMPLES, **extra})
        assert r.status_code == 409, path
        assert r.json()["code"] == "unconfirmed"
        assert r.json()["message"] == zh.API_UNCONFIRMED
        assert r.json()["targets"] == ["total"]


def test_allocation_whatif_bounds_and_errors(client: TestClient) -> None:
    ops = [
        {"target": "total", "op": "set", "value": 230000},
        {"target": "categories.food.lower", "op": "shift", "value": -5000},
    ]
    r = client.post(
        "/api/allocation/whatif", json={"model": budget(), "ops": ops, "samples": SAMPLES}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["before"]["tipping_points"] == []
    assert any(w["code"] == "extrapolated" for w in body["result"]["after"]["warnings"])

    for bad_op in (
        {"target": "unknown.target", "op": "set", "value": 1},
        {"target": "total", "op": "set", "level": "high"},
        {"target": "categories.food.lower", "op": "set", "value": 10000},
    ):
        err = client.post(
            "/api/allocation/whatif",
            json={"model": raw(MONTHLY_NO_CHOICE), "ops": [bad_op], "samples": SAMPLES},
        )
        assert err.status_code == 400 and err.json()["code"] == "patch"
        assert "Traceback" not in err.text and "pydantic" not in err.text


def test_allocation_validate_returns_valid_issues_and_missing(client: TestClient) -> None:
    good = client.post("/api/decisions/validate", json={"model": budget()}).json()
    assert good == {"valid": True, "issues": [], "missing": []}

    draft = raw(MONTHLY_NO_CHOICE)
    draft["total"] = {"value": {"kind": "exact", "value": None}}
    d_resp = client.post("/api/decisions/validate", json={"model": draft}).json()
    assert d_resp["valid"] is False
    assert d_resp["missing"] == ["total"]

    bad = client.post(
        "/api/decisions/validate", json={"model": raw(MONTHLY_NO_CHOICE, total=0)}
    ).json()
    assert bad["valid"] is False and bad["issues"]
    assert all(i["code"] for i in bad["issues"])


def test_allocation_decisions_save_list_load_and_problem_isolation(
    client: TestClient, data_dir: Path
) -> None:
    draft = {"kind": "allocation", "schema_version": 1, "title": "预算草稿"}
    r = client.post("/api/decisions", json={"model": draft})
    assert r.status_code == 201
    b = r.json()
    assert b["kind"] == "allocation" and b["valid"] is False and b["issues"]

    r2 = client.post("/api/decisions", json={"model": budget()})
    assert r2.status_code == 201
    b2 = r2.json()
    assert b2["kind"] == "allocation" and b2["valid"] is True and b2["issues"] == []

    listed = {d["id"]: d for d in client.get("/api/decisions").json()}
    assert listed[b2["id"]]["kind"] == "allocation" and listed[b2["id"]]["valid"] is True

    stored = load_decision(data_dir / "decisions" / f"{b2['id']}.json")
    assert isinstance(stored, AllocationModel)
    solved = solve_allocation(stored, samples=SAMPLES)
    assert solved.meta.samples == SAMPLES

    # Problem library never counts allocation decisions even with stray `problem` field.
    imp = client.post(
        "/api/problems", content=RENT_PROBLEM, headers={"Content-Type": "application/octet-stream"}
    )
    assert imp.status_code == 201
    stray = {**budget(), "problem": {"id": "x", "hash": RENT_HASH, "title": "租房", "version": 1}}
    client.post("/api/decisions", json={"model": stray})
    assert [p["decisions"] for p in client.get("/api/problems").json()] == [0]
    detail = client.get(f"/api/problems/{RENT_HASH}").json()
    assert detail["decisions"] == [] and detail["carry_over"] is None
