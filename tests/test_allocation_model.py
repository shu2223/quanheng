"""Tests for AllocationModel validation rules 1-13, Draft save/load, and confirm guards."""

import copy
import random
from typing import Any

import pytest
from allocation_support import MONTHLY_NO_CHOICE, TWO_HOMES_CHOICE, make, random_allocation, raw
from pydantic import ValidationError

from quanheng.allocation.draft import AllocationDraft, missing_inputs, to_model
from quanheng.allocation.model import AllocationModel
from quanheng.errors import DraftIncompleteError


def _errors(data: dict[str, Any]) -> list[tuple[tuple[Any, ...], str]]:
    with pytest.raises(ValidationError) as exc:
        AllocationModel.model_validate(data)
    return [(tuple(e["loc"]), e["msg"]) for e in exc.value.errors()]


def test_examples_validate_and_expose_accessors() -> None:
    m1 = make(MONTHLY_NO_CHOICE)
    assert m1.weighted_ids() == ["food", "fun"]
    assert m1.choice is None
    assert [c.id for c in m1.flexible()] == ["food", "fun"]
    assert m1.target_name("total") == "总量"
    assert m1.target_name("categories.food.half") == "“伙食”的半程点"

    m2 = make(TWO_HOMES_CHOICE)
    assert m2.weighted_ids() == ["food", "fun", "home"]
    assert [c.id for c in m2.by_option()] == ["rent"]
    assert m2.target_name("options.A.amounts.rent") == "候选 A 的“房租”"
    assert m2.target_name("options.A.value") == "候选 A 本身的分数"
    assert m2.quantity("options.B.amounts.rent") is not None
    assert m2.quantity("nonexistent") is None


# ---- Rule 1: schema_version ----


@pytest.mark.parametrize("version", [None, True, 1.0, 0, 2, "1"])
def test_rule_1_schema_version_must_be_int_one(version: Any) -> None:
    d = raw()
    if version is None:
        d.pop("schema_version")
    else:
        d["schema_version"] = version
    errs = _errors(d)
    assert errs


# ---- Rule 2: category count & flexible count & total categories <= 20 ----


def test_rule_2_needs_at_least_two_flexible_and_at_most_20_total() -> None:
    d1 = raw(
        MONTHLY_NO_CHOICE,
        categories=[
            {
                "id": "food",
                "name": "伙食",
                "kind": "flexible",
                "lower": 30000,
                "upper": 90000,
                "half": 50000,
            },
            {"id": "ins", "name": "保险", "kind": "fixed", "amount": 5000},
        ],
        weights={"values": {"food": 100}},
    )
    assert any(loc == ("categories",) for loc, _ in _errors(d1))

    cats_21 = [
        {
            "id": f"f{i}",
            "name": f"类{i}",
            "kind": "flexible",
            "lower": 0,
            "upper": 100,
            "half": 30,
        }
        for i in range(5)
    ] + [{"id": f"x{i}", "name": f"固{i}", "kind": "fixed", "amount": 1} for i in range(16)]
    d2 = raw(
        MONTHLY_NO_CHOICE,
        categories=cats_21,
        weights={"values": {f"f{i}": 20 for i in range(5)}},
    )
    assert any(loc == ("categories",) for loc, _ in _errors(d2))

    # Exactly 10 weighted (9 flexible + 1 choice) is valid, 11 weighted is rejected.
    cats_9 = [
        {
            "id": f"c{i}",
            "name": f"c{i}",
            "kind": "flexible",
            "lower": 0,
            "upper": 100,
            "half": 30,
        }
        for i in range(9)
    ] + [{"id": "rent", "name": "房租", "kind": "by_option"}]
    d9 = raw(
        categories=cats_9,
        weights={"values": {**{f"c{i}": 10 for i in range(9)}, "home": 10}},
    )
    assert make(d9)

    cats_10_plus_choice = [
        *cats_9[:-1],
        {"id": "c9", "name": "c9", "kind": "flexible", "lower": 0, "upper": 100, "half": 30},
        {"id": "rent", "name": "房租", "kind": "by_option"},
    ]
    d11 = raw(
        categories=cats_10_plus_choice,
        weights={"values": {**{f"c{i}": 10 for i in range(10)}, "home": 10}},
    )
    assert any(loc == ("categories",) for loc, _ in _errors(d11))


# ---- Rule 3: unique ids (no collisions across categories, choice group, or options) ----


def test_rule_3_unique_ids() -> None:
    d_dup_cat = raw(MONTHLY_NO_CHOICE)
    d_dup_cat["categories"][1]["id"] = "food"
    assert any(loc == ("categories", "1", "id") for loc, _ in _errors(d_dup_cat))

    d_choice_cat = raw()
    d_choice_cat["choice"]["id"] = "food"
    assert any(loc == ("choice", "id") for loc, _ in _errors(d_choice_cat))

    d_dup_opt = raw()
    d_dup_opt["choice"]["options"][1]["id"] = "A"
    assert any(loc == ("choice", "options", "1", "id") for loc, _ in _errors(d_dup_opt))


# ---- Rule 4: bounds 0 <= lower < upper ----


@pytest.mark.parametrize(("lo", "hi"), [(-1, 100), (50, 50), (100, 50)])
def test_rule_4_lower_upper_order(lo: float, hi: float) -> None:
    d = raw(MONTHLY_NO_CHOICE)
    d["categories"][0]["lower"] = lo
    d["categories"][0]["upper"] = hi
    d["categories"][0]["half"] = lo + 10
    errs = _errors(d)
    assert any(loc[:2] == ("categories", "0") for loc, _ in errs)


# ---- Rule 5: half ratio s in [0.01, 0.49] ----


def test_rule_5_half_ratio_bounds_and_boundary_precision() -> None:
    # Exact boundary 0.01 and 0.49 must be accepted.
    d_ok = raw(MONTHLY_NO_CHOICE)
    d_ok["categories"][0]["lower"] = 0
    d_ok["categories"][0]["upper"] = 1000
    d_ok["categories"][0]["half"] = [10, 490]
    assert make(d_ok)

    # Rejects below 0.01 (0.009) and >= 0.50 (0.491, 0.50, 0.60).
    for bad in ([9, 490], [10, 491], 500, 999):
        d_bad = copy.deepcopy(d_ok)
        d_bad["categories"][0]["half"] = bad
        errs = _errors(d_bad)
        assert any(loc == ("categories", "0", "half") for loc, _ in errs)


# ---- Rule 6: total > 0 ----


@pytest.mark.parametrize("bad_total", [0, -100, [0, 100], [-10, 50, 100]])
def test_rule_6_total_must_be_positive(bad_total: Any) -> None:
    d = raw(MONTHLY_NO_CHOICE, total=bad_total)
    errs = _errors(d)
    assert any(loc == ("total",) for loc, _ in errs)


# ---- Rule 7: all amounts >= 0 ----


def test_rule_7_amounts_non_negative() -> None:
    d_fix = raw(MONTHLY_NO_CHOICE)
    d_fix["categories"].append({"id": "debt", "name": "债", "kind": "fixed", "amount": [-1, 10]})
    assert any(loc == ("categories", "2", "amount") for loc, _ in _errors(d_fix))

    d_opt = raw()
    d_opt["choice"]["options"][0]["amounts"]["rent"] = -5
    assert any(loc == ("choice", "options", "0", "amounts", "rent") for loc, _ in _errors(d_opt))


# ---- Rule 8: no level allowed ----


def test_rule_8_level_rejected_everywhere() -> None:
    d = raw(MONTHLY_NO_CHOICE)
    d["total"] = {"value": {"kind": "exact", "value": 100000}, "level": "高"}
    assert any(loc == ("total",) for loc, _ in _errors(d))


# ---- Rule 9: half must be UserInput ----


def test_rule_9_half_must_be_user_input() -> None:
    d = raw(MONTHLY_NO_CHOICE)
    d["categories"][0]["half"] = {
        "value": {"kind": "exact", "value": 50000},
        "source": {"type": "imported", "file": "budget.csv", "location": "B2"},
    }
    assert any(loc == ("categories", "0", "half") for loc, _ in _errors(d))


# ---- Rule 10 & 11 & 12: choice / by_option sync & option counts & by_option amounts ----


def test_rule_10_by_option_and_choice_must_coexist() -> None:
    # choice present without by_option
    d1 = raw()
    d1["categories"] = [c for c in d1["categories"] if c["kind"] != "by_option"]
    assert _errors(d1)

    # by_option present without choice
    d2 = raw(MONTHLY_NO_CHOICE)
    d2["categories"].append({"id": "rent", "name": "房租", "kind": "by_option"})
    assert _errors(d2)


def test_rule_11_options_count_2_to_8() -> None:
    d1 = raw()
    d1["choice"]["options"] = d1["choice"]["options"][:1]
    assert any(loc == ("choice", "options") for loc, _ in _errors(d1))

    d9 = raw()
    d9["choice"]["options"] = [
        {"id": f"o{i}", "name": f"opt{i}", "amounts": {"rent": 50000}, "value": 5} for i in range(9)
    ]
    assert any(loc == ("choice", "options") for loc, _ in _errors(d9))


def test_rule_12_option_amounts_must_match_by_option_ids() -> None:
    d_miss = raw()
    d_miss["choice"]["options"][0]["amounts"] = {}
    assert any(loc == ("choice", "options", "0", "amounts") for loc, _ in _errors(d_miss))

    d_extra = raw()
    d_extra["choice"]["options"][0]["amounts"]["food"] = 100
    assert any(loc == ("choice", "options", "0", "amounts") for loc, _ in _errors(d_extra))


# ---- Rule 13: option.value in [0, 10] and weights match weighted_ids ----


@pytest.mark.parametrize("bad_val", [-0.1, 10.1, [2, 11], [-1, 5]])
def test_rule_13_option_value_in_0_10_and_weights_match(bad_val: Any) -> None:
    d = raw()
    d["choice"]["options"][1]["value"] = bad_val
    assert any(loc == ("choice", "options", "1", "value") for loc, _ in _errors(d))

    d_w = raw()
    d_w["weights"] = {"values": {"food": 50, "fun": 50}}  # missing "home"
    assert any(loc == ("weights", "values") for loc, _ in _errors(d_w))

    d_zero_sum = raw(MONTHLY_NO_CHOICE)
    d_zero_sum["weights"] = {"values": {"food": 0, "fun": 0}}
    assert any(loc == ("weights", "values") for loc, _ in _errors(d_zero_sum))


# ---- Unconfirmed imported tracking ----


def test_unconfirmed_inputs_preserve_order() -> None:
    d = raw()
    d["total"] = {
        "value": {"kind": "exact", "value": 200000},
        "source": {"type": "imported", "file": "budget.csv", "location": "B1"},
        "confirmed": False,
    }
    d["choice"]["options"][1]["amounts"]["rent"] = {
        "value": {"kind": "exact", "value": 80000},
        "source": {"type": "imported", "file": "rent.csv", "location": "C2"},
        "confirmed": False,
    }
    m = AllocationModel.model_validate(d)
    assert m.unconfirmed_inputs() == ["total", "options.B.amounts.rent"]


# ---- Draft partial save & to_model ----


def test_draft_allows_missing_numbers_and_blocks_until_complete() -> None:
    d = raw()
    d["total"] = {"value": {"kind": "exact", "value": None}}
    d["categories"][0]["half"] = {"value": {"kind": "range", "low": 40000, "high": None}}
    draft = AllocationDraft.model_validate(d)
    assert missing_inputs(draft) == ["total", "categories.food.half"]
    with pytest.raises(DraftIncompleteError):
        to_model(draft)

    # Complete the draft and round-trip into AllocationModel.
    d_full = raw()
    draft_full = AllocationDraft.model_validate(d_full)
    assert missing_inputs(draft_full) == []
    assert to_model(draft_full).title == TWO_HOMES_CHOICE["title"]


# ---- Seeded random model generation fuzz ----


def test_random_allocations_always_validate() -> None:
    rng = random.Random(20261202)
    for _ in range(40):
        data = random_allocation(rng)
        m = AllocationModel.model_validate(data)
        assert len(m.flexible()) >= 2
