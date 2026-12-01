"""The sentences about levels and about what a problem file suggested, word for word."""

# ruff: noqa: E501  (the expected text is kept as it is printed)

import copy
import json
from collections.abc import Callable
from typing import Any

from quanheng import zh
from quanheng.choice.explain import (
    _tipping_line,
    explain_choice,
    explain_sections,
    explain_whatif,
    explain_whatif_sections,
)
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import ASSUMPTIONS, solve_choice
from quanheng.whatif import PatchOp, compare

BY_USER = {"origin": "user"}

EXPECTED = """\
在东京租一居室，这几套房子选哪套？
明确 甲　甲 在 100% 的情况下胜出（±0.0%）
在你给出的范围和偏好之内成立，不代表事后一定更好。

为什么是 甲（按中心值计算，甲 相对 乙 的各项贡献）
  采光 +0.25
  房租 -0.16

什么会让结论翻转
  · "房租"的权重高于 0.62（现在是 0.50）
  · "采光"的权重低于 0.38（现在是 0.50）
  · 甲 的"房租"高于 97,500 日元/月（你填的是 90,000）
  · 如果 甲 的"采光"是"阴天要开灯"或更差，结论就会翻转（你选的是"全天明亮"）
  · 如果 乙 的"采光"是"全天明亮"，结论就会翻转（你选的是"阴天要开灯"）
  · 其余 1 个输入在参照范围内怎么变都不会翻转结论

最值得补的信息
  没有哪一个输入单独弄准后会明显改变把握。

这次计算的假设
  · 各个不确定的输入相互独立
  · 数值按"差"和"好"两个参照值线性换算成分数
  · 只给了范围的输入，范围内每个值同样可能
  · 给了最可能值的输入，越靠近最可能值越可能
  · 权重按你选的把握程度上下浮动
  · 分档准则各档的分数是你设定的偏好，没改过的按等距计算
  · "房租"和"采光"有关联，计算时仍按相互独立处理。问题文件作者的说明：采光好的房子往往更贵，两项并不完全独立。

参照值的来历
  · "房租"的"差"是 110,000 日元/月：问题文件的建议，你已确认
    理由：接近常见范围的上端。
    引文（未经核实）："一居室的月租金多在 7 万至 12 万日元之间。"——（虚构）东京 23 区一居室租金统计（https://example.org/rent-2026，2026-11-29 查阅）
  · "房租"的"好"是 70,000 日元/月：问题文件的建议，你已确认
    理由：常见范围的下端。
  · "采光"的档位从差到好是 白天也要开灯 → 阴天要开灯 → 全天明亮：问题文件的建议，你已确认
"""


def model_with(data: dict[str, Any], edit: Callable[[dict[str, Any]], object]) -> ChoiceModel:
    data = copy.deepcopy(data)
    edit(data)
    return ChoiceModel.model_validate(data)


def test_whole_explanation_of_a_decision_built_from_a_problem_file(
    levels_model: ChoiceModel,
) -> None:
    text = explain_choice(levels_model, solve_choice(levels_model))
    body, _, meta = text.rpartition("\n\n")
    assert body + "\n" == EXPECTED
    assert meta.startswith("抽样 10,000 次，种子 0，引擎 ")
    assert meta.endswith("，问题文件 rent-one-room-tokyo 第 1 版")


def test_sections_carry_every_sentence_of_the_text(levels_model: ChoiceModel) -> None:
    result = solve_choice(levels_model)
    e = explain_sections(levels_model, result)
    text = explain_choice(levels_model, result)
    assert e.tipping is not None and e.origins is not None
    sentences = [e.meta, e.origins.title, *e.assumptions.notes]
    sentences += [line.text for line in e.tipping.items]
    for item in e.origins.items:
        sentences += [item.text, *item.quotes]
        if item.reason is not None:
            sentences.append(item.reason)
    for sentence in sentences:
        assert sentence in text
    assert [item.target for item in e.origins.items] == [
        "criteria.rent.bad",
        "criteria.rent.good",
        "criteria.light.level_order",
    ]
    assert [line.target for line in e.tipping.items][3:] == ["scores.o1.light", "scores.o2.light"]
    assert all("未经核实" in quote for item in e.origins.items for quote in item.quotes)


# ---- 翻盘点的句子 ----


def five_levels(a: int, b: int) -> ChoiceModel:
    lv = {
        "id": "lv",
        "name": "装修",
        "bad": 0,
        "good": 10,
        "levels": [
            {"id": f"l{i}", "label": label, "score": 2.5 * i}
            for i, label in enumerate(["毛坯", "简装", "普通", "精装", "豪装"])
        ],
        "level_order": BY_USER,
    }
    q = {
        "id": "q",
        "name": "数",
        "bad": 0,
        "good": 10,
        "anchors": {"bad": BY_USER, "good": BY_USER},
    }

    def cell(i: int) -> dict[str, Any]:
        return {"value": {"kind": "exact", "value": 2.5 * i}, "level": f"l{i}"}

    return ChoiceModel.model_validate(
        {
            "schema_version": 2,
            "title": "t",
            "options": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
            "criteria": [q, lv],
            "scores": {"a": {"q": 6, "lv": cell(a)}, "b": {"q": 6.4, "lv": cell(b)}},
            "weights": {"values": {"q": 1, "lv": 1}, "certainty": "fixed"},
        }
    )


def tipping_sentences(model: ChoiceModel) -> dict[str, str]:
    """The sentence of every input that can flip the verdict, shown in the section or not."""
    result = solve_choice(model)
    return {
        t.target: _tipping_line(model, t) for t in result.tipping_points if t.flips_at is not None
    }


def test_tipping_sentence_towards_worse_and_towards_better() -> None:
    # A 是"豪装"，B 是"普通"。A 降到"普通"就翻转；B 升到"精装"还不够，要到"豪装"。
    lines = tipping_sentences(five_levels(4, 2))
    assert lines["scores.a.lv"] == '如果 A 的"装修"是"普通"或更差，结论就会翻转（你选的是"豪装"）'
    # 翻转的那一档已经是最好的一档时，没有"更好"可说
    assert lines["scores.b.lv"] == '如果 B 的"装修"是"豪装"，结论就会翻转（你选的是"普通"）'
    # A 是"精装"，B 是"毛坯"：B 升到"精装"就翻转，而且上面还有一档
    lines = tipping_sentences(five_levels(3, 0))
    assert lines["scores.b.lv"] == '如果 B 的"装修"是"精装"或更好，结论就会翻转（你选的是"毛坯"）'
    # 最差的一档也一样，没有"更差"可说
    assert lines["scores.a.lv"] == '如果 A 的"装修"是"毛坯"，结论就会翻转（你选的是"精装"）'


def test_level_sentences_are_what_the_section_shows(levels_model: ChoiceModel) -> None:
    e = explain_sections(levels_model, solve_choice(levels_model))
    assert e.tipping is not None
    shown = {line.target: line.text for line in e.tipping.items}
    assert shown["scores.o1.light"] == (
        '如果 甲 的"采光"是"阴天要开灯"或更差，结论就会翻转（你选的是"全天明亮"）'
    )
    assert shown["scores.o2.light"] == (
        '如果 乙 的"采光"是"全天明亮"，结论就会翻转（你选的是"阴天要开灯"）'
    )


def test_number_cells_of_the_same_model_keep_their_sentence(levels_model: ChoiceModel) -> None:
    lines = tipping_sentences(levels_model)
    assert lines["scores.o1.rent"] == '甲 的"房租"高于 97,500 日元/月（你填的是 90,000）'
    assert lines["weights.light"] == '"采光"的权重低于 0.38（现在是 0.50）'


# ---- 假设追问的改动行 ----


def test_whatif_change_line_names_the_levels(levels_model: ChoiceModel) -> None:
    ops = [
        PatchOp(target="scores.o1.light", op="set", level="fair"),
        PatchOp(target="scores.o2.rent", op="shift", value=1000),
    ]
    result = compare(levels_model, ops)
    e = explain_whatif_sections(levels_model, result)
    assert e.changes == [
        '甲 的"采光"：全天明亮 → 阴天要开灯',
        '乙 的"房租"：75,000–80,000 → 76,000–81,000',
    ]
    assert explain_whatif(levels_model, result).split("\n") == [
        '甲 的"采光"：全天明亮 → 阴天要开灯',
        '乙 的"房租"：75,000–80,000 → 76,000–81,000',
        "之前：明确 甲　甲 在 100% 的情况下胜出（±0.0%）",
        "之后：明确 乙　乙 在 100% 的情况下胜出（±0.0%）",
        "结论翻转了。",
    ]


# ---- 这次计算的假设 ----


def test_assumptions_name_level_scores_and_each_dependency(levels_dict: dict[str, Any]) -> None:
    def more(d: dict[str, Any]) -> None:
        d["criteria"][0]["name"] = "月租"  # 使用者改了名称：句子用现在的名称
        d["dependencies"].append({"criteria": ["light", "rent"], "note": " 第一行\n  第二行 \n"})

    model = model_with(levels_dict, more)
    result = solve_choice(model, samples=200)
    notes = explain_sections(model, result).assumptions.notes
    assert notes[:5] == list(zh.ASSUMPTION_LINES)
    assert notes[5:] == [
        "分档准则各档的分数是你设定的偏好，没改过的按等距计算",
        '"月租"和"采光"有关联，计算时仍按相互独立处理。'
        "问题文件作者的说明：采光好的房子往往更贵，两项并不完全独立。",
        '"采光"和"月租"有关联，计算时仍按相互独立处理。问题文件作者的说明：第一行 第二行',
    ]
    assert result.assumptions == [
        *ASSUMPTIONS,
        "level_scores_are_preferences",
        "dependencies_treated_as_independent",
    ]


# ---- 参照值的来历 ----


def test_origins_of_changed_values_keep_the_suggestion_and_its_basis(
    levels_dict: dict[str, Any],
) -> None:
    def change(d: dict[str, Any]) -> None:
        rent, light = d["criteria"]
        rent["bad"] = 120000
        rent["anchors"]["bad"]["state"] = "changed"
        rent["anchors"]["good"] = BY_USER  # 使用者自己的：不列出
        light["levels"] = [
            {"id": "dark", "label": "白天也要开灯", "score": 0},
            {"id": "bright", "label": "全天明亮", "score": 4},
            {"id": "fair", "label": "阴天要开灯", "score": 10},
        ]
        light["level_order"]["state"] = "changed"
        d["scores"]["o1"]["light"]["value"]["value"] = 4
        d["scores"]["o2"]["light"]["value"]["value"] = 10
        quote = rent["anchors"]["bad"]["basis"]["quotes"][0]
        quote["source"].update(publisher="某统计局", url=None)

    model = model_with(levels_dict, change)
    e = explain_sections(model, solve_choice(model, samples=200))
    assert e.origins is not None and e.origins.title == "参照值的来历"
    assert [item.model_dump() for item in e.origins.items] == [
        {
            "target": "criteria.rent.bad",
            "text": '"房租"的"差"是 120,000 日元/月：你改过，问题文件建议的是 110,000 日元/月',
            "reason": "接近常见范围的上端。",
            "quotes": [
                '引文（未经核实）："一居室的月租金多在 7 万至 12 万日元之间。"'
                "——（虚构）东京 23 区一居室租金统计（某统计局，2026-11-29 查阅）"
            ],
        },
        {
            "target": "criteria.light.level_order",
            "text": '"采光"的档位从差到好是 白天也要开灯 → 全天明亮 → 阴天要开灯：'
            "你调整过，问题文件建议的是 白天也要开灯 → 阴天要开灯 → 全天明亮",
            "reason": None,
            "quotes": [],
        },
    ]


def test_a_suggested_level_that_was_removed_is_named_by_its_id(levels_dict: dict[str, Any]) -> None:
    def remove(d: dict[str, Any]) -> None:
        light = d["criteria"][1]
        light["levels"] = [light["levels"][0], {**light["levels"][2]}]
        light["level_order"]["state"] = "changed"
        d["scores"]["o2"]["light"] = {"value": {"kind": "exact", "value": 0}, "level": "dark"}

    model = model_with(levels_dict, remove)
    e = explain_sections(model, solve_choice(model, samples=200))
    assert e.origins is not None
    assert e.origins.items[-1].text == (
        '"采光"的档位从差到好是 白天也要开灯 → 全天明亮：'
        "你调整过，问题文件建议的是 白天也要开灯 → fair → 全天明亮"
    )


# ---- 不引用问题文件、没有分档准则的决策：逐字不变 ----


def test_decisions_without_a_problem_file_read_as_before(
    rent_model: ChoiceModel, hand_model: ChoiceModel
) -> None:
    for model in (rent_model, hand_model):
        result = solve_choice(model)
        e = explain_sections(model, result)
        assert e.origins is None
        assert e.assumptions.notes == list(zh.ASSUMPTION_LINES)
        assert "问题文件" not in e.meta and "参照值的来历" not in explain_choice(model, result)
        assert result.assumptions == ASSUMPTIONS
        # 命令行的 --json 输出里也没有多出来的键
        assert '"level"' not in json.dumps(result.model_dump(mode="json")["tipping_points"])


def test_levels_made_by_the_user_have_no_origins_to_list(levels_dict: dict[str, Any]) -> None:
    def own(d: dict[str, Any]) -> None:
        del d["problem"], d["dependencies"]
        for criterion in d["criteria"]:
            del criterion["from_problem"]
        d["criteria"][0]["anchors"] = {"bad": BY_USER, "good": BY_USER}
        d["criteria"][1]["level_order"] = BY_USER

    model = model_with(levels_dict, own)
    result = solve_choice(model)
    e = explain_sections(model, result)
    assert e.origins is None and "问题文件" not in explain_choice(model, result)
    assert e.assumptions.notes == [*zh.ASSUMPTION_LINES, zh.ASSUMPTION_LEVEL_SCORES]
    assert result.assumptions == [*ASSUMPTIONS, "level_scores_are_preferences"]
