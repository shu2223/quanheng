import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem.check import check_path, render_text
from quanheng.problem.rules import Report

ROOT = Path(__file__).parent.parent


def run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "quanheng", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )


@pytest.fixture
def clean(problem_dict: dict[str, Any], tmp_path: Path) -> Path:
    path = tmp_path / "rent.problem.json"
    path.write_text(json.dumps(problem_dict, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


@pytest.fixture
def warned(problem_dict: dict[str, Any], tmp_path: Path) -> Path:
    problem_dict["excluded"] = []
    path = tmp_path / "warned.problem.json"
    path.write_text(json.dumps(problem_dict, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def broken(problem_dict: dict[str, Any], tmp_path: Path) -> Path:
    problem_dict["criteria"][0]["input"]["bad"]["basis"]["quotes"][0]["source"] = "s9"
    problem_dict["excluded"] = []
    path = tmp_path / "broken.problem.json"
    path.write_text(json.dumps(problem_dict, ensure_ascii=False), encoding="utf-8")
    return path


def test_a_clean_file_exits_0(clean: Path) -> None:
    p = run("problem", "check", str(clean))
    assert p.returncode == 0 and p.stderr == ""
    assert "没有错误" in p.stdout and "合规" in p.stdout


def test_reminders_alone_exit_0(warned: Path) -> None:
    p = run("problem", "check", str(warned))
    assert p.returncode == 0 and p.stderr == ""
    assert p.stdout.startswith("P903 提醒 excluded\n")


def test_errors_exit_2_and_are_printed_as_the_design_shows(broken: Path) -> None:
    p = run("problem", "check", str(broken))
    assert p.returncode == 2 and p.stderr == ""
    assert p.stdout.startswith(
        "P601 错误 criteria.0.input.bad.basis.quotes.0.source\n"
        '  引文指向的资料 "s9" 不在资料清单里。\n'
        "  改法："
    )
    assert "P903 提醒 excluded" in p.stdout and "Traceback" not in p.stdout


def test_the_output_is_the_rendered_report(broken: Path) -> None:
    assert run("problem", "check", str(broken)).stdout == render_text(check_path(broken)) + "\n"


def test_json_output_parses_back_into_the_report(broken: Path) -> None:
    p = run("problem", "check", str(broken), "--json")
    assert p.returncode == 2 and p.stderr == ""
    report = Report.model_validate_json(p.stdout)
    assert report == check_path(broken)
    assert [f.rule for f in report.findings] == ["P601", "P903"]
    assert set(json.loads(p.stdout)["findings"][0]) == {"rule", "level", "loc", "message", "fix"}


def test_json_output_of_a_clean_file(clean: Path) -> None:
    p = run("problem", "check", "--json", str(clean))
    assert p.returncode == 0 and json.loads(p.stdout) == {"findings": []}


def test_two_runs_print_the_same_bytes(broken: Path) -> None:
    assert (
        run("problem", "check", str(broken)).stdout == run("problem", "check", str(broken)).stdout
    )


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xff\xfe\x00\x01",
        b"{not json",
        b"[]",
        b'{"kind": "choice"}',
        b"[" * 100_000,
        b'{"a": "\\ud800"}',
        bytes(range(256)),
    ],
)
def test_no_input_gets_a_traceback(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "x.problem.json"
    path.write_bytes(data)
    for extra in ([], ["--json"]):
        p = run("problem", "check", str(path), *extra)
        assert p.returncode == 2 and "Traceback" not in p.stdout + p.stderr
        assert p.stdout.strip() and p.stderr == ""


def test_a_missing_file_exits_2_with_a_finding(tmp_path: Path) -> None:
    p = run("problem", "check", str(tmp_path / "nope.problem.json"))
    assert p.returncode == 2 and p.stdout.startswith("P000 错误") and "找不到" in p.stdout
    assert "Traceback" not in p.stdout + p.stderr


def test_a_directory_exits_2_with_a_finding(tmp_path: Path) -> None:
    p = run("problem", "check", str(tmp_path), "--json")
    assert p.returncode == 2
    assert [f.rule for f in Report.model_validate_json(p.stdout).findings] == ["P000"]


def test_a_console_that_cannot_show_chinese(broken: Path) -> None:
    p = run("problem", "check", str(broken), env={**os.environ, "PYTHONIOENCODING": "ascii"})
    assert p.returncode == 2 and "P601 错误" in p.stdout


def test_a_lone_surrogate_does_not_break_the_output(tmp_path: Path) -> None:
    path = tmp_path / "x.problem.json"
    path.write_bytes(b'{"k\\ud800": 1}')
    for extra in ([], ["--json"]):
        p = run("problem", "check", str(path), *extra)
        assert p.returncode == 2 and "P008" in p.stdout and "\\uD800" in p.stdout


@pytest.mark.parametrize(
    "args",
    [["problem"], ["problem", "check"], ["problem", "nope"], ["problem", "check", "a", "b"]],
)
def test_bad_arguments_exit_2(args: list[str]) -> None:
    p = run(*args)
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr


def test_the_other_commands_are_untouched() -> None:
    p = run("solve", "examples/rent-a-or-b.json")
    assert p.returncode == 0 and p.stdout.splitlines()[0] == "租 A 还是租 B？"
