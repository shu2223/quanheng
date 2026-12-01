"""Carrying over from the last decision made from the same problem (design 9.7).

A new decision made from a problem file starts with every suggestion waiting for the user.
When they ask for it, what they settled last time is brought along: reference values, the
order and the scores of levels, and the weights. The rule that keeps this honest: something
is carried only when, for that criterion, the file says exactly what the user settled last
time. Whatever differs, in anything, stays waiting. "Bad" and "good" are judged each on its
own.

What "the same" is checked against has two parts. The last decision records what it was
suggested and why (the value, the basis with its quotes and their sources, the order of the
levels), and the name, unit and level names it was built with; the comparison is with that
record. What a criterion means beyond that (its definition, why it is compared, how to get
its value, what each level describes) is in the problem file only. So when the two decisions
come from different files, both files have to be at hand to show that these are unchanged;
a criterion whose file of last time is not at hand is not carried.
"""

import json
from collections.abc import Iterable, Sequence
from typing import Any, Literal, Protocol, TypeVar

from pydantic import ValidationError

from quanheng import zh
from quanheng._base import Model
from quanheng.choice.draft import DecisionDraft
from quanheng.choice.explain import fmt_number
from quanheng.choice.model import (
    AnchorOrigins,
    ChoiceModel,
    Criterion,
    SuggestedAnchor,
    SuggestedOrder,
)
from quanheng.problem import model as pf
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate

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
    "notes_differ",  # the file defines or describes it differently
    "file_gone",  # the file of last time is not at hand, so that cannot be told
    # one reference value, or an order of levels
    "no_record",  # the last decision did not record what was suggested
    "was_unconfirmed",  # it was not settled last time
    "suggestion_differs",
    "basis_differs",
    "would_flip",  # alone, next to this time's other value, it would turn the scale round
    "would_equal",  # alone, it would be the same number as this time's other value
    "levels_differ",
    "level_names_differ",
    # the weights
    "weights_default",  # never set by the user
    "criteria_differ",
    "scales_differ",  # set for other criteria, reference values or levels than these
]

Side = Literal["bad", "good"]
SIDES: tuple[Side, Side] = ("bad", "good")
Settled = Literal["confirmed", "changed"]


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


def complete(model: object) -> ChoiceModel | None:
    """The decision in a saved file, when it is one that is filled in and settled.

    That is: a valid decision with nothing left to confirm, whose text a file can hold. A
    draft with a gap, a file the engine does not take, a decision in which something still
    waits, and one with a mis-encoded character in a name (a lone surrogate, which no answer
    of the service could carry) are all None.
    """
    try:
        decision = ChoiceModel.model_validate(model)
        json.dumps(model, ensure_ascii=False).encode("utf-8")
    except (ValidationError, ValueError, TypeError):
        return None
    return None if decision.unconfirmed_inputs() else decision


def _made_from(model: object, problem_id: str) -> bool:
    reference = model.get("problem") if isinstance(model, dict) else None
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
    """A reference value in full: every digit of a whole number, with separators."""
    return f"{x:,.0f}" if x.is_integer() else f"{x:,}"


def _unit(unit: str) -> str:
    return f" {unit}" if unit else ""


def _arrow(labels: list[str]) -> str:
    return zh.LEVEL_ARROW.join(labels)


def _not_carried(target: str, reason: Reason, template: str, name: str, **said: str) -> Carried:
    why = zh.CARRY_WHY[reason].format(**said)
    return Carried(
        target=target, carried=False, reason=reason, text=template.format(criterion=name, why=why)
    )


# ---- what the files say beyond what a decision records ----

Notes = tuple[tuple[str, str, str], dict[str, str]]
Told = Literal["same", "differ", "unknown"]


def _notes(problem: pf.ProblemFile) -> dict[str, Notes]:
    """By criterion id: its definition, why, how to get it, and what each level describes."""
    notes: dict[str, Notes] = {}
    for c in problem.criteria:
        levels = c.input.levels if isinstance(c.input, pf.LevelsInput) else []
        described = {level.id: level.description for level in levels}
        notes[c.id] = ((c.definition, c.why, c.how_to_get), described)
    return notes


def _say_the_same(now: Notes, then: Notes) -> bool:
    """Which levels there are is judged with their order; here, what a level of both describes."""
    return now[0] == then[0] and all(
        text == then[1][level_id] for level_id, text in now[1].items() if level_id in then[1]
    )


class _Files:
    """Whether the two decisions' problem files say the same about a criterion."""

    def __init__(
        self, draft: DecisionDraft, previous: ChoiceModel, files: Iterable[pf.ProblemFile]
    ) -> None:
        now = draft.problem.hash if draft.problem is not None else None
        then = previous.problem.hash if previous.problem is not None else None
        self._same_file = now is not None and now == then
        # A file is known by the hash of its content, so only a file that hashes to what a
        # decision names is taken for that decision's file.
        by_hash = {content_hash(problem): problem for problem in files}
        self._now = _notes(by_hash[now]) if now in by_hash else None
        self._then = _notes(by_hash[then]) if then in by_hash else None

    def told(self, criterion_id: str) -> Told:
        if self._same_file:
            return "same"
        if self._now is None or self._then is None:
            return "unknown"
        if criterion_id not in self._now or criterion_id not in self._then:
            return "unknown"
        same = _say_the_same(self._now[criterion_id], self._then[criterion_id])
        return "same" if same else "differ"


# ---- one criterion ----


def _is_number(c: Criterion) -> bool:
    return c.levels is None


def _state(mark: SuggestedAnchor | SuggestedOrder) -> Settled:
    return "changed" if mark.state == "changed" else "confirmed"


def _side_not_carried(c: Criterion, side: Side, reason: Reason, **said: str) -> Carried:
    template = zh.NOT_CARRIED_ANCHOR.replace("{side}", zh.SIDE_NAMES[side])
    return _not_carried(f"criteria.{c.id}.{side}", reason, template, c.name, **said)


def _direction(bad: float, good: float) -> int:
    """Which way "good" lies from "bad": 1 above, -1 below, 0 when they are the same."""
    return (good > bad) - (good < bad)


def _anchors(now: Criterion, then: Criterion) -> tuple[Criterion, list[Carried]]:
    assert now.anchors is not None
    unit = _unit(now.unit)
    said: dict[Side, Carried] = {}
    eligible: dict[Side, SuggestedAnchor] = {}
    for side in SIDES:
        mark = getattr(now.anchors, side)
        if not isinstance(mark, SuggestedAnchor) or mark.state != "unconfirmed":
            continue  # nothing waits here: not ours to touch
        last = getattr(then.anchors, side, None)  # no mark at all is no record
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
        turned = _direction(pair["bad"], pair["good"])
        if turned != _direction(now.bad, now.good):
            del eligible[side]
            said[side] = _side_not_carried(
                now,
                side,
                "would_equal" if turned == 0 else "would_flip",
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
        state = _state(last)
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
    assert now.levels is not None and then.levels is not None
    mark, last, levels = now.level_order, then.level_order, then.levels
    if not isinstance(mark, SuggestedOrder) or mark.state != "unconfirmed":
        return now, []
    target = f"criteria.{now.id}.level_order"

    def no(reason: Reason, **words: str) -> tuple[Criterion, list[Carried]]:
        return now, [_not_carried(target, reason, zh.NOT_CARRIED_ORDER, now.name, **words)]

    if not isinstance(last, SuggestedOrder):
        return no("no_record")
    if last.state not in ("confirmed", "changed"):
        return no("was_unconfirmed")
    labels_then = {level.id: level.label for level in levels}
    if last.suggested != mark.suggested or sorted(labels_then) != sorted(mark.suggested):
        # The second half: last time's table is not these levels in some order. What the file
        # suggested last time is shown when every one of its levels still has a name here.
        known = all(level_id in labels_then for level_id in last.suggested)
        shown = _arrow([labels_then[level_id] for level_id in last.suggested]) if known else ""
        return no("levels_differ", then=zh.CARRY_LEVELS_THEN.format(order=shown) if shown else "")
    if labels_then != {level.id: level.label for level in now.levels}:
        return no("level_names_differ")

    state = _state(last)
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
        scores=zh.CARRY_SCORES_COMMA.join(fmt_number(level.score) for level in levels),
    )
    return criterion, [Carried(target=target, carried=True, reason=state, text=text)]


def _waits(c: Criterion) -> bool:
    """Whether a suggestion of this criterion still waits for the user."""
    if c.anchors is not None:
        marks: tuple[object, ...] = (c.anchors.bad, c.anchors.good)
    else:
        marks = (c.level_order,)
    return any(
        isinstance(mark, SuggestedAnchor | SuggestedOrder) and mark.state == "unconfirmed"
        for mark in marks
    )


def _counterpart(now: Criterion, previous: ChoiceModel, files: _Files) -> Criterion | Carried:
    """The criterion of the last decision that `now` may take from, or why there is none."""
    target = f"criteria.{now.id}"

    def no(reason: Reason, **words: str) -> Carried:
        return _not_carried(target, reason, zh.NOT_CARRIED_CRITERION, now.name, **words)

    matches = [c for c in previous.criteria if c.from_problem == now.from_problem]
    if now.from_problem is None or not matches:
        return no("absent")
    if len(matches) > 1:
        return no("ambiguous")
    (then,) = matches
    if _is_number(now) != _is_number(then):
        return no("kind_differs")
    if (now.name, now.unit) != (then.name, then.unit):
        unit = zh.CARRY_THEN_UNIT.format(unit=then.unit) if then.unit else ""
        return no("text_differs", then_name=then.name, unit=unit)
    told = files.told(now.from_problem)
    if told == "unknown":
        return no("file_gone")
    if told == "differ":
        return no("notes_differ")
    return then


def _same_scale(now: Criterion, then: Criterion) -> bool:
    """Whether a weight set for `then` means the same for `now`.

    A weight says how much the step from "bad" to "good" matters, so it belongs to those two
    values; for levels, to the levels and which of them is worst and best.
    """
    return (now.bad, now.good) == (then.bad, then.good) and [
        (level.id, level.label) for level in now.levels or []
    ] == [(level.id, level.label) for level in then.levels or []]


def carry_over(
    draft: DecisionDraft, previous: ChoiceModel, files: Iterable[pf.ProblemFile] = ()
) -> tuple[DecisionDraft, list[Carried]]:
    """`draft` with what `previous` settled brought along, and the list of what came and why.

    `draft` is what `instantiate` builds; `previous` is a complete decision made from a
    problem file of the same id (`pick_previous`). Criteria are paired by the id they have in
    the problem file (`from_problem`). The candidates and every cell of `draft` stay as they
    are, so the result still needs its numbers. Neither argument is changed.

    `files` are the problem files at hand. They matter when the two decisions name different
    files: then a criterion is carried only if both files are among them and say the same
    about it. Without them, nothing of such a criterion is carried.

    The list has one entry for each thing that waited in `draft`, in the order the engine
    lists what waits, and a last one for the weights.
    """
    at_hand = _Files(draft, previous, files)
    criteria: list[Criterion] = []
    carried: list[Carried] = []
    fits: dict[str, bool] = {}  # by id: last time's weight still means the same for it
    for now in draft.criteria:
        found = _counterpart(now, previous, at_hand)
        if isinstance(found, Carried):
            criteria.append(now)
            carried += [found] if now.from_problem is not None and _waits(now) else []
            fits[now.id] = False
            continue
        criterion, said = _anchors(now, found) if _is_number(now) else _order(now, found)
        criteria.append(criterion)
        carried += said
        fits[now.id] = found.id == now.id and _same_scale(criterion, found)

    def without_weights(reason: Reason, **words: str) -> Carried:
        why = zh.CARRY_WHY[reason].format(**words)
        text = zh.NOT_CARRIED_WEIGHTS.format(why=why)
        return Carried(target="weights", carried=False, reason=reason, text=text)

    weights = draft.weights
    moved = [c.name for c in draft.criteria if not fits[c.id]]
    if not previous.weights.set_by_user:
        carried.append(without_weights("weights_default"))
    elif {c.id for c in previous.criteria} != set(fits):
        carried.append(without_weights("criteria_differ"))
    elif moved:
        names = zh.CARRY_NAMES_COMMA.join(zh.CARRY_NAME.format(name=name) for name in moved)
        carried.append(without_weights("scales_differ", criteria=names))
    else:
        weights = previous.weights
        text = zh.CARRY_WEIGHTS_PAIRWISE if weights.pairwise else zh.CARRY_WEIGHTS
        carried.append(Carried(target="weights", carried=True, reason="weights", text=text))

    result = DecisionDraft.model_validate(
        {
            **draft.model_dump(),
            "criteria": [c.model_dump() for c in criteria],
            "weights": weights.model_dump(),
        }
    )
    return result, carried


# Candidates for a draft that is never kept: what is carried does not depend on them.
_PREVIEW_OPTIONS = ["1", "2"]


def preview(
    problem: pf.ProblemFile,
    problem_hash: str,
    previous: ChoiceModel,
    files: Iterable[pf.ProblemFile] = (),
) -> list[Carried]:
    """The list `carry_over` gives for a new decision of `problem` carried over from `previous`.

    For showing it before the user agrees, before any candidate is named. It is the list of
    `carry_over` itself, for a draft of `problem` with placeholder candidates: what is carried
    is about the criteria and the weights, and the candidates have no part in it. `problem`
    must have passed the checker and `problem_hash` is its content hash, as for `instantiate`.
    """
    draft = instantiate(problem, problem_hash, _PREVIEW_OPTIONS)
    return carry_over(draft, previous, files)[1]
