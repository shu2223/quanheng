"""Files the engine and the interface hand to each other, pinned from both sides.

``tests/data/interface/*.draft.json`` is what `instantiate` builds from the kit's compliant
examples. This module writes those files (``pytest --update-golden``) and fails when one is
out of date; the interface's tests read them and show that it opens and saves them without
losing anything.

``*.model.json`` and ``*.saved.json`` go the other way. The interface's tests write them
(``npx vitest run -u`` in ``web/``): the first is what it sends to the engine after the draft
is filled in and confirmed, the second is the file it saves. This module shows that the
engine takes both for what they are, with every mark where the interface says it put it.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from quanheng.choice.explain import explain_choice
from quanheng.choice.model import ChoiceModel, SuggestedAnchor, SuggestedOrder
from quanheng.choice.solve import solve_choice
from quanheng.io import dump_text, load_model
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate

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
