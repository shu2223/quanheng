from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict

from quanheng import zh
from quanheng.problem.limits import MAX_ABS_NUMBER


class Model(BaseModel):
    """Base class of every Quanheng model: no extra fields, no NaN or infinity."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


def _within_limit(value: object) -> object:
    """Refuse a number larger than a decision may hold; every other check is the type's."""
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    if is_number and abs(value) > MAX_ABS_NUMBER:  # type: ignore[arg-type]
        raise ValueError(zh.NUMBER_TOO_LARGE)
    return value


# A number of a decision. The limit is the one problem files have: a decision built from a
# problem file holds no larger number than it, and arithmetic on numbers this size cannot
# leave what a float holds. Infinity is refused here too, with the same sentence.
Number = Annotated[float, BeforeValidator(_within_limit)]
