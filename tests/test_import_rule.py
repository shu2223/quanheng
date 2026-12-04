import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "src" / "quanheng"
# The command line and `python -m quanheng` are entry points: outer layers like the server.
OUTER_LAYERS = {"llm", "server", "cli.py", "__main__.py"}
FORBIDDEN_TOP = {
    "openai",
    "anthropic",
    "httpx",
    "requests",
    "aiohttp",
    "urllib3",
    "fastapi",
    "starlette",
    "uvicorn",
    "socket",
}
FORBIDDEN_PREFIX = ("quanheng.llm", "quanheng.server", "quanheng.cli")
LLM_FORBIDDEN_TOP = {
    "openai",
    "anthropic",
    "httpx",
    "requests",
    "aiohttp",
    "urllib3",
    "fastapi",
    "starlette",
    "uvicorn",
}
LLM_FORBIDDEN_PREFIX = ("quanheng.server", "quanheng.cli")
NETWORK_ALLOWED_FILES: dict[str, set[str]] = {
    "urllib.request": {"llm/client.py"},
    "http.client": {"llm/client.py"},
    "ssl": {"llm/client.py"},
    "socket": {"llm/client.py", "server/run.py"},
}


def package_of(path: Path) -> str:
    """The package a module under src/quanheng belongs to, e.g. ``quanheng.choice``."""
    return ".".join(["quanheng", *path.relative_to(SRC).parts[:-1]])


def imported_names(source: str, package: str) -> list[str]:
    """Absolute names the source imports, relative imports resolved against `package`.

    ``from X import y`` yields both ``X`` and ``X.y``, because ``y`` may be a submodule
    (``from quanheng import llm``, ``from . import server``).
    """
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level > 0:
                parts = package.split(".")
                anchor = parts[: max(len(parts) - (node.level - 1), 0)]
                base = ".".join([*anchor, *([node.module] if node.module else [])])
            names.append(base)
            names += [f"{base}.{a.name}" for a in node.names]
    return names


def is_forbidden(name: str) -> bool:
    if name.split(".")[0] in FORBIDDEN_TOP:
        return True
    return any(name == p or name.startswith(p + ".") for p in FORBIDDEN_PREFIX)


def offending_imports(source: str, package: str) -> list[str]:
    return [name for name in imported_names(source, package) if is_forbidden(name)]


def is_forbidden_in_llm(name: str) -> bool:
    if name.split(".")[0] in LLM_FORBIDDEN_TOP:
        return True
    return any(name == p or name.startswith(p + ".") for p in LLM_FORBIDDEN_PREFIX)


def offending_llm_imports(source: str, package: str) -> list[str]:
    return [name for name in imported_names(source, package) if is_forbidden_in_llm(name)]


def offending_network_imports(source: str, package: str, rel_posix: str) -> list[str]:
    bad: list[str] = []
    for name in imported_names(source, package):
        for mod, allowed in NETWORK_ALLOWED_FILES.items():
            bare = mod.split(".")[0] if "." in mod else ""
            matches = name == mod or name.startswith(mod + ".") or (bare != "" and name == bare)
            if matches and rel_posix not in allowed:
                bad.append(name)
    return bad


def test_engine_does_not_import_outer_layers_or_network() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        if path.relative_to(SRC).parts[0] in OUTER_LAYERS:
            continue
        source = path.read_text(encoding="utf-8")
        for name in offending_imports(source, package_of(path)):
            offenders.append(f"{path.relative_to(SRC).as_posix()}: {name}")
    assert offenders == []


def test_llm_does_not_import_server_cli_or_web_sdks() -> None:
    offenders = []
    for path in (SRC / "llm").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for name in offending_llm_imports(source, package_of(path)):
            offenders.append(f"{path.relative_to(SRC).as_posix()}: {name}")
    assert offenders == []


def test_network_modules_only_in_allowed_files() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        source = path.read_text(encoding="utf-8")
        for name in offending_network_imports(source, package_of(path), rel):
            offenders.append(f"{rel}: {name}")
    assert offenders == []


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("import quanheng.llm", "quanheng"),
        ("from quanheng.server.app import run", "quanheng.choice"),
        ("from quanheng import llm", "quanheng"),
        ("from quanheng import zh, server as s", "quanheng.choice"),
        ("from .llm import draft", "quanheng"),
        ("from . import server", "quanheng"),
        ("from ..llm import draft", "quanheng.choice"),
        ("from .. import server", "quanheng.choice"),
        ("from ..server.app import run", "quanheng.choice"),
        ("def f():\n    from .llm import draft", "quanheng"),
        ("import requests", "quanheng"),
        ("from socket import create_connection", "quanheng.choice"),
        ("from quanheng.cli import main", "quanheng"),
        ("from . import cli", "quanheng"),
    ],
)
def test_checker_flags_outer_layers_and_network(source: str, package: str) -> None:
    assert offending_imports(source, package) != []


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("from quanheng import zh", "quanheng.choice"),
        ("from . import zh", "quanheng"),
        ("from .model import ChoiceModel", "quanheng.choice"),
        ("from ..weights import noise_factors", "quanheng.choice"),
        ("from quanheng.choice.model import ChoiceModel", "quanheng"),
        ("import numpy as np", "quanheng"),
    ],
)
def test_checker_allows_engine_imports(source: str, package: str) -> None:
    assert offending_imports(source, package) == []


def test_package_of() -> None:
    assert package_of(SRC / "cli.py") == "quanheng"
    assert package_of(SRC / "choice" / "explain.py") == "quanheng.choice"
    assert package_of(SRC / "choice" / "__init__.py") == "quanheng.choice"


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("from quanheng.server import app", "quanheng.llm"),
        ("from ..server.store import DecisionStore", "quanheng.llm"),
        ("from .. import cli", "quanheng.llm"),
        ("import fastapi", "quanheng.llm"),
        ("import uvicorn", "quanheng.llm"),
        ("import openai", "quanheng.llm"),
        ("import httpx", "quanheng.llm"),
    ],
)
def test_llm_checker_flags_forbidden_imports(source: str, package: str) -> None:
    assert offending_llm_imports(source, package) != []


@pytest.mark.parametrize(
    ("source", "package", "rel_posix"),
    [
        ("import urllib.request", "quanheng.llm", "llm/settings.py"),
        ("from urllib import request", "quanheng.server", "server/app.py"),
        ("import http.client", "quanheng.llm", "llm/settings.py"),
        ("import ssl", "quanheng.server", "server/run.py"),
        ("import socket", "quanheng.llm", "llm/settings.py"),
    ],
)
def test_network_checker_flags_disallowed_locations(
    source: str, package: str, rel_posix: str
) -> None:
    assert offending_network_imports(source, package, rel_posix) != []


def test_network_checker_allows_urllib_parse_in_settings() -> None:
    assert (
        offending_network_imports(
            "import urllib.parse\nfrom urllib.parse import urlsplit",
            "quanheng.llm",
            "llm/settings.py",
        )
        == []
    )


# The neutral modules and the packages of the other kinds of model stand beside the choice
# model, not on top of it: none of them may import it, nor what is built on it.
NEUTRAL_FILES = ("robustness.py", "text.py", "patch.py")
NEUTRAL_PACKAGES = ("timing", "allocation")
NEUTRAL_FORBIDDEN = ("quanheng.choice", "quanheng.whatif", "quanheng.io")


def imports_choice_side(source: str, package: str) -> list[str]:
    return [
        name
        for name in imported_names(source, package)
        if any(name == p or name.startswith(p + ".") for p in NEUTRAL_FORBIDDEN)
    ]


def test_neutral_modules_and_other_models_do_not_import_the_choice_model() -> None:
    paths = [SRC / name for name in NEUTRAL_FILES]
    for package in NEUTRAL_PACKAGES:
        paths += sorted((SRC / package).rglob("*.py")) if (SRC / package).is_dir() else []
    offenders = []
    for path in paths:
        source = path.read_text(encoding="utf-8")
        for name in imports_choice_side(source, package_of(path)):
            offenders.append(f"{path.relative_to(SRC).as_posix()}: {name}")
    assert offenders == []


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("from quanheng.choice.result import Meta", "quanheng.timing"),
        ("from quanheng import choice", "quanheng.timing"),
        ("from ..choice import solve", "quanheng.timing"),
        ("from quanheng.whatif import compare", "quanheng.timing"),
        ("from quanheng.io import load_model", "quanheng"),
    ],
)
def test_neutral_checker_flags_the_choice_side(source: str, package: str) -> None:
    assert imports_choice_side(source, package) != []


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("from quanheng.robustness import Meta", "quanheng.timing"),
        ("from quanheng.patch import PatchOp", "quanheng.timing"),
        ("from ..text import fmt_number", "quanheng.timing"),
    ],
)
def test_neutral_checker_allows_neutral_imports(source: str, package: str) -> None:
    assert imports_choice_side(source, package) == []
