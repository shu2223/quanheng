"""Phase one: from bytes to a JSON object.

The file is untrusted. Its size, nesting and number lengths are checked on the text before the
parser sees it, so no input can exhaust the parser. Every way of failing is a numbered finding.
"""

import json
import re
from collections import Counter
from typing import Any

from quanheng.problem import chars, limits, zh
from quanheng.problem.rules import Finding, finding, loc_text

Loc = tuple[str | int, ...]

_BOM = chr(0xFEFF)
# A string (closed or running to the end of the text), a bracket, or a number.
_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"?|[\[\]{}]|-?[0-9][0-9.eE+-]*', re.DOTALL)
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"?', re.DOTALL)
_SURROGATE = re.compile(f"[{chr(0xD800)}-{chr(0xDFFF)}]")
_COMMENT = re.compile(r"//|/\*")
_TRAILING_COMMA = re.compile(r",\s*[}\]]")
_PYTHON_LITERAL = re.compile(r"\b(?:True|False|None)\b")
_CONSTANT = re.compile(r"NaN|Infinity")


class _Pairs(list[tuple[str, Any]]):
    """The members of one JSON object in file order, duplicates kept."""


class _ConstantError(ValueError):
    """The text holds NaN or Infinity, which Python's parser would accept."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.name = name


def _reject_constant(name: str) -> Any:
    raise _ConstantError(name)


def json_type(value: object) -> str:
    """The JSON type of a parsed value, as a key of `zh.JSON_TYPE_NAMES`."""
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "list"
    if isinstance(value, str):
        return "string"
    if isinstance(value, bool):
        return "boolean"
    if value is None:
        return "null"
    return "number"


def _line(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _decode(data: bytes) -> tuple[str | None, list[Finding]]:
    try:
        return data.decode("utf-8"), []
    except UnicodeDecodeError as exc:
        encoding = None
        if data[:4] in (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff"):
            encoding = "UTF-32"
        elif data[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in data[:4]:
            encoding = "UTF-16 或 UTF-32"
        message = (
            zh.NOT_UTF8_LOOKS_LIKE.format(encoding=encoding)
            if encoding
            else zh.NOT_UTF8.format(offset=exc.start)
        )
        return None, [finding("P001", "", message, zh.NOT_UTF8_FIX)]


def _scan(text: str) -> list[Finding]:
    """Nesting depth and number lengths, read off the text without parsing it."""
    findings: list[Finding] = []
    depth = 0
    long_number_seen = False
    for match in _TOKEN.finditer(text):
        token = match.group()
        first = token[0]
        if first == '"':
            continue
        if first in "[{":
            depth += 1
            if depth > limits.MAX_DEPTH:
                message = zh.TOO_DEEP.format(
                    limit=limits.MAX_DEPTH, line=_line(text, match.start())
                )
                findings.append(finding("P006", "", message, zh.TOO_DEEP_FIX))
                break
        elif first in "]}":
            depth = max(depth - 1, 0)
        elif len(token) > limits.MAX_NUMBER_CHARS and not long_number_seen:
            long_number_seen = True
            message = zh.NUMBER_TOO_LONG.format(
                line=_line(text, match.start()),
                length=len(token),
                limit=limits.MAX_NUMBER_CHARS,
            )
            findings.append(finding("P007", "", message, zh.NUMBER_TOO_LONG_FIX))
    return findings


def _mask_strings(text: str) -> str:
    """The text with the inside of every string blanked, positions unchanged."""
    return _STRING.sub(lambda m: '"' + " " * (len(m.group()) - 2) + '"', text)


def _bad_json(text: str, exc: json.JSONDecodeError | _ConstantError) -> Finding:
    """One P003 finding that names the most likely slip instead of quoting the parser."""
    masked = _mask_strings(text)
    stripped = text.strip()
    hints: list[tuple[str, str]] = []

    if isinstance(exc, _ConstantError):
        found = _CONSTANT.search(masked)
        pos = found.start() if found else 0
        problem = zh.JSON_PROBLEM_CONSTANT.format(name=exc.name)
        hints.append(zh.JSON_HINT_CONSTANT)
        message_kind = ""
    else:
        pos = exc.pos
        message_kind = exc.msg
        problem = zh.JSON_PROBLEMS.get(exc.msg, zh.JSON_PROBLEM_UNKNOWN)
        if pos >= len(text.rstrip()) and not message_kind.startswith("Unterminated"):
            problem = zh.JSON_PROBLEM_ENDS_EARLY

    fenced = stripped.startswith("```") or stripped.endswith("```")
    if "\x00" in text:
        hints.append(zh.JSON_HINT_NUL)
    if fenced:
        hints.append(zh.JSON_HINT_FENCE)
    elif stripped[:1] not in ("{", "[") and "{" in stripped:
        hints.append(zh.JSON_HINT_TEXT_BEFORE)
    if message_kind == "Extra data" and not fenced:
        hints.append(zh.JSON_HINT_TEXT_AFTER)
    if _COMMENT.search(masked):
        hints.append(zh.JSON_HINT_COMMENT)
    if _TRAILING_COMMA.search(masked):
        hints.append(zh.JSON_HINT_TRAILING_COMMA)
    if "'" in masked:
        hints.append(zh.JSON_HINT_SINGLE_QUOTE)
    if _PYTHON_LITERAL.search(masked):
        hints.append(zh.JSON_HINT_PYTHON)
    if message_kind.startswith("Invalid control character"):
        at = text[pos : pos + 1]
        if at in ("\n", "\r"):
            hints.append(zh.JSON_HINT_NEWLINE)
        elif at == "\t":
            hints.append(zh.JSON_HINT_TAB)
    if message_kind.startswith("Expecting property name") and not hints and pos < len(stripped):
        hints.append(zh.JSON_HINT_UNQUOTED_KEY)
    if not hints and (pos >= len(text.rstrip()) or message_kind.startswith("Unterminated")):
        hints.append(zh.JSON_HINT_TRUNCATED)

    line = _line(text, pos)
    column = pos - (text.rfind("\n", 0, pos) + 1) + 1
    message = zh.BAD_JSON.format(line=line, column=column, problem=problem)
    causes = [cause for cause, _ in hints if cause != problem]  # not what was just said
    if causes:
        message += zh.BAD_JSON_CAUSES.format(causes="；".join(causes))
    fix = "".join(fix for _, fix in hints) or zh.BAD_JSON_FIX
    return finding("P003", "", message, fix)


def _surrogate(text: str) -> str | None:
    found = _SURROGATE.search(text)
    return chars.show(found.group()).strip('"') if found else None


def _build(node: Any, loc: Loc, findings: list[Finding]) -> Any:
    """Plain dicts and lists from the parsed tree; reports duplicate keys and lone surrogates."""
    if isinstance(node, _Pairs):
        counts = Counter(key for key, _ in node)
        reported: set[str] = set()
        result: dict[str, Any] = {}
        for key, value in node:
            here = (*loc, key)
            if key not in reported:
                reported.add(key)
                if counts[key] > 1:
                    message = zh.DUPLICATE_KEY.format(key=chars.show(key), count=counts[key])
                    findings.append(finding("P005", loc_text(here), message, zh.DUPLICATE_KEY_FIX))
                bad = _surrogate(key)
                if bad:
                    message = zh.LONE_SURROGATE_KEY.format(char=bad)
                    findings.append(finding("P008", loc_text(here), message, zh.LONE_SURROGATE_FIX))
            result[key] = _build(value, here, findings)
        return result
    if isinstance(node, list):
        return [_build(item, (*loc, i), findings) for i, item in enumerate(node)]
    if isinstance(node, str):
        bad = _surrogate(node)
        if bad:
            message = zh.LONE_SURROGATE_VALUE.format(char=bad)
            findings.append(finding("P008", loc_text(loc), message, zh.LONE_SURROGATE_FIX))
    return node


def too_large(size: int) -> Finding:
    message = zh.TOO_LARGE.format(size=size, limit=limits.MAX_BYTES)
    return finding("P002", "", message, zh.TOO_LARGE_FIX)


def read(data: bytes) -> tuple[dict[str, Any] | None, list[Finding]]:
    """The JSON object in these bytes, or the findings that say why there is none."""
    if len(data) > limits.MAX_BYTES:
        return None, [too_large(len(data))]
    if not data:
        return None, [finding("P009", "", zh.EMPTY, zh.EMPTY_FIX)]
    text, findings = _decode(data)
    if text is None:
        return None, findings
    text = text.removeprefix(_BOM)
    if not text.strip():
        return None, [finding("P009", "", zh.BLANK if text else zh.EMPTY, zh.EMPTY_FIX)]

    findings = _scan(text)
    if findings:
        return None, findings
    try:
        parsed = json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_Pairs)
    except (json.JSONDecodeError, _ConstantError) as exc:
        return None, [_bad_json(text, exc)]

    value = _build(parsed, (), findings)
    if not isinstance(value, dict):
        wrapped = isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict)
        message = zh.NOT_OBJECT.format(actual=zh.JSON_TYPE_NAMES[json_type(value)])
        fix = zh.NOT_OBJECT_WRAPPED_FIX if wrapped else zh.NOT_OBJECT_FIX
        findings.append(finding("P004", "", message, fix))
    if findings:
        return None, findings
    return value, []
