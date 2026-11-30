"""The identity of a problem file: a hash of its content, not of its bytes.

Two files that say the same thing have the same identity however they are laid out: key
order, whitespace, a BOM, ``70000`` or ``70000.0``, an empty list written out or left out.
Only a file that passed the checker has an identity; call these on what `load_bytes` returns.
"""

import hashlib
import json
from typing import Any

from quanheng.problem.model import ProblemFile


def _normalise(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: _normalise(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_normalise(item) for item in node]
    if isinstance(node, float) and node == 0:
        return 0.0  # negative zero is the same number
    return node


def canonical_bytes(problem: ProblemFile) -> bytes:
    """The content as compact UTF-8 JSON: defaults filled in, keys sorted, numbers as floats.

    The result is itself a compliant problem file with the same identity. Raises ValueError
    for a number that is not finite, which no checked file contains.
    """
    data = _normalise(problem.model_dump(mode="json", exclude_none=True))
    text = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return text.encode("utf-8")


def content_hash(problem: ProblemFile) -> str:
    """SHA-256 of the canonical form, as 64 hexadecimal digits."""
    return hashlib.sha256(canonical_bytes(problem)).hexdigest()
