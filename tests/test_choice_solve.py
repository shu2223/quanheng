import itertools

import numpy
import pytest
import scipy
from pydantic import ValidationError

import quanheng
from quanheng import zh
from quanheng.choice.explain import explain_choice
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import Thresholds
from quanheng.choice.solve import solve_choice
from quanheng.errors import ScaleError


def patched(model, fn):
    data = model.model_dump()
    fn(data)
    return ChoiceModel.model_validate(data)


def one_criterion(a, b, certainty="fixed"):
    return ChoiceModel.model_validate(
        {
            "title": "t",
            "options": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
            "criteria": [{"id": "q", "name": "Q", "bad": 0, "good": 10}],
            "scores": {"a": {"q": a}, "b": {"q": b}},
            "weights": {"values": {"q": 1}, "certainty": certainty},
        }
    )


def test_hand_model_result(hand_model):
    r = solve_choice(hand_model)
    assert (r.verdict.level, r.verdict.winner, r.verdict.runner_up) == ("clear", "a", "b")
    assert r.verdict.win_rate == 1.0 and r.verdict.std_error == 0.0
    assert r.win_rates == {"a": 1.0, "b": 0.0} and r.none_feasible_share == 0.0
    assert r.feasibility == {"a": 1.0, "b": 1.0}
    assert r.central_scores == pytest.approx({"a": 0.625, "b": 0.5})
    assert r.contributions["a"] == pytest.approx({"rent": 0.25, "commute": 0.375})
    assert r.contributions["b"] == pytest.approx({"rent": 0.375, "commute": 0.125})
    assert r.central_leader == "a" and r.warnings == [] and r.constraint_gaps == []
    assert r.margin.p50 == pytest.approx(0.125) and r.margin.used_share == 1.0
    assert len(r.margin.counts) == 20 and sum(r.margin.counts) == 10_000
    assert r.meta.model_dump() == {
        "seed": 0,
        "samples": 10_000,
        "engine_version": quanheng.__version__,
        "numpy_version": numpy.__version__,
        "scipy_version": scipy.__version__,
        "thresholds": {"clear": 0.9, "leaning": 0.7},
    }
    assert r.assumptions == [
        "independent_inputs",
        "linear_value",
        "uniform_range",
        "triangular_three_point",
        "proportional_weight_noise",
    ]


def test_known_win_rate_and_thresholds():
    m = one_criterion(5, [0, 20 / 3])  # A 的真实胜出率 0.75，远离 0.70 界线
    r = solve_choice(m)
    assert r.win_rates["a"] == pytest.approx(0.75, abs=0.015) and r.verdict.level == "leaning"
    assert r.verdict.std_error == pytest.approx(0.0043, abs=2e-4)
    custom = Thresholds(clear=0.6, leaning=0.5)
    r = solve_choice(m, thresholds=custom)
    assert r.verdict.level == "clear" and r.meta.thresholds == custom
    assert solve_choice(m, thresholds=Thresholds(leaning=0.8)).verdict.level == "toss_up"


@pytest.mark.parametrize(
    "clear, leaning",
    [(-1, 2), (0.5, 0.6), (0.9, 0), (0.9, -0.1), (1.1, 0.7), (0.6, 0.7)],
)
def test_thresholds_must_be_ordered_within_zero_and_one(clear, leaning):
    with pytest.raises(ValidationError):
        Thresholds(clear=clear, leaning=leaning)


@pytest.mark.parametrize("clear, leaning", [(1, 1), (0.7, 0.7), (1, 0.01), (0.9, 0.7)])
def test_thresholds_boundaries_are_allowed(clear, leaning):
    assert Thresholds(clear=clear, leaning=leaning).clear == clear


def test_win_rates_and_none_feasible_sum_to_one(rent_model):
    r = solve_choice(rent_model)
    assert sum(r.win_rates.values()) + r.none_feasible_share == pytest.approx(1.0)
    assert r.verdict.level == "leaning" and r.verdict.winner == "a"
    assert 0.78 < r.verdict.win_rate < 0.84


def test_mostly_infeasible(hand_model):
    m = patched(
        hand_model,
        lambda d: d.update(constraints=[{"criterion": "rent", "op": "<=", "threshold": 50000}]),
    )
    r = solve_choice(m)
    assert r.verdict.level == "mostly_infeasible" and r.verdict.winner is None
    assert r.none_feasible_share == 1.0 and r.margin is None and r.central_leader is None
    assert [g.model_dump() for g in r.constraint_gaps] == [
        {"index": 0, "criterion": "rent", "nearest_option": "b", "gap": 10000.0}
    ]
    assert r.tipping_points == [] and r.info_values == []


def test_same_inputs_give_identical_bytes(rent_model):
    assert solve_choice(rent_model).model_dump_json() == solve_choice(rent_model).model_dump_json()
    assert solve_choice(rent_model, seed=1).win_rates != solve_choice(rent_model).win_rates


def test_outside_anchor_warning(hand_model):
    r = solve_choice(patched(hand_model, lambda d: d["scores"]["a"].update(rent=95000)))
    assert [w.model_dump() for w in r.warnings] == [
        {"code": "outside_anchors", "target": "scores.a.rent"}
    ]


def test_central_values_can_disagree_with_sampling():
    r = solve_choice(one_criterion([0, 0, 10], 2))  # A 最可能是 0，但有 64% 的情况超过 2
    assert r.central_leader == "b" and r.verdict.winner == "a"
    assert r.win_rates["a"] == pytest.approx(0.64, abs=0.015)
    assert "central_disagrees" in [w.code for w in r.warnings]


def test_poor_consistency_warning(hand_model):
    r = solve_choice(patched(hand_model, lambda d: d["weights"].update(consistency_ratio=0.2)))
    assert "poor_consistency" in [w.code for w in r.warnings]


def test_a_lead_that_is_the_same_in_every_sample(hand_dict):
    # 领先的幅度每次抽样都一样（只差浮点误差）时，直方图也要画得出来
    hand_dict["scores"] = {"a": {"rent": 70000, "commute": 40}, "b": {"rent": 80000, "commute": 50}}
    hand_dict["weights"]["certainty"] = "medium"
    result = solve_choice(ChoiceModel.model_validate(hand_dict))
    assert result.verdict.winner == "a" and result.win_rates == {"a": 1.0, "b": 0.0}
    margin = result.margin
    assert margin is not None and margin.p5 == pytest.approx(0.25) == margin.p95
    assert sum(margin.counts) == 10_000 and max(margin.counts) == 10_000
    assert len(margin.bin_edges) == 21 and margin.bin_edges[0] < 0.25 < margin.bin_edges[-1]


# ---- 极端的数 ----


def decided_by_light(model: ChoiceModel, good: float, a: float, b: float) -> ChoiceModel:
    """The example with "light" made to carry the decision, its reference range 0 to `good`."""

    def edit(d):
        d["weights"].update(values={"rent": 1, "commute": 1, "light": 10, "size": 1})
        d["weights"]["certainty"] = "fixed"
        d["criteria"][2]["good"] = good
        d["scores"]["a"]["light"] = a
        d["scores"]["b"]["light"] = b

    return patched(model, edit)


def test_a_margin_too_wide_to_cut_into_bins_is_counted_as_the_one_value_it_is(rent_model):
    # Every number within the limit; the leader is ahead by nearly 10^15 in every sample, and
    # at that size twenty bins of the usual width are not numbers a float can tell apart.
    model = decided_by_light(rent_model, good=1, a=1e15, b=0)
    result = solve_choice(model, samples=1000)
    assert result.verdict.winner == "a"
    margin = result.margin
    assert margin is not None and margin.counts[10] == sum(margin.counts) == 1000
    edges = margin.bin_edges
    assert len(edges) == 21 and all(x < y for x, y in itertools.pairwise(edges))
    assert edges[0] < margin.p50 < edges[-1]
    assert explain_choice(model, result)


@pytest.mark.parametrize(
    ("good", "a"),
    [(5e-324, 6), (1e-300, 6), (0.5, 1e15), (1e-3, -1e13)],
    ids=["the smallest float", "1e-300", "half a unit", "below bad"],
)
def test_a_value_too_far_from_its_reference_values_is_refused_with_the_reason(rent_model, good, a):
    model = decided_by_light(rent_model, good=good, a=a, b=0)
    with pytest.raises(ScaleError) as exc:
        solve_choice(model)
    assert exc.value.targets == ["scores.a.light"]
    value = f"{a:,.0f}"
    assert str(exc.value) == zh.SCORE_TOO_FAR.format(
        option="A", criterion="采光", value=value, unit=" 分"
    )


def test_a_value_as_far_as_the_limit_is_computed(rent_model):
    model = decided_by_light(rent_model, good=1, a=1e15, b=-1e15)
    assert solve_choice(model, samples=1000).verdict.winner == "a"
