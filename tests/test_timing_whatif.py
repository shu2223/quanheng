"""What-if for the timing model (design 8): changes, the model they make, and the comparison."""

import re

import pytest
from timing_support import FLIGHT, make, raw

from quanheng.errors import PatchError, UnconfirmedInputError
from quanheng.patch import PatchOp
from quanheng.timing.whatif import apply_timing_patch, compare_timing

SAMPLES = 2_000


def op(target: str, kind: str, value: float) -> PatchOp:
    return PatchOp(target=target, op=kind, value=value)  # type: ignore[arg-type]


def test_every_target_takes_set_scale_and_shift():
    model = make(wait={"cost": 100})
    cases = {
        "now.price": (40000.0, 41000.0, 1.1, 1000.0),
        "wait.cost": (100.0, 300.0, 2.0, 100.0),
        "drop.probability": (0.3, 0.2, 0.5, -0.1),
        "drop.size": (5000.0, 4000.0, 0.5, -1000.0),
        "rise.probability": (0.4, 0.2, 0.5, -0.2),
        "rise.size": (6000.0, 3000.0, 0.5, -3000.0),
        "unavailable.probability": (0.05, 0.1, 2.0, 0.05),
        "unavailable.cost": (60000.0, 50000.0, 0.5, -10000.0),
        "plan_change.probability": (0.1, 0.2, 2.0, 0.1),
        "plan_change.loss": (8000.0, 5000.0, 0.5, -3000.0),
    }
    for target, (before, set_to, factor, delta) in cases.items():
        for kind, value, after in (
            ("set", set_to, set_to),
            ("scale", factor, before * factor),
            ("shift", delta, before + delta),
        ):
            patched, changes = apply_timing_patch(model, [op(target, kind, value)])
            [change] = changes
            assert change.target == target
            assert change.before == [pytest.approx(before)], (target, kind)
            assert change.after == [pytest.approx(after)], (target, kind)
            quantity = patched.quantity(target)
            assert quantity is not None and quantity.central == pytest.approx(after)


def test_the_model_is_not_changed_and_changes_apply_in_order():
    model = make()
    patched, changes = apply_timing_patch(
        model, [op("now.price", "scale", 2.0), op("now.price", "shift", 1.0)]
    )
    assert model.now.price.central == 40000
    assert patched.now.price.central == 80001
    assert [c.after for c in changes] == [[80000.0], [80001.0]]


def test_a_change_to_an_omitted_waiting_cost_writes_it():
    model = make(wait=None)
    assert model.wait is None
    patched, changes = apply_timing_patch(model, [op("wait.cost", "shift", 300.0)])
    assert changes[0].before == [0.0] and changes[0].after == [300.0]
    assert patched.wait is not None and patched.wait.cost is not None
    assert patched.wait.cost.central == 300.0
    assert not patched.wait_cost_omitted

    named_only = make(wait={"name": "再等等"})
    patched, changes = apply_timing_patch(named_only, [op("wait.cost", "set", 50.0)])
    assert changes[0].before == [0.0]
    assert patched.wait_name == "再等等" and patched.wait_cost.central == 50.0


def test_an_event_the_file_does_not_have_is_no_target():
    model = make(rise=None)
    with pytest.raises(PatchError, match=r"目标不存在: rise\.probability"):
        apply_timing_patch(model, [op("rise.probability", "set", 0.2)])


def test_a_level_is_refused():
    with pytest.raises(PatchError, match="没有档位"):
        apply_timing_patch(make(), [PatchOp(target="drop.size", op="set", level="high")])


@pytest.mark.parametrize("target", ["scores.a.b", "foo.bar", "now", "title", "drop"])
def test_an_unknown_target_is_refused(target: str):
    with pytest.raises(PatchError, match=f"不支持的目标: {re.escape(target)}"):
        apply_timing_patch(make(), [op(target, "set", 1.0)])


def test_a_change_that_changes_nothing_is_refused():
    with pytest.raises(PatchError):
        apply_timing_patch(make(), [op("now.price", "set", 40000.0)])
    with pytest.raises(PatchError):
        apply_timing_patch(make(), [op("drop.size", "scale", 1.0)])
    with pytest.raises(PatchError):
        apply_timing_patch(make(), [op("drop.size", "shift", 0.0)])


def test_the_changed_model_is_checked_as_a_whole_with_where():
    with pytest.raises(PatchError) as probability:
        apply_timing_patch(make(), [op("rise.probability", "set", 0.9)])
    assert probability.value.message == "改过之后的决策不成立，没有计算"
    assert probability.value.issues and all(place for place, _ in probability.value.issues)
    assert "rise.probability" in str(probability.value) or "drop" in str(probability.value)

    with pytest.raises(PatchError) as bigger:
        apply_timing_patch(make(), [op("drop.size", "set", 50000.0)])
    assert any(place.startswith("drop") for place, _ in bigger.value.issues)

    with pytest.raises(PatchError):
        apply_timing_patch(make(), [op("drop.probability", "set", 1.5)])
    with pytest.raises(PatchError):
        apply_timing_patch(make(), [op("now.price", "set", -5.0)])


def test_the_comparison_runs_both_from_the_same_seed():
    model = make()
    a = compare_timing(model, [op("rise.probability", "shift", 0.1)], samples=SAMPLES)
    b = compare_timing(model, [op("rise.probability", "shift", 0.1)], samples=SAMPLES)
    assert a.model_dump_json() == b.model_dump_json()
    assert a.before.meta.seed == a.after.meta.seed == 0
    assert a.win_rate_delta["now"] == pytest.approx(
        a.after.win_rates["now"] - a.before.win_rates["now"]
    )
    assert a.win_rate_delta["wait"] == pytest.approx(
        a.after.win_rates["wait"] - a.before.win_rates["wait"]
    )


def test_it_reports_a_flip_and_a_change_of_level():
    flight = make(**{k: v for k, v in FLIGHT.items() if k not in ("kind", "schema_version")})
    flipped = compare_timing(flight, [op("rise.size", "scale", 0.1)], samples=SAMPLES)
    assert flipped.before.verdict.winner == "now"
    assert flipped.after.verdict.winner == "wait"
    assert flipped.winner_changed

    same = compare_timing(flight, [op("now.price", "shift", 1.0)], samples=SAMPLES)
    assert not same.winner_changed


def test_an_input_left_alone_is_drawn_alike_before_and_after():
    flight = make(**{k: v for k, v in FLIGHT.items() if k not in ("kind", "schema_version")})
    result = compare_timing(flight, [op("drop.size", "scale", 1.2)], samples=SAMPLES)
    before = {o.outcome: o for o in result.before.outcomes}
    after = {o.outcome: o for o in result.after.outcomes}
    for name in ("rise", "unavailable", "plan_change"):
        assert before[name].probability == after[name].probability
    assert before["drop"].probability == after["drop"].probability
    assert before["drop"].wait != after["drop"].wait


def test_analyses_can_be_left_out():
    result = compare_timing(
        make(), [op("now.price", "shift", 100.0)], samples=SAMPLES, analyses=False
    )
    assert result.before.tipping_points == [] and result.after.tipping_points == []
    assert result.before.info_values == [] and result.after.info_values == []


def test_unconfirmed_inputs_are_refused_before_and_after():
    unconfirmed = raw(
        drop={
            "probability": {
                "value": {"kind": "exact", "value": 0.3},
                "source": {"type": "imported", "file": "flights.csv", "location": "C2"},
            },
            "size": 5000,
        }
    )
    from quanheng.timing.model import TimingModel

    model = TimingModel.model_validate(unconfirmed)
    assert model.unconfirmed_inputs() == ["drop.probability"]
    with pytest.raises(UnconfirmedInputError) as caught:
        compare_timing(model, [op("now.price", "shift", 100.0)], samples=SAMPLES)
    assert caught.value.targets == ["drop.probability"]

    confirmed = unconfirmed["drop"]["probability"] | {"confirmed": True}
    unconfirmed["drop"]["probability"] = confirmed
    result = compare_timing(
        TimingModel.model_validate(unconfirmed),
        [op("now.price", "shift", 100.0)],
        samples=SAMPLES,
    )
    assert result.after.verdict.win_rate >= 0
