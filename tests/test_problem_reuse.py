"""Carrying over from the last decision made from the same problem (design 9.7).

The property these tests guard: a value a problem file suggests never counts as confirmed
without an act of the person on that criterion. Carrying over is such an act only for what is
exactly what they confirmed last time; whatever differs stays waiting.
"""

import copy
import json
import random
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any, get_args

import pytest

from quanheng import zh
from quanheng.choice.draft import DecisionDraft, missing, to_model
from quanheng.choice.model import ChoiceModel, SuggestedAnchor, SuggestedOrder
from quanheng.choice.solve import solve_choice
from quanheng.errors import DraftIncompleteError, UnconfirmedInputError
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate
from quanheng.problem.model import ProblemFile
from quanheng.problem.reuse import (
    Carried,
    Reason,
    carry_over,
    complete,
    pick_previous,
    preview,
)

Edit = Callable[[dict[str, Any]], None]


def loaded(problem: dict[str, Any]) -> ProblemFile:
    file, report = load_bytes(json.dumps(problem, ensure_ascii=False).encode("utf-8"))
    assert file is not None, report.findings
    return file


# The fresh drafts made below, by id, with the problem file each was made from.
DRAFTED: dict[int, tuple[DecisionDraft, ProblemFile]] = {}


def draft_of(problem: dict[str, Any], names: tuple[str, ...] = ("甲", "乙")) -> DecisionDraft:
    file = loaded(problem)
    draft = instantiate(file, content_hash(file), list(names))
    DRAFTED[id(draft)] = (draft, file)
    return draft


@pytest.fixture(autouse=True)
def every_list_is_the_one_shown_beforehand(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Wherever a test below carries over into a fresh draft, its list is the preview's.

    The problem's page shows `preview` before the user agrees and before any candidate is
    named; the decision made then lists what `carry_over` did. In every case these tests
    make, the two are one list.
    """
    real = carry_over

    def checked(
        draft: DecisionDraft, previous: ChoiceModel, files: Iterable[ProblemFile] = ()
    ) -> tuple[DecisionDraft, list[Carried]]:
        files = list(files)
        result = real(draft, previous, files)
        made = DRAFTED.get(id(draft))
        if made is not None and made[0] is draft:
            assert preview(made[1], content_hash(made[1]), previous, files) == result[1]
        return result

    monkeypatch.setattr(sys.modules[__name__], "carry_over", checked)
    yield
    DRAFTED.clear()


def carry(
    now: dict[str, Any], previous: ChoiceModel, then: dict[str, Any]
) -> tuple[DecisionDraft, list[Carried]]:
    """Carry over into a new draft of `now`, with the file `previous` was made from at hand."""
    return carry_over(draft_of(now), previous, files=[loaded(now), loaded(then)])


def fill(data: dict[str, Any]) -> None:
    """A number in every cell: halfway between the reference values, or the best level."""
    for row in data["scores"].values():
        for criterion in data["criteria"]:
            cell = row[criterion["id"]]
            if criterion["levels"] is None:
                middle = (criterion["bad"] + criterion["good"]) / 2
                cell["value"] = {"kind": "exact", "value": middle}
            else:
                level = criterion["levels"][-1]
                cell["value"] = {"kind": "exact", "value": level["score"]}
                cell["level"] = level["id"]


def confirm(data: dict[str, Any]) -> None:
    for criterion in data["criteria"]:
        for mark in (criterion["anchors"] or {}).values():
            if mark["origin"] == "problem" and mark["state"] == "unconfirmed":
                mark["state"] = "confirmed"
        order = criterion["level_order"]
        if order is not None and order["origin"] == "problem" and order["state"] == "unconfirmed":
            order["state"] = "confirmed"


def finished(problem: dict[str, Any], *edits: Edit) -> ChoiceModel:
    """A decision made from `problem`, filled in and confirmed, then edited as the user might."""
    data = draft_of(problem).model_dump(mode="json")
    fill(data)
    confirm(data)
    for edit in edits:
        edit(data)
    return ChoiceModel.model_validate(data)


def criterion(data: dict[str, Any], criterion_id: str) -> dict[str, Any]:
    found: dict[str, Any] = next(c for c in data["criteria"] if c["id"] == criterion_id)
    return found


def set_weights(data: dict[str, Any]) -> None:
    data["weights"] = {
        "values": {c["id"]: 10.0 * (i + 1) for i, c in enumerate(data["criteria"])},
        "certainty": "high",
        "consistency_ratio": 0.2,
        "set_by_user": True,
    }


def change_good_rent(data: dict[str, Any]) -> None:
    rent = criterion(data, "rent")
    rent["good"] = 65000.0
    rent["anchors"]["good"]["state"] = "changed"


def rescore_light(data: dict[str, Any]) -> None:
    criterion(data, "light")["levels"][1]["score"] = 3.0
    for row in data["scores"].values():
        if row["light"]["level"] == "fair":
            row["light"]["value"]["value"] = 3.0


def by_target(carried: list[Carried]) -> dict[str, Carried]:
    assert len({item.target for item in carried}) == len(carried)
    return {item.target: item for item in carried}


def outcome(carried: list[Carried]) -> dict[str, tuple[bool, str]]:
    return {item.target: (item.carried, item.reason) for item in carried}


def states(draft: DecisionDraft) -> dict[str, str]:
    found: dict[str, str] = {}
    for c in draft.criteria:
        if c.anchors is not None:
            for side in ("bad", "good"):
                mark = getattr(c.anchors, side)
                found[f"criteria.{c.id}.{side}"] = getattr(mark, "state", "user")
        elif c.level_order is not None:
            found[f"criteria.{c.id}.level_order"] = getattr(c.level_order, "state", "user")
    return found


ALL_CARRIED = {
    "criteria.rent.bad": (True, "confirmed"),
    "criteria.rent.good": (True, "confirmed"),
    "criteria.light.level_order": (True, "confirmed"),
    "weights": (True, "weights"),
}


# ---- 设计第 12 节"复用"的六种情况 ----


def test_same_content_carries_everything_the_user_settled(problem_dict: dict[str, Any]) -> None:
    previous = finished(problem_dict, set_weights, rescore_light)
    draft, carried = carry_over(draft_of(problem_dict, ("丙", "丁", "戊")), previous)

    assert outcome(carried) == ALL_CARRIED
    assert states(draft) == {
        "criteria.rent.bad": "confirmed",
        "criteria.rent.good": "confirmed",
        "criteria.light.level_order": "confirmed",
    }
    rent, light = draft.criteria
    assert (rent.bad, rent.good) == (110000.0, 70000.0)
    assert [(level.id, level.score) for level in light.levels or []] == [
        ("dark", 0.0),
        ("fair", 3.0),  # the score in between is the user's preference, and it came along
        ("bright", 10.0),
    ]
    assert draft.weights == previous.weights
    assert draft.weights.set_by_user is True and draft.weights.certainty == "high"
    assert draft.weights.consistency_ratio == 0.2
    # The candidates and their numbers are this decision's own.
    assert [o.name for o in draft.options] == ["丙", "丁", "戊"]
    assert len(missing(draft)) == 6
    assert [item.text for item in carried] == [
        "“房租”的“差”：沿用上次确认的 110,000 日元/月",
        "“房租”的“好”：沿用上次确认的 70,000 日元/月",
        "“采光”的档位：沿用上次确认的顺序（白天也要开灯 → 阴天要开灯 → 全天明亮）"
        "和各档的分数（0、3、10）",
        "权重：沿用上次你设定的权重和把握程度",
    ]


def test_a_changed_suggestion_waits_and_the_other_side_is_judged_on_its_own(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, set_weights)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2
    newer["criteria"][0]["input"]["bad"]["value"] = 120000

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried) == {
        "criteria.rent.bad": (False, "suggestion_differs"),
        "criteria.rent.good": (True, "confirmed"),
        "criteria.light.level_order": (True, "confirmed"),
        # The weights were set for the step from 110,000 to 70,000, which is not this one.
        "weights": (False, "scales_differ"),
    }
    assert states(draft)["criteria.rent.bad"] == "unconfirmed"
    assert states(draft)["criteria.rent.good"] == "confirmed"
    assert draft.criteria[0].bad == 120000.0
    assert draft.weights == draft_of(newer).weights
    said = by_target(carried)
    assert said["criteria.rent.bad"].text == (
        "“房租”的“差”没有沿用，要重新确认："
        "问题文件这次建议的是 120,000 日元/月，上次建议的是 110,000 日元/月"
    )
    assert said["weights"].text == (
        "权重没有沿用，从默认值开始：“房租”和上次不完全一样"
        "（参照值、档位、名称、单位或问题文件的说明有不同），而权重是照上次的设的"
    )


def test_changed_levels_wait_and_start_from_equal_steps(problem_dict: dict[str, Any]) -> None:
    previous = finished(problem_dict, set_weights, rescore_light)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2
    newer["criteria"][1]["input"]["levels"].insert(2, {"id": "good", "label": "晴天明亮"})

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried) == {
        "criteria.rent.bad": (True, "confirmed"),
        "criteria.rent.good": (True, "confirmed"),
        "criteria.light.level_order": (False, "levels_differ"),
        "weights": (False, "scales_differ"),
    }
    assert states(draft)["criteria.light.level_order"] == "unconfirmed"
    assert draft.criteria[1] == draft_of(newer).criteria[1]  # equal steps, nothing of last time
    assert by_target(carried)["criteria.light.level_order"].text == (
        "“采光”的档位顺序没有沿用，要重新确认："
        "档位和上次不同（上次问题文件给的是 白天也要开灯 → 阴天要开灯 → 全天明亮）"
    )


def test_a_criterion_added_to_the_file_waits_and_the_weights_start_over(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, set_weights)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2
    added = copy.deepcopy(newer["criteria"][0])
    added.update(id="deposit", name="押金")
    del added["input"]["typical"]
    newer["criteria"].append(added)

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried) == {
        "criteria.rent.bad": (True, "confirmed"),
        "criteria.rent.good": (True, "confirmed"),
        "criteria.light.level_order": (True, "confirmed"),
        "criteria.deposit": (False, "absent"),
        "weights": (False, "criteria_differ"),
    }
    assert states(draft)["criteria.deposit.bad"] == "unconfirmed"
    assert states(draft)["criteria.deposit.good"] == "unconfirmed"
    assert draft.weights.set_by_user is False
    assert set(draft.weights.values.values()) == {50.0}


def test_a_criterion_removed_from_the_file_is_simply_not_there(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, set_weights)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2
    del newer["criteria"][1]
    newer["dependencies"] = []

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried) == {
        "criteria.rent.bad": (True, "confirmed"),
        "criteria.rent.good": (True, "confirmed"),
        "weights": (False, "criteria_differ"),
    }
    assert [c.id for c in draft.criteria] == ["rent"]


def test_weights_that_were_never_set_are_not_carried(problem_dict: dict[str, Any]) -> None:
    def defaults_that_look_set(data: dict[str, Any]) -> None:
        data["weights"]["values"] = {"rent": 80.0, "light": 20.0}  # set_by_user stays false

    previous = finished(problem_dict, defaults_that_look_set)
    draft, carried = carry_over(draft_of(problem_dict), previous)

    assert outcome(carried)["weights"] == (False, "weights_default")
    assert draft.weights == draft_of(problem_dict).weights
    assert by_target(carried)["weights"].text == (
        "权重没有沿用，从默认值开始：上次的权重没有设定过，用的是默认值"
    )


@dataclass(frozen=True)
class Saved:
    id: str
    updated_at: str
    model: dict[str, Any]


def saved(decision_id: str, when: str, model: ChoiceModel | dict[str, Any]) -> Saved:
    data = model if isinstance(model, dict) else model.model_dump(mode="json")
    return Saved(id=decision_id, updated_at=when, model=data)


def test_a_decision_that_is_not_finished_is_never_the_one_to_carry_over_from(
    problem_dict: dict[str, Any],
) -> None:
    whole = finished(problem_dict).model_dump(mode="json")

    empty_cells = draft_of(problem_dict).model_dump(mode="json")
    confirm(empty_cells)

    one_waiting = copy.deepcopy(whole)
    criterion(one_waiting, "rent")["anchors"]["good"]["state"] = "unconfirmed"

    order_waiting = copy.deepcopy(whole)
    criterion(order_waiting, "light")["level_order"]["state"] = "unconfirmed"

    cell_waiting = copy.deepcopy(whole)
    cell_waiting["scores"]["o1"]["rent"] = {
        "value": {"kind": "exact", "value": 90000.0},
        "source": {"type": "imported", "file": "market.csv", "location": "B2"},
        "confirmed": False,
    }
    # A decision the engine takes, in which one cell waits: not a broken file.
    assert ChoiceModel.model_validate(cell_waiting).unconfirmed_inputs() == ["scores.o1.rent"]
    assert ChoiceModel.model_validate(one_waiting).unconfirmed_inputs() == ["criteria.rent.good"]

    broken = copy.deepcopy(whole)
    del criterion(broken, "rent")["anchors"]

    other = copy.deepcopy(whole)
    other["problem"]["id"] = "another-problem"

    no_problem = {"schema_version": 1, "title": "手写的", "options": []}

    unfinished = [
        saved("aaaaaaaaaaa1", "2026-12-01T10:00:00.000+00:00", empty_cells),
        saved("aaaaaaaaaaa2", "2026-12-01T10:00:01.000+00:00", one_waiting),
        saved("aaaaaaaaaaa3", "2026-12-01T10:00:02.000+00:00", order_waiting),
        saved("aaaaaaaaaaa4", "2026-12-01T10:00:03.000+00:00", cell_waiting),
        saved("aaaaaaaaaaa5", "2026-12-01T10:00:04.000+00:00", broken),
        saved("aaaaaaaaaaa6", "2026-12-01T10:00:05.000+00:00", other),
        saved("aaaaaaaaaaa7", "2026-12-01T10:00:06.000+00:00", no_problem),
        saved("aaaaaaaaaaa8", "2026-12-01T10:00:07.000+00:00", {"problem": "rent-one-room-tokyo"}),
        saved("aaaaaaaaaaa9", "2026-12-01T10:00:08.000+00:00", {"problem": {"id": ["x"]}}),
    ]
    assert [complete(s.model) for s in unfinished[:5]] == [None] * 5
    # A name with a character no file can hold as text (a lone surrogate, written as an
    # escape in a file placed by hand): nothing of it could be shown, so it is not offered.
    garbled = copy.deepcopy(whole)
    garbled["options"][0]["name"] = "甲\udfff"
    assert ChoiceModel.model_validate(garbled).unconfirmed_inputs() == []
    assert complete(garbled) is None
    unfinished.append(saved("aaaaaaaaaaab", "2026-12-01T10:00:09.000+00:00", garbled))
    not_an_object: Any = ["not", "an", "object"]
    unfinished.append(Saved("aaaaaaaaaaac", "2026-12-01T10:00:10.000+00:00", not_an_object))
    assert complete(["not", "an", "object"]) is None and complete(None) is None
    assert pick_previous(unfinished, "rent-one-room-tokyo") is None
    assert pick_previous([], "rent-one-room-tokyo") is None

    # An older finished one is found behind all of them, wherever it stands in the list.
    old = saved("bbbbbbbbbbbb", "2026-11-30T09:00:00.000+00:00", whole)
    for decisions in ([old, *unfinished], [*unfinished, old]):
        assert pick_previous(decisions, "rent-one-room-tokyo") is old
    assert pick_previous([old], "rent-one-room") is None


# ---- 计划点名的两条 ----


def test_a_value_the_user_changed_last_time_arrives_as_changed(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, change_good_rent)
    draft, carried = carry_over(draft_of(problem_dict), previous)

    rent = draft.criteria[0]
    assert rent.good == 65000.0
    assert isinstance(rent.anchors.good, SuggestedAnchor)  # type: ignore[union-attr]
    assert rent.anchors.good.state == "changed"  # type: ignore[union-attr]
    assert rent.anchors.good.suggested == 70000.0  # type: ignore[union-attr]
    assert outcome(carried)["criteria.rent.good"] == (True, "changed")
    assert by_target(carried)["criteria.rent.good"].text == (
        "“房租”的“好”：沿用上次你改成的 65,000 日元/月（问题文件建议的是 70,000 日元/月）"
    )


def test_a_carried_draft_still_needs_its_numbers(problem_dict: dict[str, Any]) -> None:
    previous = finished(problem_dict, set_weights)
    draft, carried = carry_over(draft_of(problem_dict), previous)
    assert all(item.carried for item in carried)

    with pytest.raises(DraftIncompleteError) as gaps:
        to_model(draft)
    assert gaps.value.missing == [
        "scores.o1.rent",
        "scores.o1.light",
        "scores.o2.rent",
        "scores.o2.light",
    ]
    data = draft.model_dump(mode="json")
    fill(data)
    data["scores"]["o2"]["rent"]["value"]["value"] = 100000.0
    model = to_model(DecisionDraft.model_validate(data))
    assert model.unconfirmed_inputs() == []
    assert solve_choice(model, samples=1_000).verdict.winner == "o1"


def test_what_was_not_carried_still_stops_the_engine(problem_dict: dict[str, Any]) -> None:
    previous = finished(problem_dict)
    newer = copy.deepcopy(problem_dict)
    newer["criteria"][0]["input"]["good"]["basis"]["reason"] = "常见范围的下端，取整。"
    draft, carried = carry(newer, previous, problem_dict)

    data = draft.model_dump(mode="json")
    fill(data)
    model = to_model(DecisionDraft.model_validate(data))
    assert model.unconfirmed_inputs() == ["criteria.rent.good"]
    with pytest.raises(UnconfirmedInputError):
        solve_choice(model, samples=1_000)
    assert outcome(carried)["criteria.rent.good"] == (False, "basis_differs")


# ---- 只有依据不同、改过名的准则、手改过的上一次 ----


@pytest.mark.parametrize(
    "edit",
    [
        lambda basis: basis.update(reason="接近常见范围的上端。 "),  # a space at the end
        lambda basis: basis.update(quotes=[]),
        lambda basis: basis["quotes"][0].update(text="一居室的月租金多在 7 万至 13 万日元之间。"),
        lambda basis: basis["quotes"].append(dict(basis["quotes"][0])),
    ],
    ids=["reason", "no-quotes", "quote-text", "quote-twice"],
)
def test_a_basis_that_differs_in_anything_makes_the_value_wait(
    problem_dict: dict[str, Any], edit: Edit
) -> None:
    previous = finished(problem_dict)
    newer = copy.deepcopy(problem_dict)
    edit(newer["criteria"][0]["input"]["bad"]["basis"])

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried)["criteria.rent.bad"] == (False, "basis_differs")
    assert outcome(carried)["criteria.rent.good"] == (True, "confirmed")
    assert states(draft)["criteria.rent.bad"] == "unconfirmed"
    # The number is the same, so the weights still mean what they meant.
    assert draft.criteria[0].bad == previous.criteria[0].bad


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "（虚构）东京 23 区一居室租金统计 2026"),
        ("accessed", "2026-11-30"),
        ("url", "https://example.org/rent-2027"),
        ("publisher", "某统计机构"),
    ],
)
def test_a_source_that_differs_makes_the_values_quoting_it_wait(
    problem_dict: dict[str, Any], field: str, value: str
) -> None:
    previous = finished(problem_dict)
    newer = copy.deepcopy(problem_dict)
    newer["sources"][0][field] = value
    newer["authoring"]["created"] = "2026-12-01"

    _, carried = carry(newer, previous, problem_dict)

    assert outcome(carried)["criteria.rent.bad"] == (False, "basis_differs")  # quotes s1
    assert outcome(carried)["criteria.rent.good"] == (True, "confirmed")  # quotes nothing


def test_a_criterion_the_user_renamed_is_their_own_and_gives_nothing(
    problem_dict: dict[str, Any],
) -> None:
    def rename(data: dict[str, Any]) -> None:
        # What the interface does on the first change of a name or a unit (design 9.6).
        criterion(data, "rent").update(name="月租", from_problem=None)

    previous = finished(problem_dict, set_weights, rename)
    draft, carried = carry_over(draft_of(problem_dict), previous)

    assert outcome(carried) == {
        "criteria.rent": (False, "absent"),
        "criteria.light.level_order": (True, "confirmed"),
        "weights": (False, "scales_differ"),
    }
    assert draft.criteria[0] == draft_of(problem_dict).criteria[0]
    assert by_target(carried)["criteria.rent"].text == (
        "“房租”没有沿用，要重新确认：上次的决策里没有这条出自问题文件的准则"
        "（它是这次新加的，或者上次被删掉了、改过名称或单位）"
    )


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (lambda c: c.update(name="租金"), "text_differs"),
        (lambda c: c.update(unit="万日元/月"), "text_differs"),
        (lambda c: c["anchors"].update(bad={"origin": "user"}), "no_record"),
        (lambda c: c["anchors"]["bad"].update(state="unconfirmed"), "was_unconfirmed"),
        (lambda c: c["anchors"]["bad"].update(suggested=100000.0, state="changed"), "differs"),
    ],
    ids=["name", "unit", "by-user", "unconfirmed", "other-suggestion"],
)
def test_a_previous_decision_edited_by_hand_gives_only_what_matches(
    problem_dict: dict[str, Any], edit: Edit, reason: str
) -> None:
    previous = finished(problem_dict, set_weights, lambda data: edit(criterion(data, "rent")))
    draft, carried = carry_over(draft_of(problem_dict), previous)

    found = outcome(carried)
    if reason == "text_differs":
        assert found["criteria.rent"] == (False, "text_differs")
        assert "criteria.rent.bad" not in found and "criteria.rent.good" not in found
        assert states(draft)["criteria.rent.good"] == "unconfirmed"
    else:
        expected = "suggestion_differs" if reason == "differs" else reason
        assert found["criteria.rent.bad"] == (False, expected)
        assert found["criteria.rent.good"] == (True, "confirmed")
    assert states(draft)["criteria.rent.bad"] == "unconfirmed"
    assert draft.criteria[0].bad == 110000.0


def test_two_criteria_that_claim_the_same_place_give_nothing(
    problem_dict: dict[str, Any],
) -> None:
    def twice(data: dict[str, Any]) -> None:
        copy_of = copy.deepcopy(criterion(data, "rent"))
        copy_of["id"] = "rent2"
        copy_of["bad"] = 1.0
        copy_of["anchors"]["bad"]["state"] = "changed"
        data["criteria"].append(copy_of)
        for row in data["scores"].values():
            row["rent2"] = copy.deepcopy(row["rent"])
        data["weights"]["values"]["rent2"] = 50.0

    previous = finished(problem_dict, twice)
    draft, carried = carry_over(draft_of(problem_dict), previous)
    assert outcome(carried)["criteria.rent"] == (False, "ambiguous")
    assert draft.criteria[0] == draft_of(problem_dict).criteria[0]


def test_a_criterion_that_changed_its_kind_gives_nothing(problem_dict: dict[str, Any]) -> None:
    newer = copy.deepcopy(problem_dict)
    newer["criteria"][1]["input"] = copy.deepcopy(newer["criteria"][0]["input"])
    newer["criteria"][1]["input"]["unit"] = ""
    del newer["criteria"][1]["input"]["typical"]
    previous = finished(problem_dict)

    draft, carried = carry(newer, previous, problem_dict)
    assert outcome(carried)["criteria.light"] == (False, "kind_differs")
    assert states(draft)["criteria.light.bad"] == "unconfirmed"

    # And the other way round.
    back, carried_back = carry(problem_dict, finished(newer), newer)
    assert outcome(carried_back)["criteria.light"] == (False, "kind_differs")
    assert states(back)["criteria.light.level_order"] == "unconfirmed"


# ---- 问题文件对准则的说明：决策文件里没有，要两份文件都在手边才比得出 ----


@pytest.mark.parametrize(
    ("field", "text"),
    [
        ("definition", "一年里付给房东的全部费用，含水电和网费。"),
        ("why", "租期内每个月都要付，而且会涨。"),
        ("how_to_get", "只看房源页面上的租金一项。"),
    ],
)
def test_a_criterion_the_file_now_defines_differently_gives_nothing(
    problem_dict: dict[str, Any], field: str, text: str
) -> None:
    # The suggestion and its basis are the same to the letter. What the number stands for
    # is not, and what the user confirmed was a number for the old meaning.
    previous = finished(problem_dict, set_weights, change_good_rent)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2
    newer["criteria"][0][field] = text

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried) == {
        "criteria.rent": (False, "notes_differ"),
        "criteria.light.level_order": (True, "confirmed"),
        # The weight of "rent" was given for what "rent" meant.
        "weights": (False, "scales_differ"),
    }
    assert draft.criteria[0] == draft_of(newer).criteria[0]
    assert by_target(carried)["criteria.rent"].text == (
        "“房租”没有沿用，要重新确认：问题文件对它的说明和上次不同"
        "（定义、为什么要比、怎么取数，或者某一档的说明）"
    )


def test_levels_the_file_now_describes_differently_wait(problem_dict: dict[str, Any]) -> None:
    older = copy.deepcopy(problem_dict)
    for level, text in zip(
        older["criteria"][1]["input"]["levels"], ["暗", "一般", "亮"], strict=True
    ):
        level["description"] = text
    previous = finished(older, set_weights, rescore_light)
    newer = copy.deepcopy(older)
    # Same ids, same names, same order: but each level now describes the opposite.
    for level, text in zip(
        newer["criteria"][1]["input"]["levels"], ["亮", "一般", "暗"], strict=True
    ):
        level["description"] = text

    draft, carried = carry(newer, previous, older)

    assert outcome(carried) == {
        "criteria.rent.bad": (True, "confirmed"),
        "criteria.rent.good": (True, "confirmed"),
        "criteria.light": (False, "notes_differ"),
        "weights": (False, "scales_differ"),
    }
    assert states(draft)["criteria.light.level_order"] == "unconfirmed"
    assert draft.criteria[1] == draft_of(newer).criteria[1]


def test_what_the_file_says_elsewhere_does_not_make_a_criterion_wait(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, set_weights)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2
    newer["summary"] += "（改了一处错字）"
    newer["scope"]["assumptions"].append("不考虑搬家费")
    newer["excluded"] = []
    newer["criteria"][0]["input"]["typical"]["high"] = 130000
    newer["criteria"][0]["input"]["usually_uncertain"] = True
    newer["sources"].append(
        {
            "id": "s2",
            "title": "另一份资料",
            "url": "https://example.org/2",
            "accessed": "2026-11-29",
        }
    )

    _, carried = carry(newer, previous, problem_dict)
    assert outcome(carried) == ALL_CARRIED


def test_without_the_file_of_last_time_nothing_of_another_file_is_carried(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, set_weights)
    newer = copy.deepcopy(problem_dict)
    newer["version"] = 2  # nothing else differs, but that cannot be known without the old file
    nothing = {
        "criteria.rent": (False, "file_gone"),
        "criteria.light": (False, "file_gone"),
        "weights": (False, "scales_differ"),
    }
    unrelated = copy.deepcopy(problem_dict)
    unrelated["title"] = "另一份文件"
    for files in (
        [],
        [loaded(newer)],
        [loaded(problem_dict)],
        [loaded(newer), loaded(unrelated)],  # a file that is not the one the decision names
    ):
        draft, carried = carry_over(draft_of(newer), previous, files=files)
        assert outcome(carried) == nothing
        assert draft == draft_of(newer)
    assert by_target(carried)["criteria.rent"].text == (
        "“房租”没有沿用，要重新确认：上次用的是这个问题的另一份文件，"
        "那份文件已经不在问题库里，没法知道它对这条准则的说明有没有变"
    )
    # With both at hand everything comes along; and the same file needs neither.
    assert outcome(carry(newer, previous, problem_dict)[1]) == ALL_CARRIED
    assert outcome(carry_over(draft_of(problem_dict), previous)[1]) == ALL_CARRIED


# ---- 档位 ----


def reorder_light(data: dict[str, Any]) -> None:
    light = criterion(data, "light")
    dark, fair, bright = light["levels"]
    light["levels"] = [{**fair, "score": 0.0}, {**dark, "score": 4.0}, {**bright, "score": 10.0}]
    light["level_order"]["state"] = "changed"
    for row in data["scores"].values():
        row["light"]["value"]["value"] = 10.0
        row["light"]["level"] = "bright"


def test_an_order_the_user_moved_arrives_as_they_left_it(problem_dict: dict[str, Any]) -> None:
    previous = finished(problem_dict, reorder_light)
    draft, carried = carry_over(draft_of(problem_dict), previous)

    light = draft.criteria[1]
    assert [(level.id, level.score) for level in light.levels or []] == [
        ("fair", 0.0),
        ("dark", 4.0),
        ("bright", 10.0),
    ]
    assert isinstance(light.level_order, SuggestedOrder)
    assert light.level_order.state == "changed"
    assert light.level_order.suggested == ["dark", "fair", "bright"]
    assert outcome(carried)["criteria.light.level_order"] == (True, "changed")
    assert by_target(carried)["criteria.light.level_order"].text == (
        "“采光”的档位：沿用上次你调整过的顺序（阴天要开灯 → 白天也要开灯 → 全天明亮）"
        "和各档的分数（0、4、10）"
    )


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (lambda levels: levels.reverse(), "levels_differ"),
        (lambda levels: levels[0].update(id="dim"), "levels_differ"),
        (lambda levels: levels.pop(1), "levels_differ"),
        (lambda levels: levels[0].update(label="整天都暗"), "level_names_differ"),
    ],
    ids=["order", "id", "fewer", "label"],
)
def test_levels_that_differ_in_anything_wait(
    problem_dict: dict[str, Any], edit: Edit, reason: str
) -> None:
    previous = finished(problem_dict, rescore_light)
    newer = copy.deepcopy(problem_dict)
    edit(newer["criteria"][1]["input"]["levels"])

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried)["criteria.light.level_order"] == (False, reason)
    assert draft.criteria[1] == draft_of(newer).criteria[1]


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        (lambda c: c.update(level_order={"origin": "user"}), "no_record"),
        (lambda c: c["level_order"].update(state="unconfirmed"), "was_unconfirmed"),
        (
            lambda c: (
                c["levels"][1].update(id="other"),
                c["level_order"].update(state="changed"),
            ),
            "levels_differ",
        ),
    ],
    ids=["by-user", "unconfirmed", "other-levels"],
)
def test_a_previous_order_edited_by_hand_gives_only_what_matches(
    problem_dict: dict[str, Any], edit: Edit, reason: str
) -> None:
    def apply(data: dict[str, Any]) -> None:
        edit(criterion(data, "light"))
        for row in data["scores"].values():
            row["light"] = {"value": {"kind": "exact", "value": 10.0}, "level": "bright"}

    previous = finished(problem_dict, apply)
    draft, carried = carry_over(draft_of(problem_dict), previous)
    assert outcome(carried)["criteria.light.level_order"] == (False, reason)
    assert draft.criteria[1] == draft_of(problem_dict).criteria[1]


# ---- 只沿用一边时，方向不能变 ----


@pytest.mark.parametrize("moved_to", [90000.0, 95000.0], ids=["equal", "flipped"])
def test_one_side_alone_is_not_carried_when_it_would_turn_the_scale_round(
    problem_dict: dict[str, Any], moved_to: float
) -> None:
    def raise_good(data: dict[str, Any]) -> None:
        rent = criterion(data, "rent")
        rent["good"] = moved_to
        rent["anchors"]["good"]["state"] = "changed"

    previous = finished(problem_dict, raise_good)
    # This time the file suggests another "bad", so only "good" could come along. Next to
    # the new "bad", last time's "good" would say that a higher rent is the better one.
    newer = copy.deepcopy(problem_dict)
    newer["criteria"][0]["input"]["bad"]["value"] = 90000

    draft, carried = carry(newer, previous, problem_dict)

    assert outcome(carried)["criteria.rent.bad"] == (False, "suggestion_differs")
    assert draft.criteria[0] == draft_of(newer).criteria[0]
    said = by_target(carried)["criteria.rent.good"]
    if moved_to == 90000.0:
        assert (said.carried, said.reason) == (False, "would_equal")
        assert said.text == (
            "“房租”的“好”没有沿用，要重新确认：上次你把它改成了 90,000 日元/月，"
            "这次另一个参照值也是 90,000 日元/月，两个值一样，就分不出好坏了"
        )
    else:
        assert (said.carried, said.reason) == (False, "would_flip")
        assert said.text == (
            "“房租”的“好”没有沿用，要重新确认：上次你把它改成了 95,000 日元/月，"
            "这次另一个参照值是 90,000 日元/月，两个放在一起，好坏的方向就和问题文件说的不一样了"
        )


def test_both_sides_together_arrive_as_the_user_left_them(problem_dict: dict[str, Any]) -> None:
    def both(data: dict[str, Any]) -> None:
        rent = criterion(data, "rent")
        rent.update(bad=100000.0, good=50000.0)
        rent["anchors"]["bad"]["state"] = "changed"
        rent["anchors"]["good"]["state"] = "changed"

    draft, carried = carry_over(draft_of(problem_dict), finished(problem_dict, both, set_weights))
    assert (draft.criteria[0].bad, draft.criteria[0].good) == (100000.0, 50000.0)
    assert outcome(carried) == {
        "criteria.rent.bad": (True, "changed"),
        "criteria.rent.good": (True, "changed"),
        "criteria.light.level_order": (True, "confirmed"),
        "weights": (True, "weights"),
    }


def test_the_direction_is_judged_without_arithmetic_that_can_fail(
    problem_dict: dict[str, Any],
) -> None:
    def scale(bad: float, good: float) -> dict[str, Any]:
        problem = copy.deepcopy(problem_dict)
        number = problem["criteria"][0]["input"]
        number["bad"]["value"], number["good"]["value"] = bad, good
        del number["typical"]
        problem["constraints"] = []
        return problem

    # A scale so short that a product of two differences would vanish.
    tiny = scale(0.0, 1e-200)
    reworded = copy.deepcopy(tiny)
    reworded["criteria"][0]["input"]["good"]["basis"]["reason"] = "换了个说法。"
    _, carried = carry(reworded, finished(tiny), tiny)
    assert outcome(carried)["criteria.rent.bad"] == (True, "confirmed")
    assert outcome(carried)["criteria.rent.good"] == (False, "basis_differs")
    assert by_target(carried)["criteria.rent.bad"].text == "“房租”的“差”：沿用上次确认的 0 日元/月"

    # And the largest numbers a file may hold.
    wide = scale(-1e15, 1e15)
    reworded = copy.deepcopy(wide)
    reworded["criteria"][0]["input"]["good"]["basis"]["reason"] = "换了个说法。"
    draft, carried = carry(reworded, finished(wide), wide)
    assert outcome(carried)["criteria.rent.bad"] == (True, "confirmed")
    assert by_target(carried)["criteria.rent.bad"].text == (
        "“房租”的“差”：沿用上次确认的 -1,000,000,000,000,000 日元/月"
    )
    assert (draft.criteria[0].bad, draft.criteria[0].good) == (-1e15, 1e15)


def test_the_scores_of_levels_are_written_as_the_engine_writes_numbers(
    problem_dict: dict[str, Any],
) -> None:
    four = copy.deepcopy(problem_dict)
    four["criteria"][1]["input"]["levels"].insert(2, {"id": "good", "label": "晴天明亮"})
    _, carried = carry_over(draft_of(four), finished(four))
    assert by_target(carried)["criteria.light.level_order"].text.endswith(
        "和各档的分数（0、3.333、6.667、10）"
    )


def test_levels_last_time_had_no_names_for_are_not_listed_by_their_ids(
    problem_dict: dict[str, Any],
) -> None:
    def other_suggestion(data: dict[str, Any]) -> None:
        order = criterion(data, "light")["level_order"]
        order.update(suggested=["dark", "gone", "bright"], state="changed")

    _, carried = carry_over(draft_of(problem_dict), finished(problem_dict, other_suggestion))
    assert by_target(carried)["criteria.light.level_order"].text == (
        "“采光”的档位顺序没有沿用，要重新确认：档位和上次不同"
    )


# ---- 权重 ----


def test_weights_come_with_their_record(problem_dict: dict[str, Any]) -> None:
    def pairwise(data: dict[str, Any]) -> None:
        data["weights"] = {
            "values": {"rent": 0.75, "light": 0.25},
            "certainty": "low",
            "consistency_ratio": 0.0,
            "pairwise": [{"a": "rent", "b": "light", "ratio": 3.0}],
            "set_by_user": True,
        }

    previous = finished(problem_dict, pairwise)
    draft, carried = carry_over(draft_of(problem_dict), previous)
    assert draft.weights.model_dump() == previous.weights.model_dump()
    # The record of the comparisons comes along, and the list says so.
    assert carried[-1].text == "权重：沿用上次你设定的权重和把握程度，连同两两比较的记录"


def test_weights_are_not_carried_onto_a_scale_they_were_not_set_for(
    problem_dict: dict[str, Any],
) -> None:
    # Last time the user moved "good" to 65,000 and set the weights for that step. This time
    # the file words its reason differently, so the value waits at the suggested 70,000.
    previous = finished(problem_dict, change_good_rent, set_weights)
    newer = copy.deepcopy(problem_dict)
    newer["criteria"][0]["input"]["good"]["basis"]["reason"] = "常见范围的下端，取整。"

    draft, carried = carry(newer, previous, problem_dict)
    assert outcome(carried)["criteria.rent.good"] == (False, "basis_differs")
    assert outcome(carried)["weights"] == (False, "scales_differ")
    assert draft.weights.set_by_user is False


def test_weights_need_the_same_criteria_and_not_only_the_same_ids(
    problem_dict: dict[str, Any],
) -> None:
    def own_criterion_under_the_old_id(data: dict[str, Any]) -> None:
        # The user's own criterion, which happens to have the id of one of the file's.
        criterion(data, "light").update(from_problem=None)

    previous = finished(problem_dict, set_weights, own_criterion_under_the_old_id)
    _, carried = carry_over(draft_of(problem_dict), previous)
    assert outcome(carried)["weights"] == (False, "scales_differ")

    def one_more(data: dict[str, Any]) -> None:
        data["criteria"].append(
            {
                "id": "mine",
                "name": "我加的",
                "bad": 0.0,
                "good": 1.0,
                "anchors": {"bad": {"origin": "user"}, "good": {"origin": "user"}},
            }
        )
        for row in data["scores"].values():
            row["mine"] = {"value": {"kind": "exact", "value": 0.5}}
        data["weights"]["values"]["mine"] = 30.0

    previous = finished(problem_dict, set_weights, one_more)
    draft, carried = carry_over(draft_of(problem_dict), previous)
    assert outcome(carried)["weights"] == (False, "criteria_differ")
    assert [c.id for c in draft.criteria] == ["rent", "light"]  # nothing of the user's own


# ---- 选哪一份 ----


def test_the_most_recently_saved_finished_decision_is_picked(problem_dict: dict[str, Any]) -> None:
    first = finished(problem_dict)
    newer_file = copy.deepcopy(problem_dict)
    newer_file["version"] = 2
    newer_file["criteria"][0]["input"]["bad"]["value"] = 120000
    second = finished(newer_file)

    a = saved("aaaaaaaaaaaa", "2026-12-01T10:00:00.000+00:00", first)
    b = saved("bbbbbbbbbbbb", "2026-12-01T11:00:00.000+00:00", second)
    for decisions in ([a, b], [b, a]):
        assert pick_previous(decisions, "rent-one-room-tokyo") is b
    # Saved at the same instant: the one the list of decisions shows first.
    c = saved("cccccccccccc", "2026-12-01T11:00:00.000+00:00", first)
    assert pick_previous([a, b, c], "rent-one-room-tokyo") is c

    # Whichever version it was made from, each criterion is judged against what it recorded.
    draft, carried = carry(problem_dict, complete(b.model), newer_file)  # type: ignore[arg-type]
    assert outcome(carried)["criteria.rent.bad"] == (False, "suggestion_differs")
    assert states(draft)["criteria.rent.bad"] == "unconfirmed"


def test_same_id_and_version_with_other_content_is_judged_by_content(
    problem_dict: dict[str, Any],
) -> None:
    previous = finished(problem_dict, set_weights)
    twin = copy.deepcopy(problem_dict)  # same id, same version: the author forgot to raise it
    twin["criteria"][0]["input"]["good"]["value"] = 60000
    twin["criteria"][1]["input"]["levels"][2]["label"] = "非常明亮"
    assert twin["version"] == problem_dict["version"]

    draft, carried = carry(twin, previous, problem_dict)
    assert previous.problem is not None and draft.problem is not None
    assert (draft.problem.id, draft.problem.version) == (
        previous.problem.id,
        previous.problem.version,
    )
    assert draft.problem.hash != previous.problem.hash
    assert outcome(carried) == {
        "criteria.rent.bad": (True, "confirmed"),
        "criteria.rent.good": (False, "suggestion_differs"),
        "criteria.light.level_order": (False, "level_names_differ"),
        "weights": (False, "scales_differ"),
    }


# ---- 沿用之后，草稿里的每一样都说得清来历 ----


def test_only_a_fresh_suggestion_is_ever_touched(problem_dict: dict[str, Any]) -> None:
    # A draft whose marks are already settled, or the user's own, is left as it is.
    data = draft_of(problem_dict).model_dump(mode="json")
    criterion(data, "rent")["anchors"]["bad"] = {"origin": "user"}
    criterion(data, "rent")["anchors"]["good"]["state"] = "confirmed"
    criterion(data, "light")["level_order"] = {"origin": "user"}
    draft = DecisionDraft.model_validate(data)
    previous = finished(problem_dict, change_good_rent, rescore_light)

    after, carried = carry_over(draft, previous)
    assert after.criteria == draft.criteria
    assert outcome(carried) == {"weights": (False, "weights_default")}


def test_the_draft_given_is_not_changed(problem_dict: dict[str, Any]) -> None:
    draft = draft_of(problem_dict)
    before = draft.model_dump()
    previous = finished(problem_dict, change_good_rent, set_weights, reorder_light)
    after, _ = carry_over(draft, previous)
    assert draft.model_dump() == before
    assert after.model_dump() != before
    assert previous == finished(problem_dict, change_good_rent, set_weights, reorder_light)


def _mutate_problem(rng: random.Random, problem: dict[str, Any]) -> None:
    number, levels = problem["criteria"][0]["input"], problem["criteria"][1]["input"]
    problem["constraints"] = []  # its direction is tied to which reference value is larger
    for _ in range(rng.randrange(4)):
        match rng.randrange(11):
            case 0:
                number[rng.choice(["bad", "good"])]["value"] = float(
                    rng.choice([50000, 65000, 70000, 100000, 110000, 120000])
                )
            case 1:
                number[rng.choice(["bad", "good"])]["basis"]["reason"] = rng.choice(
                    ["另一个理由。", "接近常见范围的上端。", "常见范围的下端。"]
                )
            case 2:
                number["bad"]["basis"]["quotes"] = []
            case 3:
                number["unit"] = rng.choice(["日元/月", "万日元/月"])
            case 4:
                problem["criteria"][0]["name"] = rng.choice(["房租", "租金"])
            case 5:
                rng.shuffle(levels["levels"])
            case 6:
                place = rng.randrange(len(levels["levels"]))
                levels["levels"][place]["label"] = f"换了个说法 {place}"
            case 7:
                problem["sources"][0]["accessed"] = "2026-11-28"
            case 8:
                problem["version"] += 1
            case 9:
                problem["criteria"][0]["definition"] = rng.choice(["只算租金。", "租金加管理费。"])
            case 10:
                place = rng.randrange(len(levels["levels"]))
                levels["levels"][place]["description"] = rng.choice(["", "说明甲", "说明乙"])
    if number["bad"]["value"] == number["good"]["value"]:
        number["good"]["value"] += 1.0


def _mutate_previous(rng: random.Random, data: dict[str, Any]) -> None:
    rent, light = criterion(data, "rent"), criterion(data, "light")
    for _ in range(rng.randrange(5)):
        match rng.randrange(8):
            case 0:
                side = rng.choice(["bad", "good"])
                if rent["anchors"][side]["origin"] == "problem":
                    rent[side] = float(rng.choice([40000, 60000, 70000, 90000, 110000, 130000]))
                    rent["anchors"][side]["state"] = "changed"
            case 1:
                rent["anchors"][rng.choice(["bad", "good"])] = {"origin": "user"}
            case 2:
                rent["from_problem"] = None
            case 3:
                if light["level_order"]["origin"] == "problem":
                    rng.shuffle(light["levels"])
                    for i, level in enumerate(light["levels"]):
                        level["score"] = 10.0 * i / (len(light["levels"]) - 1)
                    light["level_order"]["state"] = "changed"
            case 4:
                light["level_order"] = {"origin": "user"}
            case 5:
                data["weights"]["set_by_user"] = rng.random() < 0.7
                data["weights"]["values"] = {"rent": 30.0, "light": 70.0}
            case 6:
                if light["level_order"]["origin"] == "problem":
                    light["levels"][1]["score"] = float(rng.choice([2, 5, 8]))
            case 7:
                rent["name"] = rng.choice(["房租", "月租"])
    if rent["bad"] == rent["good"]:
        rent["good"] -= 1.0
        if rent["anchors"]["good"]["origin"] == "problem":
            rent["anchors"]["good"]["state"] = "changed"
    for row in data["scores"].values():
        row["light"] = {
            "value": {"kind": "exact", "value": 10.0},
            "level": light["levels"][-1]["id"],
        }


def test_whatever_differs_nothing_arrives_settled_that_the_user_did_not_settle(
    problem_dict: dict[str, Any],
) -> None:
    """Seeded random changes to the file and to the last decision; every outcome is checked.

    A mark that arrives settled must be, to the letter, a mark the last decision holds for
    the same criterion: same suggestion, same basis, same state, same value. Everything else
    must be exactly what `instantiate` builds. And the list must say which is which.
    """
    rng = random.Random(20261201)
    seen: set[tuple[bool, str]] = set()
    for _ in range(600):
        before = copy.deepcopy(problem_dict)
        _mutate_problem(rng, before)
        data = draft_of(before).model_dump(mode="json")
        fill(data)
        confirm(data)
        _mutate_previous(rng, data)
        previous = ChoiceModel.model_validate(data)
        assert previous.unconfirmed_inputs() == []

        now = copy.deepcopy(problem_dict)
        _mutate_problem(rng, now)
        fresh = draft_of(now)
        after, carried = carry_over(fresh, previous, files=[loaded(before), loaded(now)])

        DecisionDraft.model_validate(after.model_dump())  # still a draft the engine takes
        said = outcome(carried)
        seen |= set(said.values())
        old = {c.from_problem: c for c in previous.criteria if c.from_problem is not None}
        # What the two files say about a criterion beyond what a decision records.
        notes = [
            {
                c["id"]: (
                    c["definition"],
                    c["why"],
                    c["how_to_get"],
                    {lv["id"]: lv.get("description", "") for lv in c["input"].get("levels", [])},
                )
                for c in file["criteria"]
            }
            for file in (before, now)
        ]

        def defined_alike(criterion_id: str, notes: list[dict[str, Any]] = notes) -> bool:
            then, this = notes[0][criterion_id], notes[1][criterion_id]
            shared = set(then[3]) & set(this[3])
            return then[:3] == this[:3] and all(then[3][i] == this[3][i] for i in shared)

        for target, (was_carried, _) in said.items():
            if was_carried and target != "weights":
                assert defined_alike(target.split(".")[1]), target
        if said["weights"][0]:
            assert all(defined_alike(c.id) for c in fresh.criteria)
        for c, untouched in zip(after.criteria, fresh.criteria, strict=True):
            last = old.get(c.id)
            if c.anchors is not None:
                for side in ("bad", "good"):
                    target = f"criteria.{c.id}.{side}"
                    mark, value = getattr(c.anchors, side), getattr(c, side)
                    if said.get(target, (False, ""))[0]:
                        assert last is not None and last.anchors is not None
                        assert (last.name, last.unit) == (c.name, c.unit)
                        assert mark == getattr(last.anchors, side)
                        assert mark.state in ("confirmed", "changed")
                        assert value == getattr(last, side)
                        fresh_mark = getattr(untouched.anchors, side)
                        assert (mark.suggested, mark.basis) == (
                            fresh_mark.suggested,
                            fresh_mark.basis,
                        )
                    else:
                        assert mark == getattr(untouched.anchors, side)
                        assert mark.state == "unconfirmed"
                        assert value == getattr(untouched, side)
                direction = (untouched.good > untouched.bad, c.good > c.bad)
                carried_sides = [
                    side for side in ("bad", "good") if said.get(f"criteria.{c.id}.{side}", (0,))[0]
                ]
                assert len(carried_sides) != 1 or direction[0] == direction[1]
            else:
                target = f"criteria.{c.id}.level_order"
                if said.get(target, (False, ""))[0]:
                    assert last is not None
                    assert c.level_order == last.level_order
                    assert c.levels == last.levels
                    assert isinstance(c.level_order, SuggestedOrder)
                    assert c.level_order.suggested == [level.id for level in untouched.levels or []]
                else:
                    assert c == untouched
        if said["weights"][0]:
            assert previous.weights.set_by_user and after.weights == previous.weights
            for c in after.criteria:
                last = old[c.id]
                assert (c.bad, c.good) == (last.bad, last.good)
                assert [(lv.id, lv.label) for lv in c.levels or []] == [
                    (lv.id, lv.label) for lv in last.levels or []
                ]
        else:
            assert after.weights == fresh.weights
        # What the list says waits is what the engine will refuse to compute with.
        waiting = {t for t, state in states(after).items() if state == "unconfirmed"}
        listed: set[str] = set()
        for item in carried:
            if item.carried or item.target == "weights":
                continue
            if item.target.count(".") == 1:
                listed |= {t for t in waiting if t.startswith(item.target + ".")}
            else:
                listed.add(item.target)
        assert listed == waiting
        assert after.options == fresh.options and after.scores == fresh.scores
        assert after.constraints == [] and after.problem == fresh.problem
    # The run met every way it can go, so none of the branches above went untested.
    assert {reason for _, reason in seen} >= {
        "confirmed",
        "changed",
        "absent",
        "text_differs",
        "no_record",
        "suggestion_differs",
        "basis_differs",
        "would_flip",
        "would_equal",
        "notes_differ",
        "levels_differ",
        "level_names_differ",
        "weights",
        "weights_default",
        "scales_differ",
    }


def test_every_reason_has_its_sentence() -> None:
    carried_reasons = {"confirmed", "changed", "weights"}
    assert set(zh.CARRY_WHY) == set(get_args(Reason)) - carried_reasons


def test_the_preview_is_the_list_whoever_the_candidates_are(problem_dict: dict[str, Any]) -> None:
    previous = finished(problem_dict, change_good_rent, set_weights, reorder_light)
    file = loaded(problem_dict)
    lists = [
        carry_over(draft_of(problem_dict, names), previous)[1]
        for names in (("甲", "乙"), ("樱台", "站前", "河畔"), tuple(f"候选{i}" for i in range(20)))
    ]
    assert lists[0] == lists[1] == lists[2] == preview(file, content_hash(file), previous)
    assert any(item.carried for item in lists[0])
