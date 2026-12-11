"""Decision file version 2: provenance marks, levels, and the upgrade from version 1."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.errors import ModelFileError
from quanheng.io import load_model, save_model, validation_issues

EXAMPLE = Path(__file__).parent.parent / "examples" / "rent-a-or-b.json"
BY_USER = {"origin": "user"}

Edit = Callable[[dict[str, Any]], object]


def edited(data: dict[str, Any], fn: Edit) -> dict[str, Any]:
    data = copy.deepcopy(data)
    fn(data)
    return data


def issues(data: dict[str, Any]) -> list[tuple[str, str]]:
    with pytest.raises(ValidationError) as exc:
        ChoiceModel.model_validate(data)
    return validation_issues(exc.value)


# ---- 第 1 版 ----


def test_version_1_files_are_upgraded_on_load(rent_model: ChoiceModel) -> None:
    assert json.loads(EXAMPLE.read_text(encoding="utf-8"))["schema_version"] == 1
    assert rent_model.schema_version == 2
    for criterion in rent_model.criteria:
        assert criterion.anchors is not None
        assert criterion.anchors.model_dump() == {"bad": BY_USER, "good": BY_USER}
        assert criterion.levels is None and criterion.level_order is None
        assert criterion.from_problem is None
    assert rent_model.problem is None and rent_model.dependencies == []
    assert rent_model.weights.set_by_user is False
    assert all(q.level is None for row in rent_model.scores.values() for q in row.values())


def test_a_file_without_a_version_is_version_1(hand_dict: dict[str, Any]) -> None:
    assert "schema_version" not in hand_dict
    model = ChoiceModel.model_validate(hand_dict)
    assert model.schema_version == 2
    assert [c.anchors.model_dump() for c in model.criteria if c.anchors] == [
        {"bad": BY_USER, "good": BY_USER}
    ] * 2


def test_version_1_unconfirmed_inputs_are_what_they_were(rent_model: ChoiceModel) -> None:
    assert rent_model.unconfirmed_inputs() == []
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["scores"]["b"]["commute"]["source"] = {
        "type": "imported",
        "file": "rent.csv",
        "location": "C2",
    }
    data["scores"]["b"]["commute"]["confirmed"] = False
    assert ChoiceModel.model_validate(data).unconfirmed_inputs() == ["scores.b.commute"]


@pytest.mark.parametrize(
    ("fn", "place"),
    [
        (lambda d: d.update(problem=None), "problem"),
        (lambda d: d.update(dependencies=[]), "dependencies"),
        (
            lambda d: d["criteria"][0].update(anchors={"bad": BY_USER, "good": BY_USER}),
            "criteria.0",
        ),
        (lambda d: d["criteria"][1].update(from_problem="commute"), "criteria.1"),
        (lambda d: d["criteria"][0].update(levels=[]), "criteria.0"),
        (lambda d: d["criteria"][0].update(level_order=BY_USER), "criteria.0"),
        (
            lambda d: d["scores"]["a"].update(
                rent={"value": {"kind": "exact", "value": 1}, "level": "x"}
            ),
            "scores.a.rent",
        ),
        (lambda d: d["weights"].update(set_by_user=True), "weights"),
    ],
)
def test_version_1_files_cannot_carry_version_2_fields(
    hand_dict: dict[str, Any], fn: Edit, place: str
) -> None:
    # 否则去掉版本号就能让"等待确认"的标记消失。第 1 版的代码本来也不接受多余的字段。
    for version in ({}, {"schema_version": 1}):
        found = issues(edited({**hand_dict, **version}, fn))
        assert len(found) == 1 and place in found[0][1] and "第 2 版" in found[0][1]


# ---- 第 2 版 ----


def test_version_2_model_loads_and_solves(levels_model: ChoiceModel) -> None:
    rent, light = levels_model.criteria
    assert rent.anchors is not None and rent.anchors.bad.origin == "problem"
    assert light.levels is not None and [x.score for x in light.levels] == [0, 5, 10]
    assert levels_model.scores["o1"]["light"].level == "bright"
    assert levels_model.problem is not None and levels_model.problem.version == 1
    assert levels_model.weights.set_by_user is True
    assert levels_model.unconfirmed_inputs() == []
    assert solve_choice(levels_model, samples=200).verdict.winner in ("o1", "o2")


def test_round_trip_keeps_everything_and_writes_version_2(
    levels_model: ChoiceModel, rent_model: ChoiceModel, tmp_path: Path
) -> None:
    for name, model in (("levels", levels_model), ("rent", rent_model)):
        path = tmp_path / f"{name}.json"
        save_model(model, path)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["schema_version"] == 2
        assert all(("anchors" in c) != ("levels" in c and c["levels"]) for c in saved["criteria"])
        assert load_model(path) == model
        assert ChoiceModel.model_validate(model.model_dump()) == model
        assert ChoiceModel.model_validate_json(model.model_dump_json()) == model


def test_a_changed_value_no_longer_has_to_equal_the_suggestion(
    levels_dict: dict[str, Any],
) -> None:
    def change(d: dict[str, Any]) -> None:
        d["criteria"][0]["bad"] = 120000
        d["criteria"][0]["anchors"]["bad"]["state"] = "changed"
        d["criteria"][1]["levels"].reverse()
        for level, score in zip(d["criteria"][1]["levels"], (0, 2, 10), strict=True):
            level["score"] = score
        d["criteria"][1]["level_order"]["state"] = "changed"
        d["scores"]["o1"]["light"]["value"]["value"] = 0
        d["scores"]["o2"]["light"]["value"]["value"] = 2

    model = ChoiceModel.model_validate(edited(levels_dict, change))
    assert model.criteria[0].bad == 120000
    assert model.criteria[0].anchors is not None
    assert model.criteria[0].anchors.bad.model_dump()["suggested"] == 110000  # 当初的建议留着


def test_a_cell_of_a_levels_criterion_may_be_scored_directly(levels_dict: dict[str, Any]) -> None:
    # 拿不准是哪一档时，改成直接打分并给一个范围：这时它就是普通的数值格子（设计 9.4）
    data = edited(levels_dict, lambda d: d["scores"]["o1"].update(light=[4, 8]))
    model = ChoiceModel.model_validate(data)
    assert model.scores["o1"]["light"].level is None and model.scores["o1"]["light"].is_uncertain


def _rent(d: dict[str, Any]) -> dict[str, Any]:
    criterion: dict[str, Any] = d["criteria"][0]
    return criterion


def _light(d: dict[str, Any]) -> dict[str, Any]:
    criterion: dict[str, Any] = d["criteria"][1]
    return criterion


def _levels(n: int) -> list[dict[str, Any]]:
    return [{"id": f"l{i}", "label": f"第 {i} 档", "score": 10 * i / (n - 1)} for i in range(n)]


REJECTED: list[tuple[str, Edit, str]] = [
    # 来历必须写明：缺标记不等于已确认
    ("number criterion without anchors", lambda d: _rent(d).pop("anchors"), "criteria.0"),
    ("anchors set to null", lambda d: _rent(d).update(anchors=None), "criteria.0"),
    ("one anchor without a mark", lambda d: _rent(d)["anchors"].pop("good"), "criteria.0.anchors"),
    ("mark without an origin", lambda d: _rent(d)["anchors"].update(bad={}), "criteria.0.anchors"),
    (
        "suggestion without a state",
        lambda d: _rent(d)["anchors"]["bad"].pop("state"),
        "criteria.0.anchors.bad",
    ),
    (
        "suggestion without its basis",
        lambda d: _rent(d)["anchors"]["bad"].pop("basis"),
        "criteria.0.anchors.bad",
    ),
    (
        "a state that does not exist",
        lambda d: _rent(d)["anchors"]["bad"].update(state="ok"),
        "criteria.0.anchors.bad",
    ),
    ("levels criterion without level_order", lambda d: _light(d).pop("level_order"), "criteria.1"),
    (
        "level order without a state",
        lambda d: _light(d)["level_order"].pop("state"),
        "criteria.1.level_order",
    ),
    # 两种准则各用各的字段
    (
        "anchors on a levels criterion",
        lambda d: _light(d).update(anchors={"bad": BY_USER, "good": BY_USER}),
        "criteria.1",
    ),
    (
        "level_order on a number criterion",
        lambda d: _rent(d).update(level_order=BY_USER),
        "criteria.0",
    ),
    (
        "levels next to anchors",
        lambda d: _rent(d).update(levels=_levels(3), level_order=BY_USER, bad=0, good=10),
        "criteria.0",
    ),
    # 等待确认或已确认的值必须就是当初的建议
    ("confirmed anchor differs", lambda d: _rent(d).update(bad=120000), "criteria.0"),
    (
        "unconfirmed anchor differs",
        lambda d: (
            _rent(d).update(good=60000),
            _rent(d)["anchors"]["good"].update(state="unconfirmed"),
        ),
        "criteria.0",
    ),
    (
        "confirmed order differs",
        lambda d: _light(d)["level_order"]["suggested"].reverse(),
        "criteria.1",
    ),
    (
        "unconfirmed order names another level",
        lambda d: _light(d)["level_order"].update(suggested=["dark", "fair"], state="unconfirmed"),
        "criteria.1",
    ),
    # 分档准则
    ("levels criterion whose bad is not 0", lambda d: _light(d).update(bad=1), "criteria.1"),
    ("levels criterion whose good is not 10", lambda d: _light(d).update(good=5), "criteria.1"),
    (
        "one level",
        lambda d: (_light(d).update(levels=_levels(3)[:1]), _light(d).update(level_order=BY_USER)),
        "criteria.1",
    ),
    (
        "eight levels",
        lambda d: (_light(d).update(levels=_levels(8)), _light(d).update(level_order=BY_USER)),
        "criteria.1",
    ),
    ("duplicate level ids", lambda d: _light(d)["levels"][1].update(id="dark"), "criteria.1"),
    ("first score is not 0", lambda d: _light(d)["levels"][0].update(score=1), "criteria.1"),
    ("last score is not 10", lambda d: _light(d)["levels"][2].update(score=9), "criteria.1"),
    ("scores go down", lambda d: _light(d)["levels"][1].update(score=11), "criteria.1"),
    (
        "an illegal level id",
        lambda d: _light(d)["levels"][1].update(id="a b"),
        "criteria.1.levels.1.id",
    ),
    # 带档位的格子
    (
        "level on a cell of a number criterion",
        lambda d: d["scores"]["o1"].update(
            rent={"value": {"kind": "exact", "value": 0}, "level": "dark"}
        ),
        "scores.o1.rent",
    ),
    (
        "unknown level",
        lambda d: d["scores"]["o1"]["light"].update(level="sunny"),
        "scores.o1.light",
    ),
    (
        "level and score disagree",
        lambda d: d["scores"]["o2"]["light"]["value"].update(value=6),
        "scores.o2.light",
    ),
    (
        "level on a range",
        lambda d: d["scores"]["o2"]["light"].update(value={"kind": "range", "low": 4, "high": 6}),
        "scores.o2.light",
    ),
    (
        "level on a value that is not typed in by hand",
        lambda d: d["scores"]["o2"]["light"].update(
            source={"type": "imported", "file": "market.csv", "location": "B2"}, confirmed=True
        ),
        "scores.o2.light",
    ),
    # 其余
    (
        "constraint on a levels criterion",
        lambda d: d.update(constraints=[{"criterion": "light", "op": ">=", "threshold": 5}]),
        "constraints.0",
    ),
    ("from_problem without a problem", lambda d: d.pop("problem"), "criteria.0"),
    (
        "dependency on a missing criterion",
        lambda d: d["dependencies"][0].update(criteria=["rent", "size"]),
        "dependencies.0",
    ),
    (
        "dependency of a criterion on itself",
        lambda d: d["dependencies"][0].update(criteria=["rent", "rent"]),
        "dependencies.0",
    ),
    (
        "dependency among three",
        lambda d: d["dependencies"][0].update(criteria=["rent", "light", "rent"]),
        "dependencies.0.criteria",
    ),
    ("a field nobody defined", lambda d: _rent(d).update(weight=3), "criteria.0.weight"),
]


@pytest.mark.parametrize(
    ("fn", "place"), [case[1:] for case in REJECTED], ids=[c[0] for c in REJECTED]
)
def test_invalid_version_2_files_are_rejected_and_name_the_place(
    levels_dict: dict[str, Any], fn: Edit, place: str
) -> None:
    found = issues(edited(levels_dict, fn))
    assert any(
        loc == place or loc.startswith(place + ".") or place in message for loc, message in found
    ), found


def test_level_and_score_mismatch_says_which_score_is_expected(
    levels_dict: dict[str, Any],
) -> None:
    # 重点检查的情况第 6 条：调了中间档位的分数，已经选了这一档的格子没跟着变
    data = edited(levels_dict, lambda d: _light(d)["levels"][1].update(score=3))
    assert issues(data) == [
        ("", "scores.o2.light 选的是档位 fair，取值必须是这一档的分数 3，现在是 5")
    ]


def test_load_errors_name_the_place(levels_dict: dict[str, Any], tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(edited(levels_dict, lambda d: _rent(d).pop("anchors"))), "utf-8")
    with pytest.raises(ModelFileError) as exc:
        load_model(path)
    lines = str(exc.value).split("\n")
    assert lines[1].startswith("criteria.0：") and "anchors" in lines[1]


# ---- 版本太新 ----

# 重点检查的情况第 8 条。1b 的代码（提交 milestone-1b-service-ui）读到第 2 版的文件时拒绝，
# 不会丢掉标记后照算。2026-12-01 实际运行 `quanheng solve` 得到的文字是：
#
#     错误：文件 v2.json 内容有误：
#     schema_version：Input should be 1
#     criteria.0.anchors：Extra inputs are not permitted
#     weights.set_by_user：Extra inputs are not permitted
#
# 拒绝是对的，但文字是英文，也没说该怎么办。旧版本改不了；这一版起，读到更新的版本时
# 用一句明确的话（zh.SCHEMA_TOO_NEW）。


def test_a_newer_version_is_refused_with_a_clear_sentence(
    levels_dict: dict[str, Any], tmp_path: Path
) -> None:
    data = {**levels_dict, "schema_version": 3, "something_new": True}
    assert issues(data) == [
        ("", "这份决策文件是第 3 版，这个版本的权衡只认识到第 2 版。请更新权衡之后再打开。")
    ]
    path = tmp_path / "newer.json"
    path.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ModelFileError, match="请更新权衡"):
        load_model(path)


@pytest.mark.parametrize("version", [0, -1, "2", 2.5, True, None])
def test_other_versions_are_invalid(levels_dict: dict[str, Any], version: object) -> None:
    assert any(
        loc == "schema_version" for loc, _ in issues({**levels_dict, "schema_version": version})
    )


def test_results_of_version_1_files_do_not_gain_fields(rent_model: ChoiceModel) -> None:
    # 基准文件逐字不变：不带档位的翻盘点，导出时没有 level 这个键
    result = solve_choice(rent_model, samples=200)
    assert result.tipping_points
    assert all("level" not in t.model_dump() for t in result.tipping_points)
    for point in json.loads(result.model_dump_json())["tipping_points"]:
        assert set(point) == {"target", "current", "flips_at", "new_leader", "within_stated_range"}
