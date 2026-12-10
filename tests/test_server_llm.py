"""Tests for ``/api/llm/*`` and ``filled`` on ``POST /api/problems/{hash}/decisions``."""

import json
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from quanheng.llm.chat import Message
from quanheng.llm.errors import Refused as LlmRefused
from quanheng.llm.settings import LlmConfig, SettingsProblem
from quanheng.server.app import Settings, create_app
from quanheng.server.schemas import ApiError

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "rent-a-or-b.json"
KIT = ROOT / "src" / "quanheng" / "problem" / "kit" / "examples"
RENT = (KIT / "valid" / "rent-one-room-tokyo.problem.json").read_bytes()
RENT_HASH = "d1da9bc91bf13b4758bcd7f63d2ba74f9c9e13927135bad2c4774b209b0349ad"
TOKEN = "test-token-llm"
BASE = "http://127.0.0.1:8765"
ORIGINS = frozenset({BASE})


def example() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return data


class FakeClient:
    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.calls: list[list[Message]] = []

    def complete(self, messages: Sequence[Message], *, deadline: float) -> str:
        self.calls.append(list(messages))
        result: str = self.handler(list(messages), deadline)
        return result


@pytest.fixture
def static(tmp_path: Path) -> Path:
    d = tmp_path / "static"
    d.mkdir()
    (d / "index.html").write_text("<!doctype html><div>ok</div>", encoding="utf-8")
    return d


@pytest.fixture
def make_client(tmp_path: Path, static: Path) -> Any:
    def _make(
        *,
        llm_env: LlmConfig | SettingsProblem | None = None,
        client_factory: Any = None,
    ) -> TestClient:
        settings = Settings(
            data_dir=tmp_path / "data",
            token=TOKEN,
            allowed_origins=ORIGINS,
            static_dir=static,
            llm_env=llm_env,
        )
        app = create_app(settings)
        if client_factory is not None:
            app.state.llm_client = client_factory
        tc = TestClient(app, base_url=BASE)
        tc.headers["X-Quanheng-Token"] = TOKEN
        return tc

    return _make


@contextmanager
def fake_provider(responder: Any) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    received: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            body = json.loads(raw.decode("utf-8"))
            received.append({"path": self.path, "headers": dict(self.headers), "body": body})
            status, payload = responder(received[-1])
            out = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}/v1", received
    finally:
        server.shutdown()
        server.server_close()


def _configure(client: TestClient, base_url: str = "https://api.example.com/v1") -> None:
    r = client.put(
        "/api/llm/settings",
        json={
            "base_url": base_url,
            "model": "test-model",
            "api_key": "sk-secret-1234",
            "remember": False,
        },
    )
    assert r.status_code == 200


# ---- unconfigured & settings ----


def test_unconfigured_refuses_all_four_features_with_409_and_never_calls_client(
    make_client: Any,
) -> None:
    called = 0

    def factory(_cfg: LlmConfig) -> FakeClient:
        nonlocal called
        called += 1
        return FakeClient(lambda _m, _d: "{}")

    client = make_client(client_factory=factory)
    assert client.post("/api/problems", content=RENT).status_code == 201

    assert client.get("/api/llm/settings").json()["configured"] is False
    for method, path, payload in [
        ("POST", "/api/llm/test", None),
        ("POST", "/api/llm/explain", {"model": example()}),
        ("POST", "/api/llm/whatif", {"model": example(), "question": "如果 A 的房租涨 20%"}),
        ("POST", "/api/llm/problem", {"text": "帮我选一个方案"}),
        ("POST", "/api/llm/fill", {"hash": RENT_HASH, "text": "甲和乙两个方案"}),
    ]:
        r = client.request(method, path, json=payload)
        assert r.status_code == 409, (path, r.text)
        assert r.json()["code"] == "llm_not_configured"
    assert called == 0


def test_settings_lifecycle_never_exposes_key_and_drops_key_when_url_changes(
    make_client: Any, tmp_path: Path
) -> None:
    client = make_client()
    r = client.put(
        "/api/llm/settings",
        json={
            "base_url": "https://api.example.com/v1/",
            "model": "gpt-test",
            "api_key": "sk-super-secret-key",
            "remember": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "configured": True,
        "source": "file",
        "base_url": "https://api.example.com/v1",
        "model": "gpt-test",
        "key_set": True,
        "remembered": True,
        "problem": None,
    }
    assert "sk-super" not in r.text
    assert (tmp_path / "data" / "llm.json").is_file()

    # Keep key when URL matches normalized.
    r = client.put(
        "/api/llm/settings",
        json={
            "base_url": "HTTPS://API.Example.com/v1",
            "model": "gpt-test-2",
            "api_key": None,
            "remember": False,
        },
    )
    assert r.status_code == 200
    assert r.json()["key_set"] is True
    assert not (tmp_path / "data" / "llm.json").exists()

    # Drop key when URL changes.
    r = client.put(
        "/api/llm/settings",
        json={
            "base_url": "https://other.example.com/v1",
            "model": "gpt-test-2",
            "api_key": None,
            "remember": False,
        },
    )
    assert r.status_code == 200
    assert r.json()["key_set"] is False

    # Bad URL gives 400 invalid with field loc.
    bad = client.put(
        "/api/llm/settings",
        json={
            "base_url": "http://remote.example.com/v1",
            "model": "m",
            "api_key": "",
            "remember": False,
        },
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid"
    assert bad.json()["issues"][0]["loc"] == "base_url"

    assert client.delete("/api/llm/settings").status_code == 204
    assert client.get("/api/llm/settings").json()["configured"] is False


def test_env_managed_settings_cannot_be_changed_or_deleted(make_client: Any) -> None:
    cfg = LlmConfig(base_url="https://env.example.com/v1", model="env-model", api_key="sk-env-9999")
    client = make_client(llm_env=cfg)
    view = client.get("/api/llm/settings").json()
    assert view["configured"] is True and view["source"] == "env" and view["key_set"] is True
    assert "sk-env" not in json.dumps(view)

    for method, path, payload in [
        (
            "PUT",
            "/api/llm/settings",
            {"base_url": "https://a.example/v1", "model": "m", "remember": False},
        ),
        ("DELETE", "/api/llm/settings", None),
    ]:
        r = client.request(method, path, json=payload)
        assert r.status_code == 409 and r.json()["code"] == "llm_env_managed"


def test_corrupt_llm_json_marks_unconfigured_and_pure_computation_still_works(
    make_client: Any, tmp_path: Path
) -> None:
    data = tmp_path / "data"
    data.mkdir(parents=True)
    (data / "llm.json").write_text("{broken json", encoding="utf-8")
    client = make_client()
    view = client.get("/api/llm/settings").json()
    assert view["configured"] is False and view["source"] == "file" and view["problem"]
    assert client.post("/api/solve", json={"model": example(), "samples": 500}).status_code == 200


# ---- routes behavior ----


def test_test_explain_and_whatif_routes(make_client: Any) -> None:
    seen: list[tuple[list[Message], float]] = []

    def handle(msgs: list[Message], deadline: float) -> str:
        seen.append((msgs, deadline))
        if len(msgs) == 1 and msgs[0].content == "只回复一个字：好":
            return "好"
        if "paragraphs" in msgs[0].content:
            return json.dumps({"paragraphs": ["{{verdict}}主要原因在于{{contribution.commute}}。"]})
        return json.dumps(
            {
                "ops": [
                    {
                        "target": "scores.a.rent",
                        "op": "scale",
                        "value": 1.2,
                        "level": None,
                        "quote": "A 的房租涨 20%",
                    }
                ]
            }
        )

    client = make_client(client_factory=lambda _c: FakeClient(handle))
    _configure(client)

    assert client.post("/api/llm/test").json() == {"ok": True}
    assert seen[-1][1] == 30.0

    ex = client.post("/api/llm/explain", json={"model": example(), "samples": 500, "seed": 0})
    assert ex.status_code == 200
    assert ex.json()["model"] == "test-model"
    assert any(seg["kind"] == "fact" for seg in ex.json()["paragraphs"][0])

    wi = client.post(
        "/api/llm/whatif", json={"model": example(), "question": "如果 A 的房租涨 20%"}
    )
    assert wi.status_code == 200
    assert wi.json()["ops"][0]["op"]["target"] == "scores.a.rent"
    assert "→" in wi.json()["ops"][0]["text"]

    # Too-long question rejected at validation (422)
    too_long = client.post("/api/llm/whatif", json={"model": example(), "question": "a" * 301})
    assert too_long.status_code == 422


def test_llm_error_handler_maps_refused_provider_message_without_secret(make_client: Any) -> None:
    def boom(_msgs: list[Message], _deadline: float) -> str:
        raise LlmRefused(429, "rate limit for ***")

    client = make_client(client_factory=lambda _c: FakeClient(boom))
    _configure(client)
    r = client.post("/api/llm/test")
    assert r.status_code == 502
    err = ApiError.model_validate(r.json())
    assert err.code == "llm_refused"
    assert err.issues[0].loc == "provider"
    assert err.issues[0].message == "rate limit for ***"


def test_method_not_allowed_works_on_llm_routes(make_client: Any) -> None:
    client = make_client()
    r = client.get("/api/llm/test")
    assert r.status_code == 405
    assert r.headers["allow"] == "POST"


def test_end_to_end_with_local_http_provider_draft_import_fill_create_refused_solve(
    make_client: Any,
) -> None:
    rent_problem = json.loads(RENT.decode("utf-8"))
    bad_problem = json.loads(RENT.decode("utf-8"))
    bad_problem["criteria"] = []

    calls = 0

    def responder(req: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal calls
        calls += 1
        prompt = req["body"]["messages"][-1]["content"]
        if prompt == "只回复一个字：好":
            return 200, {"choices": [{"message": {"content": "好"}}]}
        if (
            "问题文件" in req["body"]["messages"][0]["content"]
            and "previous" not in prompt
            and calls == 1
        ):
            return 200, {
                "choices": [{"message": {"content": json.dumps(bad_problem, ensure_ascii=False)}}]
            }
        if "上一稿" in prompt or calls == 2:
            return 200, {
                "choices": [{"message": {"content": json.dumps(rent_problem, ensure_ascii=False)}}]
            }
        return 200, {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "options": [{"name": "樱台"}, {"name": "站前"}],
                                "cells": [
                                    {
                                        "option": 0,
                                        "criterion": "rent",
                                        "value": {"kind": "exact", "value": 85000},
                                        "quote": "樱台月租 85000 日元",
                                    },
                                    {
                                        "option": 1,
                                        "criterion": "rent",
                                        "value": {"kind": "exact", "value": 92000},
                                        "quote": None,
                                    },
                                ],
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }

    with fake_provider(responder) as (url, received):
        client = make_client()
        put = client.put(
            "/api/llm/settings",
            json={"base_url": url, "model": "local-fake", "api_key": "", "remember": False},
        )
        assert put.status_code == 200

        # 1. Draft attempt 1 -> fails checker
        first = client.post("/api/llm/problem", json={"text": "在东京租房比较樱台和站前"})
        assert first.status_code == 200
        assert first.json()["cannot"] is False
        assert first.json()["check"]["ok"] is False

        # 2. Draft attempt 2 with previous -> server re-checks previous and passes
        second = client.post(
            "/api/llm/problem",
            json={"text": "在东京租房比较樱台和站前", "previous": first.json()["text"]},
        )
        assert second.status_code == 200
        assert second.json()["check"]["ok"] is True
        drafted_bytes = second.json()["text"].encode("utf-8")

        # 3. Import drafted problem
        imp = client.post("/api/problems", content=drafted_bytes)
        assert imp.status_code == 201
        phash = imp.json()["problem"]["hash"]

        # 4. Extract candidates & values from text
        story = "樱台月租 85000 日元，站前大概九万二。"
        filled = client.post("/api/llm/fill", json={"hash": phash, "text": story})
        assert filled.status_code == 200
        assert filled.json()["options"] == ["樱台", "站前"]
        cells = filled.json()["cells"]
        assert cells[0]["source"] == "quoted"
        assert cells[1]["source"] == "llm_inferred"

        # 5. Create decision with filled (F7)
        created = client.post(
            f"/api/problems/{phash}/decisions",
            json={
                "options": ["樱台", "站前（改名）"],
                "filled": {
                    "text": story,
                    "cells": [
                        {
                            "option": c["option"],
                            "found": c["found"],
                            "criterion": c["criterion"],
                            "value": c["value"],
                            "quote": c["quote"],
                        }
                        for c in cells
                    ],
                },
            },
        )
        assert created.status_code == 201
        model = created.json()["model"]
        assert model["description"] == story
        assert model["scores"]["o1"]["rent"]["source"] == {
            "type": "quoted",
            "quote": "樱台月租 85000 日元",
        }
        assert model["scores"]["o1"]["rent"]["confirmed"] is False
        assert model["scores"]["o2"]["rent"]["source"]["type"] == "llm_inferred"
        assert model["scores"]["o2"]["rent"]["confirmed"] is False

        # Fill remaining empty cells so only confirmation blocks solve
        for oid in ("o1", "o2"):
            model["scores"][oid]["commute"] = 25
            model["scores"][oid]["area"] = 28
            model["scores"][oid]["light"] = {
                "value": {"kind": "exact", "value": 10},
                "unit": "",
                "source": {"type": "user_input"},
                "confirmed": False,
                "level": "bright",
            }
            model["scores"][oid]["noise"] = {
                "value": {"kind": "exact", "value": 10},
                "unit": "",
                "source": {"type": "user_input"},
                "confirmed": False,
                "level": "silent",
            }
        solve = client.post("/api/solve", json={"model": model})
        assert solve.status_code == 409
        assert solve.json()["code"] == "unconfirmed"
        assert "scores.o1.rent" in solve.json()["targets"]
        assert "scores.o2.rent" in solve.json()["targets"]
        assert len(received) == 3


def test_llm_explain_enforces_compute_budget(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path / "data", token=TOKEN, allowed_origins=ORIGINS))
    client = TestClient(app, headers={"X-Quanheng-Token": TOKEN, "Origin": BASE}, base_url=BASE)
    big = example()
    big["options"] = [{"id": f"o{i}", "name": f"Opt {i}"} for i in range(10)]
    big["criteria"] = [
        {"id": f"c{j}", "name": f"Crit {j}", "bad": 0, "good": 10} for j in range(10)
    ]
    big["scores"] = {f"o{i}": {f"c{j}": 5 for j in range(10)} for i in range(10)}
    big["weights"] = {"values": {f"c{j}": 1 for j in range(10)}, "certainty": "medium"}
    big["constraints"] = []
    # 10 * 10 * 100_000 = 10_000_000 > MAX_CHOICE_CELL_DRAWS (5_000_000)
    r = client.post("/api/llm/explain", json={"model": big, "samples": 100_000})
    assert r.status_code == 400 and r.json()["code"] == "invalid"
