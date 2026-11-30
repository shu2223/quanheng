"""Phase two: does the object have the fields and types of the version it declares?

Pydantic does the checking; this module turns each of its errors into a finding of rule
P104 to P107 with a Chinese message that says how to put it right.
"""

import difflib
import json
import re
from collections.abc import Iterator
from typing import Any

from pydantic import ValidationError

from quanheng._base import Model
from quanheng.problem import chars, limits, zh
from quanheng.problem.model import ProblemFile, Shape, field_shape
from quanheng.problem.reading import Loc, json_type
from quanheng.problem.rules import Finding, finding, loc_text

# Major version -> the highest minor version this checker knows.
SUPPORTED: dict[int, int] = {limits.SPEC_MAJOR: limits.SPEC_MINOR}
# A file is judged by the version it declares, so each version keeps its own structure.
_MODELS: dict[tuple[int, int], type[ProblemFile]] = {(1, 0): ProblemFile}

_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_INTEGER = re.compile(r"-?(?:0|[1-9][0-9]*)")
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?")
_MAX_VERSION_DIGITS = 9


def _version_text(version: tuple[int, int]) -> str:
    return f"{version[0]}.{version[1]}"


def _actual(value: object) -> str:
    """What the file has at this place, short and safe to print."""
    kind = json_type(value)
    if kind == "null":
        return zh.ACTUAL_NULL
    if kind == "object":
        return zh.ACTUAL_OBJECT
    if kind == "list":
        return zh.ACTUAL_LIST
    if isinstance(value, str):
        shown = chars.show(value)
    elif isinstance(value, bool):
        shown = "true" if value else "false"
    else:
        shown = json.dumps(value)
    return zh.ACTUAL.format(type=zh.JSON_TYPE_NAMES[kind], value=shown)


def _header(data: dict[str, Any]) -> tuple[list[Finding], type[ProblemFile] | None]:
    """Rules P101 to P103: what kind of file this is and which version judges it."""
    findings: list[Finding] = []
    if "kind" not in data:
        findings.append(finding("P101", "kind", zh.KIND_MISSING, zh.KIND_FIX))
    elif not (isinstance(data["kind"], str) and data["kind"] == "problem"):
        message = (
            zh.KIND_IS_DECISION
            if data["kind"] == "choice"
            else zh.KIND_WRONG.format(actual=_actual(data["kind"]))
        )
        findings.append(finding("P101", "kind", message, zh.KIND_FIX))

    newest = max(_MODELS)
    fix = zh.VERSION_FIX.format(version=_version_text(newest))
    model: type[ProblemFile] | None = None
    declared = data.get("spec_version")
    if "spec_version" not in data:
        findings.append(finding("P102", "spec_version", zh.VERSION_MISSING, fix))
    elif not isinstance(declared, str):
        message = zh.VERSION_NOT_STRING.format(actual=_actual(declared))
        findings.append(finding("P102", "spec_version", message, fix))
    elif (match := _VERSION.fullmatch(declared)) is None:
        message = zh.VERSION_BAD_FORMAT.format(actual=_actual(declared))
        findings.append(finding("P102", "spec_version", message, fix))
    else:
        major, minor = (
            int(part) if len(part) <= _MAX_VERSION_DIGITS else 10**_MAX_VERSION_DIGITS
            for part in match.groups()
        )
        model = _MODELS.get((major, minor))
        if model is None:
            too_new = major > max(SUPPORTED) or minor > SUPPORTED.get(major, minor)
            if too_new:
                message = zh.VERSION_TOO_NEW.format(
                    actual=chars.show(declared), newest=_version_text(newest)
                )
                fix = zh.VERSION_TOO_NEW_FIX.format(newest=_version_text(newest))
            else:
                supported = zh.LIST_SEPARATOR.join(_version_text(v) for v in sorted(_MODELS))
                message = zh.VERSION_UNKNOWN.format(
                    actual=chars.show(declared), supported=supported
                )
            findings.append(finding("P103", "spec_version", message, fix))
    return findings, None if findings else model


def _walk(raw: Loc, root: type[Model]) -> tuple[Loc, type[Model] | None, Shape | None]:
    """A Pydantic location without union tags, the class holding its last key, its shape."""
    clean: list[str | int] = []
    shape: Shape | None = Shape(kind="object", model=root)
    owner: type[Model] | None = None
    for part in raw:
        if shape is not None and shape.kind == "union":
            # Pydantic names the chosen member of a tagged union as a path segment of its own.
            shape = Shape(kind="object", model=dict(shape.members).get(str(part)))
            continue
        clean.append(part)
        owner = None
        if shape is None:
            continue
        if shape.kind == "object" and shape.model is not None and isinstance(part, str):
            owner = shape.model
            shape = field_shape(owner, part) if part in owner.model_fields else None
        elif shape.kind == "list" and isinstance(part, int):
            shape = shape.item
        else:
            shape = None
    return tuple(clean), owner, shape


def _at(data: Any, loc: Loc) -> Any:
    """The value at a location of the file, or None when there is none."""
    for part in loc:
        if isinstance(data, dict):
            if part not in data:
                return None
        elif not (isinstance(data, list) and isinstance(part, int) and part < len(data)):
            return None
        data = data[part]
    return data


def _fields(cls: type[Model]) -> str:
    return zh.LIST_SEPARATOR.join(cls.model_fields)


def _missing(loc: Loc, owner: type[Model] | None) -> Finding:
    name = str(loc[-1])
    doc = zh.FIELD_DOCS.get(f"{owner.__name__}.{name}", "") if owner else ""
    if len(loc) > 1:
        fix = zh.MISSING_FIX.format(where=loc_text(loc[:-1]), name=name, doc=doc)
    else:
        fix = zh.MISSING_TOP_FIX.format(name=name, doc=doc)
    return finding("P104", loc_text(loc), zh.MISSING.format(name=name), fix)


def _extra(loc: Loc, owner: type[Model] | None, data: dict[str, Any], version: str) -> Finding:
    name = str(loc[-1])
    message = zh.EXTRA.format(name=chars.show(name), version=version)
    lowered = name.lower()
    owner_name = owner.__name__ if owner else ""
    found = _at(data, loc[:-1])
    parent: dict[str, Any] = found if isinstance(found, dict) else {}
    allowed = list(owner.model_fields) if owner else []

    target = zh.FIELD_ALIASES.get(f"{owner_name}.{lowered}")
    hint = next((text for names, text in zh.EXTRA_HINTS if lowered in names), None)
    if f"{owner_name}.{lowered}" == zh.EXTRA_LEVEL_VALUE:
        hint = next(text for names, text in zh.EXTRA_HINTS if "score" in names)
    if target is None and hint is None:
        missing = [field for field in allowed if field not in parent]
        close = difflib.get_close_matches(lowered, missing, n=1, cutoff=0.8)
        target = close[0] if close else None

    if target is not None and target in parent:
        fix = zh.EXTRA_DUPLICATE_OF_FIX.format(target=target, name=chars.show(name))
    elif target is not None:
        fix = zh.EXTRA_RENAME_FIX.format(target=target)
    elif hint is not None:
        fix = hint
    else:
        where = zh.CLASS_NAMES.get(owner_name, "")
        fix = zh.EXTRA_FIX.format(where=where, allowed=zh.LIST_SEPARATOR.join(allowed))
    return finding("P105", loc_text(loc), message, fix)


def _fixed(loc: Loc, owner: type[Model] | None, allowed: tuple[str, ...], value: object) -> Finding:
    name = str(loc[-1])
    shown = zh.OR.join(chars.show(v) for v in allowed)
    message = zh.FIXED.format(name=name, allowed=shown, actual=_actual(value))
    key = f"{owner.__name__}.{name}" if owner else ""
    return finding(
        "P107", loc_text(loc), message, zh.FIXED_FIXES.get(key, zh.FIXED_FIX.format(allowed=shown))
    )


def _wrong_type(loc: Loc, shape: Shape | None, value: object) -> Finding:
    place = loc_text(loc)
    if value is None:
        return finding("P106", place, zh.NULL_VALUE, zh.NULL_FIX)
    kind = shape.kind if shape else "fixed"
    expected = zh.EXPECTED_NAMES[kind]
    message = zh.WRONG_TYPE.format(expected=expected, actual=_actual(value))
    fix = zh.WRONG_TYPE_FIX.format(expected=expected)
    text = value.strip() if isinstance(value, str) else None
    if kind == "number":
        fix = zh.NEEDS_NUMBER_FIX
        if text is not None and _NUMBER.fullmatch(text):
            fix = zh.UNQUOTE_FIX.format(value=text)
    elif kind == "integer":
        fix = zh.NEEDS_INTEGER_FIX
        if text is not None and _INTEGER.fullmatch(text):
            fix = zh.UNQUOTE_FIX.format(value=text)
    elif kind == "boolean":
        fix = zh.NEEDS_BOOLEAN_FIX
        if text is not None and text.lower() in ("true", "false"):
            fix = zh.UNQUOTE_BOOLEAN_FIX
    elif kind == "string" and isinstance(value, int | float):
        quoted = chars.show(
            "true" if value is True else "false" if value is False else json.dumps(value)
        )
        fix = zh.NEEDS_QUOTES_FIX.format(value=quoted)
    elif kind == "list" and isinstance(value, str):
        fix = zh.NEEDS_LIST_FIX.format(value=chars.show(value))
    elif kind == "object" and shape is not None and shape.model is not None:
        where = zh.CLASS_NAMES[shape.model.__name__]
        fix = zh.NEEDS_OBJECT_FIX.format(where=where, fields=_fields(shape.model))
    elif kind == "union":
        fix = zh.NEEDS_INPUT_FIX
    return finding("P106", place, message, fix)


def _translate(
    error: Any, data: dict[str, Any], root: type[Model], version: str
) -> tuple[Loc, Finding]:
    loc, owner, shape = _walk(tuple(error["loc"]), root)
    kind = error["type"]
    value = error.get("input")
    if kind == "missing":
        return loc, _missing(loc, owner)
    if kind == "extra_forbidden":
        return loc, _extra(loc, owner, data, version)
    if value is None:
        return loc, _wrong_type(loc, shape, None)
    if shape is not None and shape.kind == "union" and kind.startswith("union_tag"):
        loc = (*loc, "type")
        if kind == "union_tag_not_found":
            message = zh.MISSING.format(name="type")
            return loc, finding("P104", loc_text(loc), message, zh.MISSING_TYPE_FIX)
        tags = tuple(tag for tag, _ in shape.members)
        tag = value.get("type") if isinstance(value, dict) else None
        if tag is None:
            return loc, _wrong_type(loc, None, None)
        message = zh.FIXED.format(
            name="type", allowed=zh.OR.join(chars.show(t) for t in tags), actual=_actual(tag)
        )
        return loc, finding("P107", loc_text(loc), message, zh.FIXED_FIXES["Criterion.input"])
    if kind == "literal_error" and shape is not None:
        return loc, _fixed(loc, owner, shape.values, value)
    if kind in ("too_short", "too_long"):
        count = len(value) if isinstance(value, list) else 0
        return loc, finding("P106", loc_text(loc), zh.PAIR_SIZE.format(count=count), zh.PAIR_FIX)
    return loc, _wrong_type(loc, shape, value)


def _nulls(node: Any, loc: Loc = ()) -> Iterator[Loc]:
    if node is None:
        yield loc
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _nulls(value, (*loc, key))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _nulls(value, (*loc, i))


def validate(data: dict[str, Any]) -> tuple[ProblemFile | None, list[Finding]]:
    """The file as a `ProblemFile`, or the findings that say why its structure is wrong."""
    findings, model = _header(data)
    if model is None:
        return None, findings

    version = data["spec_version"]
    problem: ProblemFile | None = None
    located: list[tuple[Loc, Finding]] = []
    try:
        problem = model.model_validate(data)
    except ValidationError as exc:
        errors = exc.errors(include_url=False, include_context=False)
        located = [_translate(error, data, model, version) for error in errors]
    # Optional fields are left out, never set to null, so that a file has one way to be written.
    # A null at or under a place that already has a finding is not reported a second time.
    reported = {loc for loc, _ in located}
    for loc in _nulls(data):
        if not any(loc[:length] in reported for length in range(1, len(loc) + 1)):
            located.append((loc, finding("P106", loc_text(loc), zh.NULL_VALUE, zh.NULL_FIX)))
    if located:
        return None, [found for _, found in located]
    return problem, []
