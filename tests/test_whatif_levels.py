"""What-if on cells that hold a level: the only change that means anything is another level."""

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from quanheng import zh
from quanheng.choice.evaluate import draw
from quanheng.choice.model import ChoiceModel
from quanheng.errors import PatchError
from quanheng.whatif import PatchOp, apply_patch, compare

ROOT = Path(__file__).parent.parent
LEVELS_LISTED = "dark（白天也要开灯）、fair（阴天要开灯）、bright（全天明亮）"


def to_level(target: str, level: str) -> PatchOp:
    return PatchOp(target=target, op="set", level=level)


def number(target: str, kind: Any, value: float) -> PatchOp:
    return PatchOp(target=target, op=kind, value=value)


@pytest.fixture
def direct_model(levels_dict: dict[str, Any]) -> ChoiceModel:
    """The example with one cell of the levels criterion scored directly, as a range."""
    data = copy.deepcopy(levels_dict)
    data["scores"]["o2"]["light"] = [4, 6]
    data["constraints"] = [{"criterion": "rent", "op": "<=", "threshold": 100000}]
    return ChoiceModel.model_validate(data)


# ---- 一项修改要么给数值，要么给档位 ----


def test_an_op_has_a_value_or_a_level_never_both_never_neither() -> None:
    assert PatchOp(target="scores.a.q", op="set", value=1).level is None
    assert PatchOp(target="scores.a.q", op="set", level="fair").value is None
    for extra in ({}, {"value": 1, "level": "fair"}, {"value": None}, {"level": None}):
        with pytest.raises(ValidationError, match="档位"):
            PatchOp.model_validate({"target": "scores.a.q", "op": "set", **extra})


# ---- 带档位的格子 ----


def test_setting_a_level_replaces_value_and_level_together(levels_model: ChoiceModel) -> None:
    patched, changes = apply_patch(levels_model, [to_level("scores.o1.light", "fair")])
    cell = patched.scores["o1"]["light"]
    assert (cell.level, cell.central, cell.source.type) == ("fair", 5.0, "user_input")
    assert [c.model_dump() for c in changes] == [
        {
            "target": "scores.o1.light",
            "before": [10.0],
            "after": [5.0],
            "before_level": "bright",
            "after_level": "fair",
        }
    ]
    # 改之后的模型通过加载校验；原来的模型没被动过
    assert ChoiceModel.model_validate(patched.model_dump()) == patched
    assert ChoiceModel.model_validate_json(patched.model_dump_json()) == patched
    assert levels_model.scores["o1"]["light"].level == "bright"


def test_setting_the_level_it_already_holds_is_refused(levels_model: ChoiceModel) -> None:
    # As a number set to the value it has: the change would change nothing.
    with pytest.raises(PatchError) as exc:
        apply_patch(levels_model, [to_level("scores.o1.light", "bright")])
    said = zh.PATCH_NO_CHANGE.format(target="scores.o1.light", now="bright（全天明亮）")
    assert str(exc.value) == said


@pytest.mark.parametrize(
    "op",
    [
        number("scores.o1.light", "set", 5),  # 数字，哪怕正好是某一档的分数
        number("scores.o1.light", "scale", 0.5),
        number("scores.o1.light", "shift", -5),
        to_level("scores.o1.light", "sunny"),  # 没有这一档
        PatchOp(target="scores.o1.light", op="scale", level="fair"),
        PatchOp(target="scores.o1.light", op="shift", level="fair"),
    ],
)
def test_a_level_cell_takes_nothing_but_one_of_its_levels(
    levels_model: ChoiceModel, op: PatchOp
) -> None:
    with pytest.raises(PatchError) as exc:
        apply_patch(levels_model, [op])
    assert "scores.o1.light" in str(exc.value) and LEVELS_LISTED in str(exc.value)


# ---- 不带档位的目标 ----


@pytest.mark.parametrize(
    "target",
    [
        "scores.o1.rent",  # 数值准则的格子
        "scores.o2.light",  # 分档准则上改成直接打分的格子
        "weights.light",
        "constraints.0.threshold",
    ],
)
def test_a_level_is_refused_where_no_level_is_held(direct_model: ChoiceModel, target: str) -> None:
    for kind in ("set", "scale", "shift"):
        with pytest.raises(PatchError, match="档位") as exc:
            apply_patch(direct_model, [PatchOp(target=target, op=kind, level="fair")])
        assert target in str(exc.value)


def test_a_directly_scored_cell_of_a_levels_criterion_is_a_number_cell(
    direct_model: ChoiceModel,
) -> None:
    patched, changes = apply_patch(
        direct_model,
        [number("scores.o2.light", "shift", 2), number("scores.o1.rent", "scale", 1.1)],
    )
    assert [c.model_dump() for c in changes] == [
        {"target": "scores.o2.light", "before": [4.0, 6.0], "after": [6.0, 8.0]},
        {"target": "scores.o1.rent", "before": [90000.0], "after": [99000.00000000001]},
    ]
    assert patched.scores["o2"]["light"].level is None


def test_unknown_targets_are_still_reported_as_unknown(levels_model: ChoiceModel) -> None:
    for target in ("scores.o9.light", "scores.o1.size", "nonsense"):
        with pytest.raises(PatchError, match="目标"):
            apply_patch(levels_model, [to_level(target, "fair")])
    with pytest.raises(PatchError, match="锚点"):
        apply_patch(levels_model, [to_level("criteria.light.level_order", "fair")])


# ---- 前后对比 ----


def test_compare_reports_the_flip_and_keeps_the_random_streams(levels_model: ChoiceModel) -> None:
    ops = [to_level("scores.o1.light", "fair")]
    result = compare(levels_model, ops)
    assert result.before.verdict.winner == "o1" and result.after.verdict.winner == "o2"
    assert result.winner_changed and result.win_rate_delta == {"o1": -1.0, "o2": 1.0}
    assert result.changes[0].after_level == "fair"
    # 没改的输入，前后抽到的值相同
    after, _ = apply_patch(levels_model, ops)
    d0, d1 = draw(levels_model, 1000, 0), draw(after, 1000, 0)
    assert np.array_equal(d0.quantile, d1.quantile)
    assert np.array_equal(d0.raw[:, 1, :], d1.raw[:, 1, :])
    assert np.array_equal(d0.raw[:, 0, 0], d1.raw[:, 0, 0])
    assert (d0.raw[:, 0, 1] == 10.0).all() and (d1.raw[:, 0, 1] == 5.0).all()
    assert np.array_equal(d0.weight_factor, d1.weight_factor)


def test_levels_and_numbers_in_one_patch_apply_in_order(levels_model: ChoiceModel) -> None:
    patched, changes = apply_patch(
        levels_model,
        [
            to_level("scores.o1.light", "dark"),
            number("scores.o1.rent", "set", 80000),
            to_level("scores.o1.light", "fair"),
        ],
    )
    assert patched.scores["o1"]["light"].level == "fair"
    assert [(c.before_level, c.after_level) for c in changes] == [
        ("bright", "dark"),
        (None, None),
        ("dark", "fair"),
    ]


# ---- 命令行 ----


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "quanheng", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


@pytest.fixture
def levels_file(levels_dict: dict[str, Any], tmp_path: Path) -> str:
    path = tmp_path / "levels.json"
    path.write_text(json.dumps(levels_dict, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_command_line_sets_a_level(levels_file: str) -> None:
    p = run("whatif", levels_file, "--set", "scores.o1.light=fair")
    assert p.returncode == 0 and p.stderr == ""
    assert p.stdout.splitlines()[-1] == "结论翻转了。"
    p = run("whatif", levels_file, "--set", "scores.o1.light=fair", "--json")
    change = json.loads(p.stdout)["changes"][0]
    assert change == {
        "target": "scores.o1.light",
        "before": [10.0],
        "after": [5.0],
        "before_level": "bright",
        "after_level": "fair",
    }


@pytest.mark.parametrize(
    "args",
    [
        ["--set", "scores.o1.light=5"],  # 数字不行，哪怕是某一档的分数
        ["--set", "scores.o1.light=sunny"],
        ["--set", "scores.o1.light="],
    ],
)
def test_command_line_lists_the_levels_when_the_change_is_refused(
    levels_file: str, args: list[str]
) -> None:
    p = run("whatif", levels_file, *args)
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr
    assert LEVELS_LISTED in p.stderr


@pytest.mark.parametrize(
    "args",
    [
        ["--scale", "scores.o1.light=fair"],  # 乘以、加上后面必须是数字
        ["--shift", "scores.o1.light=fair"],
        ["--scale", "scores.o1.light=2"],
        ["--set", "scores.o1.rent=fair"],  # 不是带档位的格子
        ["--set", "weights.light=fair"],
        ["--set", "scores.o1.rent=nan"],
        ["--set", "scores.o1.rent=inf"],
    ],
)
def test_command_line_refuses_the_other_combinations(levels_file: str, args: list[str]) -> None:
    p = run("whatif", levels_file, *args)
    assert p.returncode == 2 and p.stdout == "" and "Traceback" not in p.stderr
    assert p.stderr.strip()


def test_command_line_reads_a_level_named_like_a_number(
    levels_dict: dict[str, Any], tmp_path: Path
) -> None:
    # 档位标识可以是 "1" "2" "3"：目标是带档位的格子、等号后面正好是它的一个档位时，按档位读
    data = copy.deepcopy(levels_dict)
    renamed = {"dark": "1", "fair": "2", "bright": "3"}
    light = data["criteria"][1]
    for level in light["levels"]:
        level["id"] = renamed[level["id"]]
    light["level_order"]["suggested"] = ["1", "2", "3"]
    for row in data["scores"].values():
        row["light"]["level"] = renamed[row["light"]["level"]]
    path = tmp_path / "numbered.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    p = run("whatif", str(path), "--set", "scores.o1.light=2", "--json")
    assert p.returncode == 0
    change = json.loads(p.stdout)["changes"][0]
    assert (change["before_level"], change["after_level"], change["after"]) == ("3", "2", [5.0])
    # 不是它的档位的数字，照旧当数字，于是被拒绝
    p = run("whatif", str(path), "--set", "scores.o1.light=5")
    assert p.returncode == 2 and "1（白天也要开灯）" in p.stderr
    # 数值格子不受影响
    p = run("whatif", str(path), "--set", "scores.o1.rent=2", "--json")
    assert json.loads(p.stdout)["changes"][0]["after"] == [2.0]
