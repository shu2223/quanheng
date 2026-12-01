"""Carrying over from the last decision made from the same problem (design 9.7).

A new decision made from a problem file starts with every suggestion waiting for the user.
When they ask for it, what they settled last time is brought along: reference values, the
order and the scores of levels, and the weights. The rule that keeps this honest: something
is carried only when the file suggests, for that criterion, exactly what the last decision
recorded as the suggestion it settled, with exactly the same basis. Whatever differs, in
anything, stays waiting. "Bad" and "good" are judged each on its own.

Nothing here reads the problem library. The last decision carries what it was suggested and
why, and the comparison is with that record.
"""

from collections.abc import Sequence
from typing import Any, Literal, Protocol, TypeVar

from pydantic import ValidationError

from quanheng import zh
from quanheng._base import Model
from quanheng.choice.draft import DecisionDraft
from quanheng.choice.model import (
    AnchorOrigins,
    ChoiceModel,
    Criterion,
    SuggestedAnchor,
    SuggestedOrder,
)

Reason = Literal[
    # carried
    "confirmed",  # as the user confirmed it last time
    "changed",  # as the user changed it last time
    "weights",
    # a criterion of which nothing is carried
    "absent",  # the last decision has no criterion made from this one
    "ambiguous",  # it has more than one
    "kind_differs",  # a number then and levels now, or the other way round
    "text_differs",  # another name or unit
    # one reference value, or an order of levels
    "no_record",  # the last decision did not record what was suggested
    "was_unconfirmed",  # it was not settled last time
    "suggestion_differs",
    "basis_differs",
    "would_flip",  # alone, next to this time's other value, it would turn the scale round
    "levels_differ",
    "level_names_differ",
    # the weights
    "weights_default",  # never set by the user
    "criteria_differ",
    "scales_differ",  # set for other reference values or levels than this decision has
]

Side = Literal["bad", "good"]
SIDES: tuple[Side, Side] = ("bad", "good")


class Carried(Model):
    """One thing that was, or was not, carried over, and why."""

    # "criteria.<id>.bad", "criteria.<id>.good", "criteria.<id>.level_order", "weights"; or
    # "criteria.<id>" when nothing of the criterion could be carried
    target: str
    carried: bool
    reason: Reason
    text: str  # the sentence for the user


class Saved(Protocol):
    """A saved decision, as a store hands it over."""

    @property
    def id(self) -> str: ...

    @property
    def updated_at(self) -> str: ...

    @property
    def model(self) -> dict[str, Any]: ...


S = TypeVar("S", bound=Saved)


def complete(model: dict[str, Any]) -> ChoiceModel | None:
    """The decision in a saved file, when it is one that is filled in and settled.

    That is: a valid decision with nothing left to confirm. A draft with a gap, a file the
    engine does not take, and a decision in which something still waits are all None.
    """
    try:
        decision = ChoiceModel.model_validate(model)
    except ValidationError:
        return None
    return None if decision.unconfirmed_inputs() else decision


def _made_from(model: dict[str, Any], problem_id: str) -> bool:
    reference = model.get("problem")
    return isinstance(reference, dict) and reference.get("id") == problem_id


def pick_previous(decisions: Sequence[S], problem_id: str) -> S | None:
    """The decision to carry over from: the most recently saved complete one of this problem.

    Whichever version of the problem file it was made from. Of two saved at the same instant,
    the one the list of decisions shows first.
    """
    for saved in sorted(decisions, key=lambda s: (s.updated_at, s.id), reverse=True):
        if _made_from(saved.model, problem_id) and complete(saved.model) is not None:
            return saved
    return None


def _number(x: float) -> str:
    """A number in full, with separators: what is carried is shown to the last digit."""
    return f"{int(x):,}" if x.is_integer() and abs(x) < 1e15 else f"{x:,}"


def _unit(unit: str) -> str:
    return f" {unit}" if unit else ""


def _arrow(labels: list[str]) -> str:
    return zh.LEVEL_ARROW.join(labels)


def _not_carried(target: str, reason: Reason, template: str, name: str, **said: str) -> Carried:
    why = zh.CARRY_WHY[reason].format(**said)
    return Carried(
        target=target, carried=False, reason=reason, text=template.format(criterion=name, why=why)
    )


def _is_number(c: Criterion) -> bool:
    return c.levels is None


def _same_scale(now: Criterion, then: Criterion) -> bool:
    """Whether a weight set for `then` means the same for `now`.

    A weight says how much the step from "bad" to "good" matters, so it belongs to those two
    values; for levels, to the levels and which of them is worst and best.
    """
    return (
        now.from_problem is not None
        and then.from_problem == now.from_problem
        and (now.name, now.unit) == (then.name, then.unit)
        and (now.bad, now.good) == (then.bad, then.good)
        and [(level.id, level.label) for level in now.levels or []]
        == [(level.id, level.label) for level in then.levels or []]
        and _is_number(now) == _is_number(then)
    )


def _side_not_carried(c: Criterion, side: Side, reason: Reason, **said: str) -> Carried:
    template = zh.NOT_CARRIED_ANCHOR.replace("{side}", zh.SIDE_NAMES[side])
    return _not_carried(f"criteria.{c.id}.{side}", reason, template, c.name, **said)


def _anchors(now: Criterion, then: Criterion) -> tuple[Criterion, list[Carried]]:
    assert now.anchors is not None
    unit = _unit(now.unit)
    said: dict[Side, Carried] = {}
    eligible: dict[Side, SuggestedAnchor] = {}
    for side in SIDES:
        mark = getattr(now.anchors, side)
        if not isinstance(mark, SuggestedAnchor) or mark.state != "unconfirmed":
            continue  # nothing waits here: not ours to touch
        last = getattr(then.anchors, side) if then.anchors is not None else None
        if not isinstance(last, SuggestedAnchor):
            said[side] = _side_not_carried(now, side, "no_record")
        elif last.state not in ("confirmed", "changed"):
            said[side] = _side_not_carried(now, side, "was_unconfirmed")
        elif last.suggested != mark.suggested:
            said[side] = _side_not_carried(
                now,
                side,
                "suggestion_differs",
                this=_number(mark.suggested),
                then=_number(last.suggested),
                unit=unit,
            )
        elif last.basis != mark.basis:
            said[side] = _side_not_carried(now, side, "basis_differs")
        else:
            eligible[side] = last

    # One side alone must leave "good" on the side of "bad" where the file puts it now.
    # (Both together are the pair the user left last time, and that pair stands.)
    if len(eligible) == 1:
        (side,) = eligible
        other: Side = "good" if side == "bad" else "bad"
        pair = {side: getattr(then, side), other: getattr(now, other)}
        if (pair["good"] - pair["bad"]) * (now.good - now.bad) <= 0:
            del eligible[side]
            said[side] = _side_not_carried(
                now,
                side,
                "would_flip",
                value=_number(pair[side]),
                other=_number(pair[other]),
                unit=unit,
            )

    if not eligible:
        return now, [said[side] for side in SIDES if side in said]
    values = {side: getattr(now, side) for side in SIDES}
    marks = {side: getattr(now.anchors, side) for side in SIDES}
    for side, last in eligible.items():
        values[side] = getattr(then, side)
        # The record of last time, which is this time's suggestion and basis to the letter.
        marks[side] = last
        state: Literal["confirmed", "changed"] = (
            "changed" if last.state == "changed" else "confirmed"
        )
        said[side] = Carried(
            target=f"criteria.{now.id}.{side}",
            carried=True,
            reason=state,
            text=zh.CARRY_ANCHOR[state].format(
                criterion=now.name,
                side=zh.SIDE_NAMES[side],
                value=_number(values[side]),
                suggested=_number(last.suggested),
                unit=unit,
            ),
        )
    criterion = Criterion.model_validate(
        {
            **now.model_dump(),
            "bad": values["bad"],
            "good": values["good"],
            "anchors": AnchorOrigins(bad=marks["bad"], good=marks["good"]).model_dump(),
        }
    )
    return criterion, [said[side] for side in SIDES if side in said]


def _order(now: Criterion, then: Criterion) -> tuple[Criterion, list[Carried]]:
    assert now.levels is not None
    mark = now.level_order
    if not isinstance(mark, SuggestedOrder) or mark.state != "unconfirmed":
        return now, []
    target = f"criteria.{now.id}.level_order"
    last, levels = then.level_order, then.levels or []

    def no(reason: Reason, **words: str) -> tuple[Criterion, list[Carried]]:
        return now, [_not_carried(target, reason, zh.NOT_CARRIED_ORDER, now.name, **words)]

    if not isinstance(last, SuggestedOrder):
        return no("no_record")
    if last.state not in ("confirmed", "changed"):
        return no("was_unconfirmed")
    labels_then = {level.id: level.label for level in levels}
    if last.suggested != mark.suggested or sorted(labels_then) != sorted(mark.suggested):
        # The second half: last time's table is not these levels in some order.
        shown = [labels_then.get(level_id, level_id) for level_id in last.suggested]
        return no("levels_differ", then=_arrow(shown))
    if labels_then != {level.id: level.label for level in now.levels}:
        return no("level_names_differ")

    state: Literal["confirmed", "changed"] = "changed" if last.state == "changed" else "confirmed"
    criterion = Criterion.model_validate(
        {
            **now.model_dump(),
            "levels": [level.model_dump() for level in levels],
            "level_order": last.model_dump(),
        }
    )
    text = zh.CARRY_ORDER[state].format(
        criterion=now.name,
        order=_arrow([level.label for level in levels]),
        scores=zh.CARRY_SCORES_COMMA.join(_number(level.score) for level in levels),
    )
    return criterion, [Carried(target=target, carried=True, reason=state, text=text)]


def _criterion(now: Criterion, previous: ChoiceModel) -> tuple[Criterion, list[Carried]]:
    if now.from_problem is None:
        return now, []  # the user's own criterion: nothing was suggested, nothing waits
    waits = (
        any(
            isinstance(mark, SuggestedAnchor) and mark.state == "unconfirmed"
            for mark in (now.anchors.bad, now.anchors.good)
        )
        if now.anchors is not None
        else isinstance(now.level_order, SuggestedOrder) and now.level_order.state == "unconfirmed"
    )
    if not waits:
        return now, []
    target = f"criteria.{now.id}"

    def no(reason: Reason, **words: str) -> tuple[Criterion, list[Carried]]:
        return now, [_not_carried(target, reason, zh.NOT_CARRIED_CRITERION, now.name, **words)]

    matches = [c for c in previous.criteria if c.from_problem == now.from_problem]
    if not matches:
        return no("absent")
    if len(matches) > 1:
        return no("ambiguous")
    (then,) = matches
    if _is_number(now) != _is_number(then):
        return no("kind_differs")
    if (now.name, now.unit) != (then.name, then.unit):
        unit = zh.CARRY_THEN_UNIT.format(unit=then.unit) if then.unit else ""
        return no("text_differs", then_name=then.name, unit=unit)
    return _anchors(now, then) if _is_number(now) else _order(now, then)


def _weights(draft: DecisionDraft, previous: ChoiceModel) -> Carried | None:
    """Whether last time's weights fit this draft; None when they do."""

    def no(reason: Reason, **words: str) -> Carried:
        why = zh.CARRY_WHY[reason].format(**words)
        text = zh.NOT_CARRIED_WEIGHTS.format(why=why)
        return Carried(target="weights", carried=False, reason=reason, text=text)

    if not previous.weights.set_by_user:
        return no("weights_default")
    then = {c.id: c for c in previous.criteria}
    if set(then) != {c.id for c in draft.criteria}:
        return no("criteria_differ")
    moved = [c.name for c in draft.criteria if not _same_scale(c, then[c.id])]
    if moved:
        return no("scales_differ", criteria=zh.CARRY_NAMES_COMMA.join(f'"{n}"' for n in moved))
    return None


def carry_over(draft: DecisionDraft, previous: ChoiceModel) -> tuple[DecisionDraft, list[Carried]]:
    """`draft` with what `previous` settled brought along, and the list of what came and why.

    `draft` is what `instantiate` builds; `previous` is a complete decision made from a
    problem file of the same id (`pick_previous`). Criteria are paired by the id they have in
    the problem file (`from_problem`). The candidates and every cell of `draft` stay as they
    are, so the result still needs its numbers. Neither argument is changed.

    The list has one entry for each thing that waited in `draft`, in the order the engine
    lists what waits, and a last one for the weights.
    """
    criteria: list[Criterion] = []
    carried: list[Carried] = []
    for now in draft.criteria:
        criterion, said = _criterion(now, previous)
        criteria.append(criterion)
        carried += said

    refused = _weights(draft.model_copy(update={"criteria": criteria}), previous)
    weights = draft.weights if refused is not None else previous.weights
    carried.append(
        refused
        if refused is not None
        else Carried(target="weights", carried=True, reason="weights", text=zh.CARRY_WEIGHTS)
    )
    result = DecisionDraft.model_validate(
        {
            **draft.model_dump(),
            "criteria": [c.model_dump() for c in criteria],
            "weights": weights.model_dump(),
        }
    )
    return result, carried
