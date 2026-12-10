import asyncio
import io
import json
import os
import stat
import sys
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Scope

from quanheng import zh
from quanheng.choice.explain import ChoiceExplanation, explain_choice, render_text
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.problem import limits
from quanheng.problem import zh as problem_zh
from quanheng.problem.check import check_bytes, load_bytes
from quanheng.problem.check import render_text as render_report
from quanheng.problem.check import summary as summary_of
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate
from quanheng.problem.kit import kit_files
from quanheng.problem.reuse import carry_over
from quanheng.server import openapi
from quanheng.server.api import MAX_FINDINGS
from quanheng.server.app import Settings, create_app
from quanheng.server.body import MAX_BODY
from quanheng.server.store import MAX_BYTES

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "rent-a-or-b.json"
ROOMS = ROOT / "examples" / "rent-three-rooms.json"
KIT = ROOT / "src" / "quanheng" / "problem" / "kit" / "examples"
RENT = (KIT / "valid" / "rent-one-room-tokyo.problem.json").read_bytes()
PHONE = (KIT / "valid" / "buy-a-used-phone.problem.json").read_bytes()
BROKEN = (KIT / "invalid" / "P601-unknown-source.problem.json").read_bytes()
NOTHING_EXCLUDED = (KIT / "warnings" / "P903-nothing-excluded.problem.json").read_bytes()
NO_SOURCES = (KIT / "warnings" / "P905-no-sources.problem.json").read_bytes()
RENT_HASH = "d1da9bc91bf13b4758bcd7f63d2ba74f9c9e13927135bad2c4774b209b0349ad"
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
    assert body["explanation"]["changes"] == ["A 的“房租”：78,000 → 93,600"]
    assert body["explanation"]["flipped"] == "结论翻转了。"


def test_whatif_rejects_bad_targets_and_empty_patches(client: TestClient) -> None:
    ops = [{"target": "scores.zzz.rent", "op": "set", "value": 1}]
    r = client.post("/api/whatif", json={"model": example(), "ops": ops})
    assert r.status_code == 400
    assert r.json()["code"] == "patch"
    r = client.post("/api/whatif", json={"model": example(), "ops": []})
    assert r.status_code == 422


def test_absurdly_large_numbers_are_refused_where_they_are_never_with_a_500(
    client: TestClient,
) -> None:
    data = example()
    data["scores"]["a"]["size"] = 1e308
    ops = [{"target": "scores.a.rent", "op": "scale", "value": 1.1}]
    for path, body in (
        ("/api/solve", {"model": data}),
        ("/api/whatif", {"model": data, "ops": ops}),
    ):
        r = client.post(path, json=body)
        assert r.status_code == 422 and r.json()["code"] == "invalid", path
        assert {(i["loc"], i["message"]) for i in r.json()["issues"]} == {
            ("model.scores.a.size.value.exact.value", zh.NUMBER_TOO_LARGE)
        }
    # A what-if whose change makes one.
    for change in (
        {"target": "scores.a.size", "op": "scale", "value": 1e308},
        {"target": "constraints.0.threshold", "op": "shift", "value": 1e300},
    ):
        r = client.post("/api/whatif", json={"model": example(), "ops": [change]})
        assert r.status_code == 400 and r.json()["code"] == "patch"
        assert r.json()["message"] == zh.PATCH_INVALID
        assert [i["message"] for i in r.json()["issues"]] == [zh.NUMBER_TOO_LARGE]
        assert "pydantic" not in r.text and "validation error" not in r.text


def test_a_value_too_far_from_its_reference_values_is_refused_with_the_cells(
    client: TestClient,
) -> None:
    data = example()
    data["criteria"][2]["good"] = 5e-324  # "light": within the limit, and next to nothing
    for path, body in (
        ("/api/solve", {"model": data}),
        (
            "/api/whatif",
            {"model": data, "ops": [{"target": "scores.a.rent", "op": "set", "value": 1}]},
        ),
    ):
        r = client.post(path, json=body)
        assert r.status_code == 400, path
        assert r.json()["code"] == "invalid" and r.json()["message"] == zh.API_SCALE
        assert [i["loc"] for i in r.json()["issues"]] == ["scores.a.light", "scores.b.light"]
        assert all("离两个参照值太远" in i["message"] for i in r.json()["issues"])


def test_a_what_if_that_changes_nothing_is_refused(client: TestClient) -> None:
    for model, change, now in (
        (example(), {"target": "scores.a.rent", "op": "set", "value": 78000}, "78,000"),
        (
            rooms(),
            {"target": "scores.o1.noise", "op": "set", "level": "calm"},
            "calm（关窗后安静）",
        ),
    ):
        r = client.post("/api/whatif", json={"model": model, "ops": [change]})
        assert r.status_code == 400 and r.json()["code"] == "patch"
        assert r.json()["message"] == zh.PATCH_NO_CHANGE.format(target=change["target"], now=now)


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


def test_rescaling_by_an_absurd_factor_is_refused_never_with_a_500(client: TestClient) -> None:
    body = {
        "values": {"rent": 0.5, "commute": 0.5},
        "criterion": "rent",
        "old": {"bad": 0, "good": 5e-324},  # within the limit, and next to nothing
        "new": {"bad": 0, "good": 1e15},
    }
    r = client.post("/api/weights/rescale", json=body)
    assert r.status_code == 400
    assert r.json()["code"] == "invalid" and r.json()["message"] == zh.API_RESCALE_TOO_FAR
    body["new"] = {"bad": 0, "good": 1e300}
    r = client.post("/api/weights/rescale", json=body)
    assert r.status_code == 422 and r.json()["code"] == "invalid"
    assert [i["message"] for i in r.json()["issues"]] == [zh.NUMBER_TOO_LARGE]

    underflow = {
        "values": {"rent": 0.5, "commute": 0.5},
        "criterion": "rent",
        "old": {"bad": 0, "good": 1e15},
        "new": {"bad": 0, "good": 1e-315},
    }
    r_uf = client.post("/api/weights/rescale", json=underflow)
    assert r_uf.status_code == 400 and r_uf.json()["message"] == zh.API_RESCALE_TOO_FAR

    zero_sum = {
        "values": {"rent": 1e-300, "commute": 0.0},
        "criterion": "rent",
        "old": {"bad": 0, "good": 1e15},
        "new": {"bad": 0, "good": 1e-15},
    }
    r_zs = client.post("/api/weights/rescale", json=zero_sum)
    assert r_zs.status_code == 400 and r_zs.json()["message"] == zh.API_RESCALE_TOO_FAR


def test_validate_accepts_drafts_and_lists_problems(client: TestClient) -> None:
    r = client.post("/api/decisions/validate", json={"model": example()})
    assert r.json() == {"valid": True, "issues": [], "missing": []}
    r = client.post("/api/decisions/validate", json={"model": {"title": "x", "options": []}})
    body = r.json()
    assert body["valid"] is False
    assert {i["loc"] for i in body["issues"]} >= {"criteria", "scores", "weights"}
    assert all(i["code"] for i in body["issues"])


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


def test_nan_and_infinity_are_refused_and_never_reach_the_disk(
    client: TestClient, tmp_path: Path
) -> None:
    folder = tmp_path / "data" / "decisions"
    json_header = {"Content-Type": "application/json"}
    for constant in ("NaN", "Infinity", "-Infinity"):
        body = ('{"model": {"title": "x", "n": ' + constant + "}}").encode()
        r = client.post("/api/decisions", content=body, headers=json_header)
        assert r.status_code == 400 and r.json()["code"] == "invalid"
        assert not folder.exists() or list(folder.glob("*.json")) == []
    did = client.post("/api/decisions", json={"model": example()}).json()["id"]
    r = client.put(
        f"/api/decisions/{did}",
        content=b'{"model": {"title": "x", "n": NaN}}',
        headers=json_header,
    )
    assert r.status_code == 400
    assert client.get(f"/api/decisions/{did}").json()["model"] == example()


def test_a_file_placed_by_hand_with_nan_is_skipped_not_a_server_error(
    client: TestClient, tmp_path: Path
) -> None:
    folder = tmp_path / "data" / "decisions"
    did = client.post("/api/decisions", json={"model": example()}).json()["id"]
    poisoned = "0123456789ab"
    (folder / f"{poisoned}.json").write_text('{"title": "x", "n": NaN}', encoding="utf-8")
    assert client.get(f"/api/decisions/{poisoned}").status_code == 404
    assert [d["id"] for d in client.get("/api/decisions").json()] == [did]


def test_the_loser_of_two_deletes_is_told_not_found(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 两个请求同时删同一个东西：后到的得到 404，不是没有说明的 500。
    did = client.post("/api/decisions", json={"model": example()}).json()["id"]
    import_problem(client)
    real = os.replace

    def lose(src: str | Path, dst: str | Path) -> None:
        Path(src).unlink()  # the other request moved it between this one's look and its move
        real(src, dst)

    monkeypatch.setattr(os, "replace", lose)
    for path, message in [
        (f"/api/decisions/{did}", zh.API_NOT_FOUND),
        (f"/api/problems/{RENT_HASH}", zh.API_PROBLEM_NOT_FOUND),
    ]:
        r = client.delete(path)
        assert r.status_code == 404
        assert r.json()["code"] == "not_found" and r.json()["message"] == message
    trash = tmp_path / "data" / "trash"
    assert [p.name for p in trash.rglob("*") if p.is_file()] == []


def test_a_decision_trashed_twice_in_the_same_second_is_kept_twice(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(time, "strftime", lambda _format: "20261201-093000")
    did = client.post("/api/decisions", json={"model": {"title": "第一次"}}).json()["id"]
    path = tmp_path / "data" / "decisions" / f"{did}.json"
    assert client.delete(f"/api/decisions/{did}").status_code == 204
    # Somebody puts a file back under the same name and deletes it again at once.
    path.write_text('{"title": "第二次"}', encoding="utf-8")
    assert client.delete(f"/api/decisions/{did}").status_code == 204
    trash = tmp_path / "data" / "trash"
    titles = {p.name: json.loads(p.read_text(encoding="utf-8"))["title"] for p in trash.iterdir()}
    assert titles == {
        f"{did}-20261201-093000.json": "第一次",
        f"{did}-20261201-093000-2.json": "第二次",
    }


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


REPLACEMENT = "\U0000fffd"
# "café" in Latin-1: what an editor that does not write UTF-8 leaves in a file.
NOT_UTF8 = b"caf\xe9"


def place_garbled(folder: Path) -> tuple[str, str]:
    """Two decisions placed by hand, filled in whole, each with a mis-encoded title.

    The first holds a lone surrogate, written as an escape; the second bytes that are not
    UTF-8. The service never writes either.
    """
    folder.mkdir(parents=True, exist_ok=True)
    surrogate = rooms()
    surrogate["title"] = "第一次\udfff找房"
    (folder / "aaaaaaaaaaaa.json").write_text(json.dumps(surrogate), encoding="ascii")
    raw = rooms()
    raw["title"] = "@@"
    text = json.dumps(raw, ensure_ascii=False).encode("utf-8")
    (folder / "bbbbbbbbbbbb.json").write_bytes(text.replace(b"@@", b"\xe5\x9d\x8f" + NOT_UTF8))
    return "aaaaaaaaaaaa", "bbbbbbbbbbbb"


def test_a_mis_encoded_decision_is_listed_as_unfinished_and_answered_with_an_error(
    client: TestClient, tmp_path: Path
) -> None:
    folder = tmp_path / "data" / "decisions"
    good = client.post("/api/decisions", json={"model": example()}).json()["id"]
    surrogate, not_utf8 = place_garbled(folder)

    r = client.get("/api/decisions")
    assert r.status_code == 200
    listed = {d["id"]: d for d in r.json()}
    assert set(listed) == {good, surrogate, not_utf8}
    assert listed[good]["valid"] is True
    assert listed[surrogate]["title"] == f"第一次{REPLACEMENT}找房"
    assert listed[not_utf8]["title"] == f"坏caf{REPLACEMENT}"
    assert not listed[surrogate]["valid"] and not listed[not_utf8]["valid"]

    for did in (surrogate, not_utf8):
        r = client.get(f"/api/decisions/{did}")
        assert r.status_code == 409
        assert r.json() == {
            "code": "unreadable",
            "message": zh.API_DECISION_UNREADABLE,
            "issues": [],
            "targets": [],
            "findings": [],
        }
    # It can be saved over, which mends it, or moved to the trash.
    assert client.put(f"/api/decisions/{surrogate}", json={"model": example()}).status_code == 200
    assert client.get(f"/api/decisions/{surrogate}").json()["model"] == example()
    assert client.delete(f"/api/decisions/{not_utf8}").status_code == 204
    assert {d["id"] for d in client.get("/api/decisions").json()} == {good, surrogate}


def test_a_mis_encoded_decision_is_never_offered_to_carry_over_from(
    client: TestClient, tmp_path: Path
) -> None:
    import_problem(client)
    good = client.post("/api/decisions", json={"model": rooms()}).json()
    saved_long_ago(tmp_path, good["id"])
    good = client.get(f"/api/decisions/{good['id']}").json()
    surrogate, not_utf8 = place_garbled(tmp_path / "data" / "decisions")

    r = client.get(f"/api/problems/{RENT_HASH}")
    assert r.status_code == 200
    assert r.json()["carry_over"]["id"] == good["id"]
    assert {d["id"] for d in r.json()["decisions"]} == {good["id"], surrogate, not_utf8}
    for did in (surrogate, not_utf8):
        body = {
            "options": ["甲", "乙"],
            "carry_over": {"id": did, "updated_at": good["updated_at"]},
        }
        r = client.post(f"/api/problems/{RENT_HASH}/decisions", json=body)
        assert r.status_code == 409 and r.json()["code"] == "carry_over_changed"


def test_the_list_of_decisions_says_which_problem_each_was_made_from(
    client: TestClient, tmp_path: Path
) -> None:
    import_problem(client)
    url = f"/api/problems/{RENT_HASH}/decisions"
    made = client.post(url, json={"options": ["甲", "乙"]}).json()["id"]
    plain = client.post("/api/decisions", json={"model": example()}).json()["id"]
    folder = tmp_path / "data" / "decisions"
    title = "在东京租一居室，这几套房子选哪套？"
    odd: dict[str, Any] = {
        "cccccccccccc": {"problem": "rent-one-room-tokyo"},
        "dddddddddddd": {"problem": {"title": 5, "version": "1"}},
        "eeeeeeeeeeee": {"problem": {"title": title, "version": True}},
        "ffffffffffff": {"problem": {"title": [title], "version": 0}},
        "gggggggggggg": {"problem": {"title": title}},
        "hhhhhhhhhhhh": {"problem": {"version": 3, "title": None}},
        "iiiiiiiiiiii": {"problem": None, "title": "没有问题文件"},
        "jjjjjjjjjjjj": {"problem": {"title": "第一\udfff版", "version": 2}},
    }
    for did, model in odd.items():
        (folder / f"{did}.json").write_text(json.dumps(model), encoding="ascii")

    r = client.get("/api/decisions")
    assert r.status_code == 200
    said = {d["id"]: (d["problem_title"], d["problem_version"]) for d in r.json()}
    assert said == {
        made: (title, 1),
        plain: (None, None),
        "cccccccccccc": (None, None),
        "dddddddddddd": (None, None),
        "eeeeeeeeeeee": (title, None),
        "ffffffffffff": (None, None),
        "gggggggggggg": (title, None),
        "hhhhhhhhhhhh": (None, 3),
        "iiiiiiiiiiii": (None, None),
        "jjjjjjjjjjjj": (f"第一{REPLACEMENT}版", 2),
    }
    # The problem's page lists its decisions the same way.
    (listed,) = client.get(f"/api/problems/{RENT_HASH}").json()["decisions"]
    assert (listed["id"], listed["problem_title"], listed["problem_version"]) == (made, title, 1)


STORAGE_ERROR = {
    "code": "storage",
    "message": zh.API_STORAGE,
    "issues": [],
    "targets": [],
    "findings": [],
}


def _a_folder_under_the_name_of_the_file(data: Path) -> None:
    (data / "problems" / f"{RENT_HASH}.problem.json").mkdir(parents=True)


def _a_file_where_the_folder_should_be(data: Path) -> None:
    data.mkdir(parents=True, exist_ok=True)
    (data / "problems").write_text("x", encoding="utf-8")


def _a_folder_that_may_not_be_written(data: Path) -> None:
    if sys.platform == "win32" or os.geteuid() == 0:
        pytest.skip("this system does not keep its user from writing into a read-only folder")
    (data / "problems").mkdir(parents=True)
    (data / "problems").chmod(0o500)


@pytest.mark.parametrize(
    "spoil",
    [
        _a_folder_under_the_name_of_the_file,
        _a_file_where_the_folder_should_be,
        _a_folder_that_may_not_be_written,
    ],
)
def test_a_data_directory_that_cannot_be_written_is_reported_as_that(
    client: TestClient,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    spoil: Callable[[Path], None],
) -> None:
    data = tmp_path / "data"
    spoil(data)
    try:
        r = client.post("/api/problems", content=RENT)
    finally:
        if (data / "problems").is_dir():
            (data / "problems").chmod(0o700)
    assert r.status_code == 500
    assert r.headers["content-type"] == "application/json"
    assert r.json() == STORAGE_ERROR
    # The answer says nothing about where the files are; the terminal of the service does.
    assert "problems" not in r.text and tmp_path.name not in r.text and "Traceback" not in r.text
    assert "problems" in capsys.readouterr().err
    if (data / "problems").is_dir():
        assert [p.name for p in (data / "problems").iterdir() if p.is_file()] == []


def test_the_decision_routes_report_the_data_directory_the_same_way(
    client: TestClient, tmp_path: Path
) -> None:
    did = client.post("/api/decisions", json={"model": example()}).json()["id"]
    (tmp_path / "data" / "trash").write_text("x", encoding="utf-8")
    r = client.delete(f"/api/decisions/{did}")
    assert r.status_code == 500 and r.json() == STORAGE_ERROR
    assert client.get(f"/api/decisions/{did}").status_code == 200  # still where it was

    # Where the folder of decisions should be there is a file.
    other = TestClient(
        create_app(Settings(data_dir=tmp_path / "other", token=TOKEN, allowed_origins=ORIGINS)),
        base_url=BASE,
        headers={"X-Quanheng-Token": TOKEN},
    )
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "decisions").write_text("x", encoding="utf-8")
    r = other.post("/api/decisions", json={"model": example()})
    assert r.status_code == 500 and r.json() == STORAGE_ERROR


def test_a_decision_with_text_no_file_can_hold_is_refused(
    client: TestClient, tmp_path: Path
) -> None:
    # 孤立的代理字符写不进 UTF-8 的文件：拒绝并说明，不是没有说明的 500。
    did = client.post("/api/decisions", json={"model": {"title": "原来的"}}).json()["id"]
    body = b'{"model": {"title": "\\ud800"}}'
    json_body = {"Content-Type": "application/json"}
    for r in (
        client.post("/api/decisions", content=body, headers=json_body),
        client.put(f"/api/decisions/{did}", content=body, headers=json_body),
    ):
        assert r.status_code == 400
        assert r.json()["code"] == "invalid" and r.json()["message"] == zh.API_UNENCODABLE
    assert [d["title"] for d in client.get("/api/decisions").json()] == ["原来的"]
    assert [p.name for p in (tmp_path / "data" / "decisions").iterdir()] == [f"{did}.json"]


def test_page_is_read_fresh_after_a_rebuild(client: TestClient, static: Path) -> None:
    del client.headers["X-Quanheng-Token"]
    (static / "index.html").write_text(
        '<script src="/assets/new.js"></script>__QUANHENG_TOKEN__', encoding="utf-8"
    )
    r = client.get("/")
    assert "/assets/new.js" in r.text and TOKEN in r.text


# ---- 问题库 ----


def rooms() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(ROOMS.read_text(encoding="utf-8"))
    return data


def import_problem(client: TestClient, data: bytes = RENT) -> dict[str, Any]:
    r = client.post("/api/problems", content=data)
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def test_check_reports_without_saving(client: TestClient, tmp_path: Path) -> None:
    r = client.post("/api/problems/check", content=RENT)
    assert r.status_code == 200
    assert r.json() == {
        "ok": True,
        "title": "在东京租一居室，这几套房子选哪套？",
        "findings": [],
        "total": 0,
        "text": problem_zh.SUMMARY_CLEAN,
        "summary": problem_zh.SUMMARY_CLEAN,
    }
    assert client.get("/api/problems").json() == []
    assert not (tmp_path / "data" / "problems").exists()


def test_check_lists_each_finding_and_the_text_the_command_prints(client: TestClient) -> None:
    r = client.post("/api/problems/check", content=BROKEN)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False and body["title"] is None and body["total"] == 1
    (found,) = body["findings"]
    assert found["rule"] == "P601" and found["level"] == "error"
    assert found["loc"].endswith("quotes.0.source")
    assert found["message"] and found["fix"]
    assert body["text"] == render_report(check_bytes(BROKEN))  # what `problem check` prints
    # Its last sentence, given on its own: what the checker says of the file as a whole.
    assert body["summary"] == summary_of(check_bytes(BROKEN))
    assert (
        body["summary"]
        == problem_zh.SUMMARY_ERRORS_ONLY.format(errors=1) + (problem_zh.SUMMARY_FAILED["content"])
    )
    assert body["text"].endswith("\n\n" + body["summary"])


def test_check_shows_reminders_of_a_file_that_complies(client: TestClient) -> None:
    body = client.post("/api/problems/check", content=NOTHING_EXCLUDED).json()
    assert body["ok"] is True
    assert [(f["rule"], f["level"]) for f in body["findings"]] == [("P903", "warning")]


@pytest.mark.parametrize(
    ("data", "rule"),
    [(b"", "P009"), (b"\xff\xfe{}", "P001"), (b"```json\n{}\n```", "P003"), (b"[]", "P004")],
)
def test_check_never_fails_on_what_is_not_a_problem_file(
    client: TestClient, data: bytes, rule: str
) -> None:
    r = client.post("/api/problems/check", content=data)
    assert r.status_code == 200
    assert [f["rule"] for f in r.json()["findings"]] == [rule]
    assert r.json()["summary"] == summary_of(check_bytes(data))
    r = client.post("/api/problems", content=data)
    assert r.status_code == 400
    assert [f["rule"] for f in r.json()["findings"]] == [rule]


@pytest.mark.parametrize("path", ["/api/problems/check", "/api/problems"])
def test_text_over_the_size_limit_is_refused(client: TestClient, path: str) -> None:
    # With no Content-Length to go by. The test client still hands the application the whole
    # body as one piece; the test after this one sends pieces.
    def pieces() -> Iterator[bytes]:
        for _ in range(limits.MAX_BYTES // 65_536 + 1):
            yield b" " * 65_536

    for content in (b" " * (limits.MAX_BYTES + 1), pieces()):
        r = client.post(path, content=content)
        assert r.status_code == 413
        assert r.json()["code"] == "too_large"
        assert "262,144" in r.json()["message"] and "P002" in r.json()["message"]
    # Exactly at the limit it is read, and judged by the checker like any other text.
    r = client.post(path, content=b" " * limits.MAX_BYTES)
    assert r.status_code != 413
    assert client.get("/api/problems").json() == []


def post_in_pieces(client: TestClient, path: str, pieces: list[bytes]) -> tuple[int, Any]:
    """Hand the application a body piece by piece, as a server does with a chunked upload."""
    status, body, _ = send_in_pieces(client, "POST", path, pieces)
    return status, body


def send_in_pieces(
    client: TestClient, method: str, path: str, pieces: list[bytes]
) -> tuple[int, Any, int]:
    """The status and body of the answer, and how many pieces the application never read."""
    waiting: list[Message] = [
        {"type": "http.request", "body": piece, "more_body": i + 1 < len(pieces)}
        for i, piece in enumerate(pieces)
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return waiting.pop(0) if waiting else {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"127.0.0.1:8765"),
            (b"x-quanheng-token", TOKEN.encode()),
            (b"transfer-encoding", b"chunked"),
        ],
        "client": ("127.0.0.1", 50_000),
        "server": ("127.0.0.1", 8765),
    }

    async def call() -> None:
        await client.app(scope, receive, send)

    asyncio.run(call())
    (start,) = [message for message in sent if message["type"] == "http.response.start"]
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], json.loads(body), len(waiting)


@pytest.mark.parametrize("path", ["/api/problems/check", "/api/problems"])
def test_a_text_that_arrives_in_pieces_is_measured_as_a_whole(
    client: TestClient, path: str
) -> None:
    # 分块上传：每一块都远小于上限，合起来超过 1 个字节。要按累计的长度拒绝。
    piece = b" " * 65_536
    at_the_limit = [piece] * (limits.MAX_BYTES // len(piece))
    over = [*at_the_limit, b" "]
    assert len(over) == 5 and max(map(len, over)) < limits.MAX_BYTES
    assert sum(map(len, over)) == limits.MAX_BYTES + 1
    status, body = post_in_pieces(client, path, over)
    assert status == 413
    assert body["code"] == "too_large" and "262,144" in body["message"]
    # Exactly at the limit it is read, and judged by the checker like any other text.
    status, body = post_in_pieces(client, path, at_the_limit)
    assert status == (200 if path.endswith("/check") else 400)
    assert [found["rule"] for found in body["findings"]] == ["P009"]
    assert client.get("/api/problems").json() == []


JSON_ROUTES = [
    ("POST", "/api/solve"),
    ("POST", "/api/whatif"),
    ("POST", "/api/weights/pairwise"),
    ("POST", "/api/weights/rescale"),
    ("POST", "/api/timing/solve"),
    ("POST", "/api/timing/whatif"),
    ("POST", "/api/allocation/solve"),
    ("POST", "/api/allocation/whatif"),
    ("POST", "/api/decisions/validate"),
    ("POST", "/api/decisions"),
    ("PUT", "/api/decisions/{decision_id}"),
    ("POST", "/api/problems/{problem_hash}/decisions"),
]


def too_large_error() -> dict[str, Any]:
    return {
        "code": "too_large",
        "message": zh.API_BODY_TOO_LARGE.format(limit=f"{MAX_BODY:,}"),
        "issues": [],
        "targets": [],
        "findings": [],
    }


@pytest.mark.parametrize(("method", "template"), JSON_ROUTES)
def test_a_json_body_over_the_limit_is_refused_before_it_is_read_whole(
    client: TestClient, tmp_path: Path, method: str, template: str
) -> None:
    import_problem(client)
    did = client.post("/api/decisions", json={"model": {"title": "原来的"}}).json()["id"]
    path = template.format(decision_id=did, problem_hash=RENT_HASH)
    before = files_under(tmp_path / "data")
    # A JSON text that is fine as far as the limit, and is cut off there: read whole, it
    # would be refused for not being JSON. It is refused for its length, and what follows
    # the limit is never read.
    piece = b" " * 65_536
    over = [b"{", *[piece] * (MAX_BODY // len(piece) + 4)]
    assert sum(map(len, over)) > MAX_BODY + 3 * len(piece)
    status, body, unread = send_in_pieces(client, method, path, over)
    assert (status, body) == (413, too_large_error())
    assert unread >= 3
    # Said in advance, the length is refused without reading anything.
    r = client.request(method, path, content=b"{" + b" " * MAX_BODY)
    assert (r.status_code, r.json()) == (413, too_large_error())
    assert files_under(tmp_path / "data") == before  # no draft, nothing saved

    # Exactly at the limit it is read, and judged like any other body.
    at_the_limit = [b"{", *[piece] * (MAX_BODY // len(piece)), b" " * (MAX_BODY % len(piece) - 1)]
    assert sum(map(len, at_the_limit)) == MAX_BODY
    status, body, unread = send_in_pieces(client, method, path, at_the_limit)
    assert status == 422 and body["code"] == "invalid" and unread == 0


def test_the_limit_on_json_bodies_leaves_room_for_the_largest_decision(
    client: TestClient,
) -> None:
    # A decision as large as a file may hold, every character escaped as a client may send
    # it: the body still fits.
    model = {"title": "大" * ((MAX_BYTES - 200) // 3)}
    assert MAX_BYTES - 1000 < len(json.dumps(model, ensure_ascii=False).encode()) <= MAX_BYTES
    body = json.dumps({"model": model}).encode()  # \u5927 for each character
    assert len(body) <= MAX_BODY
    r = client.post("/api/decisions", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 201


def test_a_long_report_is_cut_and_says_so(client: TestClient) -> None:
    problem = json.loads(RENT)
    problem["sources"] = [None] * 300
    data = json.dumps(problem).encode()
    body = client.post("/api/problems/check", content=data).json()
    assert body["total"] == 300
    assert len(body["findings"]) == MAX_FINDINGS == 200
    assert problem_zh.MORE_FINDINGS.format(count=100) in body["text"]
    assert body["text"].endswith(problem_zh.SUMMARY_FAILED["structure"])
    # The sentence counts the whole report, not the part of it that is shown.
    assert (
        body["summary"]
        == problem_zh.SUMMARY_ERRORS_ONLY.format(errors=300)
        + (problem_zh.SUMMARY_FAILED["structure"])
    )
    # A refused import cuts its report at the same place, and says so too.
    r = client.post("/api/problems", content=data)
    assert r.status_code == 400 and len(r.json()["findings"]) == MAX_FINDINGS
    assert r.json()["message"] == zh.API_PROBLEM_INVALID_CUT.format(total=300, shown=200)
    assert zh.API_PROBLEM_INVALID in r.json()["message"]
    assert "300" in r.json()["message"] and "200" in r.json()["message"]
    # A report that fits is whole, and the sentence stays the plain one.
    problem["sources"] = [None] * MAX_FINDINGS
    r = client.post("/api/problems", content=json.dumps(problem).encode())
    assert r.status_code == 400 and len(r.json()["findings"]) == MAX_FINDINGS
    assert r.json()["message"] == zh.API_PROBLEM_INVALID


def test_import_keeps_the_file_and_answers_with_its_summary(
    client: TestClient, tmp_path: Path
) -> None:
    r = client.post("/api/problems", content=RENT)
    assert r.status_code == 201
    body = r.json()
    summary = body["problem"]
    imported_at = summary.pop("imported_at")
    assert imported_at.endswith("+00:00")
    assert summary == {
        "hash": RENT_HASH,
        "id": "rent-one-room-tokyo",
        "version": 1,
        "title": "在东京租一居室，这几套房子选哪套？",
        "author": "示例作者",
        "created": "2026-11-30",
        "earliest_accessed": "2026-11-28",
        "warnings": 0,
        "decisions": 0,
        "same_version_other": False,
    }
    assert body["warnings"] == [] and body["already"] is False
    stored = tmp_path / "data" / "problems" / f"{RENT_HASH}.problem.json"
    assert stored.read_bytes() == RENT

    # The same content laid out differently is the same problem: nothing new is kept.
    again = client.post("/api/problems", content=json.dumps(json.loads(RENT)).encode())
    assert again.status_code == 200
    assert again.json()["already"] is True and again.json()["problem"]["hash"] == RENT_HASH
    assert stored.read_bytes() == RENT
    assert [p["hash"] for p in client.get("/api/problems").json()] == [RENT_HASH]


def test_import_refuses_a_file_with_errors_and_lists_them(
    client: TestClient, tmp_path: Path
) -> None:
    r = client.post("/api/problems", content=BROKEN)
    assert r.status_code == 400
    body = r.json()
    assert body["code"] == "problem_invalid" and body["message"] == zh.API_PROBLEM_INVALID
    assert [f["rule"] for f in body["findings"]] == ["P601"]
    assert client.get("/api/problems").json() == []
    assert not (tmp_path / "data" / "problems").exists()


def test_import_with_reminders_succeeds_and_shows_them(client: TestClient) -> None:
    body = import_problem(client, NOTHING_EXCLUDED)
    assert [f["rule"] for f in body["warnings"]] == ["P903"]
    assert body["problem"]["warnings"] == 1
    (listed,) = client.get("/api/problems").json()
    assert listed["warnings"] == 1
    detail = client.get(f"/api/problems/{listed['hash']}").json()
    assert [f["rule"] for f in detail["warnings"]] == ["P903"]


def test_list_marks_same_version_with_other_content_and_counts_decisions(
    client: TestClient,
) -> None:
    original = import_problem(client)["problem"]
    changed = json.loads(RENT)
    changed["summary"] = "改过一轮，忘了加版本号。"
    twin = import_problem(client, json.dumps(changed, ensure_ascii=False).encode())["problem"]
    assert twin["same_version_other"] is True  # said at once, when the second one arrives
    import_problem(client, PHONE)
    no_sources = import_problem(client, NO_SOURCES)["problem"]
    assert no_sources["earliest_accessed"] is None

    made = client.post(f"/api/problems/{twin['hash']}/decisions", json={"options": ["甲", "乙"]})
    assert made.status_code == 201
    by_hash = {p["hash"]: p for p in client.get("/api/problems").json()}
    assert len(by_hash) == 4
    assert {h for h, p in by_hash.items() if p["same_version_other"]} == {
        original["hash"],
        twin["hash"],
    }
    assert by_hash[twin["hash"]]["decisions"] == 1
    assert by_hash[original["hash"]]["decisions"] == 0


def test_the_kits_examples_imported_side_by_side_are_each_a_problem_of_its_own(
    client: TestClient,
) -> None:
    for path in sorted([*(KIT / "valid").glob("*.json"), *(KIT / "warnings").glob("P*.json")]):
        import_problem(client, path.read_bytes())
    listed = client.get("/api/problems").json()
    assert len(listed) == 8 and not any(p["same_version_other"] for p in listed)


def test_problem_page_has_the_whole_file_and_the_decisions_made_from_it(
    client: TestClient,
) -> None:
    import_problem(client)
    did = client.post("/api/decisions", json={"model": rooms()}).json()["id"]
    client.post("/api/decisions", json={"model": example()})  # not made from a problem
    r = client.get(f"/api/problems/{RENT_HASH}")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["hash"] == RENT_HASH and body["summary"]["decisions"] == 1
    problem, _ = load_bytes(RENT)
    assert problem is not None
    assert body["problem"] == problem.model_dump(mode="json")
    assert body["problem"]["criteria"][0]["definition"].startswith("每月固定付给房东的钱")
    assert body["warnings"] == []
    assert [(d["id"], d["title"], d["valid"]) for d in body["decisions"]] == [
        (did, "在东京租一居室，这几套房子选哪套？", True)
    ]


def test_deleting_a_problem_leaves_its_decisions_working(
    client: TestClient, tmp_path: Path
) -> None:
    # 重点检查的情况第 7 条：问题文件被删了，用它建的决策照常打开、照常计算。
    import_problem(client)
    did = client.post("/api/decisions", json={"model": rooms()}).json()["id"]
    assert client.delete(f"/api/problems/{RENT_HASH}").status_code == 204
    assert client.get(f"/api/problems/{RENT_HASH}").status_code == 404
    assert client.delete(f"/api/problems/{RENT_HASH}").status_code == 404
    assert client.get("/api/problems").json() == []
    trashed = list((tmp_path / "data" / "trash" / "problems").glob(f"{RENT_HASH}-*.problem.json"))
    assert len(trashed) == 1 and trashed[0].read_bytes() == RENT

    decision = client.get(f"/api/decisions/{did}").json()
    assert decision["valid"] is True and decision["model"] == rooms()
    r = client.post("/api/solve", json={"model": decision["model"]})
    assert r.status_code == 200
    explanation = r.json()["explanation"]
    assert explanation["origins"]["items"][0]["reason"] == "接近常见范围的上端。"
    assert explanation["meta"].endswith("问题文件 rent-one-room-tokyo 第 1 版")


def test_what_the_library_does_not_show_cannot_be_deleted(
    client: TestClient, tmp_path: Path
) -> None:
    # Under a hash name, but no problem of the library: not shown, so not there to delete.
    folder = tmp_path / "data" / "problems"
    folder.mkdir(parents=True)
    broken, renamed = "b" * 64, "c" * 64
    (folder / f"{broken}.problem.json").write_text("{not json", encoding="utf-8")
    (folder / f"{renamed}.problem.json").write_bytes(PHONE)  # not the content its name says
    before = files_under(tmp_path / "data")
    for name in (broken, renamed):
        assert client.get(f"/api/problems/{name}").status_code == 404
        r = client.delete(f"/api/problems/{name}")
        assert r.status_code == 404 and r.json()["message"] == zh.API_PROBLEM_NOT_FOUND
    assert files_under(tmp_path / "data") == before
    assert not (tmp_path / "data" / "trash").exists()


def files_under(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    "spelling",
    [
        "a" * 64,  # a hash, of nothing that is here
        "abc",
        "g" * 64,
        "{rent}0",
        "{rent}%0A",
        "%2E%2E",
        # The same, where the spelling does lead to a file: the one in the library, compliant
        # files that are not in it, a problem that was deleted.
        "{RENT}",  # hexadecimal digits are written in lower case; many file systems do not care
        "notes",
        "..%5Cproblems%5C{rent}",  # a path on Windows
        "..%5Celsewhere%5C{phone}",
        "..%5Ctrash%5Cproblems%5C{trashed}",
        "..%2Fproblems%2F{rent}",
        "..%2Felsewhere%2F{phone}",
        "..%2Ftrash%2Fproblems%2F{trashed}",
    ],
)
def test_unknown_or_unsafe_hashes_are_not_found(
    client: TestClient, tmp_path: Path, spelling: str
) -> None:
    data = tmp_path / "data"
    import_problem(client)
    phone = import_problem(client, PHONE)["problem"]["hash"]
    assert client.delete(f"/api/problems/{phone}").status_code == 204
    (trashed,) = (data / "trash" / "problems").iterdir()
    for place in (
        data / "problems" / "notes.problem.json",
        data / "elsewhere" / f"{phone}.problem.json",
    ):
        place.parent.mkdir(exist_ok=True)
        place.write_bytes(PHONE)
    before = files_under(data)
    assert len(before) == 4

    bad = spelling.format(
        rent=RENT_HASH,
        RENT=RENT_HASH.upper(),
        phone=phone,
        trashed=trashed.name.removesuffix(".problem.json"),
    )
    answers = [
        client.get(f"/api/problems/{bad}"),
        client.delete(f"/api/problems/{bad}"),
        client.post(f"/api/problems/{bad}/decisions", json={"options": ["甲", "乙"]}),
    ]
    for r in answers:
        if "%2F" in bad:
            # A "/" never gets as far as the library: no route has that many parts.
            assert r.status_code in (404, 405)
            continue
        assert r.status_code == 404
        assert r.json() == {
            "code": "not_found",
            "message": zh.API_PROBLEM_NOT_FOUND,
            "issues": [],
            "targets": [],
            "findings": [],
        }
    assert files_under(data) == before  # nothing was moved, nothing was made
    assert [p["hash"] for p in client.get("/api/problems").json()] == [RENT_HASH]
    assert client.get("/api/decisions").json() == []


def test_a_decision_made_from_a_problem_is_the_draft_the_engine_builds(
    client: TestClient, tmp_path: Path
) -> None:
    import_problem(client)
    names = ["樱台", " 站前 ", "河畔"]
    r = client.post(f"/api/problems/{RENT_HASH}/decisions", json={"options": names})
    assert r.status_code == 201
    decision = r.json()
    problem, _ = load_bytes(RENT)
    assert problem is not None and content_hash(problem) == RENT_HASH
    assert decision["model"] == instantiate(problem, RENT_HASH, names).model_dump(mode="json")
    assert decision["model"]["problem"]["hash"] == RENT_HASH
    assert [o["name"] for o in decision["model"]["options"]] == ["樱台", "站前", "河畔"]
    assert decision["valid"] is False  # nothing is filled in yet
    path = tmp_path / "data" / "decisions" / f"{decision['id']}.json"
    assert json.loads(path.read_text(encoding="utf-8")) == decision["model"]
    assert client.get(f"/api/decisions/{decision['id']}").json()["model"] == decision["model"]


@pytest.mark.parametrize(
    ("names", "status", "said"),
    [
        (["只有一个"], 400, "候选要有 2 到 20 个，现在是 1 个"),
        ([f"候选{i}" for i in range(21)], 400, "候选要有 2 到 20 个，现在是 21 个"),
        (["甲", "  "], 400, "第 2 个候选的名称是空的"),
        (["甲", "乙", " 甲"], 400, "第 3 个候选的名称和第 1 个重复：甲"),
        (["a\x00b", "乙"], 400, "第 1 个候选的名称里有不允许出现的字符：U+0000（控制字符）"),
        (["甲", "c\nd"], 400, "第 2 个候选的名称里有换行，名称只能写成一行"),
        (["\U0000202egnp.exe", "乙"], 400, "第 1 个候选的名称里有不允许出现的字符：U+202E"),
        (["\U0000200b", "乙"], 400, "第 1 个候选的名称里有不允许出现的字符：U+200B"),
        (["甲", "甲\U0000200b"], 400, "第 2 个候选的名称里有不允许出现的字符：U+200B"),
        (["甲", "x" * 100_000], 400, "第 2 个候选的名称有 100000 个字符，超过了 40 个的上限"),
        ("甲乙", 422, ""),
        ([1, 2], 422, ""),
    ],
)
def test_option_names_are_checked(client: TestClient, names: Any, status: int, said: str) -> None:
    import_problem(client)
    r = client.post(f"/api/problems/{RENT_HASH}/decisions", json={"options": names})
    assert r.status_code == status
    assert r.json()["code"] == "invalid"
    if said:
        assert r.json()["message"].startswith(said)
        assert "--option" not in r.json()["message"]  # nothing about command-line flags
    assert client.get("/api/decisions").json() == []


def filled(model: dict[str, Any]) -> dict[str, Any]:
    """The draft of the rent problem with every cell filled in, nothing confirmed."""
    for row in model["scores"].values():
        for criterion in model["criteria"]:
            cell = row[criterion["id"]]
            if criterion["levels"] is None:
                middle = (criterion["bad"] + criterion["good"]) / 2
                cell["value"] = {"kind": "exact", "value": middle}
            else:
                level = criterion["levels"][-1]
                cell["value"] = {"kind": "exact", "value": level["score"]}
                cell["level"] = level["id"]
    return model


def test_a_decision_made_from_a_problem_is_refused_until_everything_is_confirmed(
    client: TestClient,
) -> None:
    import_problem(client)
    made = client.post(f"/api/problems/{RENT_HASH}/decisions", json={"options": ["甲", "乙"]})
    model = made.json()["model"]

    # Straight from the problem it is not a decision yet: the cells are empty.
    r = client.post("/api/solve", json={"model": model})
    assert r.status_code == 422 and r.json()["code"] == "invalid"

    model = filled(model)
    waiting = [
        "criteria.rent.bad",
        "criteria.rent.good",
        "criteria.commute.bad",
        "criteria.commute.good",
        "criteria.area.bad",
        "criteria.area.good",
        "criteria.light.level_order",
        "criteria.noise.level_order",
    ]
    for path in ("/api/solve", "/api/whatif"):
        ops = [{"target": "scores.o1.rent", "op": "scale", "value": 1.1}]
        r = client.post(
            path, json={"model": model, "ops": ops} if "whatif" in path else {"model": model}
        )
        assert r.status_code == 409
        assert r.json()["code"] == "unconfirmed"
        assert r.json()["message"] == zh.API_UNCONFIRMED_SUGGESTIONS
        assert r.json()["targets"] == waiting

    # 重点检查的情况第 10 条：一条准则的两个参照值，只确认了一个，另一个仍然要确认。
    by_id = {c["id"]: c for c in model["criteria"]}
    by_id["rent"]["anchors"]["bad"]["state"] = "confirmed"
    r = client.post("/api/solve", json={"model": model})
    assert r.status_code == 409 and r.json()["targets"] == waiting[1:]

    for criterion in model["criteria"]:
        for mark in (criterion["anchors"] or {}).values():
            mark["state"] = "confirmed"
        if criterion["level_order"] is not None:
            criterion["level_order"]["state"] = "confirmed"
    r = client.post("/api/solve", json={"model": model})
    assert r.status_code == 200
    assert len(r.json()["explanation"]["origins"]["items"]) == 8

    # A mark that is taken out is not a confirmation: the file is no decision file then.
    del by_id["rent"]["anchors"]
    r = client.post("/api/solve", json={"model": model})
    assert r.status_code == 422
    assert any("anchors" in issue["message"] for issue in r.json()["issues"])


# ---- 沿用上次的 ----

CARRIED_FROM_ROOMS = [
    "criteria.rent.bad",
    "criteria.rent.good",
    "criteria.commute.bad",
    "criteria.commute.good",
    "criteria.area.bad",
    "criteria.area.good",
    "criteria.light.level_order",
    "criteria.noise.level_order",
    "weights",
]
ROOMS_SOURCE = {
    "title": "在东京租一居室，这几套房子选哪套？",
    "options": ["樱台", "站前", "河畔"],
    "problem_version": 1,
    "same_file": True,
    "file_at_hand": True,
}


def named(decision: dict[str, Any]) -> dict[str, str]:
    """A saved decision as the request to carry over from it names it."""
    return {"id": decision["id"], "updated_at": decision["updated_at"]}


def make_from(client: TestClient, problem_hash: str, body: dict[str, Any]) -> Any:
    """Make a decision from a problem; when it carries over, its list is the one shown first.

    The problem's page lists, before the user agrees, what carrying over will do; the new
    decision lists what it did. The two are one list.
    """
    shown = client.get(f"/api/problems/{problem_hash}").json()["carry_over"]
    r = client.post(f"/api/problems/{problem_hash}/decisions", json=body)
    if r.status_code == 201 and body.get("carry_over") is not None:
        made = r.json()
        assert shown is not None and made["carried"] == shown["carried"]
        assert made["carried_from"] == shown
    return r


def rent_with(edit: Callable[[dict[str, Any]], None]) -> bytes:
    """The rent example with something changed: another file of the same `id`."""
    data = json.loads(RENT)
    edit(data)
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def saved_long_ago(tmp_path: Path, decision_id: str) -> None:
    """Make a saved decision older than anything saved from now on, whatever the clock's grain."""
    os.utime(
        tmp_path / "data" / "decisions" / f"{decision_id}.json", (1_700_000_000, 1_700_000_000)
    )


def test_the_problem_page_names_the_decision_to_carry_over_from(
    client: TestClient, tmp_path: Path
) -> None:
    import_problem(client)
    url = f"/api/problems/{RENT_HASH}"
    assert client.get(url).json()["carry_over"] is None

    # A decision that is not filled in is not one to carry over from, however recent.
    client.post(f"{url}/decisions", json={"options": ["甲", "乙"]})
    client.post("/api/decisions", json={"model": example()})  # not made from a problem
    assert client.get(url).json()["carry_over"] is None

    first = client.post("/api/decisions", json={"model": rooms()}).json()
    offered = client.get(url).json()["carry_over"]
    assert offered == {
        "id": first["id"],
        "updated_at": first["updated_at"],
        **ROOMS_SOURCE,
        "carried": offered["carried"],
    }
    # What carrying over would do, item by item, before anything is made: here, all of it.
    assert [(item["target"], item["carried"]) for item in offered["carried"]] == [
        (target, True) for target in CARRIED_FROM_ROOMS
    ]

    # The most recently saved one is offered; an unfinished one after it changes nothing.
    saved_long_ago(tmp_path, first["id"])
    renamed = rooms()
    renamed["title"] = "第二次找房"
    second = client.post("/api/decisions", json={"model": renamed}).json()
    client.post(f"{url}/decisions", json={"options": ["丙", "丁"]})
    offered = client.get(url).json()["carry_over"]
    assert (offered["id"], offered["title"]) == (second["id"], "第二次找房")

    # Another file of the same `id` is offered the same decision, and told it is not its own.
    def raise_version(data: dict[str, Any]) -> None:
        data["version"] = 2

    newer = import_problem(client, rent_with(raise_version))["problem"]
    offered = client.get(f"/api/problems/{newer['hash']}").json()["carry_over"]
    assert (offered["id"], offered["problem_version"]) == (second["id"], 1)
    assert (offered["same_file"], offered["file_at_hand"]) == (False, True)

    # Once the file of last time is gone from the library, the decision is still the one
    # named, but the answer says the two files can no longer be compared.
    client.delete(url)
    offered = client.get(f"/api/problems/{newer['hash']}").json()["carry_over"]
    assert (offered["id"], offered["same_file"], offered["file_at_hand"]) == (
        second["id"],
        False,
        False,
    )


def test_a_new_decision_carries_over_only_when_asked_and_lists_what_it_carried(
    client: TestClient, tmp_path: Path
) -> None:
    import_problem(client)
    previous = client.post("/api/decisions", json={"model": rooms()}).json()
    url = f"/api/problems/{RENT_HASH}/decisions"
    names = ["南向", "北向"]
    problem, _ = load_bytes(RENT)
    assert problem is not None
    fresh = instantiate(problem, RENT_HASH, names)

    # Not asked for: nothing is carried, though there is a decision to carry over from.
    for body in ({"options": names}, {"options": names, "carry_over": None}):
        plain = client.post(url, json=body).json()
        assert plain["model"] == fresh.model_dump(mode="json")
        assert plain["carried_from"] is None and plain["carried"] == []

    r = make_from(client, RENT_HASH, {"options": names, "carry_over": named(previous)})
    assert r.status_code == 201
    made = r.json()
    draft, carried = carry_over(fresh, ChoiceModel.model_validate(rooms()))
    assert made["model"] == draft.model_dump(mode="json")
    assert made["carried"] == [item.model_dump() for item in carried]
    assert made["carried_from"] == {
        "id": previous["id"],
        "updated_at": previous["updated_at"],
        **ROOMS_SOURCE,
        "carried": made["carried"],
    }
    assert [(item["target"], item["carried"], item["reason"]) for item in made["carried"]] == [
        ("criteria.rent.bad", True, "confirmed"),
        ("criteria.rent.good", True, "confirmed"),
        ("criteria.commute.bad", True, "confirmed"),
        ("criteria.commute.good", True, "confirmed"),
        ("criteria.area.bad", True, "confirmed"),
        ("criteria.area.good", True, "changed"),
        ("criteria.light.level_order", True, "confirmed"),
        ("criteria.noise.level_order", True, "confirmed"),
        ("weights", True, "weights"),
    ]
    assert made["carried"][5]["text"] == (
        "“面积”的“好”：沿用上次你改成的 35 平方米（问题文件建议的是 30 平方米）"
    )
    path = tmp_path / "data" / "decisions" / f"{made['id']}.json"
    assert json.loads(path.read_text(encoding="utf-8")) == made["model"]

    # What was not carried: the candidates, their numbers, the constraint, the direct score.
    model = made["model"]
    assert [o["name"] for o in model["options"]] == names
    assert model["constraints"] == [] and made["valid"] is False
    assert model["scores"] == fresh.model_dump(mode="json")["scores"]  # every cell is empty
    assert client.post("/api/solve", json={"model": model}).status_code == 422

    # With the numbers filled in, nothing waits: the user settled all of it last time.
    assert client.post("/api/solve", json={"model": filled(model)}).status_code == 200


def test_what_the_file_changed_is_not_carried_and_still_stops_the_engine(
    client: TestClient,
) -> None:
    import_problem(client)
    previous = client.post("/api/decisions", json={"model": rooms()}).json()

    def revise(data: dict[str, Any]) -> None:
        data["version"] = 2
        by_id = {c["id"]: c for c in data["criteria"]}
        by_id["rent"]["input"]["bad"]["value"] = 120000
        by_id["commute"]["input"]["good"]["basis"]["reason"] += "（措辞改了）"
        by_id["noise"]["input"]["levels"][0]["label"] = "很吵"

    newer = import_problem(client, rent_with(revise))["problem"]
    r = make_from(client, newer["hash"], {"options": ["甲", "乙"], "carry_over": named(previous)})
    assert r.status_code == 201
    made = r.json()
    assert made["carried_from"]["same_file"] is False
    assert made["carried_from"]["file_at_hand"] is True
    not_carried = [
        (item["target"], item["reason"]) for item in made["carried"] if not item["carried"]
    ]
    assert not_carried == [
        ("criteria.rent.bad", "suggestion_differs"),
        ("criteria.commute.good", "basis_differs"),
        ("criteria.noise.level_order", "level_names_differ"),
        ("weights", "scales_differ"),
    ]
    r = client.post("/api/solve", json={"model": filled(made["model"])})
    assert r.status_code == 409
    assert r.json()["targets"] == [target for target, _ in not_carried[:3]]
    assert made["model"]["weights"]["set_by_user"] is False


def test_carrying_over_from_another_decision_than_the_one_offered_makes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    import_problem(client)
    url = f"/api/problems/{RENT_HASH}/decisions"
    names = ["甲", "乙"]

    def refused(decision_id: str, updated_at: str = "2026-12-01T00:00:00.000+00:00") -> None:
        before = client.get("/api/decisions").json()
        body = {"options": names, "carry_over": {"id": decision_id, "updated_at": updated_at}}
        r = client.post(url, json=body)
        assert r.status_code == 409, decision_id
        assert r.json()["code"] == "carry_over_changed"
        assert r.json()["message"] == zh.API_CARRY_OVER_CHANGED
        assert client.get("/api/decisions").json() == before

    refused("abcdefabcdef")  # nothing to carry over from at all
    unfinished = client.post(url, json={"options": names}).json()
    refused(unfinished["id"], unfinished["updated_at"])
    older = client.post("/api/decisions", json={"model": rooms()}).json()
    saved_long_ago(tmp_path, older["id"])
    older = client.get(f"/api/decisions/{older['id']}").json()
    newer = client.post("/api/decisions", json={"model": rooms()}).json()
    refused(older["id"], older["updated_at"])  # a newer one was finished meanwhile
    # An id of digits only (about one in 280) has no other case; then a letter stands in.
    other_case = (
        newer["id"].upper() if newer["id"].upper() != newer["id"] else "A" + newer["id"][1:]
    )
    for odd in ("", "../" + newer["id"], other_case, newer["id"] + " "):
        refused(odd, newer["updated_at"])
    refused(newer["id"], older["updated_at"])  # the right decision, as it stood at another time
    refused(newer["id"], "")

    # The one offered was saved again meanwhile. It is still whole, but it is no longer the
    # decision that was named: its values, its weights and its title may all be others.
    again = rooms()
    again["title"] = "改了标题"
    again["weights"]["values"]["rent"] = 99.0
    os.utime(
        tmp_path / "data" / "decisions" / f"{newer['id']}.json", (1_750_000_000, 1_750_000_000)
    )
    offered = client.get(f"/api/problems/{RENT_HASH}").json()["carry_over"]
    assert offered["id"] == newer["id"] and offered["updated_at"] != newer["updated_at"]
    client.put(f"/api/decisions/{newer['id']}", json={"model": again})
    refused(offered["id"], offered["updated_at"])
    now_offered = client.get(f"/api/problems/{RENT_HASH}").json()["carry_over"]
    assert (now_offered["id"], now_offered["title"]) == (newer["id"], "改了标题")
    r = make_from(client, RENT_HASH, {"options": names, "carry_over": named(now_offered)})
    assert r.status_code == 201 and r.json()["model"]["weights"]["values"]["rent"] == 99.0
    client.delete(f"/api/decisions/{r.json()['id']}")

    # The one offered was edited meanwhile and is no longer whole.
    broken = rooms()
    broken["criteria"][0]["anchors"]["bad"]["state"] = "unconfirmed"
    client.put(f"/api/decisions/{newer['id']}", json={"model": broken})
    refused(now_offered["id"], now_offered["updated_at"])
    assert client.get(f"/api/problems/{RENT_HASH}").json()["carry_over"]["id"] == older["id"]

    # It was deleted meanwhile.
    client.delete(f"/api/decisions/{older['id']}")
    refused(older["id"], older["updated_at"])
    assert client.get(f"/api/problems/{RENT_HASH}").json()["carry_over"] is None

    # What does not name a decision the way the page does is a wrong request, and option
    # names are still checked first.
    for odd_type in (True, 1, "abcdefabcdef", ["x"], {"id": "x"}, {"id": 1, "updated_at": "x"}):
        r = client.post(url, json={"options": names, "carry_over": odd_type})
        assert r.status_code == 422, odd_type
    extra = {"id": "abcdefabcdef", "updated_at": "x", "force": True}
    assert client.post(url, json={"options": names, "carry_over": extra}).status_code == 422
    r = client.post(
        url, json={"options": ["甲"], "carry_over": {"id": "abcdefabcdef", "updated_at": "x"}}
    )
    assert r.status_code == 400


def test_a_criterion_the_file_defines_differently_is_not_carried_over(client: TestClient) -> None:
    import_problem(client)
    previous = client.post("/api/decisions", json={"model": rooms()}).json()

    def redefine(data: dict[str, Any]) -> None:
        data["version"] = 2
        by_id = {c["id"]: c for c in data["criteria"]}
        # Every suggestion and basis is as it was. What they are about is not.
        by_id["rent"]["definition"] = "一年里付给房东的全部费用，含水电和网费。"
        for level in by_id["light"]["input"]["levels"]:
            level["description"] = "（和原来相反的说明）"

    newer = import_problem(client, rent_with(redefine))["problem"]
    url = f"/api/problems/{newer['hash']}/decisions"
    body = {"options": ["甲", "乙"], "carry_over": named(previous)}
    made = make_from(client, newer["hash"], body).json()
    not_carried = [
        (item["target"], item["reason"]) for item in made["carried"] if not item["carried"]
    ]
    assert not_carried == [
        ("criteria.rent", "notes_differ"),
        ("criteria.light", "notes_differ"),
        ("weights", "scales_differ"),
    ]
    r = client.post("/api/solve", json={"model": filled(made["model"])})
    assert r.status_code == 409
    assert r.json()["targets"] == [
        "criteria.rent.bad",
        "criteria.rent.good",
        "criteria.light.level_order",
    ]

    # With the file of last time gone from the library, the two cannot be compared at all:
    # nothing of any criterion is carried, and the engine waits for every one of them.
    client.delete(f"/api/problems/{RENT_HASH}")
    offered = client.get(f"/api/problems/{newer['hash']}").json()["carry_over"]
    assert offered["file_at_hand"] is False
    body = {"options": ["甲", "乙"], "carry_over": named(offered)}
    made = make_from(client, newer["hash"], body).json()
    assert {item["reason"] for item in made["carried"]} == {"file_gone", "scales_differ"}
    assert not any(item["carried"] for item in made["carried"])
    assert made["model"] == client.post(url, json={"options": ["甲", "乙"]}).json()["model"]
    r = client.post("/api/solve", json={"model": filled(made["model"])})
    assert r.status_code == 409 and len(r.json()["targets"]) == 8


def test_a_saved_decision_with_text_no_answer_can_carry_is_not_offered(
    client: TestClient, tmp_path: Path
) -> None:
    # A file placed by hand: a lone surrogate, written as an escape, in a name. The service
    # never writes such a file. It must not take the problem's page down with it.
    import_problem(client)
    good = client.post("/api/decisions", json={"model": rooms()}).json()
    saved_long_ago(tmp_path, good["id"])
    good = client.get(f"/api/decisions/{good['id']}").json()
    garbled = rooms()
    garbled["options"][0]["name"] = "甲\udfff"
    path = tmp_path / "data" / "decisions" / "aaaaaaaaaaaa.json"
    path.write_text(json.dumps(garbled), encoding="ascii")

    r = client.get(f"/api/problems/{RENT_HASH}")
    assert r.status_code == 200
    assert r.json()["carry_over"]["id"] == good["id"]  # the one behind it is offered
    body = {"options": ["甲", "乙"], "carry_over": {"id": "aaaaaaaaaaaa", "updated_at": "x"}}
    r = client.post(f"/api/problems/{RENT_HASH}/decisions", json=body)
    assert r.status_code == 409
    body["carry_over"] = named(good)
    assert make_from(client, RENT_HASH, body).status_code == 201


def test_carrying_over_is_behind_the_three_checks(client: TestClient, tmp_path: Path) -> None:
    import_problem(client)
    previous = client.post("/api/decisions", json={"model": rooms()}).json()
    body = {"options": ["甲", "乙"], "carry_over": named(previous)}
    refused = [
        {"X-Quanheng-Token": "wrong"},
        {"X-Quanheng-Token": ""},
        {"Host": "evil.example:8765"},
        {"Origin": "https://evil.example"},
        {"Sec-Fetch-Site": "cross-site"},
    ]
    for headers in refused:
        r = client.post(f"/api/problems/{RENT_HASH}/decisions", json=body, headers=headers)
        assert r.status_code == 403 and r.json()["code"] == "forbidden"
        # Which decision could be carried over from is told to nobody else either.
        r = client.get(f"/api/problems/{RENT_HASH}", headers=headers)
        assert r.status_code == 403 and previous["id"] not in r.text
    assert len(list((tmp_path / "data" / "decisions").glob("*.json"))) == 1


def test_unconfirmed_cells_alone_keep_the_old_sentence(client: TestClient) -> None:
    data = example()
    data["scores"]["b"]["commute"]["confirmed"] = False
    r = client.post("/api/solve", json={"model": data})
    assert r.json()["message"] == "还有未确认的数值，引擎拒绝计算"


def test_whatif_sets_a_cell_to_another_level(client: TestClient) -> None:
    ops = [{"target": "scores.o1.noise", "op": "set", "level": "heard"}]
    r = client.post("/api/whatif", json={"model": rooms(), "ops": ops})
    assert r.status_code == 200
    body = r.json()
    assert body["explanation"]["changes"] == ["樱台 的“安静程度”：关窗后安静 → 关窗后还听得到"]
    assert body["explanation"]["flipped"] == "结论翻转了。"
    (change,) = body["result"]["changes"]
    assert (change["before_level"], change["after_level"]) == ("calm", "heard")
    assert (change["before"], change["after"]) == ([8.0], [4.0])


@pytest.mark.parametrize(
    ("op", "status", "said"),
    [
        ({"target": "scores.o1.noise", "op": "set", "value": 4}, 400, "只能设为另一档"),
        ({"target": "scores.o1.noise", "op": "scale", "value": 0.5}, 400, "只能设为另一档"),
        ({"target": "scores.o1.noise", "op": "shift", "level": "heard"}, 400, "只能设为另一档"),
        ({"target": "scores.o1.noise", "op": "set", "level": "nope"}, 400, "没有档位 nope"),
        # A cell of a levels criterion that was scored directly is an ordinary number.
        ({"target": "scores.o3.light", "op": "set", "level": "fair"}, 400, "不是选了档位的格子"),
        ({"target": "scores.o1.rent", "op": "set", "level": "fair"}, 400, "不是选了档位的格子"),
        ({"target": "weights.rent", "op": "set", "level": "fair"}, 400, "请给一个数值"),
        ({"target": "scores.o1.noise", "op": "set", "value": 4, "level": "heard"}, 422, ""),
        ({"target": "scores.o1.noise", "op": "set"}, 422, ""),
    ],
)
def test_whatif_refuses_what_makes_no_sense_for_a_level(
    client: TestClient, op: dict[str, Any], status: int, said: str
) -> None:
    r = client.post("/api/whatif", json={"model": rooms(), "ops": [op]})
    assert r.status_code == status
    assert r.json()["code"] == ("patch" if status == 400 else "invalid")
    if status == 400:
        assert said in r.json()["message"]
    else:
        assert zh.PATCH_VALUE_OR_LEVEL in json.dumps(r.json(), ensure_ascii=False)


def test_kit_is_the_authoring_kit_as_a_zip(client: TestClient) -> None:
    r = client.get("/api/kit")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert r.headers["content-disposition"] == 'attachment; filename="quanheng-problem-kit.zip"'
    assert r.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
        assert archive.testzip() is None
        unpacked = {name: archive.read(name) for name in archive.namelist()}
        # Each entry a regular file readable by all, written as Unix writes it, on any system.
        for entry in archive.infolist():
            mode = entry.external_attr >> 16
            assert entry.create_system == 3, entry.filename
            assert stat.S_ISREG(mode) and stat.S_IMODE(mode) == 0o644, entry.filename
    assert unpacked == {f"quanheng-problem-kit/{name}": data for name, data in kit_files().items()}
    assert client.get("/api/kit").content == r.content  # the same bytes every time


# ---- 每个接口都受三道检查保护 ----

ROUTES = {
    ("GET", "/api/health"),
    ("POST", "/api/solve"),
    ("POST", "/api/whatif"),
    ("POST", "/api/weights/pairwise"),
    ("POST", "/api/weights/rescale"),
    ("GET", "/api/example"),
    ("POST", "/api/timing/solve"),
    ("POST", "/api/timing/whatif"),
    ("GET", "/api/timing/example"),
    ("POST", "/api/allocation/solve"),
    ("POST", "/api/allocation/whatif"),
    ("GET", "/api/allocation/example"),
    ("POST", "/api/decisions/validate"),
    ("GET", "/api/decisions"),
    ("POST", "/api/decisions"),
    ("GET", "/api/decisions/{decision_id}"),
    ("PUT", "/api/decisions/{decision_id}"),
    ("DELETE", "/api/decisions/{decision_id}"),
    ("POST", "/api/problems/check"),
    ("GET", "/api/problems"),
    ("POST", "/api/problems"),
    ("GET", "/api/problems/{problem_hash}"),
    ("DELETE", "/api/problems/{problem_hash}"),
    ("POST", "/api/problems/{problem_hash}/decisions"),
    ("GET", "/api/kit"),
    ("GET", "/api/llm/settings"),
    ("PUT", "/api/llm/settings"),
    ("DELETE", "/api/llm/settings"),
    ("POST", "/api/llm/test"),
    ("POST", "/api/llm/explain"),
    ("POST", "/api/llm/whatif"),
    ("POST", "/api/llm/problem"),
    ("POST", "/api/llm/fill"),
}


def test_the_routes_are_the_ones_listed_here() -> None:
    # A route added later has to be added to this list, and so to the checks below.
    described = {
        (method.upper(), path)
        for path, methods in openapi.schema()["paths"].items()
        for method in methods
    }
    assert described == ROUTES


@pytest.mark.parametrize(("method", "template"), sorted(ROUTES))
def test_every_route_is_behind_the_three_checks(
    client: TestClient, tmp_path: Path, method: str, template: str
) -> None:
    import_problem(client)
    did = client.post("/api/decisions", json={"model": example()}).json()["id"]
    path = template.format(decision_id=did, problem_hash=RENT_HASH)
    refused = [
        {"X-Quanheng-Token": "wrong"},
        {"X-Quanheng-Token": ""},
        {"Host": "evil.example:8765"},  # DNS rebinding
        {"Origin": "https://evil.example"},
        {"Origin": "http://localhost:9999"},
        {"Sec-Fetch-Site": "cross-site"},
    ]
    for headers in refused:
        r = client.request(method, path, headers=headers, content=RENT)
        assert r.status_code == 403, headers
        assert r.json()["code"] == "forbidden"
    del client.headers["X-Quanheng-Token"]
    assert client.request(method, path, content=RENT).status_code == 403
    # Nothing a refused request asked for was done.
    assert (tmp_path / "data" / "problems" / f"{RENT_HASH}.problem.json").is_file()
    assert (tmp_path / "data" / "decisions" / f"{did}.json").is_file()
    assert len(list((tmp_path / "data" / "decisions").glob("*.json"))) == 1
    assert len(list((tmp_path / "data" / "problems").glob("*.json"))) == 1


# ---- 没有的接口、不接受的请求方式 ----


def no_such(code: str, message: str) -> dict[str, Any]:
    return {"code": code, "message": message, "issues": [], "targets": [], "findings": []}


@pytest.mark.parametrize("built", [True, False], ids=["interface built", "not built"])
def test_what_no_route_answers_under_api_is_said_like_every_other_error(
    tmp_path: Path, static: Path, built: bool
) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        token=TOKEN,
        allowed_origins=ORIGINS,
        static_dir=static if built else tmp_path / "none",
    )
    client = TestClient(create_app(settings), base_url=BASE, headers={"X-Quanheng-Token": TOKEN})
    for method, path in [
        ("GET", "/api/nothing"),
        ("POST", "/api/nothing"),
        ("GET", "/api"),
        ("GET", "/api/decisions/abcdefabcdef/more"),
        ("DELETE", "/api/problems/check/x"),
    ]:
        r = client.request(method, path)
        assert r.status_code == 404, (method, path)
        assert r.json() == no_such("not_found", zh.API_NO_SUCH_ROUTE), (method, path)
    for method, path, allowed in [
        ("GET", "/api/solve", "POST"),
        ("POST", "/api/health", "GET"),
        ("DELETE", "/api/decisions", "GET, POST"),
        ("PATCH", f"/api/problems/{RENT_HASH}", "DELETE, GET"),
        ("PUT", "/api/kit", "GET"),
    ]:
        r = client.request(method, path)
        assert r.status_code == 405, (method, path)
        message = zh.API_METHOD_NOT_ALLOWED.format(method=method)
        assert r.json() == no_such("method_not_allowed", message), (method, path)
        assert r.headers["allow"] == allowed
    # The access checks come first: without the token, no route says whether it is there.
    for method, path in [("GET", "/api/nothing"), ("GET", "/api/solve"), ("POST", "/api/health")]:
        r = client.request(method, path, headers={"X-Quanheng-Token": "wrong"})
        assert r.status_code == 403 and r.json()["code"] == "forbidden"
    # Outside /api, the pages are as they were.
    if built:
        del client.headers["X-Quanheng-Token"]
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/assets/missing.js").status_code == 404


# ---- 接口描述 ----


def test_schema_names_are_short_and_say_which_file_they_belong_to() -> None:
    document = openapi.schema()
    names = set(document["components"]["schemas"])
    assert not [name for name in names if "__" in name]
    # The decision file keeps the names it had; the problem file's parts say "Problem".
    assert {"ChoiceModel", "Criterion", "Constraint", "Dependency", "Level", "Option"} <= names
    assert {
        "ProblemFile",
        "ProblemCriterion",
        "ProblemConstraint",
        "ProblemDependency",
        "ProblemLevel",
        "ProblemNumberInput",
        "ProblemLevelsInput",
        "ProblemSource",
        "ProblemAnchor",
        "ProblemBasis",
        "ProblemQuote",
        "ProblemTypical",
        "ProblemScope",
        "ProblemOptions",
        "ProblemAuthoring",
        "ProblemExcluded",
    } <= names
    assert "definition" in document["components"]["schemas"]["ProblemCriterion"]["properties"]
    assert "cap_at_good" in document["components"]["schemas"]["Criterion"]["properties"]

    def references(node: Any) -> Iterator[str]:
        if isinstance(node, dict):
            for value in node.values():
                yield from references(value)
        elif isinstance(node, list):
            for value in node:
                yield from references(value)
        elif isinstance(node, str) and node.startswith("#/components/schemas/"):
            yield node.removeprefix("#/components/schemas/")

    assert set(references(document)) <= names


def test_the_checked_in_interface_description_is_current() -> None:
    # `npm run gen:api` writes this file; the TypeScript types are generated from it.
    checked_in = (ROOT / "web" / "src" / "api" / "openapi.json").read_text(encoding="utf-8")
    assert checked_in == openapi.text()


def test_a_request_that_would_need_too_many_draws_is_refused(client: TestClient) -> None:
    model = example()
    options = [{"id": f"o{i}", "name": f"O{i}"} for i in range(10)]
    criteria = [{"id": f"c{j}", "name": f"C{j}", "bad": 0, "good": 10} for j in range(5)]
    model.update(
        options=options,
        criteria=criteria,
        scores={o["id"]: {c["id"]: 5 for c in criteria} for o in options},
        weights={"values": {c["id"]: 1 for c in criteria}},
    )
    model.pop("constraints", None)
    for path, body in (
        ("/api/solve", {"model": model, "samples": 1_000_000}),
        (
            "/api/whatif",
            {
                "model": model,
                "samples": 1_000_000,
                "ops": [{"target": "scores.o0.c0", "op": "set", "value": 6}],
            },
        ),
    ):
        r = client.post(path, json=body)
        assert r.status_code == 400, r.text
        assert r.json()["message"] == zh.API_SOLVE_TOO_LARGE
    assert client.post("/api/solve", json={"model": model, "samples": 10_000}).status_code == 200


def test_a_host_with_anything_after_the_bracket_is_not_loopback(client: TestClient) -> None:
    for host in ("[::1]evil", "[::1]evil:8765", "[::1]:port", "[::1", "[::1]:"):
        assert client.get("/api/health", headers={"Host": host}).status_code == 403, host
    assert client.get("/api/health", headers={"Host": "[::1]"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "[::1]:8765"}).status_code == 200


def test_the_template_is_not_served_under_its_file_name(client: TestClient) -> None:
    r = client.get("/index.html")
    assert r.status_code == 404
    assert "__QUANHENG_TOKEN__" not in r.text and TOKEN not in r.text
    assert client.get("/Index.html").status_code == 404
    assert client.get("/index.html/").status_code == 404


def test_every_file_of_the_interface_is_sent_with_the_headers_that_stop_guessing(
    client: TestClient,
) -> None:
    r = client.get("/assets/app.js")
    assert r.status_code == 200
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
