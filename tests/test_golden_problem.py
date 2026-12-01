"""The benchmark of a decision built from a problem file: `examples/rent-three-rooms.json`.

It was made the way a user would make it: `quanheng problem draft` on the kit's example
problem file, every value filled in, every suggestion confirmed, one reference value changed,
one cell of a levels criterion scored directly, the middle levels of another given the user's
own scores, one constraint switched on.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_golden import explanation_without_meta, rounded_view

from quanheng.choice.model import ChoiceModel, SuggestedAnchor
from quanheng.choice.solve import solve_choice
from quanheng.io import dump_text, load_model
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "examples" / "rent-three-rooms.json"
GOLDEN = ROOT / "examples" / "golden" / "rent-three-rooms.result.json"
GOLDEN_TEXT = GOLDEN.parent / "rent-three-rooms.explain.txt"
PROBLEM = ROOT / "src/quanheng/problem/kit/examples/valid/rent-one-room-tokyo.problem.json"


@pytest.fixture
def rooms_model() -> ChoiceModel:
    return load_model(EXAMPLE)


def test_result_matches_golden(rooms_model: ChoiceModel, request: pytest.FixtureRequest) -> None:
    view = rounded_view(solve_choice(rooms_model).model_dump())
    if request.config.getoption("--update-golden"):
        text = json.dumps(view, ensure_ascii=False, indent=2) + "\n"
        GOLDEN.write_bytes(text.encode("utf-8"))  # LF on every platform
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert view == golden
    assert golden["verdict"]["level"] == "toss_up" and golden["verdict"]["winner"] == "o1"
    assert golden["win_rates"] == {"o1": 0.6488, "o2": 0.0079, "o3": 0.3433}
    by_target = {t["target"]: t for t in golden["tipping_points"]}
    assert by_target["scores.o1.noise"]["level"] == "heard"
    assert by_target["scores.o1.light"]["level"] == "fair"
    assert by_target["scores.o1.noise"]["and_beyond"] is True
    assert "level" not in by_target["scores.o3.light"]  # 直接打分的格子按数值处理
    assert golden["assumptions"][-2:] == [
        "level_scores_are_preferences",
        "dependencies_treated_as_independent",
    ]


def test_explanation_matches_golden(
    rooms_model: ChoiceModel, request: pytest.FixtureRequest
) -> None:
    text = explanation_without_meta(rooms_model)
    if request.config.getoption("--update-golden"):
        GOLDEN_TEXT.write_bytes(text.encode("utf-8"))  # LF on every platform
    assert GOLDEN_TEXT.read_bytes().decode("utf-8") == text
    # 设计第 12 节：讲解里有关联说明和每个建议值的依据
    assert text.count("有关联，计算时仍按相互独立处理") == 3
    assert text.count("\n    理由：") == 6 and text.count("引文（未经核实）") == 3
    assert "你改过，问题文件建议的是 30 平方米" in text


def test_command_line_solves_it_without_a_problem_library(tmp_path: Path) -> None:
    # 问题库不存在：决策文件自带计算和复核需要的一切（设计 9.5）
    nowhere = tmp_path / "no-data-here"
    p = subprocess.run(
        [sys.executable, "-m", "quanheng", "solve", str(EXAMPLE)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "QUANHENG_DATA_DIR": str(nowhere)},
        check=False,
    )
    assert p.returncode == 0 and p.stderr == ""
    lines = p.stdout.rstrip("\n").split("\n")
    assert "\n".join(lines[:-2]) + "\n" == GOLDEN_TEXT.read_bytes().decode("utf-8")
    assert lines[-1].startswith("抽样 10,000 次，种子 0，引擎 ")
    assert lines[-1].endswith("，问题文件 rent-one-room-tokyo 第 1 版")
    assert not nowhere.exists()


def test_the_example_comes_from_the_kit_example(rooms_model: ChoiceModel) -> None:
    problem, report = load_bytes(PROBLEM.read_bytes())
    assert problem is not None and report.findings == []
    draft = instantiate(problem, content_hash(problem), ["樱台", "站前", "河畔"])
    assert rooms_model.problem == draft.problem
    assert rooms_model.title == draft.title and rooms_model.options == draft.options
    assert rooms_model.dependencies == draft.dependencies
    assert rooms_model.unconfirmed_inputs() == []
    states: list[str] = []
    for made, suggested in zip(rooms_model.criteria, draft.criteria, strict=True):
        assert (made.id, made.name, made.unit) == (suggested.id, suggested.name, suggested.unit)
        assert made.from_problem == suggested.from_problem == made.id
        if made.anchors is not None and suggested.anchors is not None:
            for side in ("bad", "good"):
                mine, theirs = getattr(made.anchors, side), getattr(suggested.anchors, side)
                assert isinstance(mine, SuggestedAnchor) and isinstance(theirs, SuggestedAnchor)
                assert (mine.suggested, mine.basis) == (theirs.suggested, theirs.basis)
                states.append(mine.state)
        else:
            assert made.levels is not None and suggested.levels is not None
            assert [(x.id, x.label) for x in made.levels] == [
                (x.id, x.label) for x in suggested.levels
            ]
            assert made.level_order is not None and suggested.level_order is not None
            assert made.level_order.model_dump() == {
                **suggested.level_order.model_dump(),
                "state": "confirmed",
            }
    assert sorted(states) == ["changed", *["confirmed"] * 5]
    assert rooms_model.weights.set_by_user is True


def test_the_example_file_is_what_the_engine_writes(rooms_model: ChoiceModel) -> None:
    assert EXAMPLE.read_bytes().decode("utf-8") == dump_text(rooms_model)
