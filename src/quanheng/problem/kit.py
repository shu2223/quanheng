"""The authoring kit: what an author needs to write a problem file without help.

The schema and the specification are generated from the structure, the rule registry and the
limits, so they cannot disagree with the checker. The guide and the examples are written by
hand and ship inside the package, next to this module.
"""

import json
import re
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any

from quanheng._base import Model
from quanheng.errors import QuanhengError
from quanheng.problem import chars, limits, zh
from quanheng.problem.model import CLASSES, ProblemFile, Shape, field_shape
from quanheng.problem.rules import RULES

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
_DATE_PATTERN = "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
_URL_PATTERN = "^https?://"
_PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")


class KitError(QuanhengError):
    """Raised when the kit cannot be written where it was asked to go."""


# ---- JSON 模式 ----


def _limits_of(key: str, shape: Shape) -> dict[str, Any]:
    """The JSON Schema keywords that restate, for one field, what the rules enforce."""
    found: dict[str, Any] = {}
    item: dict[str, Any] = {}
    target = item if shape.kind == "list" else found
    if key in limits.TEXTS:
        if limits.TEXTS[key].required:
            target["minLength"] = 1
        target["maxLength"] = limits.TEXTS[key].max_len
    if key in limits.IDENTIFIER_FIELDS:
        target["pattern"] = f"^{limits.IDENTIFIER_PATTERN}$"
    if key in limits.DATE_FIELDS:
        target["pattern"] = _DATE_PATTERN
    if key == "ProblemFile.id":
        target["pattern"] = f"^{limits.PROBLEM_ID_PATTERN}$"
    if key == "Source.url":
        target["pattern"] = _URL_PATTERN
    if key == "ProblemFile.version":
        found["minimum"] = limits.MIN_VERSION
        found["maximum"] = int(limits.MAX_ABS_NUMBER)
    elif shape.kind == "number":
        found["minimum"] = -limits.MAX_ABS_NUMBER
        found["maximum"] = limits.MAX_ABS_NUMBER
    if key in limits.COUNTS:
        low, high = limits.COUNTS[key]
        if low:
            found["minItems"] = low
        found["maxItems"] = high
    if item:
        found["items"] = item
    return found


def _property(key: str, shape: Shape, generated: dict[str, Any]) -> dict[str, Any]:
    node = dict(generated)
    node.pop("title", None)
    node.pop("discriminator", None)  # an OpenAPI word; `oneOf` already says it
    if "anyOf" in node:
        # An optional field is left out, never null: keep the one real alternative.
        (real,) = [option for option in node.pop("anyOf") if option != {"type": "null"}]
        node.update(real)
    if node.get("default", "") is None:
        del node["default"]
    extra = _limits_of(key, shape)
    if "items" in extra:
        node["items"] = {**node.get("items", {}), **extra.pop("items")}
    return {"description": zh.FIELD_DOCS[key], **node, **extra}


def _object(cls: type[Model], generated: dict[str, Any]) -> dict[str, Any]:
    name = cls.__name__
    return {
        "description": zh.CLASS_NAMES[name],
        "type": "object",
        "additionalProperties": False,
        "properties": {
            field: _property(f"{name}.{field}", field_shape(cls, field), node)
            for field, node in generated["properties"].items()
        },
        "required": generated.get("required", []),
    }


def schema() -> dict[str, Any]:
    """The JSON Schema of a problem file. Conforming to it is not the same as complying."""
    generated = ProblemFile.model_json_schema()
    definitions = generated["$defs"]
    return {
        "$schema": SCHEMA_DIALECT,
        "title": zh.SCHEMA_TITLE.format(version=limits.SPEC_VERSION),
        **_object(ProblemFile, generated),
        "description": zh.SCHEMA_DESCRIPTION,
        "$defs": {
            cls.__name__: _object(cls, definitions[cls.__name__])
            for cls in CLASSES
            if cls is not ProblemFile
        },
    }


# ---- 规范文档 ----


def _quoted(values: tuple[str, ...]) -> str:
    return zh.OR.join(f'`"{value}"`' for value in values)


def _type_text(key: str, shape: Shape) -> str:
    if shape.kind == "fixed":
        template = zh.SPEC_TYPE_FIXED if len(shape.values) == 1 else zh.SPEC_TYPE_ONE_OF
        return template.format(values=_quoted(shape.values))
    if shape.kind == "list" and shape.item is not None:
        return zh.SPEC_TYPE_LIST.format(item=_type_text(key, shape.item))
    if shape.kind == "object" and shape.model is not None:
        return zh.SPEC_TYPE_OBJECT.format(name=zh.CLASS_SHORT[shape.model.__name__])
    if shape.kind == "union":
        names = zh.SPEC_UNION_JOIN.join(zh.CLASS_SHORT[cls.__name__] for _, cls in shape.members)
        return zh.SPEC_TYPE_UNION.format(names=names)
    if shape.kind == "string":
        if key in limits.TEXTS:
            return zh.SPEC_TYPE_MULTI if limits.TEXTS[key].multiline else zh.SPEC_TYPE_SINGLE
        if key in limits.IDENTIFIER_FIELDS or key in limits.REFERENCE_FIELDS:
            return zh.SPEC_TYPE_IDENTIFIER
        if key in limits.DATE_FIELDS:
            return zh.SPEC_TYPE_DATE
        return zh.SPEC_TYPE_STRING
    return {
        "integer": zh.SPEC_TYPE_INTEGER,
        "number": zh.SPEC_TYPE_NUMBER,
        "boolean": zh.SPEC_TYPE_BOOLEAN,
    }[shape.kind]


def _limit_text(key: str, shape: Shape) -> str:
    parts: list[str] = []
    if key in limits.COUNTS:
        low, high = limits.COUNTS[key]
        template = zh.SPEC_COUNT_RANGE if low else zh.SPEC_COUNT_MAX
        parts.append(template.format(low=low, high=high))
    if key == "Dependency.criteria":
        parts.append(zh.SPEC_COUNT_EXACT.format(count=limits.DEPENDENCY_SIZE))
    if key == "ProblemFile.id":
        parts.append(
            zh.SPEC_PROBLEM_ID.format(low=limits.PROBLEM_ID_MIN, high=limits.PROBLEM_ID_MAX)
        )
    if key == "ProblemFile.version":
        parts.append(zh.SPEC_VERSION_MIN.format(low=limits.MIN_VERSION))
    if key in limits.DATE_FIELDS:
        parts.append(zh.SPEC_DATE)
    if key == "Source.url":
        parts.append(zh.SPEC_URL)
    if key in limits.TEXTS:
        template = zh.SPEC_ITEM_MAX_CHARS if shape.kind == "list" else zh.SPEC_MAX_CHARS
        parts.append(template.format(limit=limits.TEXTS[key].max_len))
    if key in zh.SPEC_FIELD_NOTES:
        parts.append(zh.SPEC_FIELD_NOTES[key])
    return zh.SPEC_JOIN.join(parts) or zh.SPEC_NONE


def _fields_text() -> str:
    sections: list[str] = []
    for cls in CLASSES:
        rows = [f"### {zh.CLASS_NAMES[cls.__name__]}", "", zh.SPEC_FIELDS_HEADER]
        for name, info in cls.model_fields.items():
            key = f"{cls.__name__}.{name}"
            shape = field_shape(cls, name)
            rows.append(
                zh.SPEC_FIELD_ROW.format(
                    name=name,
                    type=_type_text(key, shape),
                    required=zh.SPEC_YES if info.is_required() else zh.SPEC_NO,
                    limits=_limit_text(key, shape),
                    doc=zh.FIELD_DOCS[key],
                )
            )
        sections.append("\n".join(rows))
    return "\n\n".join(sections)


def _rules_text() -> str:
    sections: list[str] = []
    for phase, heading in zh.SPEC_PHASE_HEADINGS.items():
        rows = [heading, "", zh.SPEC_RULES_HEADER]
        rows += [
            zh.SPEC_RULE_ROW.format(
                id=rule.id,
                level=zh.LEVEL_NAMES[rule.level],
                statement=rule.statement,
                reason=rule.reason,
            )
            for rule in RULES.values()
            if rule.phase == phase
        ]
        sections.append("\n".join(rows))
    return "\n\n".join(sections)


def _keyword_fields_text() -> str:
    return zh.LIST_SEPARATOR.join(
        zh.SPEC_KEYWORD_FIELD.format(owner=zh.CLASS_SHORT[cls.__name__], field=name)
        for cls in CLASSES
        for name in cls.model_fields
        if f"{cls.__name__}.{name}" in limits.KEYWORD_FIELDS
    )


def _kit() -> Traversable:
    return resources.files("quanheng.problem").joinpath("kit")


def render_spec() -> str:
    """The specification: the hand-written template with the generated tables filled in."""
    values = {
        "SPEC_VERSION": limits.SPEC_VERSION,
        "IDENTIFIER_MAX": str(limits.IDENTIFIER_MAX),
        "UNICODE_VERSION": chars.UNICODE_VERSION,
        "WARN_CRITERIA_ABOVE": str(limits.WARN_CRITERIA_ABOVE),
        "MAX_CRITERIA": str(limits.COUNTS["ProblemFile.criteria"][1]),
        "FIELDS": _fields_text(),
        "RULES": _rules_text(),
        "RANKING_WORDS": zh.LIST_SEPARATOR.join(zh.RANKING_WORDS),
        "KEYWORD_FIELDS": _keyword_fields_text(),
        "LIMITS": "\n".join(zh.SPEC_LIMITS).format(
            max_bytes=limits.MAX_BYTES,
            max_depth=limits.MAX_DEPTH,
            max_number_chars=limits.MAX_NUMBER_CHARS,
            unicode=chars.UNICODE_VERSION,
        ),
    }
    template = _kit().joinpath("SPEC.template.md").read_text(encoding="utf-8")
    return _PLACEHOLDER.sub(lambda match: values[match.group(1)], template)


# ---- 写出套件 ----


def _files_under(directory: Traversable, prefix: str) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for child in sorted(directory.iterdir(), key=lambda entry: entry.name):
        if child.name.startswith("."):
            continue  # nothing a file manager left behind
        path = f"{prefix}/{child.name}"
        if child.is_dir():
            files.update(_files_under(child, path))
        else:
            files[path] = child.read_bytes()
    return files


def kit_files() -> dict[str, bytes]:
    """Every file of the kit, by its path inside the kit folder."""
    schema_text = json.dumps(schema(), ensure_ascii=False, indent=2) + "\n"
    return {
        "AUTHORING.md": _kit().joinpath("AUTHORING.md").read_bytes(),
        "SPEC.md": render_spec().encode("utf-8"),
        "schema.json": schema_text.encode("utf-8"),
        **_files_under(_kit().joinpath("examples"), "examples"),
    }


def write_kit(directory: Path, *, force: bool = False) -> list[Path]:
    """Write the kit into a directory and return the files written.

    A directory that already holds something is refused unless `force` is set; then files of
    the same name are overwritten and everything else is left alone. Nothing is ever deleted.
    """
    if directory.exists() and not directory.is_dir():
        raise KitError(zh.KIT_NOT_A_DIRECTORY.format(directory=directory))
    if not force and directory.is_dir() and any(directory.iterdir()):
        raise KitError(zh.KIT_NOT_EMPTY.format(directory=directory))
    written: list[Path] = []
    for name, data in kit_files().items():
        path = directory.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written.append(path)
    return written
