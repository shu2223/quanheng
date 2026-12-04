"""The timing model's files: the benchmark of the example, and what the interface is handed.

``examples/golden/flight-now-or-wait.*`` is the benchmark of the repository's example: the
result rounded to six digits, and the explanation but for its last line, which names versions
that differ from one platform to the next.

``tests/data/interface/timing-flight.solve.json`` is what the service answers when the
interface asks it to solve the example: the result and every sentence of the explanation. The
interface's tests draw the result page from it.

``tests/data/interface/timing-validation.json`` is a list of files, each with whether the
engine takes it and where it finds the first fault. The interface checks a form in the browser
with a copy of the rules, and its tests read this to show the copy agrees with the engine.

All of them are written by ``pytest --update-golden`` and fail when out of date.
"""

import json
from pathlib import Path
from typing import Any

import numpy
import pytest
from pydantic import ValidationError
from test_golden import rounded_view
from timing_support import FLIGHT, make, raw

from quanheng.io import dump_text, load_decision, save_model
from quanheng.timing.explain import explain_timing, explain_timing_sections
from quanheng.timing.model import TimingModel
from quanheng.timing.solve import solve_timing

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "flight-now-or-wait.json"
GOLDEN = ROOT / "examples" / "golden" / "flight-now-or-wait.result.json"
GOLDEN_TEXT = GOLDEN.parent / "flight-now-or-wait.explain.txt"
FILES = Path(__file__).parent / "data" / "interface"


def example() -> TimingModel:
    model = load_decision(EXAMPLE)
    assert isinstance(model, TimingModel)
    return model


def test_the_example_is_the_flight_of_the_design() -> None:
    assert example().title == FLIGHT["title"]
    assert example().unit == "日元"
    assert example().inputs()[0] == "now.price"


def test_example_matches_golden(request: pytest.FixtureRequest) -> None:
    view = rounded_view(solve_timing(example()).model_dump())
    if request.config.getoption("--update-golden"):
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(view, ensure_ascii=False, indent=2) + "\n"
        GOLDEN.write_bytes(text.encode("utf-8"))  # LF on every platform
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert view == golden
    assert golden["verdict"]["winner"] == "now"
    assert golden["costs"]["now"]["mean"] == 38600
    assert golden["costs"]["wait"]["mean"] == 39375


def explanation_without_meta(model: TimingModel) -> str:
    """The explanation minus its last line (versions differ by platform), ending in one LF."""
    lines = explain_timing(model, solve_timing(model)).split("\n")
    assert lines[-1].startswith("抽样 ") and lines[-2] == ""
    return "\n".join(lines[:-2]) + "\n"


def test_example_explanation_matches_golden(request: pytest.FixtureRequest) -> None:
    # Across systems the numbers and the verdict must be the same, so they are compared as text.
    text = explanation_without_meta(example())
    if request.config.getoption("--update-golden"):
        GOLDEN_TEXT.write_bytes(text.encode("utf-8"))  # LF on every platform
    assert GOLDEN_TEXT.read_bytes().decode("utf-8") == text
    assert "情况" not in text


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    model = example()
    save_model(model, tmp_path / "m.json")
    assert load_decision(tmp_path / "m.json") == model
    assert dump_text(model).endswith("\n")
    assert "去大阪的机票，现在买还是等到 12 月 20 日？" in (tmp_path / "m.json").read_text(
        encoding="utf-8"
    )


def test_the_result_page_data_is_what_the_engine_says(request: pytest.FixtureRequest) -> None:
    model = example()
    result = solve_timing(model)
    answer = {
        "result": rounded_view(result.model_dump(mode="json")),
        "explanation": explain_timing_sections(model, result).model_dump(mode="json"),
    }
    text = json.dumps(answer, ensure_ascii=False, indent=2) + "\n"
    # The explanation's last line names the NumPy it ran on, which differs between the Python
    # versions this is tested on. The file holds a version that no NumPy has.
    assert f"NumPy {numpy.__version__}" in text
    text = text.replace(f"NumPy {numpy.__version__}", "NumPy 0.0.0")
    path = FILES / "timing-flight.solve.json"
    if request.config.getoption("--update-golden"):
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text


# ---- the files the interface checks its form against ----


def _without(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k not in keys}


def validation_cases() -> list[tuple[str, dict[str, Any]]]:
    unit = {"value": {"kind": "exact", "value": 50000}}
    return [
        ("example", raw()),
        ("flight", FLIGHT),
        (
            "shorthand-and-three-point",
            raw(drop={"probability": [0.1, 0.2], "size": [1000, 2000, 6000]}),
        ),
        ("wait-left-out", raw(wait=None)),
        ("wait-cost-left-out", raw(wait={"name": "再看看"})),
        ("rule-1-no-version", _without(raw(), "schema_version")),
        ("rule-1-version-two", raw(schema_version=2)),
        ("rule-1-version-true", raw(schema_version=True)),
        ("rule-2-level", raw(now={"price": {**unit, "level": "x"}})),
        ("rule-2-unit-other", raw(now={"price": {**unit, "unit": "美元"}})),
        ("rule-2-unit-same", raw(now={"price": {**unit, "unit": "日元"}})),
        ("rule-3-now-name-blank", raw(now={"name": " ", "price": 50000})),
        ("rule-3-names-same", raw(now={"name": "买", "price": 50000}, wait={"name": "买"})),
        ("rule-3-names-differ", raw(now={"name": "买", "price": 50000}, wait={"name": "买了"})),
        (
            "rule-4-nothing-may-happen",
            raw(drop=None, rise=None, unavailable=None, plan_change=None),
        ),
        ("rule-4-only-a-plan-change", raw(drop=None, rise=None, unavailable=None)),
        ("rule-6-price-zero", raw(now={"price": 0}, drop={"probability": 0.3, "size": 0})),
        (
            "rule-6-price-range-from-zero",
            raw(now={"price": [0, 100]}, drop={"probability": 0.3, "size": 0}),
        ),
        (
            "rule-6-price-tiny",
            raw(
                now={"price": 1e-9},
                drop={"probability": 0.3, "size": 0},
                rise=None,
                unavailable=None,
            ),
        ),
        ("rule-7-probability-above-one", raw(drop={"probability": 1.1, "size": 5000})),
        ("rule-7-probability-below-zero", raw(rise={"probability": -0.1, "size": 6000})),
        ("rule-7-probability-one", raw(plan_change={"probability": 1, "loss": 8000})),
        ("rule-7-probability-zero", raw(plan_change={"probability": 0, "loss": 8000})),
        (
            "rule-8-chances-above-one",
            raw(
                drop={"probability": [0.1, 0.5], "size": 5000},
                rise={"probability": [0.1, 0.4], "size": 6000},
                unavailable={"probability": [0.01, 0.2], "cost": 60000},
            ),
        ),
        (
            "rule-8-chances-add-to-one",
            raw(
                drop={"probability": 0.5, "size": 5000},
                rise={"probability": 0.3, "size": 6000},
                unavailable={"probability": 0.2, "cost": 60000},
            ),
        ),
        ("rule-9-drop-below-zero", raw(drop={"probability": 0.3, "size": -1})),
        ("rule-9-rise-range-below-zero", raw(rise={"probability": 0.4, "size": [-5, 100]})),
        ("rule-9-unavailable-below-zero", raw(unavailable={"probability": 0.05, "cost": -1})),
        ("rule-9-loss-below-zero", raw(plan_change={"probability": 0.1, "loss": -1})),
        ("rule-9-wait-below-zero", raw(wait={"cost": -1})),
        (
            "rule-9-all-zero",
            raw(
                drop={"probability": 0.3, "size": 0},
                rise={"probability": 0.4, "size": 0},
                unavailable={"probability": 0.05, "cost": 0},
                plan_change={"probability": 0.1, "loss": 0},
                wait={"cost": 0},
            ),
        ),
        (
            "rule-10-drop-above-price",
            raw(now={"price": [40000, 50000]}, drop={"probability": 0.3, "size": 40001}),
        ),
        (
            "rule-10-drop-at-price",
            raw(now={"price": [40000, 50000]}, drop={"probability": 0.3, "size": 40000}),
        ),
        ("rule-10-share-above-one", raw(drop={"probability": 0.3, "size": 1.01, "relative": True})),
        ("rule-10-share-one", raw(drop={"probability": 0.3, "size": 1, "relative": True})),
        (
            "rise-and-loss-above-the-price-are-fine",
            raw(
                rise={"probability": 0.4, "size": 3, "relative": True},
                plan_change={"probability": 0.1, "loss": 2.5, "relative": True},
            ),
        ),
    ]


def first_places(data: dict[str, Any]) -> list[str]:
    try:
        TimingModel.model_validate(data)
    except ValidationError as exc:
        return [".".join(str(part) for part in err["loc"]) for err in exc.errors()]
    return []


def test_the_validation_cases_are_what_the_engine_says(request: pytest.FixtureRequest) -> None:
    cases = [
        {"name": name, "model": data, "valid": not first_places(data), "places": first_places(data)}
        for name, data in validation_cases()
    ]
    text = json.dumps(cases, ensure_ascii=False, indent=2) + "\n"
    path = FILES / "timing-validation.json"
    if request.config.getoption("--update-golden"):
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text


def test_every_rule_has_a_case_that_is_refused_and_one_that_is_not() -> None:
    by_name = {name: not first_places(data) for name, data in validation_cases()}
    for rule in ("1", "2", "3", "4", "6", "7", "8", "9", "10"):
        names = [n for n in by_name if n.startswith(f"rule-{rule}-")]
        assert any(not by_name[n] for n in names), f"rule {rule} has no refused case"
        if rule != "1":
            assert any(by_name[n] for n in names), f"rule {rule} has no boundary case"
    assert make() == TimingModel.model_validate(raw())
