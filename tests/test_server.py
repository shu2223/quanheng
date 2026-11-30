import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quanheng.choice.explain import ChoiceExplanation, explain_choice, render_text
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.server.app import Settings, create_app
from quanheng.server.store import MAX_BYTES

EXAMPLE = Path(__file__).parent.parent / "examples" / "rent-a-or-b.json"
TOKEN = "test-token-123"
BASE = "http://127.0.0.1:8765"
ORIGINS = frozenset({BASE, "http://localhost:8765"})


def example() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return data


@pytest.fixture
def static(tmp_path: Path) -> Path:
    d = tmp_path / "static"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(
        '<meta name="quanheng-token" content="__QUANHENG_TOKEN__"><div id="root"></div>',
        encoding="utf-8",
    )
    (d / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return d


@pytest.fixture
def client(tmp_path: Path, static: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data", token=TOKEN, allowed_origins=ORIGINS, static_dir=static
    )
    c = TestClient(create_app(settings), base_url=BASE)
    c.headers["X-Quanheng-Token"] = TOKEN
    return c


# ---- 防止其他网页调用本地接口 ----


def test_api_requires_the_token(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 200
    r = client.get("/api/health", headers={"X-Quanheng-Token": "wrong"})
    assert r.status_code == 403
    assert r.json()["code"] == "forbidden"
    del client.headers["X-Quanheng-Token"]
    assert client.get("/api/health").status_code == 403
    assert client.post("/api/solve", json={"model": example()}).status_code == 403


def test_non_loopback_host_is_refused_even_with_the_token(client: TestClient) -> None:
    # DNS rebinding: an attacker's domain resolving to 127.0.0.1
    assert client.get("/api/health", headers={"Host": "evil.example:8765"}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "localhost:8765"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "[::1]:8765"}).status_code == 200


def test_foreign_origin_is_refused(client: TestClient) -> None:
    assert client.get("/api/health", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/health", headers={"Origin": "http://localhost:9999"}).status_code == 403
    assert client.get("/api/health", headers={"Origin": BASE}).status_code == 200
    r = client.get("/api/health", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_preflight_is_never_approved(client: TestClient) -> None:
    r = client.options(
        "/api/solve",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-quanheng-token",
        },
    )
    assert r.status_code == 403
    assert "access-control-allow-origin" not in r.headers


def test_page_carries_the_token_and_refuses_framing(client: TestClient) -> None:
    del client.headers["X-Quanheng-Token"]
    r = client.get("/")
    assert r.status_code == 200
    assert f'content="{TOKEN}"' in r.text
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/assets/app.js").text == "console.log(1)"


def test_unbuilt_interface_explains_how_to_build(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path, token=TOKEN, allowed_origins=ORIGINS, static_dir=tmp_path / "none"
    )
    c = TestClient(create_app(settings), base_url=BASE)
    r = c.get("/")
    assert r.status_code == 200
    assert "npm run build" in r.text
    assert c.get("/api/health", headers={"X-Quanheng-Token": TOKEN}).status_code == 200


# ---- 纯计算接口 ----


def test_solve_returns_result_and_the_engine_sentences(client: TestClient) -> None:
    r = client.post("/api/solve", json={"model": example()})
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["verdict"]["level"] == "leaning"
    assert body["result"]["win_rates"]["a"] == pytest.approx(0.8092)
    assert body["explanation"]["verdict"].startswith("倾向 A　A 在 81% 的情况下胜出")
    model = ChoiceModel.model_validate(example())
    explanation = ChoiceExplanation.model_validate(body["explanation"])
    assert render_text(explanation) == explain_choice(model, solve_choice(model))


def test_solve_respects_samples_and_seed(client: TestClient) -> None:
    r = client.post("/api/solve", json={"model": example(), "samples": 500, "seed": 7})
    assert r.json()["result"]["meta"]["samples"] == 500
    assert r.json()["result"]["meta"]["seed"] == 7
    for bad in ({"samples": 50}, {"samples": 2_000_000}, {"seed": -1}):
        r = client.post("/api/solve", json={"model": example(), **bad})
        assert r.status_code == 422
        assert r.json()["code"] == "invalid"


def test_solve_refuses_unconfirmed_values(client: TestClient) -> None:
    data = example()
    data["scores"]["b"]["commute"]["confirmed"] = False
    r = client.post("/api/solve", json={"model": data})
    assert r.status_code == 409
    assert r.json()["code"] == "unconfirmed"
    assert r.json()["targets"] == ["scores.b.commute"]


def test_solve_reports_where_the_model_is_wrong(client: TestClient) -> None:
    data = example()
    data["scores"]["a"]["commute"] = [35, 25]
    r = client.post("/api/solve", json={"model": data})
    assert r.status_code == 422
    issues = r.json()["issues"]
    assert issues and issues[0]["loc"].startswith("model.scores.a.commute")
    assert "low < high" in issues[0]["message"]


def test_whatif_compares_before_and_after(client: TestClient) -> None:
    ops = [{"target": "scores.a.rent", "op": "scale", "value": 1.2}]
    r = client.post("/api/whatif", json={"model": example(), "ops": ops})
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["winner_changed"] is True
    assert body["explanation"]["changes"] == ['A 的"房租"：78,000 → 93,600']
    assert body["explanation"]["flipped"] == "结论翻转了。"


def test_whatif_rejects_bad_targets_and_empty_patches(client: TestClient) -> None:
    ops = [{"target": "scores.zzz.rent", "op": "set", "value": 1}]
    r = client.post("/api/whatif", json={"model": example(), "ops": ops})
    assert r.status_code == 400
    assert r.json()["code"] == "patch"
    r = client.post("/api/whatif", json={"model": example(), "ops": []})
    assert r.status_code == 422


def test_pairwise_weights_and_consistency(client: TestClient) -> None:
    judgments = [
        {"a": "x", "b": "y", "ratio": 3},
        {"a": "y", "b": "z", "ratio": 3},
        {"a": "x", "b": "z", "ratio": 1 / 9},  # contradicts the two above
    ]
    r = client.post(
        "/api/weights/pairwise", json={"criteria": ["x", "y", "z"], "judgments": judgments}
    )
    assert r.status_code == 200
    body = r.json()
    assert sum(body["weights"].values()) == pytest.approx(1)
    assert body["consistency_ratio"] > 0.1
    assert body["most_inconsistent"] is not None
    r = client.post("/api/weights/pairwise", json={"criteria": ["x", "y"], "judgments": []})
    assert r.status_code == 400
    assert r.json()["code"] == "invalid"


def test_rescale_keeps_the_exchange_rate(client: TestClient) -> None:
    body = {
        "values": {"rent": 0.5, "commute": 0.5},
        "criterion": "rent",
        "old": {"bad": 90000, "good": 60000},
        "new": {"bad": 90000, "good": 30000},
    }
    r = client.post("/api/weights/rescale", json=body)
    assert r.status_code == 200
    values = r.json()["values"]
    assert values["rent"] / values["commute"] == pytest.approx(2)
    flipped = {**body, "new": {"bad": 60000, "good": 90000}}
    r = client.post("/api/weights/rescale", json=flipped)
    assert r.status_code == 400
    assert "方向" in r.json()["message"]
    equal = {**body, "new": {"bad": 1, "good": 1}}
    assert client.post("/api/weights/rescale", json=equal).status_code == 400
    unknown = {**body, "criterion": "size"}
    assert client.post("/api/weights/rescale", json=unknown).status_code == 400


def test_validate_accepts_drafts_and_lists_problems(client: TestClient) -> None:
    r = client.post("/api/validate", json={"model": example()})
    assert r.json() == {"valid": True, "issues": []}
    r = client.post("/api/validate", json={"model": {"title": "x", "options": []}})
    body = r.json()
    assert body["valid"] is False
    assert {i["loc"] for i in body["issues"]} >= {"criteria", "scores", "weights"}


def test_example_is_the_repository_example(client: TestClient) -> None:
    assert client.get("/api/example").json() == example()


# ---- 本地存储 ----


def test_decisions_round_trip(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/decisions").json() == []
    r = client.post("/api/decisions", json={"model": example()})
    assert r.status_code == 201
    created = r.json()
    did = created["id"]
    assert created["valid"] is True and created["model"] == example()

    path = tmp_path / "data" / "decisions" / f"{did}.json"
    assert ChoiceModel.model_validate_json(path.read_text(encoding="utf-8"))  # a decision file

    draft = {"title": "还没填完", "options": []}
    r = client.put(f"/api/decisions/{did}", json={"model": draft})
    assert r.status_code == 200
    assert r.json()["valid"] is False and r.json()["issues"]
    listed = client.get("/api/decisions").json()
    assert [(d["id"], d["title"], d["valid"]) for d in listed] == [(did, "还没填完", False)]

    assert client.get(f"/api/decisions/{did}").json()["model"] == draft
    assert client.delete(f"/api/decisions/{did}").status_code == 204
    assert client.get(f"/api/decisions/{did}").status_code == 404
    assert len(list((tmp_path / "data" / "trash").glob(f"{did}-*.json"))) == 1


def test_decisions_most_recent_first(client: TestClient) -> None:
    first = client.post("/api/decisions", json={"model": {"title": "1"}}).json()["id"]
    second = client.post("/api/decisions", json={"model": {"title": "2"}}).json()["id"]
    client.put(f"/api/decisions/{first}", json={"model": {"title": "1 again"}})
    ids = [d["id"] for d in client.get("/api/decisions").json()]
    assert ids[0] == first and set(ids) == {first, second}


@pytest.mark.parametrize("bad", ["%2E%2E", "ABCDEF123456", "short", "a" * 13, "abcdef.json"])
def test_unknown_or_unsafe_ids_are_not_found(client: TestClient, bad: str) -> None:
    assert client.get(f"/api/decisions/{bad}").status_code == 404
    assert client.put(f"/api/decisions/{bad}", json={"model": {}}).status_code == 404
    assert client.delete(f"/api/decisions/{bad}").status_code == 404


def test_too_large_decisions_are_refused(client: TestClient) -> None:
    r = client.post("/api/decisions", json={"model": {"description": "x" * MAX_BYTES}})
    assert r.status_code == 413
    assert r.json()["code"] == "too_large"


def test_unreadable_files_are_skipped(client: TestClient, tmp_path: Path) -> None:
    did = client.post("/api/decisions", json={"model": example()}).json()["id"]
    broken = tmp_path / "data" / "decisions" / "abcdefabcdef.json"
    broken.write_text("{not json", encoding="utf-8")
    (tmp_path / "data" / "decisions" / "notes.json").write_text("{}", encoding="utf-8")
    assert [d["id"] for d in client.get("/api/decisions").json()] == [did]


def test_page_is_read_fresh_after_a_rebuild(client: TestClient, static: Path) -> None:
    del client.headers["X-Quanheng-Token"]
    (static / "index.html").write_text(
        '<script src="/assets/new.js"></script>__QUANHENG_TOKEN__', encoding="utf-8"
    )
    r = client.get("/")
    assert "/assets/new.js" in r.text and TOKEN in r.text
