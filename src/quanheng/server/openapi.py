"""Print the interface description; the front end generates its TypeScript types from it.

uv run python -m quanheng.server.openapi > web/src/api/openapi.json
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

from quanheng.problem.model import CLASSES
from quanheng.server.app import Settings, create_app

_REF = "#/components/schemas/"
# How a class is named when two classes of the same name are in one description.
_QUALIFIED = re.compile(r"quanheng__(?P<package>[a-z]+)__model__(?P<name>\w+)")
_PROBLEM = "Problem"


def _names(schemas: dict[str, Any]) -> dict[str, str]:
    """A short, telling name for every schema that would otherwise carry its module path.

    The decision file and the problem file both have a `Criterion`, a `Level`, a `Constraint`
    and a `Dependency`. The parts of the decision file keep their plain names; every part of
    the problem file is called `Problem…`, whether its name collides or not.
    """
    problem_parts = {cls.__name__ for cls in CLASSES}
    renamed: dict[str, str] = {}
    for name in schemas:
        match = _QUALIFIED.fullmatch(name)
        if match is not None:
            short = match["name"]
            if match["package"] == "problem":
                short = _PROBLEM + short
            renamed[name] = short
        elif name in problem_parts and not name.startswith(_PROBLEM):
            renamed[name] = _PROBLEM + name
    taken = [renamed.get(name, name) for name in schemas]
    if len(set(taken)) != len(taken) or any("__" in name or "-" in name for name in taken):
        raise RuntimeError("the schemas of the interface description have no clear names")
    return renamed


def _rewrite(node: Any, renamed: dict[str, str]) -> Any:
    if isinstance(node, dict):
        return {key: _rewrite(value, renamed) for key, value in node.items()}
    if isinstance(node, list):
        return [_rewrite(value, renamed) for value in node]
    if isinstance(node, str) and node.startswith(_REF):
        name = node.removeprefix(_REF)
        return _REF + renamed.get(name, name)
    return node


def schema() -> dict[str, Any]:
    app = create_app(
        Settings(data_dir=Path("."), token="", allowed_origins=frozenset(), static_dir=Path("."))
    )
    data: dict[str, Any] = app.openapi()
    schemas: dict[str, Any] = data["components"]["schemas"]
    renamed = _names(schemas)
    data = _rewrite(data, renamed)
    data["components"]["schemas"] = {
        renamed.get(name, name): _rewrite(body, renamed) for name, body in schemas.items()
    }
    return data


def text() -> str:
    """The description as the file the front end keeps: sorted keys, LF, a final newline."""
    return json.dumps(schema(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
    sys.stdout.write(text())


if __name__ == "__main__":
    main()
