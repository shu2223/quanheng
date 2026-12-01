"""Files the engine and the interface hand to each other, pinned from both sides.

``tests/data/interface/*.draft.json`` is what `instantiate` builds from the kit's compliant
examples. This module writes those files (``pytest --update-golden``) and fails when one is
out of date; the interface's tests read them and show that it opens and saves them without
losing anything.

``*.problem-detail.json`` is what the service answers when the interface asks for a problem
file, written and checked the same way; the interface's tests draw the problem page from it.

``rent-three-rooms.solve.json`` is what the service answers when the interface asks it to
solve the repository's example of a decision made from a problem file: the result (rounded,
as the benchmark files are) and every sentence of the explanation. The interface's tests
draw the result page from it.

``*.carried.json`` and ``*.carried-partly.json`` are what the service answers when a new
decision is made from the rent example with "carry over from the last one", the last one
being the file the interface saved (``rent-one-room-tokyo.saved.json``, so that one has to be
current first). In the first the problem file is the same and everything comes along; in the
second the file was revised and some things wait. The interface's tests open the drafts in
them, save them without loss, and draw the list of what was carried from them.

``*.model.json`` and ``*.saved.json`` go the other way. The interface's tests write them
(``npx vitest run -u`` in ``web/``): the first is what it sends to the engine after the draft
is filled in and confirmed, the second is the file it saves. This module shows that the
engine takes both for what they are, with every mark where the interface says it put it.
"""

import json
from pathlib import Path
from typing import Any

import numpy
import pytest
from fastapi.testclient import TestClient
from test_golden import rounded_view

from quanheng.choice.draft import DecisionDraft, missing
from quanheng.choice.explain import Line, explain_choice, explain_sections
from quanheng.choice.model import ChoiceModel, SuggestedAnchor, SuggestedOrder
from quanheng.choice.solve import solve_choice
from quanheng.io import dump_text, load_model
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate
from quanheng.server.app import Settings, create_app

ROOT = Path(__file__).parent.parent
FILES = Path(__file__).parent / "data" / "interface"
VALID = ROOT / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
NAMES = ["樱台", "站前", "河畔"]
PROBLEMS = ["rent-one-room-tokyo", "buy-a-laptop", "buy-a-used-phone"]


def read(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FILES / name).read_text(encoding="utf-8"))
    return data


@pytest.mark.parametrize("name", PROBLEMS)
def test_the_drafts_are_what_the_engine_builds(name: str, request: pytest.FixtureRequest) -> None:
    problem, report = load_bytes((VALID / f"{name}.problem.json").read_bytes())
    assert problem is not None and report.findings == []
    text = dump_text(instantiate(problem, content_hash(problem), NAMES))
    path = FILES / f"{name}.draft.json"
    if request.config.getoption("--update-golden"):
        path.write_bytes(text.encode("utf-8"))  # LF on every platform
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    "name", ["rent-one-room-tokyo.model.json", "rent-one-room-tokyo.saved.json"]
)
def test_what_the_interface_makes_of_a_draft_is_a_decision(name: str) -> None:
    draft = read("rent-one-room-tokyo.draft.json")
    model = ChoiceModel.model_validate(read(name))  # a decision file, version 2
    assert model.unconfirmed_inputs() == []

    # Nothing the problem file brought was lost or turned into the user's own on the way.
    assert model.problem is not None
    assert model.problem.model_dump() == draft["problem"]
    assert [d.model_dump() for d in model.dependencies] == draft["dependencies"]
    states: dict[str, str] = {}
    for criterion, before in zip(model.criteria, draft["criteria"], strict=True):
        assert criterion.from_problem == before["from_problem"] == criterion.id
        if criterion.anchors is not None:
            for side in ("bad", "good"):
                mark = getattr(criterion.anchors, side)
                assert isinstance(mark, SuggestedAnchor)
                assert mark.suggested == before["anchors"][side]["suggested"]
                assert mark.basis.model_dump() == before["anchors"][side]["basis"]
                states[f"{criterion.id}.{side}"] = mark.state
        else:
            assert isinstance(criterion.level_order, SuggestedOrder)
            assert criterion.level_order.suggested == before["level_order"]["suggested"]
            states[criterion.id] = criterion.level_order.state
    # What the interface's test did: changed one reference value, moved one level, and
    # confirmed everything else, one criterion at a time.
    assert states == {
        "rent.bad": "confirmed",
        "rent.good": "confirmed",
        "commute.bad": "confirmed",
        "commute.good": "confirmed",
        "area.bad": "confirmed",
        "area.good": "changed",
        "light": "confirmed",
        "noise": "changed",
    }
    by_id = {c.id: c for c in model.criteria}
    assert (by_id["area"].good, by_id["area"].anchors.good.suggested) == (35.0, 30.0)  # type: ignore[union-attr]
    assert [level.id for level in by_id["noise"].levels or []] == [
        "loud",
        "calm",
        "heard",
        "silent",
    ]
    assert [level.score for level in by_id["light"].levels or []] == [0.0, 3.0, 10.0]
    # A cell that holds a level followed its level's score; one cell is scored directly.
    assert model.scores["o1"]["light"].level == "fair"
    assert model.scores["o1"]["light"].central == 3.0
    assert model.scores["o3"]["light"].level is None
    assert model.weights.set_by_user is True

    result = solve_choice(model, samples=2_000)
    assert result.verdict.winner in {"o1", "o2", "o3"}
    assert "参照值的来历" in explain_choice(model, result)


def test_a_version_1_decision_comes_back_from_the_interface_computing_the_same() -> None:
    # The interface reads the repository's version 1 example and sends version 2. The engine
    # must make of it exactly what it makes of the file itself.
    sent = ChoiceModel.model_validate(read("rent-a-or-b.model.json"))
    original = load_model(ROOT / "examples" / "rent-a-or-b.json")
    assert sent.unconfirmed_inputs() == original.unconfirmed_inputs() == []
    assert solve_choice(sent).model_dump() == solve_choice(original).model_dump()
    assert explain_choice(sent, solve_choice(sent)) == explain_choice(
        original, solve_choice(original)
    )


def test_the_problem_page_data_is_what_the_service_answers(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    base = "http://127.0.0.1:8765"
    settings = Settings(
        data_dir=tmp_path, token="t", allowed_origins=frozenset({base}), static_dir=tmp_path / "x"
    )
    client = TestClient(create_app(settings), base_url=base, headers={"X-Quanheng-Token": "t"})
    data = (VALID / "rent-one-room-tokyo.problem.json").read_bytes()
    imported = client.post("/api/problems", content=data).json()["problem"]
    made = client.post(f"/api/problems/{imported['hash']}/decisions", json={"options": NAMES})
    detail = client.get(f"/api/problems/{imported['hash']}").json()
    # What differs from run to run is pinned, so the file can be compared.
    detail["summary"]["imported_at"] = "2026-12-01T00:00:00.000+00:00"
    assert [d["id"] for d in detail["decisions"]] == [made.json()["id"]]
    detail["decisions"][0].update(id="abcdef123456", updated_at="2026-12-01T00:00:00.000+00:00")
    text = json.dumps(detail, ensure_ascii=False, indent=2) + "\n"
    path = FILES / "rent-one-room-tokyo.problem-detail.json"
    if request.config.getoption("--update-golden"):
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text


def revise(problem: dict[str, Any]) -> None:
    """A second version of the rent example: one number, one reason and one level name differ."""
    problem["version"] = 2
    by_id = {c["id"]: c for c in problem["criteria"]}
    by_id["rent"]["input"]["bad"]["value"] = 120000
    by_id["commute"]["input"]["good"]["basis"]["reason"] += "（措辞改了）"
    by_id["noise"]["input"]["levels"][0]["label"] = "很吵"


@pytest.mark.parametrize("partly", [False, True], ids=["carried", "carried-partly"])
def test_the_answer_to_carrying_over_is_what_the_service_gives(
    tmp_path: Path, request: pytest.FixtureRequest, partly: bool
) -> None:
    base = "http://127.0.0.1:8765"
    settings = Settings(
        data_dir=tmp_path, token="t", allowed_origins=frozenset({base}), static_dir=tmp_path / "x"
    )
    client = TestClient(create_app(settings), base_url=base, headers={"X-Quanheng-Token": "t"})
    problem = json.loads((VALID / "rent-one-room-tokyo.problem.json").read_text(encoding="utf-8"))
    if partly:
        revise(problem)
    data = json.dumps(problem, ensure_ascii=False).encode("utf-8")
    imported = client.post("/api/problems", content=data).json()["problem"]
    # The file of last time stays in the library, so the two can be compared.
    client.post("/api/problems", content=(VALID / "rent-one-room-tokyo.problem.json").read_bytes())
    # The last decision is the file the interface saved: one reference value changed, one
    # order of levels moved, one level rescored, the weights set.
    last = client.post("/api/decisions", json={"model": read("rent-one-room-tokyo.saved.json")})
    answer = client.post(
        f"/api/problems/{imported['hash']}/decisions",
        json={
            "options": NAMES,
            "carry_over": {"id": last.json()["id"], "updated_at": last.json()["updated_at"]},
        },
    ).json()
    assert answer["carried_from"]["id"] == last.json()["id"]
    assert answer["carried_from"]["same_file"] is not partly
    assert answer["carried_from"]["file_at_hand"] is True

    draft = DecisionDraft.model_validate(answer["model"])
    assert len(missing(draft)) == 15  # every cell is still to be filled in
    waiting = {item["target"]: item["reason"] for item in answer["carried"] if not item["carried"]}
    carried = {item["target"]: item["reason"] for item in answer["carried"] if item["carried"]}
    if partly:
        assert waiting == {
            "criteria.rent.bad": "suggestion_differs",
            "criteria.commute.good": "basis_differs",
            "criteria.noise.level_order": "level_names_differ",
            "weights": "scales_differ",
        }
        assert draft.weights.set_by_user is False
    else:
        assert waiting == {}
        assert draft.weights.set_by_user is True
        assert carried["criteria.noise.level_order"] == "changed"
    assert carried["criteria.area.good"] == "changed"
    assert carried["criteria.light.level_order"] == "confirmed"

    # What differs from run to run is pinned, so the file can be compared.
    answer.update(id="abcdef123456", updated_at="2026-12-01T00:00:00.000+00:00")
    answer["carried_from"].update(id="fedcba654321", updated_at="2026-11-30T00:00:00.000+00:00")
    text = json.dumps(answer, ensure_ascii=False, indent=2) + "\n"
    path = FILES / f"rent-one-room-tokyo.{'carried-partly' if partly else 'carried'}.json"
    if request.config.getoption("--update-golden"):
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text


def test_the_result_page_data_is_what_the_service_answers(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    base = "http://127.0.0.1:8765"
    settings = Settings(
        data_dir=tmp_path, token="t", allowed_origins=frozenset({base}), static_dir=tmp_path / "x"
    )
    client = TestClient(create_app(settings), base_url=base, headers={"X-Quanheng-Token": "t"})
    example = json.loads((ROOT / "examples" / "rent-three-rooms.json").read_text(encoding="utf-8"))
    answer = client.post("/api/solve", json={"model": example}).json()
    answer["result"] = rounded_view(answer["result"])

    # The example's sentences about levels do not make its five nearest tipping points.
    # One of them is added here as the engine words it, so the interface's tests can try it.
    model = load_model(ROOT / "examples" / "rent-three-rooms.json")
    result = solve_choice(model)
    sentences = explain_sections(
        model,
        result.model_copy(
            update={
                "tipping_points": [
                    t for t in result.tipping_points if t.target == "scores.o1.noise"
                ]
            }
        ),
    )
    assert sentences.tipping is not None
    (line,) = sentences.tipping.items
    assert line == Line(
        text="如果 樱台 的“安静程度”是“关窗后还听得到”或更差，结论就会翻转（你选的是“关窗后安静”）",
        target="scores.o1.noise",
    )
    answer["level_line"] = line.model_dump()

    text = json.dumps(answer, ensure_ascii=False, indent=2) + "\n"
    # The engine's last line names the NumPy it ran on, and that differs between the Python
    # versions this is tested on. The file holds a version that no NumPy has.
    assert f"NumPy {numpy.__version__}" in text
    text = text.replace(f"NumPy {numpy.__version__}", "NumPy 0.0.0")
    path = FILES / "rent-three-rooms.solve.json"
    if request.config.getoption("--update-golden"):
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text
