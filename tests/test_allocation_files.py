"""Golden benchmarks and web-UI interface fixtures for allocation models."""

import copy
import json
from pathlib import Path
from typing import Any

import numpy
import pytest
import scipy
from allocation_support import MONTHLY_NO_CHOICE, TWO_HOMES_CHOICE, raw
from pydantic import ValidationError
from test_golden import rounded_view

from quanheng.allocation.explain import explain_allocation, explain_allocation_sections
from quanheng.allocation.model import AllocationModel
from quanheng.allocation.solve import solve_allocation
from quanheng.io import dump_text, load_decision, save_model

ROOT = Path(__file__).parent.parent
GOLDEN_DIR = ROOT / "examples" / "golden"
FILES = Path(__file__).parent / "data" / "interface"

EXAMPLES = (
    (
        "budget-two-homes",
        ROOT / "examples" / "budget-two-homes.json",
        "allocation-budget.solve.json",
    ),
    ("budget-monthly", ROOT / "examples" / "budget-monthly.json", "allocation-monthly.solve.json"),
)


def _explanation_without_meta(model: AllocationModel, result: Any | None = None) -> str:
    res = solve_allocation(model) if result is None else result
    lines = explain_allocation(model, res).split("\n")
    assert lines[-1].startswith("抽样 ") and lines[-2] == ""
    return "\n".join(lines[:-2]) + "\n"


@pytest.mark.parametrize(("stem", "example_path", "_iface"), EXAMPLES)
def test_examples_match_golden(
    stem: str, example_path: Path, _iface: str, request: pytest.FixtureRequest
) -> None:
    model = load_decision(example_path)
    assert isinstance(model, AllocationModel)
    res = solve_allocation(model)
    view = rounded_view(res.model_dump(mode="json"))
    golden_json = GOLDEN_DIR / f"{stem}.result.json"
    golden_txt = GOLDEN_DIR / f"{stem}.explain.txt"
    if request.config.getoption("--update-golden"):
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        golden_json.write_bytes(
            (json.dumps(view, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
        golden_txt.write_bytes(_explanation_without_meta(model, res).encode("utf-8"))
    assert json.loads(golden_json.read_text(encoding="utf-8")) == view
    assert golden_txt.read_bytes().decode("utf-8") == _explanation_without_meta(model, res)


@pytest.mark.parametrize(("stem", "example_path", "iface_name"), EXAMPLES)
def test_interface_solve_fixtures(
    stem: str, example_path: Path, iface_name: str, request: pytest.FixtureRequest
) -> None:
    _ = stem
    model = load_decision(example_path)
    assert isinstance(model, AllocationModel)
    result = solve_allocation(model)
    payload = {
        "result": rounded_view(result.model_dump(mode="json")),
        "explanation": explain_allocation_sections(model, result).model_dump(mode="json"),
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    text = text.replace(f"NumPy {numpy.__version__}", "NumPy 0.0.0")
    text = text.replace(f"SciPy {scipy.__version__}", "SciPy 0.0.0")
    path = FILES / iface_name
    if request.config.getoption("--update-golden"):
        FILES.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    model = load_decision(ROOT / "examples" / "budget-two-homes.json")
    assert isinstance(model, AllocationModel)
    save_model(model, tmp_path / "m.json")
    assert load_decision(tmp_path / "m.json") == model
    assert dump_text(model).endswith("\n")


def _without(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k not in keys}


def _first_places(data: dict[str, Any]) -> list[str]:
    try:
        AllocationModel.model_validate(data)
    except ValidationError as exc:
        return [".".join(str(part) for part in err["loc"]) for err in exc.errors()]
    return []


def _validation_cases() -> list[tuple[str, dict[str, Any]]]:
    d_choice = TWO_HOMES_CHOICE
    d_plain = MONTHLY_NO_CHOICE

    def bad_ver(v: Any) -> dict[str, Any]:
        d = raw(d_plain)
        if v is None:
            d.pop("schema_version")
        else:
            d["schema_version"] = v
        return d

    def dup_cat() -> dict[str, Any]:
        d = raw(d_plain)
        d["categories"][1]["id"] = "food"
        return d

    def dup_choice_id() -> dict[str, Any]:
        d = raw(d_choice)
        d["choice"]["id"] = "food"
        return d

    def dup_opt_id() -> dict[str, Any]:
        d = raw(d_choice)
        d["choice"]["options"][1]["id"] = "A"
        return d

    def one_flex() -> dict[str, Any]:
        d = raw(d_plain)
        d["categories"] = [d["categories"][0]]
        d["weights"] = {"values": {"food": 100}}
        return d

    def bad_bounds(lo: float, hi: float, half: Any) -> dict[str, Any]:
        d = raw(d_plain)
        d["categories"][0]["lower"] = lo
        d["categories"][0]["upper"] = hi
        d["categories"][0]["half"] = half
        return d

    def bad_source_half() -> dict[str, Any]:
        d = raw(d_plain)
        d["categories"][0]["half"] = {
            "value": {"kind": "exact", "value": 50000},
            "source": {"type": "imported", "file": "budget.csv", "location": "B2"},
        }
        return d

    def no_by_option_with_choice() -> dict[str, Any]:
        d = raw(d_choice)
        d["categories"] = [c for c in d["categories"] if c["kind"] != "by_option"]
        return d

    def by_option_without_choice() -> dict[str, Any]:
        d = raw(d_plain)
        d["categories"].append({"id": "rent", "name": "房租", "kind": "by_option"})
        return d

    def one_option() -> dict[str, Any]:
        d = raw(d_choice)
        d["choice"]["options"] = d["choice"]["options"][:1]
        return d

    def mismatch_opt_amt() -> dict[str, Any]:
        d = raw(d_choice)
        d["choice"]["options"][0]["amounts"] = {}
        return d

    def mismatch_weights() -> dict[str, Any]:
        d = raw(d_choice)
        d["weights"] = {"values": {"food": 50, "fun": 50}}
        return d

    def bad_opt_val(v: Any) -> dict[str, Any]:
        d = raw(d_choice)
        d["choice"]["options"][0]["value"] = v
        return d

    def bad_fixed_neg() -> dict[str, Any]:
        d = raw(d_plain)
        d["categories"].append({"id": "debt", "name": "债", "kind": "fixed", "amount": [-1, 10]})
        return d

    def with_level() -> dict[str, Any]:
        d = raw(d_plain)
        d["total"] = {"value": {"kind": "exact", "value": 100000}, "level": "高"}
        return d

    return [
        ("example-plain", raw(d_plain)),
        ("example-choice", copy.deepcopy(d_choice)),
        ("rule-1-no-version", _without(raw(d_plain), "schema_version")),
        ("rule-1-version-2", bad_ver(2)),
        ("rule-1-version-true", bad_ver(True)),
        ("rule-2-dup-category", dup_cat()),
        ("rule-2-choice-collides", dup_choice_id()),
        ("rule-2-dup-option", dup_opt_id()),
        ("rule-3-one-flexible", one_flex()),
        ("rule-4-negative-lower", bad_bounds(-1, 100, 30)),
        ("rule-4-equal-bounds", bad_bounds(50, 50, 50)),
        ("rule-4-zero-lower-ok", bad_bounds(0, 100, 30)),
        ("rule-5-half-too-low", bad_bounds(0, 1000, 9)),
        ("rule-5-half-at-low-edge", bad_bounds(0, 1000, 10)),
        ("rule-5-half-too-high", bad_bounds(0, 1000, 500)),
        ("rule-5-half-at-high-edge", bad_bounds(0, 1000, 490)),
        ("rule-6-total-zero", raw(d_plain, total=0)),
        ("rule-6-total-neg", raw(d_plain, total=[-5, 100])),
        ("rule-7-fixed-negative", bad_fixed_neg()),
        ("rule-8-option-val-above-10", bad_opt_val(10.5)),
        ("rule-8-option-val-edge-10", bad_opt_val(10)),
        ("rule-9-half-not-user-input", bad_source_half()),
        ("rule-10-choice-no-by-opt", no_by_option_with_choice()),
        ("rule-10-by-opt-no-choice", by_option_without_choice()),
        ("rule-11-one-option", one_option()),
        ("rule-11-option-amounts-mismatch", mismatch_opt_amt()),
        ("rule-12-weights-mismatch", mismatch_weights()),
        ("rule-13-level-disallowed", with_level()),
    ]


def test_validation_interface_fixtures(request: pytest.FixtureRequest) -> None:
    cases = [
        {"name": n, "model": d, "valid": not _first_places(d), "places": _first_places(d)}
        for n, d in _validation_cases()
    ]
    text = json.dumps(cases, ensure_ascii=False, indent=2) + "\n"
    path = FILES / "allocation-validation.json"
    if request.config.getoption("--update-golden"):
        FILES.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    assert path.read_text(encoding="utf-8") == text
