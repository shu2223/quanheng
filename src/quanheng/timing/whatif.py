"""What-if for the timing model (design 8): a few changes to the numbers, and the verdict
before and after, from the same seed.

Each input has a stream of its own, so an input left alone is drawn alike before and after,
and a difference between the two results comes from the changes only.
"""

import copy
from typing import Any

from pydantic import ValidationError

from quanheng._base import Model
from quanheng.errors import PatchError
from quanheng.patch import Change, PatchOp, patch_quantity
from quanheng.robustness import Thresholds
from quanheng.timing import zh
from quanheng.timing.model import DEFAULT_WAIT_COST, INPUT_ORDER, TimingModel
from quanheng.timing.result import TimingResult
from quanheng.timing.solve import solve_timing

_VALUE_ERROR_PREFIX = "Value error, "


class TimingWhatIfResult(Model):
    changes: list[Change]
    before: TimingResult
    after: TimingResult
    win_rate_delta: dict[str, float]
    winner_changed: bool
    level_changed: bool


def _issues(exc: ValidationError) -> list[tuple[str, str]]:
    """(place, message) for each problem, the place written like ``drop.probability``."""
    return [
        (".".join(str(part) for part in err["loc"]), err["msg"].removeprefix(_VALUE_ERROR_PREFIX))
        for err in exc.errors()
    ]


def apply_timing_patch(model: TimingModel, ops: list[PatchOp]) -> tuple[TimingModel, list[Change]]:
    """The model with the changes applied in order, and what each changed.

    A change that changes nothing, where it is applied, is refused, and so is one for an input
    the file does not have. The model the changes make is checked as a whole: what it may
    not be is said in the words of reading a file, with where.
    """
    data: dict[str, Any] = copy.deepcopy(model.model_dump())
    present = set(model.inputs())
    changes: list[Change] = []
    for op in ops:
        target = op.target
        if target not in INPUT_ORDER:
            raise PatchError(zh.PATCH_UNSUPPORTED_TARGET.format(target=target))
        if target not in present:
            raise PatchError(zh.PATCH_NO_SUCH_TARGET.format(target=target))
        if op.level is not None:
            raise PatchError(zh.PATCH_NO_LEVEL.format(target=target))
        group, _, field = target.partition(".")
        if target == "wait.cost":
            # What waiting costs is always an input, written or not: a change writes it.
            if data["wait"] is None:
                data["wait"] = {"name": zh.WAIT_NAME, "cost": None}
            if data["wait"]["cost"] is None:
                data["wait"]["cost"] = DEFAULT_WAIT_COST.model_dump()
        changes.append(patch_quantity(data[group][field], op))
    try:
        patched = TimingModel.model_validate(data)
    except ValidationError as exc:
        raise PatchError(zh.PATCH_INVALID_AFTER, _issues(exc)) from exc
    return patched, [Change.model_validate(c.model_dump()) for c in changes]


def compare_timing(
    model: TimingModel,
    ops: list[PatchOp],
    *,
    samples: int = 10_000,
    seed: int = 0,
    thresholds: Thresholds | None = None,
    analyses: bool = True,
) -> TimingWhatIfResult:
    """Before and after the changes, with the same seed. See `solve_timing` for ``analyses``."""
    patched, changes = apply_timing_patch(model, ops)
    before, after = (
        solve_timing(m, samples=samples, seed=seed, thresholds=thresholds, analyses=analyses)
        for m in (model, patched)
    )
    delta = {
        way: float(after.win_rates[way]) - float(before.win_rates[way]) for way in ("now", "wait")
    }
    return TimingWhatIfResult(
        changes=changes,
        before=before,
        after=after,
        win_rate_delta=delta,
        winner_changed=before.verdict.winner != after.verdict.winner,
        level_changed=before.verdict.level != after.verdict.level,
    )
