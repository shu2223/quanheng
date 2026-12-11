"""HTTP server tests for market packs, screening previews, decision creation, and kit."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quanheng.market.kit import kit_files
from quanheng.server.app import Settings, create_app

TOKEN = "test-market-token"
BASE = "http://127.0.0.1:8765"
ORIGINS = frozenset({BASE, "http://localhost:8765"})


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<div></div>", encoding="utf-8")
    settings = Settings(
        data_dir=tmp_path / "data",
        token=TOKEN,
        allowed_origins=ORIGINS,
        static_dir=static,
    )
    c = TestClient(create_app(settings), base_url=BASE)
    c.headers["X-Quanheng-Token"] = TOKEN
    return c


def test_market_check_import_dedup_list_detail_and_delete(client: TestClient) -> None:
    sample = kit_files()["examples/rent-listings-sample.market.json"]

    # Check
    r_check = client.post("/api/markets/check", content=sample)
    assert r_check.status_code == 200
    assert r_check.json()["ok"] is True

    # Invalid check & import
    r_bad = client.post("/api/markets", content=b"{bad")
    assert r_bad.status_code == 422

    # Import new
    r_imp = client.post("/api/markets", content=sample)
    assert r_imp.status_code == 201
    body = r_imp.json()
    assert body["already"] is False
    h = body["market"]["hash"]

    # Dedup second import
    r_dup = client.post("/api/markets", content=sample)
    assert r_dup.status_code == 201
    assert r_dup.json()["already"] is True

    # List & detail
    assert [m["hash"] for m in client.get("/api/markets").json()] == [h]
    detail = client.get(f"/api/markets/{h}").json()
    assert detail["listings_preview"]["outlier_count"] == 1

    # Delete moves to trash
    assert client.delete(f"/api/markets/{h}").status_code == 204
    assert client.get("/api/markets").json() == []
    assert client.get(f"/api/markets/{h}").status_code == 404


def test_market_listings_preview_and_choice_end_to_end(client: TestClient) -> None:
    sample = kit_files()["examples/rent-listings-sample.market.json"]
    h = client.post("/api/markets", content=sample).json()["market"]["hash"]

    prev = client.post(
        f"/api/markets/{h}/preview/listings",
        json={
            "exclude_outliers": True,
            "filters": [{"criterion": "rent", "op": "<=", "threshold": 80000}],
        },
    )
    assert prev.status_code == 200
    assert prev.json()["matched_count"] == 7

    created = client.post(
        f"/api/markets/{h}/decisions/choice",
        json={
            "selected_ids": ["h01", "h03", "h05"],
            "exclude_outliers": True,
            "filters": [{"criterion": "rent", "op": "<=", "threshold": 80000}],
            "carry_constraints": True,
        },
    )
    assert created.status_code == 201
    model = created.json()["model"]

    # Unconfirmed imported cells -> 409 from /api/solve
    assert client.post("/api/solve", json={"model": model}).status_code == 409

    for row in model["scores"].values():
        for cell in row.values():
            cell["confirmed"] = True
    solved = client.post("/api/solve", json={"model": model, "samples": 200})
    assert solved.status_code == 200
    assert solved.json()["result"]["verdict"]["winner"] in {"h01", "h03", "h05"}


def test_market_price_series_and_timing_end_to_end(client: TestClient) -> None:
    sample = kit_files()["examples/flight-prices-sample.market.json"]
    h = client.post("/api/markets", content=sample).json()["market"]["hash"]

    prev = client.post(
        f"/api/markets/{h}/preview/price-series",
        json={"exclude_outliers": True},
    )
    assert prev.status_code == 200
    assert prev.json()["outlier_count"] == 1

    created = client.post(
        f"/api/markets/{h}/decisions/timing",
        json={"exclude_outliers": True, "current_price": 39500},
    )
    assert created.status_code == 201
    model = created.json()["model"]

    assert client.post("/api/timing/solve", json={"model": model}).status_code == 409

    for key in ("drop", "rise", "unavailable"):
        part = model.get(key)
        if not part:
            continue
        for field in ("probability", "size", "cost"):
            if field in part and isinstance(part[field], dict):
                part[field]["confirmed"] = True

    solved = client.post("/api/timing/solve", json={"model": model, "samples": 200})
    assert solved.status_code == 200
    assert solved.json()["result"]["verdict"]["winner"] in {"now", "wait"}


def test_market_kit_zip_and_body_limit(client: TestClient) -> None:
    r_kit = client.get("/api/market-kit")
    assert r_kit.status_code == 200
    assert r_kit.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r_kit.content)) as zf:
        names = set(zf.namelist())
        assert "quanheng-market-kit/SPEC.md" in names
        assert "quanheng-market-kit/AUTHORING.md" in names
        assert "quanheng-market-kit/examples/rent-listings-sample.market.json" in names

    too_big = b"x" * (5 * 1024 * 1024 + 1)
    r_big = client.post("/api/markets/check", content=too_big)
    assert r_big.status_code == 413
    assert json.loads(r_big.content)["code"] == "too_large"
