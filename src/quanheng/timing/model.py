"""The timing model's file: what it holds and the rules it has to keep (design 5.5, 5.6)."""

from typing import Any, Literal

from pydantic import ValidationError, model_validator
from pydantic_core import InitErrorDetails

from quanheng._base import Model
from quanheng.quantity import Exact, Quantity
from quanheng.text import fmt_number, fmt_rate, format_quantity
from quanheng.timing import zh

SCHEMA_VERSION: Literal[1] = 1
PROBABILITY_SUM_TOLERANCE = 1e-9

# The inputs, in the order every list of them is written (5.5). The names are used in the
# random streams, the lists of what waits for confirmation, the tipping points, the value of
# information and the what-if: they are not to be changed.
INPUT_ORDER = (
    "now.price",
    "wait.cost",
    "drop.probability",
    "drop.size",
    "rise.probability",
    "rise.size",
    "unavailable.probability",
    "unavailable.cost",
    "plan_change.probability",
    "plan_change.loss",
)
DEFAULT_WAIT_COST = Quantity(value=Exact(value=0.0))


class NowOption(Model):
    name: str = zh.NOW_NAME
    price: Quantity


class WaitOption(Model):
    name: str = zh.WAIT_NAME
    cost: Quantity | None = None


class PriceChange(Model):
    """The price drops, or rises, when the time comes: how likely and by how much."""

    probability: Quantity
    size: Quantity
    relative: bool = False  # the size is a share of the price, not an amount


class Unavailable(Model):
    probability: Quantity
    cost: Quantity  # what the other way of getting it costs in all, not the extra


class PlanChange(Model):
    probability: Quantity
    loss: Quantity
    relative: bool = False


def _fail(loc: tuple[str, ...], text: str) -> ValidationError:
    return ValidationError.from_exception_data(
        "TimingModel",
        [
            InitErrorDetails(
                type="value_error", loc=loc, input=None, ctx={"error": ValueError(text)}
            )
        ],
    )


def _fail_all(places: list[tuple[tuple[str, ...], str]]) -> ValidationError:
    return ValidationError.from_exception_data(
        "TimingModel",
        [
            InitErrorDetails(
                type="value_error", loc=loc, input=None, ctx={"error": ValueError(text)}
            )
            for loc, text in places
        ],
    )


def _stated(q: Quantity, fmt: Any = fmt_number) -> str:
    return format_quantity(q, fmt)


class TimingModel(Model):
    kind: Literal["timing"] = "timing"
    # No default: there is no older file to take care of, so a file says which version it is.
    schema_version: Literal[1]
    title: str
    description: str = ""
    unit: str = ""
    now: NowOption
    wait: WaitOption | None = None
    drop: PriceChange | None = None
    rise: PriceChange | None = None
    unavailable: Unavailable | None = None
    plan_change: PlanChange | None = None

    @model_validator(mode="before")
    @classmethod
    def _version_first(cls, data: Any) -> Any:
        """Rule 1, before anything else: a file of another version gets that sentence only,
        not the list of every field it has that this version does not know."""
        if not isinstance(data, dict):
            return data
        version = data.get("schema_version")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise _fail(("schema_version",), zh.SCHEMA_VERSION_BAD)
        if version > SCHEMA_VERSION:
            raise _fail(
                ("schema_version",), zh.SCHEMA_TOO_NEW.format(found=version, known=SCHEMA_VERSION)
            )
        return data

    # ---- what the model holds ----

    @property
    def wait_name(self) -> str:
        return self.wait.name if self.wait is not None else zh.WAIT_NAME

    @property
    def wait_cost_omitted(self) -> bool:
        return self.wait is None or self.wait.cost is None

    @property
    def wait_cost(self) -> Quantity:
        """What waiting costs by itself; nothing when the file does not say (5.4)."""
        if self.wait is None or self.wait.cost is None:
            return DEFAULT_WAIT_COST
        return self.wait.cost

    def quantity(self, target: str) -> Quantity | None:
        """The number an input stands for; none for an input of something not written."""
        if target == "now.price":
            return self.now.price
        if target == "wait.cost":
            return self.wait_cost
        group, _, field = target.partition(".")
        part = getattr(self, group, None)
        if part is None:
            return None
        found = getattr(part, field, None)
        return found if isinstance(found, Quantity) else None

    def is_relative(self, target: str) -> bool:
        """Whether the number is a share of the price (4.3), not an amount."""
        if target not in ("drop.size", "rise.size", "plan_change.loss"):
            return False
        part = getattr(self, target.split(".")[0])
        return bool(part is not None and part.relative)

    def inputs(self) -> list[str]:
        """The inputs the model has, in the fixed order."""
        return [t for t in INPUT_ORDER if self.quantity(t) is not None]

    def numbers(self) -> list[tuple[str, Quantity]]:
        return [(t, q) for t in INPUT_ORDER if (q := self.quantity(t)) is not None]

    def unconfirmed_inputs(self) -> list[str]:
        """What waits for the user's confirmation; the engine computes only when empty."""
        return [t for t, q in self.numbers() if q.needs_confirmation]

    # ---- the rules (5.6): the first one broken is the one reported ----

    @model_validator(mode="after")
    def _rules(self) -> "TimingModel":
        for rule in (
            self._rule_2,
            self._rule_3,
            self._rule_4,
            self._rule_6,
            self._rule_7,
            self._rule_8,
            self._rule_9,
            self._rule_10,
        ):
            found = rule()
            if found:
                raise _fail_all(found)
        return self

    def _rule_2(self) -> list[tuple[tuple[str, ...], str]]:
        found: list[tuple[tuple[str, ...], str]] = []
        for target, q in self.numbers():
            loc = tuple(target.split("."))
            if q.level is not None:
                found.append((loc, zh.LEVEL_NOT_ALLOWED))
            if q.unit not in ("", self.unit):
                found.append(
                    (loc, zh.UNIT_MISMATCH.format(unit=self.unit or "（空）", value=q.unit))
                )
        return found

    def _rule_3(self) -> list[tuple[tuple[str, ...], str]]:
        found: list[tuple[tuple[str, ...], str]] = []
        now, wait = self.now.name.strip(), self.wait_name.strip()
        if not now:
            found.append((("now", "name"), zh.NAME_BLANK))
        if not wait:
            found.append((("wait", "name"), zh.NAME_BLANK))
        if now and wait and now == wait:
            found.append((("wait", "name"), zh.NAMES_SAME.format(name=wait)))
        return found

    def _rule_4(self) -> list[tuple[tuple[str, ...], str]]:
        if all(x is None for x in (self.drop, self.rise, self.unavailable, self.plan_change)):
            return [((), zh.NO_EVENT)]
        return []

    def _rule_6(self) -> list[tuple[tuple[str, ...], str]]:
        if not self.now.price.bounds[0] > 0:
            return [(("now", "price"), zh.PRICE_NOT_POSITIVE)]
        return []

    def _probabilities(self) -> list[tuple[str, Quantity]]:
        return [(t, q) for t, q in self.numbers() if t.endswith(".probability")]

    def _rule_7(self) -> list[tuple[tuple[str, ...], str]]:
        found: list[tuple[tuple[str, ...], str]] = []
        for target, q in self._probabilities():
            low, high = q.bounds
            if not (low >= 0 and high <= 1):
                text = _stated(q, fmt_number)
                found.append((tuple(target.split(".")), zh.PROBABILITY_RANGE.format(text=text)))
        return found

    def _rule_8(self) -> list[tuple[tuple[str, ...], str]]:
        total = 0.0
        places: list[tuple[tuple[str, ...], str]] = []
        for target in ("drop.probability", "rise.probability", "unavailable.probability"):
            q = self.quantity(target)
            if q is not None:
                total = total + q.bounds[1]  # one by one, in this order: not the built-in sum
                places.append((tuple(target.split(".")), ""))
        if total > 1.0 + PROBABILITY_SUM_TOLERANCE:
            text = zh.PROBABILITY_SUM.format(total=fmt_rate(total))
            return [(loc, text) for loc, _ in places]
        return []

    def _rule_9(self) -> list[tuple[tuple[str, ...], str]]:
        found: list[tuple[tuple[str, ...], str]] = []
        for target in (
            "drop.size",
            "rise.size",
            "unavailable.cost",
            "plan_change.loss",
            "wait.cost",
        ):
            q = self.quantity(target)
            if q is None or (target == "wait.cost" and self.wait_cost_omitted):
                continue
            if q.bounds[0] < 0:
                template = zh.NOT_NEGATIVE_DROP if target == "drop.size" else zh.NOT_NEGATIVE
                found.append(
                    (
                        tuple(target.split(".")),
                        template.format(what=zh.INPUT_NAMES[target], text=_stated(q, fmt_number)),
                    )
                )
        return found

    def _rule_10(self) -> list[tuple[tuple[str, ...], str]]:
        if self.drop is None:
            return []
        size, high = self.drop.size, self.drop.size.bounds[1]
        if self.drop.relative:
            if high > 1:
                text = zh.DROP_RATIO_TOO_BIG.format(text=_stated(size, fmt_number))
                return [(("drop", "size"), text)]
        elif high > self.now.price.bounds[0]:
            text = zh.DROP_MONEY_TOO_BIG.format(
                price=fmt_number(self.now.price.bounds[0]), text=_stated(size, fmt_number)
            )
            return [(("drop", "size"), text)]
        return []
