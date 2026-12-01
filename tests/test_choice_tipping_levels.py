"""Tipping points of cells that hold a level: tried level by level, not searched on a line."""

import copy
from typing import Any

from quanheng.choice.evaluate import draw
from quanheng.choice.explain import _tipping_line, explain_choice
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult, TippingPoint
from quanheng.choice.solve import solve_choice
from quanheng.choice.tipping import leader_with_pinned

BY_USER = {"origin": "user"}


def by_target(result: ChoiceResult) -> dict[str, TippingPoint]:
    return {t.target: t for t in result.tipping_points}


def levels(*scores: float) -> list[dict[str, Any]]:
    return [{"id": f"l{i}", "label": f"第 {i} 档", "score": s} for i, s in enumerate(scores)]


def cell(criterion: dict[str, Any], index: int) -> dict[str, Any]:
    level = criterion["levels"][index]
    return {"value": {"kind": "exact", "value": level["score"]}, "level": level["id"]}


def two_criteria(
    level_scores: tuple[float, ...], rows: dict[str, tuple[Any, int]], weights: tuple[float, float]
) -> ChoiceModel:
    """Options scored on a number `q` (0 to 10) and on a criterion `lv` with levels."""
    lv = {
        "id": "lv",
        "name": "档",
        "bad": 0,
        "good": 10,
        "levels": levels(*level_scores),
        "level_order": BY_USER,
    }
    q = {
        "id": "q",
        "name": "数",
        "bad": 0,
        "good": 10,
        "anchors": {"bad": BY_USER, "good": BY_USER},
    }
    return ChoiceModel.model_validate(
        {
            "schema_version": 2,
            "title": "t",
            "options": [{"id": o, "name": o.upper()} for o in rows],
            "criteria": [q, lv],
            "scores": {
                o: {"q": value, "lv": cell(lv, index)} for o, (value, index) in rows.items()
            },
            "weights": {"values": {"q": weights[0], "lv": weights[1]}, "certainty": "fixed"},
        }
    )


def with_level(model: ChoiceModel, target: str, level_id: str) -> ChoiceModel:
    """The model with one cell moved to another level of its criterion."""
    _, option, criterion_id = target.split(".")
    data = model.model_dump()
    criterion = next(c for c in data["criteria"] if c["id"] == criterion_id)
    score = next(x["score"] for x in criterion["levels"] if x["id"] == level_id)
    data["scores"][option][criterion_id].update(
        value={"kind": "exact", "value": score}, level=level_id
    )
    return ChoiceModel.model_validate(data)


def test_example_decision(levels_model: ChoiceModel) -> None:
    result = solve_choice(levels_model)
    assert result.verdict.winner == "o1"
    tp = by_target(result)
    # 甲选的是"全天明亮"；降到"阴天要开灯"就翻转，这是离得最近的一档
    mine = tp["scores.o1.light"]
    assert (mine.current, mine.flips_at, mine.level, mine.new_leader) == (10.0, 5.0, "fair", "o2")
    # 乙选的是"阴天要开灯"；升到"全天明亮"才翻转，降一档不会
    other = tp["scores.o2.light"]
    assert (other.current, other.flips_at, other.level, other.new_leader) == (
        5.0,
        10.0,
        "bright",
        "o2",
    )
    assert mine.within_stated_range is False and other.within_stated_range is False
    # 数值格子和权重照旧，不带档位
    assert tp["scores.o1.rent"].level is None and tp["scores.o1.rent"].flips_at is not None
    assert tp["weights.rent"].level is None
    assert "level" not in tp["scores.o1.rent"].model_dump()
    assert mine.model_dump()["level"] == "fair"


def test_moving_the_cell_to_the_reported_level_flips_the_verdict(levels_model: ChoiceModel) -> None:
    result = solve_choice(levels_model)
    checked = 0
    for point in result.tipping_points:
        if point.level is None:
            continue
        moved = with_level(levels_model, point.target, point.level)
        after = solve_choice(moved, analyses=False)
        assert after.verdict.winner == point.new_leader != result.verdict.winner
        checked += 1
    assert checked == 2


def test_levels_between_the_current_and_the_reported_one_do_not_flip() -> None:
    # A 现在是最好的一档（10 分）。降到 7.5、5 都还领先，降到 2.5 才翻转。
    model = two_criteria((0, 2.5, 5, 7.5, 10), {"a": (6, 4), "b": (5.6, 2)}, (1, 1))
    result = solve_choice(model)
    assert result.verdict.winner == "a"
    point = by_target(result)["scores.a.lv"]
    assert (point.level, point.flips_at, point.new_leader) == ("l1", 2.5, "b")
    for between in ("l3", "l2"):
        moved = solve_choice(with_level(model, "scores.a.lv", between), analyses=False)
        assert moved.verdict.winner == "a"
    for at_or_past in ("l1", "l0"):
        moved = solve_choice(with_level(model, "scores.a.lv", at_or_past), analyses=False)
        assert moved.verdict.winner == "b"
    # 排序用的距离和数值格子一样：分数差占 0 到 10 的比例
    draws = draw(model, 10_000, 0)
    assert leader_with_pinned(model, draws, "scores.a.lv", 5.0) == "a"
    assert leader_with_pinned(model, draws, "scores.a.lv", 2.5) == "b"


def test_equally_near_levels_report_the_worse_one() -> None:
    # 三个候选。X 现在是中间一档：升一档 X 自己领先，降一档原来输给 X 的那些情况多数归了 Y，
    # Y 反超 W。两边一样近，报更差的那一档。
    model = two_criteria((0, 5, 10), {"w": ([-5, 14], 1), "x": ([3, 6.2], 1), "y": (5, 1)}, (1, 1))
    result = solve_choice(model)
    assert result.verdict.winner == "w"
    draws = draw(model, 10_000, 0)
    assert leader_with_pinned(model, draws, "scores.x.lv", 10.0) == "x"
    assert leader_with_pinned(model, draws, "scores.x.lv", 0.0) == "y"
    point = by_target(result)["scores.x.lv"]
    assert (point.level, point.flips_at, point.new_leader) == ("l0", 0.0, "y")


def test_a_cell_no_level_can_flip_is_listed_without_a_value() -> None:
    # 权重几乎全在"数"上，"档"选哪一档都翻不了
    model = two_criteria((0, 5, 10), {"a": (9, 0), "b": (2, 2)}, (99, 1))
    result = solve_choice(model)
    assert result.verdict.winner == "a"
    for target in ("scores.a.lv", "scores.b.lv"):
        point = by_target(result)[target]
        assert point.flips_at is None and point.level is None and point.new_leader is None
        assert point.within_stated_range is False
    assert result.tipping_points[-1].flips_at is None  # 排在最后的是翻不了的


def test_levels_with_equal_scores() -> None:
    # 两档分数相同时，换到同分的那一档什么也不变，不算翻转
    model = two_criteria((0, 5, 5, 10), {"a": (6, 3), "b": (5.6, 1)}, (1, 1))
    point = by_target(solve_choice(model))["scores.a.lv"]
    assert (point.level, point.flips_at) == ("l0", 0.0)
    model = two_criteria((0, 5, 5, 10), {"a": (6, 2), "b": (7.6, 3)}, (1, 1))
    result = solve_choice(model)
    assert result.verdict.winner == "b"
    assert by_target(result)["scores.a.lv"].flips_at is None  # 升到最好一档也还是落后


def test_ordering_puts_level_cells_by_the_share_of_the_scale(levels_model: ChoiceModel) -> None:
    points = solve_choice(levels_model).tipping_points
    assert [p.flips_at is None for p in points] == sorted(p.flips_at is None for p in points)
    order = [p.target for p in points]
    # 两个分档格子都要挪 5 分，也就是量程的一半
    for target in ("scores.o1.light", "scores.o2.light"):
        point = by_target(solve_choice(levels_model))[target]
        assert point.flips_at is not None and abs(point.flips_at - point.current) / 10 == 0.5
    assert order.index("scores.o1.light") < order.index("scores.o2.light")  # 同样远：按声明顺序


def test_cells_without_a_level_are_computed_as_before(levels_dict: dict[str, Any]) -> None:
    # 同一份数据写两遍：一遍是分档准则上直接打分的格子，一遍是普通的 0 到 10 分准则
    direct = copy.deepcopy(levels_dict)
    direct["scores"]["o1"]["light"] = [8, 10]
    direct["scores"]["o2"]["light"] = 5
    plain = copy.deepcopy(direct)
    light = plain["criteria"][1]
    del light["levels"], light["level_order"]
    light["anchors"] = {"bad": BY_USER, "good": BY_USER}
    a = solve_choice(ChoiceModel.model_validate(direct))
    b = solve_choice(ChoiceModel.model_validate(plain))
    assert a.tipping_points == b.tipping_points
    assert all(p.level is None for p in a.tipping_points)
    # 整份结果只差一处：有分档准则的那份多一条假设（档位分数是偏好）
    extra = "level_scores_are_preferences"
    assert extra in a.assumptions and extra not in b.assumptions
    assert [code for code in a.assumptions if code != extra] == b.assumptions
    assert a.model_copy(update={"assumptions": b.assumptions}) == b


def test_two_levels_criteria_one_step_apart_on_each() -> None:
    # 两条分档准则都按等距给分、一个候选在两条上都高一档：最平常的情况，曾经让求解崩溃
    def criterion(cid: str) -> dict[str, Any]:
        return {
            "id": cid,
            "name": cid,
            "bad": 0,
            "good": 10,
            "levels": levels(0, 5, 10),
            "level_order": BY_USER,
        }

    x, y = criterion("x"), criterion("y")
    model = ChoiceModel.model_validate(
        {
            "schema_version": 2,
            "title": "t",
            "options": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
            "criteria": [x, y],
            "scores": {
                "a": {"x": cell(x, 2), "y": cell(y, 2)},
                "b": {"x": cell(x, 1), "y": cell(y, 1)},
            },
            "weights": {"values": {"x": 50, "y": 50}},
        }
    )
    for seed in range(5):
        result = solve_choice(model, samples=1000, seed=seed)
        assert result.verdict.winner == "a" and result.margin is not None
        assert sum(result.margin.counts) == 1000
    assert explain_choice(model, solve_choice(model)).startswith("t\n明确 A")


# 三个候选、胜出率接近。O0 的 C1 现在是最好的一档（第 3 档）：
# 降到第 1 档结论会翻转，再降到第 0 档却不会
# （独立审阅时用随机模型找到的，抽样 200 次、种子 250）。
NOT_MONOTONE: dict[str, Any] = {
    "schema_version": 2,
    "title": "t",
    "options": [{"id": f"o{i}", "name": f"O{i}"} for i in range(3)],
    "criteria": [
        {
            "id": "c0",
            "name": "C0",
            "bad": 100,
            "good": 0,
            "anchors": {"bad": BY_USER, "good": BY_USER},
        },
        {
            "id": "c1",
            "name": "C1",
            "bad": 0,
            "good": 10,
            "levels": levels(0, 2.5, 7.5, 10),
            "level_order": BY_USER,
        },
        {
            "id": "c2",
            "name": "C2",
            "bad": 100,
            "good": 0,
            "anchors": {"bad": BY_USER, "good": BY_USER},
        },
        {
            "id": "c3",
            "name": "C3",
            "bad": 0,
            "good": 10,
            "levels": levels(0, 2.4747338182046166, 2.5, 10),
            "level_order": BY_USER,
        },
    ],
    "scores": {
        "o0": {
            "c0": 57.110242164955565,
            "c1": {"value": {"kind": "exact", "value": 10}, "level": "l3"},
            "c2": [20, 80],
            "c3": [1, 4, 9],
        },
        "o1": {
            "c0": [20, 80],
            "c1": {"value": {"kind": "exact", "value": 10}, "level": "l3"},
            "c2": 63.66720069835107,
            "c3": {"value": {"kind": "exact", "value": 10}, "level": "l3"},
        },
        "o2": {
            "c0": [20, 80],
            "c1": {"value": {"kind": "exact", "value": 10}, "level": "l3"},
            "c2": [20, 80],
            "c3": [2, 8],
        },
    },
    "weights": {"values": {"c0": 5, "c1": 1, "c2": 5, "c3": 1}, "certainty": "low"},
}


def test_and_beyond_says_whether_every_further_level_flips_too(
    levels_model: ChoiceModel,
) -> None:
    tp = by_target(solve_choice(levels_model))
    assert tp["scores.o1.light"].and_beyond is True  # 降到"阴天要开灯"翻转，再差一档也翻转
    assert tp["scores.o2.light"].and_beyond is False  # "全天明亮"已经是最好的一档
    assert tp["scores.o1.rent"].and_beyond is None and tp["weights.rent"].and_beyond is None
    assert "and_beyond" not in tp["scores.o1.rent"].model_dump()

    model = ChoiceModel.model_validate(NOT_MONOTONE)
    result = solve_choice(model, samples=200, seed=250)
    assert result.verdict.winner == "o1"
    point = by_target(result)["scores.o0.c1"]
    assert (point.level, point.new_leader, point.and_beyond) == ("l1", "o2", False)
    winners = {
        level: solve_choice(
            with_level(model, "scores.o0.c1", level), samples=200, seed=250, analyses=False
        ).verdict.winner
        for level in ("l0", "l1", "l2")
    }
    assert winners == {"l0": "o1", "l1": "o2", "l2": "o1"}
    # 所以这句话不说"或更差"
    assert (
        _tipping_line(model, point)
        == "如果 O0 的“C1”是“第 1 档”，结论就会翻转（你选的是“第 3 档”）"
    )
