"""The confirmation gate: nothing a problem file suggested is computed with before the user
has confirmed it. The check sits at the engine's entry, so no caller gets around it."""

import copy
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quanheng import zh
from quanheng.choice.evaluate import draw
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.errors import PatchError, UnconfirmedInputError
from quanheng.whatif import PatchOp, apply_patch, compare

ROOT = Path(__file__).parent.parent

Edit = Callable[[dict[str, Any]], object]


def model_with(data: dict[str, Any], *edits: Edit) -> ChoiceModel:
    data = copy.deepcopy(data)
    for edit in edits:
        edit(data)
    return ChoiceModel.model_validate(data)


def bad_unconfirmed(d: dict[str, Any]) -> None:
    d["criteria"][0]["anchors"]["bad"]["state"] = "unconfirmed"


def good_unconfirmed(d: dict[str, Any]) -> None:
    d["criteria"][0]["anchors"]["good"]["state"] = "unconfirmed"


def order_unconfirmed(d: dict[str, Any]) -> None:
    d["criteria"][1]["level_order"]["state"] = "unconfirmed"


def cell_unconfirmed(d: dict[str, Any]) -> None:
    d["scores"]["o2"]["rent"] = {
        "value": {"kind": "exact", "value": 80000},
        "source": {"type": "imported", "file": "market.csv", "location": "B2"},
        "confirmed": False,
    }


def test_confirmed_model_has_nothing_to_confirm(levels_model: ChoiceModel) -> None:
    assert levels_model.unconfirmed_inputs() == []
    assert solve_choice(levels_model, samples=200).verdict.winner is not None


def test_one_unconfirmed_reference_value_stops_every_entry(levels_dict: dict[str, Any]) -> None:
    model = model_with(levels_dict, bad_unconfirmed)
    targets = ["criteria.rent.bad"]
    assert model.unconfirmed_inputs() == targets
    op = PatchOp(target="scores.o1.rent", op="set", value=80000)
    calls: list[Callable[[], object]] = [
        lambda: draw(model, 200, 0),
        lambda: solve_choice(model, samples=200),
        lambda: solve_choice(model, samples=200, analyses=False),
        lambda: compare(model, [op], samples=200),
    ]
    for call in calls:
        with pytest.raises(UnconfirmedInputError) as exc:
            call()
        assert exc.value.targets == targets


def test_compare_refuses_before_and_after(levels_dict: dict[str, Any]) -> None:
    # 前后两次求解都要过关卡：改动之后的模型一样带着未确认的参照值
    model = model_with(levels_dict, good_unconfirmed)
    patched, _ = apply_patch(model, [PatchOp(target="weights.rent", op="set", value=0.8)])
    for m in (model, patched):
        with pytest.raises(UnconfirmedInputError) as exc:
            solve_choice(m, samples=200)
        assert exc.value.targets == ["criteria.rent.good"]


def test_confirming_one_of_two_leaves_the_other(levels_dict: dict[str, Any]) -> None:
    # 重点检查的情况第 10 条
    both = model_with(levels_dict, bad_unconfirmed, good_unconfirmed)
    assert both.unconfirmed_inputs() == ["criteria.rent.bad", "criteria.rent.good"]
    one = model_with(levels_dict, good_unconfirmed)
    assert one.unconfirmed_inputs() == ["criteria.rent.good"]


def test_changing_one_of_two_leaves_the_other(levels_dict: dict[str, Any]) -> None:
    def change_bad(d: dict[str, Any]) -> None:
        d["criteria"][0]["bad"] = 120000
        d["criteria"][0]["anchors"]["bad"]["state"] = "changed"

    model = model_with(levels_dict, change_bad, good_unconfirmed)
    assert model.unconfirmed_inputs() == ["criteria.rent.good"]
    with pytest.raises(UnconfirmedInputError):
        solve_choice(model, samples=200)


def test_changed_values_are_the_users_own(levels_dict: dict[str, Any]) -> None:
    def change(d: dict[str, Any]) -> None:
        for side, value in (("bad", 120000), ("good", 60000)):
            d["criteria"][0][side] = value
            d["criteria"][0]["anchors"][side]["state"] = "changed"
        d["criteria"][1]["level_order"]["state"] = "changed"

    model = model_with(levels_dict, change)
    assert model.unconfirmed_inputs() == []
    assert solve_choice(model, samples=200).verdict.winner is not None


def test_unconfirmed_level_order_stops_the_engine(levels_dict: dict[str, Any]) -> None:
    model = model_with(levels_dict, order_unconfirmed)
    with pytest.raises(UnconfirmedInputError) as exc:
        solve_choice(model, samples=200)
    assert exc.value.targets == ["criteria.light.level_order"]


def test_targets_are_listed_criteria_first_then_cells(levels_dict: dict[str, Any]) -> None:
    model = model_with(
        levels_dict, cell_unconfirmed, order_unconfirmed, good_unconfirmed, bad_unconfirmed
    )
    assert model.unconfirmed_inputs() == [
        "criteria.rent.bad",
        "criteria.rent.good",
        "criteria.light.level_order",
        "scores.o2.rent",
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


def write(tmp_path: Path, model: ChoiceModel) -> str:
    path = tmp_path / "decision.json"
    path.write_text(json.dumps(model.model_dump(mode="json"), ensure_ascii=False), "utf-8")
    return str(path)


def test_command_line_exits_3_and_lists_the_targets(
    levels_dict: dict[str, Any], tmp_path: Path
) -> None:
    file = write(tmp_path, model_with(levels_dict, good_unconfirmed, order_unconfirmed))
    for args in (["solve", file], ["whatif", file, "--set", "scores.o1.rent=80000"]):
        p = run(*args)
        assert p.returncode == 3 and p.stdout == ""
        assert p.stderr.splitlines() == [
            zh.UNCONFIRMED_SUGGESTIONS_HEADER,
            "criteria.rent.good",
            "criteria.light.level_order",
        ]


def test_command_line_text_for_unconfirmed_cells_is_what_it_was(
    levels_dict: dict[str, Any], tmp_path: Path
) -> None:
    p = run("solve", write(tmp_path, model_with(levels_dict, cell_unconfirmed)))
    assert p.returncode == 3
    assert p.stderr.splitlines() == [
        "以下数值尚未确认，引擎拒绝计算（请先确认，把 confirmed 改为 true）：",
        "scores.o2.rent",
    ]


# ---- 不靠"模型已经校验过" ----


def test_a_mark_removed_in_code_counts_as_waiting(levels_model: ChoiceModel) -> None:
    # model_copy 和直接赋值都不经过校验。标记没了，不能当作已确认。
    rent, light = levels_model.criteria
    stripped = levels_model.model_copy(
        update={
            "criteria": [
                rent.model_copy(update={"anchors": None}),
                light.model_copy(update={"level_order": None}),
            ]
        }
    )
    waiting = ["criteria.rent.bad", "criteria.rent.good", "criteria.light.level_order"]
    assert stripped.unconfirmed_inputs() == waiting
    with pytest.raises(UnconfirmedInputError) as exc:
        solve_choice(stripped, samples=200)
    assert exc.value.targets == waiting

    assigned = levels_model.model_copy(deep=True)
    assigned.criteria[0].anchors = None
    assert assigned.unconfirmed_inputs() == ["criteria.rent.bad", "criteria.rent.good"]
    with pytest.raises(UnconfirmedInputError):
        solve_choice(assigned, samples=200)
    # 假设追问先重新校验改动后的模型，在那一步就被拒绝了
    with pytest.raises(PatchError, match="anchors"):
        compare(assigned, [PatchOp(target="weights.rent", op="set", value=0.8)], samples=200)


def test_a_state_nobody_defined_counts_as_waiting(levels_model: ChoiceModel) -> None:
    rent, light = levels_model.criteria
    assert rent.anchors is not None and light.level_order is not None
    odd_anchor = rent.anchors.good.model_copy(update={"state": "approved"})
    odd_order = light.level_order.model_copy(update={"state": None})
    odd = levels_model.model_copy(
        update={
            "criteria": [
                rent.model_copy(
                    update={"anchors": rent.anchors.model_copy(update={"good": odd_anchor})}
                ),
                light.model_copy(update={"level_order": odd_order}),
            ]
        }
    )
    assert odd.unconfirmed_inputs() == ["criteria.rent.good", "criteria.light.level_order"]
    with pytest.raises(UnconfirmedInputError):
        draw(odd, 200, 0)
