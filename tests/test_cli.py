import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from quanheng import zh

ROOT = Path(__file__).parent.parent
EXAMPLE = "examples/rent-a-or-b.json"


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


def test_solve_prints_the_explanation():
    p = run("solve", EXAMPLE)
    assert p.returncode == 0 and p.stdout.splitlines()[0] == "租 A 还是租 B？"
    assert "倾向 A　A 在 81% 的情况下胜出（±0.8%）" in p.stdout and p.stderr == ""


def test_solve_json_and_reproducibility():
    a, b = run("solve", EXAMPLE, "--json"), run("solve", EXAMPLE, "--json")
    data = json.loads(a.stdout)
    assert data["kind"] == "choice_result" and data["meta"]["seed"] == 0
    assert a.stdout == b.stdout
    other = json.loads(run("solve", EXAMPLE, "--json", "--seed", "1").stdout)
    assert other["win_rates"] != data["win_rates"]


def test_whatif_applies_ops_in_command_line_order():
    p = run("whatif", EXAMPLE, "--scale", "scores.a.rent=1.2")
    assert p.returncode == 0 and p.stdout.splitlines()[-1] == "结论翻转了。"
    p = run(
        "whatif", EXAMPLE, "--scale", "scores.a.rent=2", "--set", "scores.a.rent=78000", "--json"
    )
    assert json.loads(p.stdout)["changes"][-1]["after"] == [78000.0]


def test_version():
    assert run("--version").stdout.strip() == "quanheng 0.3.0"


def test_console_that_cannot_show_chinese():
    p = run("solve", EXAMPLE, env={**os.environ, "PYTHONIOENCODING": "ascii"})
    assert p.returncode == 0 and "倾向 A" in p.stdout


def test_file_with_bom_loads(tmp_path):
    f = tmp_path / "bom.json"
    f.write_text((ROOT / EXAMPLE).read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert run("solve", str(f)).returncode == 0


@pytest.mark.parametrize("content", ["", "{not json", "[]", '{"kind": "timing"}'])
def test_broken_files(tmp_path, content):
    f = tmp_path / "broken.json"
    f.write_text(content, encoding="utf-8")
    p = run("solve", str(f))
    assert p.returncode == 2 and p.stderr.strip() and "Traceback" not in p.stderr


def test_missing_file_and_bad_arguments():
    for args in (
        ["solve", "no-such-file.json"],
        ["solve", EXAMPLE, "--samples", "50"],
        ["solve", EXAMPLE, "--samples", "10000000"],
        ["whatif", EXAMPLE, "--set", "criteria.rent.bad=1"],
        ["whatif", EXAMPLE, "--set", "scores.a.rent"],
        ["whatif", EXAMPLE, "--set", "scores.a.rent=abc"],
        ["solve", EXAMPLE, "--seed", "-1"],
        ["whatif", EXAMPLE, "--set", "scores.a.rent=nan"],
        ["whatif", EXAMPLE, "--scale", "scores.a.rent=inf"],
        ["whatif", EXAMPLE, "--shift", "scores.a.rent=1e999"],
        ["whatif", EXAMPLE, "--set", "constraints.².threshold=1"],
    ):
        p = run(*args)
        assert p.returncode == 2 and "Traceback" not in p.stderr, args


def test_whatif_needs_at_least_one_change():
    p = run("whatif", EXAMPLE)
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr
    assert "--set" in p.stderr


@pytest.mark.parametrize(
    ("fn", "place"),
    [
        (lambda d: d["scores"]["a"].update(rent=[5, 5]), "scores.a.rent"),  # 字段本身不合法
        (lambda d: d["scores"]["b"].pop("size"), "scores.b"),  # 跨字段：缺一个数值
    ],
)
def test_validation_errors_name_the_place(tmp_path, fn, place):
    data = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))
    fn(data)
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    p = run("solve", str(f))
    assert p.returncode == 2 and place in p.stderr and "Traceback" not in p.stderr


def test_nan_is_rejected(tmp_path):
    text = (ROOT / EXAMPLE).read_text(encoding="utf-8").replace('"rent": 78000', '"rent": NaN')
    f = tmp_path / "nan.json"
    f.write_text(text, encoding="utf-8")
    assert run("solve", str(f)).returncode == 2


def test_unconfirmed_inputs_exit_3(tmp_path):
    data = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))
    data["scores"]["b"]["commute"]["source"] = {
        "type": "imported",
        "file": "rent.csv",
        "location": "C2",
    }
    data["scores"]["b"]["commute"]["confirmed"] = False
    f = tmp_path / "u.json"
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    p = run("solve", str(f))
    assert p.returncode == 3 and "scores.b.commute" in p.stderr


def test_whatif_setting_an_unconfirmed_input_still_exits_3(tmp_path):
    data = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))
    data["scores"]["b"]["commute"]["source"] = {
        "type": "imported",
        "file": "rent.csv",
        "location": "C2",
    }
    data["scores"]["b"]["commute"]["confirmed"] = False
    f = tmp_path / "u.json"
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    p = run("whatif", str(f), "--set", "scores.b.commute=45")
    assert p.returncode == 3 and "scores.b.commute" in p.stderr and p.stdout == ""


# ---- 大得离谱的数 ----


def example_with(edit) -> dict:
    data = json.loads((ROOT / EXAMPLE).read_text(encoding="utf-8"))
    edit(data)
    return data


def fixed_weights_and(edit):
    def both(d):
        d["weights"]["certainty"] = "fixed"
        edit(d)

    return both


BEYOND = {
    "a score": lambda d: d["scores"]["a"].update(size=1e308),
    "the largest float": lambda d: d["scores"]["a"].update(rent=1.7976931348623157e308),
    "an anchor": lambda d: d["criteria"][0].update(bad=1e308),
    "anchors of both signs": lambda d: d["criteria"][0].update(bad=1e308, good=-1e308),
    "a weight": lambda d: d["weights"]["values"].update(rent=1e308),
    "every weight": lambda d: d["weights"].update(
        values=dict.fromkeys(d["weights"]["values"], 1e308)
    ),
    "a range up to it": lambda d: d["scores"]["a"].update(commute=[25, 1e308]),
    "a range of both signs": lambda d: d["scores"]["a"].update(commute=[-1e308, 1e308]),
    "a three-point estimate": lambda d: d["scores"]["b"].update(light=[-1e308, 0, 1e308]),
    "a threshold": lambda d: d["constraints"][0].update(threshold=1e308),
    "fixed weights and 1e17": fixed_weights_and(lambda d: d["scores"]["a"].update(size=1e17)),
}


@pytest.mark.parametrize("edit", BEYOND.values(), ids=BEYOND.keys())
def test_absurdly_large_numbers_end_in_a_clear_error(tmp_path, edit):
    f = tmp_path / "big.json"
    f.write_text(json.dumps(example_with(edit)), encoding="utf-8")
    for args in (["solve", str(f)], ["whatif", str(f), "--scale", "scores.a.rent=1.1"]):
        p = run(*args)
        assert p.returncode == 2 and p.stdout == "", args
        assert p.stderr.startswith(zh.ERROR_PREFIX) and zh.NUMBER_TOO_LARGE in p.stderr
        assert "Traceback" not in p.stderr and "Error" not in p.stderr


def test_a_what_if_that_makes_a_number_absurdly_large_ends_in_a_clear_error():
    for change in ("scores.a.size=1e308", "scores.a.commute=1e20", "constraints.0.threshold=1e300"):
        flag = "--shift" if "commute" in change else "--scale"
        p = run("whatif", EXAMPLE, flag, change)
        assert p.returncode == 2 and p.stdout == "", change
        assert p.stderr.startswith(zh.ERROR_PREFIX + zh.PATCH_INVALID), p.stderr
        assert zh.NUMBER_TOO_LARGE in p.stderr
        assert "Traceback" not in p.stderr and "pydantic" not in p.stderr


def test_a_value_too_far_from_its_reference_values_ends_in_a_clear_error(tmp_path):
    def narrow(d):
        d["criteria"][2]["good"] = 5e-324  # within the limit, and next to nothing

    f = tmp_path / "narrow.json"
    f.write_text(json.dumps(example_with(narrow)), encoding="utf-8")
    p = run("solve", str(f))
    assert p.returncode == 2 and p.stdout == ""
    assert p.stderr.startswith(zh.ERROR_PREFIX) and "离两个参照值太远" in p.stderr
    assert "Traceback" not in p.stderr


def test_a_what_if_that_changes_nothing_is_refused():
    p = run("whatif", EXAMPLE, "--set", "scores.a.rent=78000")
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr
    assert zh.PATCH_NO_CHANGE.format(target="scores.a.rent", now="78,000") in p.stderr
