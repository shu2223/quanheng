"""The command line on timing files: solve, whatif, exit codes, and what is said on error."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from timing_support import raw

from quanheng.errors import ModelFileError
from quanheng.io import load_decision
from quanheng.timing.model import TimingModel

ROOT = Path(__file__).parent.parent
EXAMPLE = "examples/flight-now-or-wait.json"
GOLDEN_TEXT = ROOT / "examples" / "golden" / "flight-now-or-wait.explain.txt"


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


def write(path: Path, data: object) -> str:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_solve_prints_the_explanation_of_the_design():
    p = run("solve", EXAMPLE)
    assert p.returncode == 0 and p.stderr == ""
    lines = p.stdout.splitlines()
    assert lines[0] == "去大阪的机票，现在买还是等到 12 月 20 日？"
    assert lines[1] == (
        "倾向 现在买　从你填的范围里取 10,000 组数，现在买 在 78% 的组里期望成本更低（±0.8%）"
    )
    assert "现在买：按你填的数平均 38,600 日元" in p.stdout
    assert "涨价的幅度低于现价的 7.405%（你填的是现价的 5%–20%）" in p.stdout
    golden = GOLDEN_TEXT.read_text(encoding="utf-8").splitlines()[:-1]
    assert lines[: len(golden)] == golden
    assert "情况" not in p.stdout


def test_solve_json_is_a_timing_result_and_reproducible():
    a, b = run("solve", EXAMPLE, "--json"), run("solve", EXAMPLE, "--json")
    data = json.loads(a.stdout)
    assert data["kind"] == "timing_result" and data["meta"]["seed"] == 0
    assert data["verdict"]["winner"] == "now"
    assert a.stdout == b.stdout
    other = json.loads(run("solve", EXAMPLE, "--json", "--seed", "1").stdout)
    assert other["win_rates"] != data["win_rates"]
    assert run("solve", EXAMPLE, "--samples", "500", "--json").returncode == 0


def test_whatif_prints_before_after_and_whether_it_flipped():
    p = run("whatif", EXAMPLE, "--scale", "rise.size=0.1")
    assert p.returncode == 0 and p.stderr == ""
    assert "结论翻转了。" in p.stdout.splitlines()
    assert p.stdout.splitlines()[0].startswith("涨价的幅度：")
    p = run("whatif", EXAMPLE, "--set", "drop.probability=0.05")
    assert p.returncode == 0 and "结论" in p.stdout


def test_whatif_json_and_order_of_changes():
    p = run("whatif", EXAMPLE, "--scale", "now.price=2", "--shift", "now.price=1", "--json")
    data = json.loads(p.stdout)
    assert [c["after"] for c in data["changes"]] == [[84000.0], [84001.0]]
    assert (
        run("whatif", EXAMPLE, "--scale", "now.price=2", "--json").stdout
        == run("whatif", EXAMPLE, "--scale", "now.price=2", "--json").stdout
    )


@pytest.mark.parametrize(
    "args",
    [
        ("--set", "drop.probability=abc"),
        ("--set", "scores.a.b=1"),
        ("--set", "drop.size=nan"),
        ("--scale", "drop.size=0"),
        ("--set", "drop.size=999999"),
        ("--set", "rise.probability=0.99"),
    ],
)
def test_a_bad_change_is_exit_2_without_a_traceback(args: tuple[str, ...]):
    p = run("whatif", EXAMPLE, *args)
    assert p.returncode == 2 and p.stdout == ""
    assert p.stderr.strip() and "Traceback" not in p.stderr, p.stderr


def test_a_change_to_a_level_is_refused_in_words():
    p = run("whatif", EXAMPLE, "--set", "drop.size=high")
    assert p.returncode == 2 and "Traceback" not in p.stderr and p.stderr.strip()


def test_an_invalid_timing_file_is_exit_2_with_where(tmp_path: Path):
    bad = write(tmp_path / "bad.json", raw(drop={"probability": 1.5, "size": 5000}))
    p = run("solve", bad)
    assert p.returncode == 2 and "drop.probability" in p.stderr
    assert "Traceback" not in p.stderr and p.stdout == ""


def test_a_timing_file_without_its_kind_is_told_to_say_it(tmp_path: Path):
    body = raw()
    del body["kind"]
    p = run("solve", write(tmp_path / "nokind.json", body))
    assert p.returncode == 2 and '"kind": "timing"' in p.stderr
    assert "Traceback" not in p.stderr


def test_another_kind_names_both_it_knows(tmp_path: Path):
    p = run("solve", write(tmp_path / "other.json", {"kind": "unknown_kind", "schema_version": 1}))
    assert p.returncode == 2 and '"unknown_kind"' in p.stderr
    assert '"choice"' in p.stderr and '"timing"' in p.stderr and '"allocation"' in p.stderr
    assert "Traceback" not in p.stderr


def unconfirmed_file(tmp_path: Path) -> str:
    body = raw(
        drop={
            "probability": {
                "value": {"kind": "exact", "value": 0.3},
                "source": {"type": "imported", "file": "flights.csv", "location": "C2"},
            },
            "size": 5000,
        }
    )
    return write(tmp_path / "unconfirmed.json", body)


def test_unconfirmed_numbers_are_exit_3_and_named(tmp_path: Path):
    path = unconfirmed_file(tmp_path)
    for args in (("solve", path), ("whatif", path, "--shift", "now.price=100")):
        p = run(*args)
        assert p.returncode == 3 and p.stdout == ""
        assert "confirmed" in p.stderr and "drop.probability" in p.stderr
        assert "criteria." not in p.stderr and "Traceback" not in p.stderr
    from quanheng import zh

    assert p.stderr.splitlines()[0] == zh.UNCONFIRMED_HEADER
    assert p.stderr.splitlines()[0] != zh.UNCONFIRMED_SUGGESTIONS_HEADER


def test_a_file_with_a_bom_loads(tmp_path: Path):
    f = tmp_path / "bom.json"
    f.write_text((ROOT / EXAMPLE).read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert isinstance(load_decision(f), TimingModel)
    p = run("solve", str(f), "--json")
    assert p.returncode == 0 and json.loads(p.stdout)["kind"] == "timing_result"


def test_output_survives_a_console_that_cannot_write_it():
    p = run("solve", EXAMPLE, env={**os.environ, "PYTHONIOENCODING": "ascii"})
    assert p.returncode == 0 and "Traceback" not in p.stderr
    p = run("solve", EXAMPLE, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert p.returncode == 0 and "Traceback" not in p.stderr


def test_load_decision_tells_the_two_kinds_apart(tmp_path: Path):
    timing = load_decision(ROOT / EXAMPLE)
    assert isinstance(timing, TimingModel) and timing.kind == "timing"
    choice = load_decision(ROOT / "examples" / "rent-a-or-b.json")
    assert choice.kind == "choice"
    with pytest.raises(ModelFileError, match="kind"):
        load_decision(Path(write(tmp_path / "x.json", {"kind": "nope"})))
    with pytest.raises(ModelFileError):
        load_decision(tmp_path / "missing.json")
    (tmp_path / "broken.json").write_text("{", encoding="utf-8")
    with pytest.raises(ModelFileError):
        load_decision(tmp_path / "broken.json")
    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ModelFileError):
        load_decision(tmp_path / "list.json")
