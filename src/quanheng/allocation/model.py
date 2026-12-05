"""The allocation decision file (design 5): total, categories, optional choice, and weights."""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, ValidationError, model_validator
from pydantic_core import InitErrorDetails

from quanheng._base import Model, Number
from quanheng.allocation import zh
from quanheng.quantity import Quantity
from quanheng.text import fmt_number, format_quantity
from quanheng.weights import WeightSpec

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]

SCHEMA_VERSION: Literal[1] = 1
MIN_FLEXIBLE = 2
MAX_WEIGHTED = 10
MAX_CATEGORIES = 20
MIN_OPTIONS = 2
MAX_OPTIONS = 8
MIN_S = 0.01
MAX_S = 0.49
MIN_VALUE = 0.0
MAX_VALUE = 10.0


def half_ratio(lower: float, upper: float, half_value: float) -> float:
    """Where the half-value sits between `lower` and `upper`: 0 at lower, 1 at upper (5.3).

    Used identically by rule 5 validation and by the logarithmic curve formulas.
    """
    return (half_value - lower) / (upper - lower)


def _fail(loc: tuple[str, ...], text: str) -> ValidationError:
    return ValidationError.from_exception_data(
        "AllocationModel",
        [
            InitErrorDetails(
                type="value_error", loc=loc, input=None, ctx={"error": ValueError(text)}
            )
        ],
    )


def _fail_all(places: list[tuple[tuple[str, ...], str]]) -> ValidationError:
    return ValidationError.from_exception_data(
        "AllocationModel",
        [
            InitErrorDetails(
                type="value_error", loc=loc, input=None, ctx={"error": ValueError(text)}
            )
            for loc, text in places
        ],
    )


def _stated(q: Quantity) -> str:
    return format_quantity(q, fmt_number)


class FlexibleCategory(Model):
    kind: Literal["flexible"] = "flexible"
    id: Id
    name: str
    lower: Number
    upper: Number
    half: Quantity


class FixedCategory(Model):
    kind: Literal["fixed"] = "fixed"
    id: Id
    name: str
    amount: Quantity


class ByOptionCategory(Model):
    kind: Literal["by_option"] = "by_option"
    id: Id
    name: str


Category = Annotated[
    FlexibleCategory | FixedCategory | ByOptionCategory, Field(discriminator="kind")
]


class AllocationOption(Model):
    id: Id
    name: str
    note: str = ""
    amounts: dict[str, Quantity] = Field(default_factory=dict)
    value: Quantity


class AllocationChoice(Model):
    id: Id
    name: str
    options: list[AllocationOption]


def check_allocation_version(data: Any) -> Any:
    """Rule 1, before structure validation: a wrong or newer version stops at that sentence."""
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


def _half_endpoints(q: Quantity) -> tuple[float, ...]:
    low, high = q.bounds
    if hasattr(q.value, "mode"):
        return (low, float(q.value.mode), high)
    return (low, high)


def check_allocation_rules(
    *,
    total: Quantity | None,
    categories: list[FlexibleCategory | FixedCategory | ByOptionCategory] | Any,
    choice: Any,
    weights: WeightSpec,
    quantities: list[tuple[tuple[str, ...], Quantity]],
    require_complete_half: bool = True,
) -> None:
    """Shared validation of Rules 2–13 for both completed models and drafts."""
    found: list[tuple[tuple[str, ...], str]] = []

    # Rule 2: unique category ids, choice id distinct from categories, unique option ids.
    seen_cats: set[str] = set()
    for i, cat in enumerate(categories):
        if cat.id in seen_cats:
            found.append(
                (("categories", str(i), "id"), zh.DUPLICATE_CATEGORY_ID.format(cid=cat.id))
            )
        seen_cats.add(cat.id)
    if choice is not None:
        if choice.id in seen_cats:
            found.append((("choice", "id"), zh.CHOICE_ID_COLLIDES.format(cid=choice.id)))
        seen_opts: set[str] = set()
        for i, opt in enumerate(choice.options):
            if opt.id in seen_opts:
                found.append(
                    (
                        ("choice", "options", str(i), "id"),
                        zh.DUPLICATE_OPTION_ID.format(oid=opt.id),
                    )
                )
            seen_opts.add(opt.id)
    if found:
        raise _fail_all(found)

    # Rule 3: counts.
    flexibles = [c for c in categories if c.kind == "flexible"]
    weighted_count = len(flexibles) + (1 if choice is not None else 0)
    if len(flexibles) < MIN_FLEXIBLE:
        found.append(
            (("categories",), zh.TOO_FEW_FLEXIBLE.format(low=MIN_FLEXIBLE, count=len(flexibles)))
        )
    if weighted_count > MAX_WEIGHTED:
        found.append(
            (("categories",), zh.TOO_MANY_WEIGHTED.format(high=MAX_WEIGHTED, count=weighted_count))
        )
    if len(categories) > MAX_CATEGORIES:
        found.append(
            (
                ("categories",),
                zh.TOO_MANY_CATEGORIES.format(high=MAX_CATEGORIES, count=len(categories)),
            )
        )

    # Rule 10 & 11: by_option <-> choice coherence and option count/keys.
    by_opts = [c for c in categories if c.kind == "by_option"]
    if by_opts and choice is None:
        found.append((("choice",), zh.BY_OPTION_NEEDS_CHOICE))
    elif not by_opts and choice is not None:
        found.append((("choice",), zh.CHOICE_NEEDS_BY_OPTION))
    if choice is not None:
        n_opts = len(choice.options)
        if not (MIN_OPTIONS <= n_opts <= MAX_OPTIONS):
            found.append(
                (
                    ("choice", "options"),
                    zh.OPTION_COUNT.format(low=MIN_OPTIONS, high=MAX_OPTIONS, count=n_opts),
                )
            )
        expected_by_opt = {c.id for c in by_opts}
        for i, opt in enumerate(choice.options):
            if set(opt.amounts.keys()) != expected_by_opt:
                found.append(
                    (
                        ("choice", "options", str(i), "amounts"),
                        zh.OPTION_AMOUNTS_MISMATCH.format(
                            option=opt.id,
                            expected=", ".join(sorted(expected_by_opt)) or "（空）",
                            found=", ".join(sorted(opt.amounts.keys())) or "（空）",
                        ),
                    )
                )

    # Rule 12: weights keys match flexible categories + optional choice id.
    expected_weights = {c.id for c in flexibles} | ({choice.id} if choice is not None else set())
    if set(weights.values.keys()) != expected_weights:
        found.append(
            (
                ("weights", "values"),
                zh.WEIGHTS_KEYS_MISMATCH.format(
                    expected=", ".join(sorted(expected_weights)),
                    found=", ".join(sorted(weights.values.keys())),
                ),
            )
        )

    # Rule 4 & 9 & 5 on flexible categories.
    for i, cat in enumerate(categories):
        if cat.kind != "flexible":
            continue
        loc = ("categories", str(i))
        lo, hi = cat.lower, cat.upper
        bounds_ok = True
        if lo is not None and lo < 0:
            found.append(((*loc, "lower"), zh.BOUNDS_NEGATIVE.format(value=fmt_number(lo))))
            bounds_ok = False
        if lo is not None and hi is not None and not (lo < hi):
            found.append(
                (
                    (*loc, "upper"),
                    zh.BOUNDS_ORDER.format(lower=fmt_number(lo), upper=fmt_number(hi)),
                )
            )
            bounds_ok = False
        if cat.half.source.type != "user_input":
            found.append(((*loc, "half"), zh.HALF_MUST_BE_USER_INPUT))
        if bounds_ok and lo is not None and hi is not None and require_complete_half:
            q: Quantity = cat.half
            for x in _half_endpoints(q):
                s = half_ratio(float(lo), float(hi), float(x))
                if not (MIN_S <= s <= MAX_S):
                    found.append(((*loc, "half"), zh.HALF_OUT_OF_RANGE.format(text=_stated(q))))
                    break

    # Rule 6: total > 0.
    if total is not None and total.bounds[0] <= 0:
        found.append((("total",), zh.TOTAL_NOT_POSITIVE.format(text=_stated(total))))

    # Rule 7, 8, 13 on all complete quantities.
    for loc_path, q_item in quantities:
        if q_item.level is not None:
            found.append((loc_path, zh.LEVEL_NOT_ALLOWED))
    for i, cat in enumerate(categories):
        if cat.kind == "fixed" and hasattr(cat.amount, "bounds") and cat.amount.bounds[0] < 0:
            found.append(
                (
                    ("categories", str(i), "amount"),
                    zh.AMOUNT_NEGATIVE.format(text=_stated(cat.amount)),
                )
            )
    if choice is not None:
        for i, opt in enumerate(choice.options):
            for cid, amt in opt.amounts.items():
                if hasattr(amt, "bounds") and amt.bounds[0] < 0:
                    found.append(
                        (
                            ("choice", "options", str(i), "amounts", cid),
                            zh.AMOUNT_NEGATIVE.format(text=_stated(amt)),
                        )
                    )
            if hasattr(opt.value, "bounds"):
                vlo, vhi = opt.value.bounds
                if not (vlo >= MIN_VALUE and vhi <= MAX_VALUE):
                    found.append(
                        (
                            ("choice", "options", str(i), "value"),
                            zh.OPTION_VALUE_RANGE.format(text=_stated(opt.value)),
                        )
                    )

    if found:
        raise _fail_all(found)


class AllocationModel(Model):
    kind: Literal["allocation"] = "allocation"
    schema_version: Literal[1]
    title: str
    description: str = ""
    unit: str = ""
    total: Quantity
    categories: list[Category]
    choice: AllocationChoice | None = None
    weights: WeightSpec

    @model_validator(mode="before")
    @classmethod
    def _version_first(cls, data: Any) -> Any:
        return check_allocation_version(data)

    # ---- inspectors ----

    def flexible(self) -> list[FlexibleCategory]:
        return [c for c in self.categories if isinstance(c, FlexibleCategory)]

    def fixed(self) -> list[FixedCategory]:
        return [c for c in self.categories if isinstance(c, FixedCategory)]

    def by_option(self) -> list[ByOptionCategory]:
        return [c for c in self.categories if isinstance(c, ByOptionCategory)]

    def weighted_ids(self) -> list[str]:
        ids = [c.id for c in self.flexible()]
        if self.choice is not None:
            ids.append(self.choice.id)
        return ids

    def category_map(self) -> dict[str, Category]:
        return {c.id: c for c in self.categories}

    def numbers(self) -> list[tuple[str, Quantity]]:
        """Every Quantity in canonical order, paired with its dotted input target."""
        out: list[tuple[str, Quantity]] = [("total", self.total)]
        for cat in self.categories:
            if isinstance(cat, FixedCategory):
                out.append((f"categories.{cat.id}.amount", cat.amount))
            elif isinstance(cat, FlexibleCategory):
                out.append((f"categories.{cat.id}.half", cat.half))
        if self.choice is not None:
            by_opts = self.by_option()
            for opt in self.choice.options:
                for bcat in by_opts:
                    if bcat.id in opt.amounts:
                        out.append((f"options.{opt.id}.amounts.{bcat.id}", opt.amounts[bcat.id]))
                out.append((f"options.{opt.id}.value", opt.value))
        return out

    def quantity(self, target: str) -> Quantity | None:
        if target == "total":
            return self.total
        parts = target.split(".")
        if len(parts) == 3 and parts[0] == "categories":
            cat = self.category_map().get(parts[1])
            if isinstance(cat, FixedCategory) and parts[2] == "amount":
                return cat.amount
            if isinstance(cat, FlexibleCategory) and parts[2] == "half":
                return cat.half
            return None
        if self.choice is not None and parts[0] == "options" and len(parts) >= 3:
            opt = next((o for o in self.choice.options if o.id == parts[1]), None)
            if opt is None:
                return None
            if len(parts) == 3 and parts[2] == "value":
                return opt.value
            if len(parts) == 4 and parts[2] == "amounts":
                return opt.amounts.get(parts[3])
        return None

    def unconfirmed_inputs(self) -> list[str]:
        """Inputs waiting for confirmation before the engine will solve."""
        return [t for t, q in self.numbers() if q.needs_confirmation]

    def target_name(self, target: str) -> str:
        """Human-readable Chinese name of a target identifier."""
        if target == "total":
            return zh.TOTAL_NAME
        parts = target.split(".")
        cats = self.category_map()
        if len(parts) == 3 and parts[0] == "categories":
            cat = cats.get(parts[1])
            cname = cat.name.strip() if cat is not None else parts[1]
            cname = cname or parts[1]
            if parts[2] == "amount":
                return zh.FIXED_NAME.format(name=cname)
            if parts[2] == "half":
                return zh.HALF_NAME.format(name=cname)
            if parts[2] == "lower":
                return zh.LOWER_NAME.format(name=cname)
            if parts[2] == "upper":
                return zh.UPPER_NAME.format(name=cname)
        if len(parts) == 2 and parts[0] == "weights":
            wid = parts[1]
            if wid in cats:
                wname = cats[wid].name.strip() or wid
            elif self.choice is not None and wid == self.choice.id:
                wname = self.choice.name.strip() or wid
            else:
                wname = wid
            return zh.WEIGHT_NAME.format(name=wname)
        if self.choice is not None and parts[0] == "options" and len(parts) >= 3:
            opt = next((o for o in self.choice.options if o.id == parts[1]), None)
            oname = (opt.name.strip() if opt is not None else parts[1]) or parts[1]
            if len(parts) == 3 and parts[2] == "value":
                return zh.OPTION_VALUE_NAME.format(option=oname)
            if len(parts) == 4 and parts[2] == "amounts":
                cat = cats.get(parts[3])
                cname = (cat.name.strip() if cat is not None else parts[3]) or parts[3]
                return zh.OPTION_AMOUNT_NAME.format(option=oname, category=cname)
        return target

    @model_validator(mode="after")
    def _rules(self) -> "AllocationModel":
        check_allocation_rules(
            total=self.total,
            categories=self.categories,
            choice=self.choice,
            weights=self.weights,
            quantities=[(tuple(t.split(".")), q) for t, q in self.numbers()],
            require_complete_half=True,
        )
        return self
