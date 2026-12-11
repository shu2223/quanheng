import copy
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from quanheng import zh
from quanheng.choice.model import ChoiceModel
from quanheng.io import validation_issues


def test_example_and_hand_model_load(rent_model: ChoiceModel, hand_model: ChoiceModel) -> None:
    assert rent_model.title == "租 A 还是租 B？" and len(rent_model.criteria) == 4
    assert hand_model.weights.normalized() == {"rent": 0.5, "commute": 0.5}
    assert rent_model.unconfirmed_inputs() == [] == hand_model.unconfirmed_inputs()


def test_unconfirmed_inputs_are_listed(rent_model: ChoiceModel) -> None:
    data = rent_model.model_dump()
    data["scores"]["b"]["commute"]["source"] = {
        "type": "imported",
        "file": "rent.csv",
        "location": "C2",
    }
    data["scores"]["b"]["commute"]["confirmed"] = False
    assert ChoiceModel.model_validate(data).unconfirmed_inputs() == ["scores.b.commute"]


def mutate(d: dict[str, Any], fn: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
    d = copy.deepcopy(d)
    fn(d)
    return d


@pytest.mark.parametrize(
    "fn",
    [
        lambda d: d["options"].pop(),  # only one option left
        lambda d: d.update(criteria=[]),  # no criteria
        lambda d: d["options"].append({"id": "a", "name": "重复"}),  # duplicate option id
        lambda d: d["options"][0].update(id="a.b"),  # illegal id characters
        lambda d: d["criteria"][0].update(good=90000),  # bad == good
        lambda d: d["scores"]["b"].pop("commute"),  # missing value
        lambda d: d["scores"].update(c={"rent": 1, "commute": 1}),  # extra option scores
        lambda d: d.update(constraints=[{"criterion": "nope", "op": "<=", "threshold": 1}]),
        lambda d: d["weights"]["values"].pop("commute"),  # missing weight
        lambda d: d.update(schema_version=2),
    ],
)
def test_invalid_models_rejected(hand_dict: dict[str, Any], fn: Callable[..., object]) -> None:
    with pytest.raises(ValidationError):
        ChoiceModel.model_validate(mutate(hand_dict, fn))


@pytest.mark.parametrize(
    ("fn", "message"),
    [
        (lambda d: d["scores"]["b"].pop("commute"), "scores.b 缺少准则 commute"),
        (lambda d: d["scores"].update(c={"rent": 1, "commute": 1}), "scores 多出候选 c"),
        (
            lambda d: d.update(constraints=[{"criterion": "nope", "op": "<=", "threshold": 1}]),
            "constraints.0 引用了不存在的准则 nope",
        ),
        (lambda d: d["weights"]["values"].pop("commute"), "weights.values 缺少准则 commute"),
    ],
)
def test_cross_field_errors_name_the_place(
    hand_dict: dict[str, Any], fn: Callable[..., object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message.replace(".", r"\.")):
        ChoiceModel.model_validate(mutate(hand_dict, fn))


# ---- 数的大小：和问题文件一样，绝对值不超过 10 的 15 次方 ----

BEYOND = {
    "just over": 1e15 + 1,
    "just under": -(1e15 + 1),
    "1e308": 1e308,
    "-1e308": -1e308,
    "the largest float": 1.7976931348623157e308,
    "no float at all": 10**400,
    "nor this": -(10**400),
}


def wide(x: float) -> list[float]:
    return [min(x, 0), max(x, 0)]


def three_point(x: float) -> list[float]:
    return [min(x, 0), 0, max(x, 1)]


@pytest.mark.parametrize("x", BEYOND.values(), ids=BEYOND.keys())
@pytest.mark.parametrize(
    ("place", "fn"),
    [
        ("criteria.0.bad", lambda d, x: d["criteria"][0].update(bad=x)),
        ("criteria.1.good", lambda d, x: d["criteria"][1].update(good=x)),
        ("scores.a.rent", lambda d, x: d["scores"]["a"].update(rent=x)),
        ("scores.a.commute", lambda d, x: d["scores"]["a"].update(commute=wide(x))),
        ("scores.b.commute", lambda d, x: d["scores"]["b"].update(commute=three_point(x))),
        (
            "constraints.0.threshold",
            lambda d, x: d.update(constraints=[{"criterion": "rent", "op": "<=", "threshold": x}]),
        ),
        ("weights.values.rent", lambda d, x: d["weights"]["values"].update(rent=abs(x))),
    ],
)
def test_a_number_beyond_the_limit_is_refused_where_it_is(
    hand_dict: dict[str, Any], place: str, fn: Callable[..., object], x: float
) -> None:
    data = copy.deepcopy(hand_dict)
    fn(data, x)
    with pytest.raises(ValidationError) as exc:
        ChoiceModel.model_validate(data)
    issues = validation_issues(exc.value)
    assert any(loc.startswith(place) for loc, _ in issues), issues
    assert {message for _, message in issues} == {zh.NUMBER_TOO_LARGE}


def test_a_suggested_reference_value_beyond_the_limit_is_refused(
    levels_dict: dict[str, Any],
) -> None:
    levels_dict["criteria"][0]["anchors"]["good"]["suggested"] = 1e300
    levels_dict["criteria"][0]["anchors"]["good"]["state"] = "changed"
    with pytest.raises(ValidationError) as exc:
        ChoiceModel.model_validate(levels_dict)
    assert [m for _, m in validation_issues(exc.value)] == [zh.NUMBER_TOO_LARGE]


def test_numbers_at_the_limit_are_taken(hand_dict: dict[str, Any]) -> None:
    hand_dict["criteria"][0].update(bad=1e15, good=-1e15)
    hand_dict["scores"]["a"]["rent"] = [-1e15, 1e15]
    hand_dict["weights"]["values"]["rent"] = 1e15
    model = ChoiceModel.model_validate(hand_dict)
    assert model.criteria[0].bad == 1e15


def _grid(options: int, criteria: int) -> dict[str, Any]:
    oids = [f"o{i}" for i in range(options)]
    cids = [f"c{j}" for j in range(criteria)]
    return {
        "title": "t",
        "options": [{"id": o, "name": o.upper()} for o in oids],
        "criteria": [{"id": c, "name": c.upper(), "bad": 0, "good": 10} for c in cids],
        "scores": {o: {c: 5 for c in cids} for o in oids},
        "weights": {"values": {c: 1 for c in cids}},
    }


def test_the_number_of_options_and_criteria_is_limited() -> None:
    from quanheng.choice.model import MAX_CRITERIA, MAX_OPTIONS

    assert ChoiceModel.model_validate(_grid(MAX_OPTIONS, MAX_CRITERIA))
    with pytest.raises(ValidationError) as many_options:
        ChoiceModel.model_validate(_grid(MAX_OPTIONS + 1, 2))
    assert zh.TOO_MANY_OPTIONS.format(limit=MAX_OPTIONS) in str(many_options.value)
    with pytest.raises(ValidationError) as many_criteria:
        ChoiceModel.model_validate(_grid(2, MAX_CRITERIA + 1))
    assert zh.TOO_MANY_CRITERIA.format(limit=MAX_CRITERIA) in str(many_criteria.value)
