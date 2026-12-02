"""Finding the one JSON object in what a model wrote.

A model is asked for a JSON object and nothing else. Some wrap it in a code fence, some think
aloud first. This finds the object; whether it is the right object is each feature's business.
"""

import json
import re
from typing import Any

from quanheng.llm.errors import OutputRejected
from quanheng.llm.zh import transport as zh

# How many places an object may start at before giving up: each try can read to the end of
# the text, and a reply made of nothing but opening braces would otherwise cost its square.
_MAX_STARTS = 50
_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _no_constant(name: str) -> Any:
    raise ValueError(name)  # NaN, Infinity, -Infinity: not JSON, and not numbers we can use


def _no_twice(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate key")  # the second value would silently win
    return dict(pairs)


def json_text(reply: str, *, max_chars: int) -> str:
    """The text of the first JSON object in `reply`, as it was written.

    Nothing is judged here but that an object can be read from that place: duplicate keys
    and `NaN` are left in, for whoever reads the text next to find and report.
    """
    if len(reply) > max(max_chars * 4, max_chars + 20_000):
        raise OutputRejected("R1", zh.REJECTED_TOO_LONG)
    text = _THINKING.sub("", reply)
    decoder = json.JSONDecoder()
    starts = 0
    at = text.find("{")
    while at != -1 and starts < _MAX_STARTS:
        starts += 1
        try:
            value, end = decoder.raw_decode(text, at)
        except (ValueError, RecursionError):
            at = text.find("{", at + 1)
            continue
        if isinstance(value, dict):
            found = text[at:end]
            if len(found) > max_chars:
                raise OutputRejected("R1", zh.REJECTED_TOO_LONG)
            return found
        at = text.find("{", end)
    raise OutputRejected("R1", zh.REJECTED_NO_OBJECT)


def json_object(reply: str, *, max_chars: int) -> dict[str, Any]:
    """The first JSON object in `reply`, read strictly: no `NaN`, no key twice."""
    text = json_text(reply, max_chars=max_chars)
    try:
        value = json.loads(text, parse_constant=_no_constant, object_pairs_hook=_no_twice)
    except (ValueError, RecursionError):
        raise OutputRejected("R2", zh.REJECTED_BAD_JSON) from None
    if not isinstance(value, dict):  # cannot happen after `json_text`; kept for the type
        raise OutputRejected("R1", zh.REJECTED_NO_OBJECT)
    return value
