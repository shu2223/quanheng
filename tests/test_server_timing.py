"""The service for the timing model (design 11.1): computation routes and shared storage."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from timing_support import make, raw

from quanheng import zh
from quanheng.io import load_decision
from quanheng.server.app import Settings, create_app
from quanheng.timing.explain import TimingExplanation, explain_timing, render_timing_text
from quanheng.timing.model import TimingModel
from quanheng.timing.solve import solve_timing

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "flight-now-or-wait.json"
RENT = ROOT / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
RENT_PROBLEM = (RENT / "rent-one-room-tokyo.problem.json").read_bytes()
RENT_HASH = "d1da9bc91bf13b4758bcd7f63d2ba74f9c9e13927135bad2c4774b209b0349ad"
CHOICE = json.loads((ROOT / "examples" / "rent-a-or-b.json").read_text(encoding="utf-8"))
TOKEN = "test-token-123"
BASE = "http://127.0.0.1:8765"
ORIGINS = frozenset({BASE, "http://localhost:8765"})
SAMPLES = 1_000


def flight() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return data


def unconfirmed() -> dict[str, Any]:
    data = raw()
    data["drop"] = {
        "probability": {
            "value": {"kind": "exact", "value": 0.3},
            "source": {"type": "llm_inferred", "reason": "a guess"},
        },
        "size": 5000,
    }
    return data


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


# ---- computation ----


def test_the_example_is_the_repository_example(client: TestClient) -> None:
    assert client.get("/api/timing/example").json() == flight()


def test_solve_returns_the_result_and_the_engine_sentences(client: TestClient) -> None:
    r = client.post("/api/timing/solve", json={"model": flight()})
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["kind"] == "timing_result"
    assert body["result"]["verdict"]["winner"] == "now"
    assert body["explanation"]["verdict"].startswith("倾向 现在买　从你填的范围里取 10,000 组数")
    model = TimingModel.model_validate(flight())
    explanation = TimingExplanation.model_validate(body["explanation"])
    assert render_timing_text(explanation) == explain_timing(model, solve_timing(model))
    assert "情况" not in json.dumps(body["explanation"], ensure_ascii=False)


def test_solve_respects_samples_and_seed(client: TestClient) -> None:
    r = client.post("/api/timing/solve", json={"model": flight(), "samples": 500, "seed": 7})
    assert r.json()["result"]["meta"]["samples"] == 500
    assert r.json()["result"]["meta"]["seed"] == 7
    for bad in ({"samples": 50}, {"samples": 2_000_000}, {"seed": -1}):
        r = client.post("/api/timing/solve", json={"model": flight(), **bad})
        assert r.status_code == 422 and r.json()["code"] == "invalid"


def test_solve_reports_where_the_model_is_wrong(client: TestClient) -> None:
    bad = raw(drop={"probability": 1.5, "size": 5000})
    r = client.post("/api/timing/solve", json={"model": bad})
    assert r.status_code == 422
    issues = r.json()["issues"]
    assert issues and issues[0]["loc"].startswith("model.drop.probability")
    r = client.post("/api/timing/solve", json={"model": {"kind": "timing"}})
    assert r.status_code == 422 and r.json()["issues"]


def test_unconfirmed_numbers_are_refused_with_the_plain_sentence(client: TestClient) -> None:
    for path, extra in (
        ("/api/timing/solve", {}),
        ("/api/timing/whatif", {"ops": [{"target": "now.price", "op": "shift", "value": 1}]}),
    ):
        r = client.post(path, json={"model": unconfirmed(), **extra})
        assert r.status_code == 409, path
        assert r.json()["code"] == "unconfirmed"
        assert r.json()["message"] == zh.API_UNCONFIRMED
        assert r.json()["targets"] == ["drop.probability"]


def test_whatif_compares_before_and_after_without_the_slow_analyses(client: TestClient) -> None:
    ops = [{"target": "rise.size", "op": "scale", "value": 0.1}]
    r = client.post("/api/timing/whatif", json={"model": flight(), "ops": ops, "samples": SAMPLES})
    assert r.status_code == 200
    body = r.json()
    assert body["result"]["winner_changed"] is True
    assert body["result"]["before"]["tipping_points"] == []
    assert body["result"]["after"]["info_values"] == []
    assert body["explanation"]["flipped"] == "结论翻转了。"
    assert body["explanation"]["changes"] == ["涨价的幅度：现价的 5%–20% → 现价的 0.5%–2%"]


@pytest.mark.parametrize(
    "op",
    [
        {"target": "scores.a.b", "op": "set", "value": 1},
        {"target": "foo.bar", "op": "set", "value": 1},
        {"target": "drop.size", "op": "set", "level": "high"},
        {"target": "now.price", "op": "set", "value": 42000},
        {"target": "drop.size", "op": "set", "value": 999999},
        {"target": "rise.probability", "op": "set", "value": 0.99},
    ],
)
def test_a_change_that_cannot_be_made_is_a_400_patch_error(
    client: TestClient, op: dict[str, Any]
) -> None:
    r = client.post("/api/timing/whatif", json={"model": flight(), "ops": [op]})
    assert r.status_code == 400 and r.json()["code"] == "patch"
    assert "Traceback" not in r.text and "pydantic" not in r.text


def test_a_change_to_an_event_the_file_lacks_is_refused(client: TestClient) -> None:
    model = raw(rise=None)
    ops = [{"target": "rise.probability", "op": "set", "value": 0.2}]
    r = client.post("/api/timing/whatif", json={"model": model, "ops": ops})
    assert r.status_code == 400 and r.json()["code"] == "patch"


def test_a_change_that_makes_no_decision_says_where(client: TestClient) -> None:
    ops = [{"target": "drop.size", "op": "set", "value": 999999}]
    r = client.post("/api/timing/whatif", json={"model": flight(), "ops": ops})
    assert r.status_code == 400
    assert r.json()["message"] == "改过之后的决策不成立，没有计算"
    assert r.json()["issues"] and all(i["loc"] for i in r.json()["issues"])


def test_whatif_needs_a_change(client: TestClient) -> None:
    r = client.post("/api/timing/whatif", json={"model": flight(), "ops": []})
    assert r.status_code == 422


def test_validate_says_whether_a_file_is_a_timing_decision(client: TestClient) -> None:
    good = client.post("/api/decisions/validate", json={"model": flight()}).json()
    assert good == {"valid": True, "issues": [], "missing": []}
    bad = client.post(
        "/api/decisions/validate",
        json={"model": raw(rise=None, drop=None, unavailable=None, plan_change=None)},
    ).json()
    assert bad["valid"] is False and bad["issues"]
    assert all(i["code"] for i in bad["issues"])
    draft = client.post("/api/decisions/validate", json={"model": {"kind": "timing"}}).json()
    assert draft["valid"] is False and draft["issues"]


# ---- shared storage ----


def test_an_unfinished_timing_draft_is_saved_and_listed_as_timing(client: TestClient) -> None:
    draft = {"kind": "timing", "schema_version": 1, "title": "草稿"}
    r = client.post("/api/decisions", json={"model": draft})
    assert r.status_code == 201
    body = r.json()
    assert body["kind"] == "timing" and body["valid"] is False and body["issues"]
    saved = client.put(f"/api/decisions/{body['id']}", json={"model": {**draft, "title": "改过"}})
    assert saved.status_code == 200 and saved.json()["kind"] == "timing"
    [listed] = client.get("/api/decisions").json()
    assert listed["kind"] == "timing" and listed["valid"] is False and listed["title"] == "改过"


def test_a_valid_timing_decision_is_a_file_the_command_line_reads(
    client: TestClient, data_dir: Path
) -> None:
    r = client.post("/api/decisions", json={"model": flight()})
    body = r.json()
    assert body["kind"] == "timing" and body["valid"] is True and body["issues"] == []
    assert client.get(f"/api/decisions/{body['id']}").json()["kind"] == "timing"
    stored = load_decision(data_dir / "decisions" / f"{body['id']}.json")
    assert isinstance(stored, TimingModel)
    solved = solve_timing(stored, samples=SAMPLES)
    assert solved.verdict.winner == "now"
    assert solved.meta.samples == SAMPLES


def test_the_kind_of_a_choice_is_choice_whether_or_not_the_file_says_it(
    client: TestClient,
) -> None:
    plain = client.post("/api/decisions", json={"model": CHOICE}).json()
    said = client.post("/api/decisions", json={"model": {**CHOICE, "kind": "choice"}}).json()
    odd = client.post(
        "/api/decisions", json={"model": {"title": "x", "kind": "unknown_kind"}}
    ).json()
    for made in (plain, said, odd):
        assert made["kind"] == "choice"
        assert client.get(f"/api/decisions/{made['id']}").json()["kind"] == "choice"
    assert plain["valid"] is True and odd["valid"] is False


def test_the_list_tells_each_decision_its_own_kind_and_validity(client: TestClient) -> None:
    ids = {
        "choice": client.post("/api/decisions", json={"model": CHOICE}).json()["id"],
        "timing": client.post("/api/decisions", json={"model": flight()}).json()["id"],
        "broken-timing": client.post(
            "/api/decisions", json={"model": raw(drop={"probability": 2, "size": 1})}
        ).json()["id"],
    }
    listed = {d["id"]: d for d in client.get("/api/decisions").json()}
    assert (listed[ids["choice"]]["kind"], listed[ids["choice"]]["valid"]) == ("choice", True)
    assert (listed[ids["timing"]]["kind"], listed[ids["timing"]]["valid"]) == ("timing", True)
    broken = listed[ids["broken-timing"]]
    assert (broken["kind"], broken["valid"]) == ("timing", False)
    assert all(
        d["problem_title"] is None and d["problem_version"] is None
        for d in listed.values()
        if d["kind"] == "timing"
    )


def test_a_timing_decision_is_never_counted_with_a_problem_file(client: TestClient) -> None:
    imported = client.post(
        "/api/problems", content=RENT_PROBLEM, headers={"Content-Type": "application/octet-stream"}
    )
    assert imported.status_code == 201
    stray = {**flight(), "problem": {"id": "x", "hash": RENT_HASH, "title": "租房", "version": 1}}
    for model in (stray, make().model_dump(mode="json") | {"problem": stray["problem"]}):
        client.post("/api/decisions", json={"model": model})
    assert [p["decisions"] for p in client.get("/api/problems").json()] == [0]
    detail = client.get(f"/api/problems/{RENT_HASH}").json()
    assert detail["decisions"] == [] and detail["carry_over"] is None
    listed = client.get("/api/decisions").json()
    assert len(listed) == 2 and all(d["kind"] == "timing" for d in listed)
    assert all(d["problem_title"] is None and d["problem_version"] is None for d in listed)
