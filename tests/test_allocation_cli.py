"""CLI and file-loading tests for allocation models (design 9, 10.2)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from allocation_support import MONTHLY_NO_CHOICE, raw

from quanheng.allocation.model import AllocationModel
from quanheng.errors import ModelFileError
from quanheng.io import load_decision

ROOT = Path(__file__).parent.parent
BUDGET_EXAMPLE = "examples/budget-two-homes.json"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "quanheng", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_cli_solve_and_solve_json_and_reproducibility() -> None:
    p = _run("solve", BUDGET_EXAMPLE, "--samples", "300")
    assert p.returncode == 0, p.stderr
    assert p.stderr == ""
    assert "每月的钱怎么分、住哪套房？" in p.stdout
    assert "建议的分法" in p.stdout

    j1 = _run("solve", BUDGET_EXAMPLE, "--samples", "300", "--json")
    j2 = _run("solve", BUDGET_EXAMPLE, "--samples", "300", "--json")
    assert j1.returncode == 0
    assert j1.stdout == j2.stdout
    data = json.loads(j1.stdout)
    assert data["kind"] == "allocation_result"
    assert data["meta"]["samples"] == 300


def test_cli_whatif_set_and_shift_bounds() -> None:
    p = _run(
        "whatif",
        BUDGET_EXAMPLE,
        "--samples",
        "300",
        "--set",
        "total=230000",
        "--shift",
        "categories.food.lower=-5000",
    )
    assert p.returncode == 0, p.stderr
    assert "总量" in p.stdout
    assert "外推" in p.stdout


def test_cli_unconfirmed_exit_3_and_invalid_exit_2(tmp_path: Path) -> None:
    d_unconf = raw(
        MONTHLY_NO_CHOICE,
        total={
            "value": {"kind": "exact", "value": 100000},
            "source": {"type": "imported", "file": "budget.csv", "location": "B1"},
            "confirmed": False,
        },
    )
    f_unconf = tmp_path / "unconf.json"
    f_unconf.write_text(json.dumps(d_unconf, ensure_ascii=False), encoding="utf-8")
    p3 = _run("solve", str(f_unconf), "--samples", "200")
    assert p3.returncode == 3
    assert "total" in p3.stderr

    # Missing kind looks like allocation -> helpful hint, exit 2
    d_nokind = raw(MONTHLY_NO_CHOICE)
    d_nokind.pop("kind")
    f_nokind = tmp_path / "nokind.json"
    f_nokind.write_text(json.dumps(d_nokind, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ModelFileError) as exc_hint:
        load_decision(f_nokind)
    assert '"kind": "allocation"' in str(exc_hint.value)

    # Unknown kind mentions all three kinds
    d_unk = {"kind": "other", "schema_version": 1, "title": "x"}
    f_unk = tmp_path / "unk.json"
    f_unk.write_text(json.dumps(d_unk, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ModelFileError) as exc_unk:
        load_decision(f_unk)
    for k in ("choice", "timing", "allocation"):
        assert k in str(exc_unk.value)


def test_load_decision_dispatches_allocation(tmp_path: Path) -> None:
    model = load_decision(ROOT / BUDGET_EXAMPLE)
    assert isinstance(model, AllocationModel)

    # Unfinished allocation draft lists missing inputs clearly
    d_draft = raw(MONTHLY_NO_CHOICE)
    d_draft["total"] = {"value": {"kind": "exact", "value": None}}
    f_draft = tmp_path / "draft.json"
    f_draft.write_text(json.dumps(d_draft, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ModelFileError) as exc:
        load_decision(f_draft)
    assert "total" in str(exc.value)
