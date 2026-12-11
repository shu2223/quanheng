"""The timing model's file: what it reads and what it refuses (design 5.5, 5.6)."""

import contextlib
import copy
import json
import random
from typing import Any

import pytest
from pydantic import ValidationError
from timing_support import EXAMPLE, make, random_model, raw

from quanheng.timing.model import INPUT_ORDER, TimingModel


def refused(data: dict[str, Any]) -> list[tuple[tuple[Any, ...], str]]:
    with pytest.raises(ValidationError) as caught:
        TimingModel.model_validate(data)
    return [(tuple(e["loc"]), e["msg"]) for e in caught.value.errors()]


def test_the_example_is_a_model() -> None:
    model = make()
    assert model.inputs() == list(INPUT_ORDER)
    assert model.now.name == "现在买"
    assert model.wait_name == "等一等"


def test_shorthand_values_a_range_and_a_three_point_estimate() -> None:
    model = make(drop={"probability": [0.15, 0.35], "size": [1000, 2000, 6000]})
    assert model.drop is not None
    assert model.drop.probability.bounds == (0.15, 0.35)
    assert model.drop.size.mean == 3000  # not the most likely value, 2000


def test_wait_can_be_left_out_and_costs_nothing_then() -> None:
    model = make(wait=None)
    assert model.wait_cost_omitted
    assert model.wait_cost.mean == 0
    assert model.wait_name == "等一等"
    assert "wait.cost" in model.inputs()  # always there, in its place
    assert make(wait={"name": "再看看"}).wait_cost_omitted
    assert not make().wait_cost_omitted


def test_defaults_of_the_names_and_of_the_unit() -> None:
    model = TimingModel.model_validate(
        {
            "schema_version": 1,
            "title": "t",
            "now": {"price": 5},
            "drop": {"probability": 0.5, "size": 1},
        }
    )
    assert (model.now.name, model.unit, model.description) == ("现在买", "", "")


def test_the_input_order_is_fixed_and_leaves_out_what_is_not_written() -> None:
    model = make(rise=None, plan_change=None)
    assert model.inputs() == [
        "now.price",
        "wait.cost",
        "drop.probability",
        "drop.size",
        "unavailable.probability",
        "unavailable.cost",
    ]
    assert model.quantity("rise.size") is None
    assert model.quantity("plan_change.loss") is None


def test_which_numbers_are_shares_of_the_price() -> None:
    model = make(
        drop={"probability": 0.3, "size": 0.1, "relative": True},
        plan_change={"probability": 0.1, "loss": 0.5, "relative": True},
    )
    assert model.is_relative("drop.size")
    assert model.is_relative("plan_change.loss")
    assert not model.is_relative("rise.size")
    assert not model.is_relative("now.price")


# ---- rule 1: the version comes before everything else ----


@pytest.mark.parametrize("version", [None, True, 1.0, 0, -1, "1"])
def test_a_version_that_is_not_the_integer_one_is_refused(version: Any) -> None:
    data = raw()
    if version is None:
        data.pop("schema_version")
    else:
        data["schema_version"] = version
    errors = refused(data)
    assert [loc for loc, _ in errors] == [("schema_version",)]


def test_a_newer_file_gets_that_sentence_and_not_a_list_of_unknown_fields() -> None:
    data = raw(schema_version=2, something_new={"a": 1})
    errors = refused(data)
    assert len(errors) == 1
    assert errors[0][0] == ("schema_version",)
    assert "需要更新权衡" in errors[0][1]


def test_a_file_with_json_one_point_zero_is_refused() -> None:
    text = json.dumps(raw()).replace('"schema_version": 1', '"schema_version": 1.0')
    with pytest.raises(ValidationError):
        TimingModel.model_validate_json(text)


# ---- rules 2 to 10: each has a case that is refused and a boundary that is not ----


def test_rule_2_a_number_does_not_hold_a_level() -> None:
    errors = refused(raw(now={"price": {"value": {"kind": "exact", "value": 5}, "level": "x"}}))
    assert errors[0][0] == ("now", "price")


def test_rule_2_the_unit_of_a_number_is_empty_or_the_files() -> None:
    wrong = {"value": {"kind": "exact", "value": 5}, "unit": "美元"}
    assert refused(raw(now={"price": wrong}))[0][0] == ("now", "price")
    make(now={"price": {"value": {"kind": "exact", "value": 50000}, "unit": "日元"}})
    make(now={"price": {"value": {"kind": "exact", "value": 50000}, "unit": ""}})


def test_rule_3_the_two_names_are_not_blank_and_not_the_same() -> None:
    assert refused(raw(now={"name": "  ", "price": 50000}))[0][0] == ("now", "name")
    assert refused(raw(wait={"name": "", "cost": 0}))[0][0] == ("wait", "name")
    same = refused(raw(now={"name": "买", "price": 50000}, wait={"name": " 买 "}))
    assert same[0][0] == ("wait", "name")
    make(now={"name": "买", "price": 50000}, wait={"name": "买了"})


def test_rule_4_at_least_one_thing_that_may_happen() -> None:
    errors = refused(raw(drop=None, rise=None, unavailable=None, plan_change=None))
    assert errors[0][0] == ()
    make(drop=None, rise=None, unavailable=None)  # plan_change alone is enough


def test_rule_5_numbers_are_at_most_ten_to_the_fifteenth() -> None:
    errors = refused(raw(now={"price": 1e15 + 1}))
    assert any("太大" in text for _, text in errors)
    make(now={"price": 1e15}, drop={"probability": 0.3, "size": 5000})


def test_rule_6_the_lowest_price_is_above_zero() -> None:
    assert refused(raw(now={"price": 0}, drop={"probability": 0.3, "size": 0}))[0][0] == (
        "now",
        "price",
    )
    assert refused(raw(now={"price": [0, 100]}, drop={"probability": 0.3, "size": 0}))[0][0] == (
        "now",
        "price",
    )
    make(now={"price": 1e-9}, drop={"probability": 0.3, "size": 0}, unavailable=None, rise=None)


@pytest.mark.parametrize(
    ("change", "place"),
    [
        ({"drop": {"probability": 1.1, "size": 5000}}, ("drop", "probability")),
        ({"rise": {"probability": -0.1, "size": 6000}}, ("rise", "probability")),
        (
            {"unavailable": {"probability": [0.1, 1.2], "cost": 60000}},
            ("unavailable", "probability"),
        ),
        ({"plan_change": {"probability": 2, "loss": 8000}}, ("plan_change", "probability")),
    ],
)
def test_rule_7_a_probability_is_between_zero_and_one(change: dict[str, Any], place: Any) -> None:
    errors = refused(raw(**change))
    assert errors[0][0] == place


def test_rule_7_zero_and_one_are_probabilities() -> None:
    make(plan_change={"probability": 1, "loss": 8000})
    make(plan_change={"probability": 0, "loss": 8000})
    make(drop={"probability": 1, "size": 5000}, rise=None, unavailable=None)


def test_rule_8_the_three_chances_do_not_add_up_to_more_than_one() -> None:
    errors = refused(
        raw(
            drop={"probability": [0.1, 0.5], "size": 5000},
            rise={"probability": [0.1, 0.4], "size": 6000},
            unavailable={"probability": [0.01, 0.2], "cost": 60000},
        )
    )
    assert {loc for loc, _ in errors} == {
        ("drop", "probability"),
        ("rise", "probability"),
        ("unavailable", "probability"),
    }


def test_rule_8_exactly_one_is_fine_and_the_plan_change_is_apart() -> None:
    make(
        drop={"probability": 0.5, "size": 5000},
        rise={"probability": 0.3, "size": 6000},
        unavailable={"probability": 0.2, "cost": 60000},
        plan_change={"probability": 0.9, "loss": 8000},
    )


@pytest.mark.parametrize(
    ("change", "place"),
    [
        ({"drop": {"probability": 0.3, "size": -1}}, ("drop", "size")),
        ({"rise": {"probability": 0.4, "size": [-5, 100]}}, ("rise", "size")),
        ({"unavailable": {"probability": 0.05, "cost": -1}}, ("unavailable", "cost")),
        ({"plan_change": {"probability": 0.1, "loss": -1}}, ("plan_change", "loss")),
        ({"wait": {"cost": -1}}, ("wait", "cost")),
    ],
)
def test_rule_9_amounts_are_not_below_zero(change: dict[str, Any], place: Any) -> None:
    assert refused(raw(**change))[0][0] == place


def test_rule_9_a_drop_below_zero_is_told_to_be_a_rise() -> None:
    text = refused(raw(drop={"probability": 0.3, "size": -1}))[0][1]
    assert "涨价" in text


def test_rule_9_zero_is_an_amount() -> None:
    make(
        drop={"probability": 0.3, "size": 0},
        rise={"probability": 0.4, "size": 0},
        unavailable={"probability": 0.05, "cost": 0},
        plan_change={"probability": 0.1, "loss": 0},
        wait={"cost": 0},
    )


def test_rule_10_a_drop_in_money_is_at_most_the_lowest_price() -> None:
    errors = refused(raw(now={"price": [40000, 50000]}, drop={"probability": 0.3, "size": 40001}))
    assert errors[0][0] == ("drop", "size")
    make(now={"price": [40000, 50000]}, drop={"probability": 0.3, "size": 40000})


def test_rule_10_a_drop_as_a_share_is_at_most_all_of_the_price() -> None:
    errors = refused(raw(drop={"probability": 0.3, "size": 1.01, "relative": True}))
    assert errors[0][0] == ("drop", "size")
    make(drop={"probability": 0.3, "size": 1, "relative": True})


def test_a_rise_and_a_loss_may_be_more_than_all_of_the_price() -> None:
    make(
        rise={"probability": 0.4, "size": 3, "relative": True},
        plan_change={"probability": 0.1, "loss": 2.5, "relative": True},
    )


def test_the_first_rule_broken_is_the_one_reported() -> None:
    # Rule 4 (nothing may happen) comes before rule 6 (the price): only rule 4 is said.
    errors = refused(
        raw(now={"price": 0}, drop=None, rise=None, unavailable=None, plan_change=None)
    )
    assert [loc for loc, _ in errors] == [()]


def test_structure_is_the_base_class_work() -> None:
    assert refused(raw(extra=1))
    assert refused(raw(now={"price": "40000"}))
    assert refused(raw(title=None))
    assert refused(raw(now=None))
    assert refused(raw(drop={"probability": 0.3}))
    assert refused(raw(drop={"probability": float("nan"), "size": 5}))


# ---- what waits for confirmation ----


def test_nothing_waits_when_every_number_is_the_users() -> None:
    assert make().unconfirmed_inputs() == []


def test_an_imported_number_waits_until_it_is_confirmed_in_the_fixed_order() -> None:
    imported_prob = {
        "value": {"kind": "exact", "value": 0.3},
        "source": {"type": "imported", "file": "flights.csv", "location": "C2"},
    }
    imported_price = {
        "value": {"kind": "exact", "value": 40000},
        "source": {"type": "imported", "file": "flights.csv", "location": "B2"},
    }
    model = make(now={"price": imported_price}, drop={"probability": imported_prob, "size": 5000})
    assert model.unconfirmed_inputs() == ["now.price", "drop.probability"]
    confirmed = {**imported_prob, "confirmed": True}
    model = make(drop={"probability": confirmed, "size": 5000})
    assert model.unconfirmed_inputs() == []


# ---- a model that is a draft, and a model that is changed at random ----


def test_the_file_a_model_is_written_to_reads_back_the_same() -> None:
    model = make(drop={"probability": [0.1, 0.2], "size": [1000, 2000, 6000]})
    again = TimingModel.model_validate_json(model.model_dump_json())
    assert again == model


def test_random_valid_models_are_models() -> None:
    rng = random.Random(7)
    for _ in range(100):
        model = TimingModel.model_validate(random_model(rng))
        assert model.inputs()


def test_any_change_to_a_valid_file_is_read_or_refused_never_a_crash() -> None:
    rng = random.Random(11)

    def mutate(value: Any) -> Any:
        kind = rng.choice(["drop", "type", "negative", "huge", "swap", "null", "string"])
        if kind == "drop" and isinstance(value, dict) and value:
            key = rng.choice(sorted(value))
            return {k: v for k, v in value.items() if k != key}
        if kind == "type":
            return [value]
        if kind == "negative" and isinstance(value, int | float) and not isinstance(value, bool):
            return -abs(value) - 1
        if kind == "huge" and isinstance(value, int | float) and not isinstance(value, bool):
            return value * 1e20
        if kind == "swap" and isinstance(value, list) and len(value) >= 2:
            return list(reversed(value))
        if kind == "null":
            return None
        if kind == "string":
            return "x"
        return value

    def walk(data: Any) -> Any:
        if isinstance(data, dict):
            data = {k: walk(v) for k, v in data.items()}
            if data and rng.random() < 0.15:
                key = rng.choice(sorted(data))
                data[key] = mutate(data[key])
            return data
        if isinstance(data, list):
            return [walk(v) for v in data]
        return data

    for _ in range(400):
        data = walk(copy.deepcopy(EXAMPLE))
        with contextlib.suppress(ValidationError):
            TimingModel.model_validate(data)
