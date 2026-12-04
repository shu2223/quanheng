"""How numbers are written, and the structure sentences of an explanation come in.

Shared by every kind of model: a number is written one way wherever it appears.
"""

import math
from collections.abc import Callable, Sequence

from quanheng import zh
from quanheng._base import Model
from quanheng.quantity import Exact, Quantity, Range
from quanheng.robustness import Thresholds


def fmt_number(x: float) -> str:
    r = float(f"{x:.4g}")
    if abs(r) >= 1000:
        return f"{round(r):,}"
    if r.is_integer():
        return str(int(r))
    return f"{r:g}"


def fmt_money(x: float) -> str:
    """An amount of money: whole units with separators from 1,000 up, else four digits.

    Two prices a few hundred apart must stay told apart, which four significant digits
    would not do for a five-digit amount (39,375 would read 39,380).
    """
    if abs(x) >= 1000:
        return f"{round(x):,}"
    shown = fmt_number(x)
    return "0" if shown in ("-0", "0") else shown


def fmt_rate(p: float) -> str:
    """A probability or a ratio as a percentage, to four significant digits."""
    shown = fmt_number(p * 100)
    return f"{'0' if shown in ('-0', '0') else shown}%"


def _whole_percent(p: float) -> int:
    return int(f"{p * 100:.0f}")


def fmt_percent(p: float) -> str:
    """A share as a whole percent that never rounds onto 0% or 100% unless it is exactly that."""
    if p == 0:
        return "0%"
    if p == 1:
        return "100%"
    if p < 0.005:
        return "<1%"
    if p >= 0.995:
        return ">99%"
    # 0.005 * 100 is exactly 0.5 in binary, which rounds half to even, i.e. to 0.
    return f"{max(_whole_percent(p), 1)}%"


def verdict_percent(p: float, thresholds: Thresholds) -> str:
    """The verdict's win rate; never rounded up onto a level threshold that p is below."""
    shown = _whole_percent(p)
    for threshold in (thresholds.clear, thresholds.leaning):
        if p < threshold <= shown / 100:
            return f"{math.floor(p * 1000) / 10:.1f}%"
    return fmt_percent(p)


def format_numbers(nums: Sequence[float], fmt: Callable[[float], str]) -> str:
    """One, two or three numbers as a value, a range or a three-point estimate."""
    if len(nums) == 1:
        return fmt(nums[0])
    if len(nums) == 2:
        return zh.RANGE_TEXT.format(low=fmt(nums[0]), high=fmt(nums[1]))
    return zh.THREE_POINT_TEXT.format(low=fmt(nums[0]), mode=fmt(nums[1]), high=fmt(nums[2]))


def format_quantity(q: Quantity, fmt: Callable[[float], str]) -> str:
    v = q.value
    if isinstance(v, Exact):
        return format_numbers([v.value], fmt)
    if isinstance(v, Range):
        return format_numbers([v.low, v.high], fmt)
    return format_numbers([v.low, v.mode, v.high], fmt)


def numbers_text(nums: list[float]) -> str:
    return format_numbers(nums, fmt_number)


def quantity_text(q: Quantity) -> str:
    return format_quantity(q, fmt_number)


class Line(Model):
    """One sentence of an explanation, optionally about one input of the model."""

    text: str
    target: str | None = None  # e.g. "scores.a.rent" or "weights.rent"


class Section(Model):
    """A titled list: `items` are about single inputs, `notes` summarise the rest."""

    title: str
    items: list[Line]
    notes: list[str]


def bulleted(section: Section) -> list[str]:
    return [
        section.title,
        *(zh.BULLET + line.text for line in section.items),
        *(zh.BULLET + note for note in section.notes),
    ]
