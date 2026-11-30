import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem import limits, zh
from quanheng.problem.model import CLASSES, ProblemFile, Shape, field_shape
from quanheng.problem.rules import RULES, Finding
from quanheng.problem.structure import SUPPORTED, validate

DESIGN = (
    Path(__file__).parent.parent
    / "docs"
    / "superpowers"
    / "specs"
    / "2026-11-30-problem-file-design.md"
)
Mutation = Callable[[dict[str, Any]], Any]


def found(data: dict[str, Any]) -> list[tuple[str, str]]:
    problem, findings = validate(data)
    assert (problem is None) == bool(findings)
    for f in findings:
        assert f.level == "error" and RULES[f.rule].phase == "structure"
        assert f.message.strip() and f.fix.strip()
    return sorted((f.rule, f.loc) for f in findings)


def only(data: dict[str, Any]) -> Finding:
    _, findings = validate(data)
    assert len(findings) == 1, findings
    return findings[0]


def rent(d: dict[str, Any]) -> dict[str, Any]:
    """The number input of the example."""
    result: dict[str, Any] = d["criteria"][0]["input"]
    return result


def light(d: dict[str, Any]) -> dict[str, Any]:
    """The levels input of the example."""
    result: dict[str, Any] = d["criteria"][1]["input"]
    return result


# ---- 合规的 ----


def test_fixture_is_the_example_of_the_design_document(problem_dict: dict[str, Any]) -> None:
    text = DESIGN.read_text(encoding="utf-8")
    section = text[text.index("### 6.6 示例") :]
    block = re.search(r"```json\n(.*?)\n```", section, re.DOTALL)
    assert block is not None
    assert json.loads(block.group(1)) == problem_dict


def test_the_design_example_passes(problem_dict: dict[str, Any]) -> None:
    problem, findings = validate(problem_dict)
    assert findings == [] and isinstance(problem, ProblemFile)
    assert problem.criteria[0].input.type == "number"
    assert problem.criteria[1].input.type == "levels"
    # 省略的可选字段有默认值；整数写的数字读成浮点数。
    assert problem.sources[0].publisher == "" and problem.criteria[1].input.type == "levels"
    number = problem.criteria[0].input
    assert number.type == "number"
    assert number.bad.value == 110000.0 and isinstance(number.bad.value, float)
    assert number.usually_uncertain is False and number.good.basis.quotes == []


def test_optional_parts_can_be_left_out(problem_dict: dict[str, Any]) -> None:
    for key in ("sources", "constraints", "dependencies", "excluded"):
        del problem_dict[key]
    del problem_dict["scope"]["not_for"], problem_dict["scope"]["assumptions"]
    del rent(problem_dict)["typical"], rent(problem_dict)["unit"]
    problem, findings = validate(problem_dict)
    assert findings == [] and problem is not None
    assert problem.sources == [] and problem.scope.not_for == [] and problem.excluded == []
    assert problem.criteria[0].input.type == "number" and problem.criteria[0].input.typical is None


def test_structure_does_not_judge_content(problem_dict: dict[str, Any]) -> None:
    # 格式、长度、数量、数值范围都是内容规则，结构阶段一律放行。
    problem_dict["id"] = "租房 问题"
    problem_dict["version"] = 0
    problem_dict["title"] = "很长" * 5000
    problem_dict["summary"] = ""
    problem_dict["authoring"]["created"] = "昨天"
    problem_dict["sources"][0]["url"] = "ftp://example.org"
    problem_dict["scope"]["applies_to"] = []
    problem_dict["criteria"] = []
    problem_dict["constraints"][0]["criterion"] = "no-such"
    problem_dict["dependencies"][0]["criteria"] = ["x", "x"]
    assert found(problem_dict) == []


def test_a_number_too_large_for_a_float_is_left_to_the_content_rules(
    problem_dict: dict[str, Any],
) -> None:
    rent(problem_dict)["bad"]["value"] = float("inf")
    rent(problem_dict)["good"]["value"] = 10**31
    problem_dict["version"] = 10**31
    assert found(problem_dict) == []


def test_validate_does_not_change_its_input(problem_dict: dict[str, Any]) -> None:
    before = copy.deepcopy(problem_dict)
    validate(problem_dict)
    assert problem_dict == before


# ---- P101、P102、P103 ----


def test_supported_versions() -> None:
    assert SUPPORTED == {1: 0}


@pytest.mark.parametrize("kind", ["choice", "Problem", "", 5, ["problem"]])
def test_wrong_kind(problem_dict: dict[str, Any], kind: Any) -> None:
    problem_dict["kind"] = kind
    assert found(problem_dict) == [("P101", "kind")]


def test_missing_kind(problem_dict: dict[str, Any]) -> None:
    del problem_dict["kind"]
    assert found(problem_dict) == [("P101", "kind")]


def test_a_decision_file_is_named_as_such(problem_dict: dict[str, Any]) -> None:
    problem_dict["kind"] = "choice"
    assert "决策文件" in only(problem_dict).message


@pytest.mark.parametrize(
    ("version", "rule", "hint"),
    [
        ("1", "P102", "次版本"),
        ("1.0.0", "P102", "次版本"),
        ("v1.0", "P102", "次版本"),
        (" 1.0", "P102", "次版本"),
        ("01.0", "P102", "次版本"),
        ("1.00", "P102", "次版本"),
        ("", "P102", "次版本"),
        (1.0, "P102", "引号"),
        (1, "P102", "引号"),
        ("1.1", "P103", "更新"),
        ("2.0", "P103", "更新"),
        ("99999999999999999999.0", "P103", "更新"),
        ("0.9", "P103", "1.0"),
        ("0.0", "P103", "1.0"),
    ],
)
def test_spec_version(problem_dict: dict[str, Any], version: Any, rule: str, hint: str) -> None:
    problem_dict["spec_version"] = version
    assert found(problem_dict) == [(rule, "spec_version")]
    f = only(problem_dict)
    assert hint in f.message + f.fix, f


def test_missing_spec_version(problem_dict: dict[str, Any]) -> None:
    del problem_dict["spec_version"]
    assert found(problem_dict) == [("P102", "spec_version")]


def test_a_newer_version_is_not_called_unsupported_forever(problem_dict: dict[str, Any]) -> None:
    problem_dict["spec_version"] = "1.1"
    assert "权衡" in only(problem_dict).fix  # tells the author to update Quanheng


def test_header_problems_stop_the_phase(problem_dict: dict[str, Any]) -> None:
    # kind 或 spec_version 不合格就停：不知道该按哪个版本的字段去查，其余的发现没有意义。
    problem_dict["kind"] = "choice"
    problem_dict["spec_version"] = "3.0"
    problem_dict["weights"] = {"rent": 1}
    del problem_dict["title"]
    assert found(problem_dict) == [("P101", "kind"), ("P103", "spec_version")]


# ---- P104 缺少必填字段 ----

REQUIRED: list[tuple[str, Mutation]] = [
    ("model", lambda d: d.pop("model")),
    ("id", lambda d: d.pop("id")),
    ("version", lambda d: d.pop("version")),
    ("language", lambda d: d.pop("language")),
    ("title", lambda d: d.pop("title")),
    ("summary", lambda d: d.pop("summary")),
    ("scope", lambda d: d.pop("scope")),
    ("scope.applies_to", lambda d: d["scope"].pop("applies_to")),
    ("authoring", lambda d: d.pop("authoring")),
    ("authoring.author", lambda d: d["authoring"].pop("author")),
    ("authoring.created", lambda d: d["authoring"].pop("created")),
    ("sources.0.id", lambda d: d["sources"][0].pop("id")),
    ("sources.0.title", lambda d: d["sources"][0].pop("title")),
    ("sources.0.accessed", lambda d: d["sources"][0].pop("accessed")),
    ("options", lambda d: d.pop("options")),
    ("options.noun", lambda d: d["options"].pop("noun")),
    ("options.guidance", lambda d: d["options"].pop("guidance")),
    ("criteria", lambda d: d.pop("criteria")),
    ("criteria.0.id", lambda d: d["criteria"][0].pop("id")),
    ("criteria.0.name", lambda d: d["criteria"][0].pop("name")),
    ("criteria.0.definition", lambda d: d["criteria"][0].pop("definition")),
    ("criteria.1.why", lambda d: d["criteria"][1].pop("why")),
    ("criteria.1.how_to_get", lambda d: d["criteria"][1].pop("how_to_get")),
    ("criteria.0.input", lambda d: d["criteria"][0].pop("input")),
    ("criteria.0.input.type", lambda d: rent(d).pop("type")),
    ("criteria.0.input.bad", lambda d: rent(d).pop("bad")),
    ("criteria.0.input.good", lambda d: rent(d).pop("good")),
    ("criteria.0.input.bad.value", lambda d: rent(d)["bad"].pop("value")),
    ("criteria.0.input.good.basis", lambda d: rent(d)["good"].pop("basis")),
    ("criteria.0.input.good.basis.reason", lambda d: rent(d)["good"]["basis"].pop("reason")),
    (
        "criteria.0.input.bad.basis.quotes.0.source",
        lambda d: rent(d)["bad"]["basis"]["quotes"][0].pop("source"),
    ),
    (
        "criteria.0.input.bad.basis.quotes.0.text",
        lambda d: rent(d)["bad"]["basis"]["quotes"][0].pop("text"),
    ),
    ("criteria.0.input.typical.low", lambda d: rent(d)["typical"].pop("low")),
    ("criteria.0.input.typical.high", lambda d: rent(d)["typical"].pop("high")),
    ("criteria.0.input.typical.basis", lambda d: rent(d)["typical"].pop("basis")),
    ("criteria.1.input.type", lambda d: light(d).pop("type")),
    ("criteria.1.input.levels", lambda d: light(d).pop("levels")),
    ("criteria.1.input.levels.2.id", lambda d: light(d)["levels"][2].pop("id")),
    ("criteria.1.input.levels.0.label", lambda d: light(d)["levels"][0].pop("label")),
    ("constraints.0.criterion", lambda d: d["constraints"][0].pop("criterion")),
    ("constraints.0.op", lambda d: d["constraints"][0].pop("op")),
    ("constraints.0.prompt", lambda d: d["constraints"][0].pop("prompt")),
    ("constraints.0.reason", lambda d: d["constraints"][0].pop("reason")),
    ("dependencies.0.criteria", lambda d: d["dependencies"][0].pop("criteria")),
    ("dependencies.0.note", lambda d: d["dependencies"][0].pop("note")),
    ("excluded.0.name", lambda d: d["excluded"][0].pop("name")),
    ("excluded.0.reason", lambda d: d["excluded"][0].pop("reason")),
]


@pytest.mark.parametrize(("loc", "mutate"), REQUIRED, ids=[loc for loc, _ in REQUIRED])
def test_missing_required_field(problem_dict: dict[str, Any], loc: str, mutate: Mutation) -> None:
    mutate(problem_dict)
    assert found(problem_dict) == [("P104", loc)]
    f = only(problem_dict)
    name = loc.rsplit(".", 1)[-1]
    assert name in f.message and name in f.fix


def test_every_required_field_has_a_case() -> None:
    # 除了 kind 和 spec_version（它们有自己的规则），每个必填字段都删过一次。
    covered = {re.sub(r"\.[0-9]+", "", loc).rsplit(".", 1)[-1] for loc, _ in REQUIRED}
    required = {
        name for cls in CLASSES for name, info in cls.model_fields.items() if info.is_required()
    }
    assert required - covered == {"kind", "spec_version"}


def test_the_fix_for_a_missing_field_says_what_belongs_there(
    problem_dict: dict[str, Any],
) -> None:
    del problem_dict["criteria"][0]["how_to_get"]
    assert zh.FIELD_DOCS["Criterion.how_to_get"] in only(problem_dict).fix


def test_an_empty_object_reports_every_missing_part() -> None:
    top = ["model", "id", "version", "language", "title", "summary", "scope", "authoring"]
    top += ["options", "criteria"]
    assert found({"kind": "problem", "spec_version": "1.0"}) == [
        ("P104", name) for name in sorted(top)
    ]


# ---- P105 多余的字段 ----

EXTRA: list[tuple[str, Mutation, str]] = [
    ("weights", lambda d: d.update(weights={"rent": 60, "light": 40}), "权重"),
    ("ranking", lambda d: d.update(ranking=["rent", "light"]), "排序"),
    ("recommendation", lambda d: d.update(recommendation="选最便宜的"), "推荐"),
    ("candidates", lambda d: d.update(candidates=[{"name": "A"}]), "候选"),
    ("notes", lambda d: d.update(notes="x"), "删掉"),
    ("scope.audience", lambda d: d["scope"].update(audience="x"), "删掉"),
    ("authoring.model", lambda d: d["authoring"].update(model="x"), "删掉"),
    ("sources.0.author", lambda d: d["sources"][0].update(author="x"), "删掉"),
    ("options.examples", lambda d: d["options"].update(examples=["A"]), "删掉"),
    ("criteria.0.weight", lambda d: d["criteria"][0].update(weight=0.6), "权重"),
    ("criteria.1.importance", lambda d: d["criteria"][1].update(importance="high"), "权重"),
    ("criteria.0.description", lambda d: d["criteria"][0].update(description="x"), "definition"),
    ("criteria.0.input.min", lambda d: rent(d).update(min=0), "typical"),
    ("criteria.0.input.max", lambda d: rent(d).update(max=500000), "typical"),
    ("criteria.0.input.cap_at_good", lambda d: rent(d).update(cap_at_good=True), "使用者"),
    ("criteria.0.input.formula", lambda d: rent(d).update(formula="rent + fee"), "公式"),
    ("criteria.0.input.levels", lambda d: rent(d).update(levels=[]), "删掉"),
    ("criteria.0.input.bad.source", lambda d: rent(d)["bad"].update(source="s1"), "删掉"),
    (
        "criteria.0.input.bad.basis.url",
        lambda d: rent(d)["bad"]["basis"].update(url="https://example.org"),
        "删掉",
    ),
    (
        "criteria.0.input.bad.basis.quotes.0.page",
        lambda d: rent(d)["bad"]["basis"]["quotes"][0].update(page=3),
        "删掉",
    ),
    ("criteria.0.input.typical.mode", lambda d: rent(d)["typical"].update(mode=90000), "删掉"),
    ("criteria.1.input.unit", lambda d: light(d).update(unit="档"), "删掉"),
    ("criteria.1.input.levels.0.score", lambda d: light(d)["levels"][0].update(score=0), "分数"),
    ("criteria.1.input.levels.1.value", lambda d: light(d)["levels"][1].update(value=5), "分数"),
    ("criteria.1.input.levels.2.name", lambda d: light(d)["levels"][2].update(name="x"), "label"),
    ("constraints.0.threshold", lambda d: d["constraints"][0].update(threshold=90000), "门槛"),
    ("dependencies.0.strength", lambda d: d["dependencies"][0].update(strength=0.5), "删掉"),
    ("excluded.0.weight", lambda d: d["excluded"][0].update(weight=1), "权重"),
]


@pytest.mark.parametrize(("loc", "mutate", "hint"), EXTRA, ids=[loc for loc, _, _ in EXTRA])
def test_extra_field(problem_dict: dict[str, Any], loc: str, mutate: Mutation, hint: str) -> None:
    mutate(problem_dict)
    assert found(problem_dict) == [("P105", loc)]
    f = only(problem_dict)
    assert hint in f.message + f.fix, f


def test_every_class_has_an_extra_field_case() -> None:
    # 每一层都加过一个多余的字段。
    assert len(CLASSES) == 16
    assert len({re.sub(r"[0-9]+", "N", loc).rsplit(".", 1)[0] for loc, _, _ in EXTRA}) >= 15


def test_the_fix_for_an_unknown_field_lists_what_is_allowed(problem_dict: dict[str, Any]) -> None:
    problem_dict["options"]["examples"] = ["A"]
    fix = only(problem_dict).fix
    assert "noun" in fix and "guidance" in fix


def test_a_misspelt_field_is_matched_to_the_real_one(problem_dict: dict[str, Any]) -> None:
    criterion = problem_dict["criteria"][0]
    criterion["how_to_measure"] = criterion.pop("how_to_get")
    assert found(problem_dict) == [
        ("P104", "criteria.0.how_to_get"),
        ("P105", "criteria.0.how_to_measure"),
    ]
    _, findings = validate(problem_dict)
    extra = next(f for f in findings if f.rule == "P105")
    assert "how_to_get" in extra.fix


def test_an_odd_key_is_shown_safely(problem_dict: dict[str, Any]) -> None:
    zero_width = chr(0x200B)
    problem_dict[f"ti{zero_width}tle\n"] = "x"
    f = only(problem_dict)
    assert f.rule == "P105" and f.loc == '"ti\\u200Btle\\n"'
    assert zero_width not in f.message + f.fix and "\n" not in f.loc


# ---- P106 类型 ----

WRONG_TYPE: list[tuple[str, Mutation, str]] = [
    # 重点检查的情况第 2 条：数字、布尔值写成了字符串。
    ("criteria.0.input.bad.value", lambda d: rent(d)["bad"].update(value="110000"), "去掉引号"),
    ("criteria.0.input.good.value", lambda d: rent(d)["good"].update(value="7 万"), "数字"),
    ("criteria.0.input.typical.low", lambda d: rent(d)["typical"].update(low="70000"), "去掉引号"),
    (
        "criteria.0.input.usually_uncertain",
        lambda d: rent(d).update(usually_uncertain="true"),
        "去掉引号",
    ),
    ("criteria.0.input.usually_uncertain", lambda d: rent(d).update(usually_uncertain=1), "true"),
    ("criteria.0.input.bad.value", lambda d: rent(d)["bad"].update(value=True), "数字"),
    ("version", lambda d: d.update(version="1"), "去掉引号"),
    ("version", lambda d: d.update(version=1.0), "整数"),
    ("version", lambda d: d.update(version=1.5), "整数"),
    ("version", lambda d: d.update(version=True), "整数"),
    ("title", lambda d: d.update(title=5), "引号"),
    ("title", lambda d: d.update(title=["a"]), "字符串"),
    ("summary", lambda d: d.update(summary={"text": "x"}), "字符串"),
    ("scope", lambda d: d.update(scope="一个人住"), "对象"),
    ("scope.applies_to", lambda d: d["scope"].update(applies_to="一个人住"), "列表"),
    ("scope.applies_to.1", lambda d: d["scope"]["applies_to"].__setitem__(1, 3), "字符串"),
    ("authoring", lambda d: d.update(authoring="示例作者"), "对象"),
    ("authoring.created", lambda d: d["authoring"].update(created=20261130), "引号"),
    ("sources", lambda d: d.update(sources={"s1": {}}), "列表"),
    ("sources.0", lambda d: d["sources"].__setitem__(0, "s1"), "对象"),
    ("sources.0.url", lambda d: d["sources"][0].update(url=["https://example.org"]), "字符串"),
    ("criteria", lambda d: d.update(criteria={"rent": {}}), "列表"),
    ("criteria.1", lambda d: d["criteria"].__setitem__(1, "采光"), "对象"),
    ("criteria.0.input", lambda d: d["criteria"][0].update(input="number"), "对象"),
    ("criteria.0.input", lambda d: d["criteria"][0].update(input=True), "对象"),
    ("criteria.0.input.unit", lambda d: rent(d).update(unit=1), "字符串"),
    ("criteria.0.input.bad", lambda d: rent(d).update(bad=110000), "value"),
    ("criteria.0.input.good.basis", lambda d: rent(d)["good"].update(basis="下端"), "reason"),
    (
        "criteria.0.input.bad.basis.quotes",
        lambda d: rent(d)["bad"]["basis"].update(quotes="s1"),
        "列表",
    ),
    (
        "criteria.0.input.bad.basis.quotes.0",
        lambda d: rent(d)["bad"]["basis"]["quotes"].__setitem__(0, "s1"),
        "对象",
    ),
    ("criteria.1.input.levels", lambda d: light(d).update(levels={"dark": "暗"}), "列表"),
    ("criteria.1.input.levels.0", lambda d: light(d)["levels"].__setitem__(0, "暗"), "对象"),
    ("criteria.1.input.levels.0.id", lambda d: light(d)["levels"][0].update(id=1), "字符串"),
    ("constraints.0", lambda d: d["constraints"].__setitem__(0, "rent <= 90000"), "对象"),
    ("dependencies.0.criteria", lambda d: d["dependencies"][0].update(criteria="rent"), "列表"),
    ("dependencies.0.criteria", lambda d: d["dependencies"][0].update(criteria=["rent"]), "两"),
    (
        "dependencies.0.criteria",
        lambda d: d["dependencies"][0].update(criteria=["rent", "light", "x"]),
        "两",
    ),
    ("dependencies.0.criteria", lambda d: d["dependencies"][0].update(criteria=[]), "两"),
    ("dependencies.0.criteria.1", lambda d: d["dependencies"][0]["criteria"].__setitem__(1, 2), ""),
    ("excluded", lambda d: d.update(excluded="无"), "列表"),
]


@pytest.mark.parametrize(
    ("loc", "mutate", "hint"), WRONG_TYPE, ids=[f"{i}-{c[0]}" for i, c in enumerate(WRONG_TYPE)]
)
def test_wrong_type(problem_dict: dict[str, Any], loc: str, mutate: Mutation, hint: str) -> None:
    mutate(problem_dict)
    assert found(problem_dict) == [("P106", loc)]
    f = only(problem_dict)
    assert hint in f.message + f.fix, f


NULLS: list[tuple[str, Mutation]] = [
    ("title", lambda d: d.update(title=None)),
    ("sources", lambda d: d.update(sources=None)),
    ("sources.0.url", lambda d: d["sources"][0].update(url=None)),
    ("sources.0.publisher", lambda d: d["sources"][0].update(publisher=None)),
    ("criteria.0.input.typical", lambda d: rent(d).update(typical=None)),
    ("criteria.0.input.unit", lambda d: rent(d).update(unit=None)),
    ("criteria.0.input.bad.value", lambda d: rent(d)["bad"].update(value=None)),
    (
        "criteria.1.input.levels.0.description",
        lambda d: light(d)["levels"][0].update(description=None),
    ),
    ("scope.applies_to.0", lambda d: d["scope"]["applies_to"].__setitem__(0, None)),
    ("excluded.0", lambda d: d["excluded"].__setitem__(0, None)),
    ("language", lambda d: d.update(language=None)),
    ("constraints.0.op", lambda d: d["constraints"][0].update(op=None)),
    ("criteria.0.input", lambda d: d["criteria"][0].update(input=None)),
    ("criteria.0.input.type", lambda d: rent(d).update(type=None)),
    ("dependencies.0.criteria", lambda d: d["dependencies"][0].update(criteria=None)),
]


@pytest.mark.parametrize(("loc", "mutate"), NULLS, ids=[loc for loc, _ in NULLS])
def test_null_is_never_a_value(problem_dict: dict[str, Any], loc: str, mutate: Mutation) -> None:
    mutate(problem_dict)
    assert found(problem_dict) == [("P106", loc)]
    f = only(problem_dict)
    assert "null" in f.message and "省略" in f.fix


def test_null_in_an_unknown_field_is_just_an_unknown_field(problem_dict: dict[str, Any]) -> None:
    problem_dict["notes"] = None
    assert found(problem_dict) == [("P105", "notes")]


# ---- P107 固定取值 ----

FIXED: list[tuple[str, Mutation, str]] = [
    ("model", lambda d: d.update(model="timing"), "choice"),
    ("model", lambda d: d.update(model=1), "choice"),
    ("language", lambda d: d.update(language="en"), "zh-CN"),
    ("language", lambda d: d.update(language="zh"), "zh-CN"),
    ("constraints.0.op", lambda d: d["constraints"][0].update(op="<"), "<="),
    ("constraints.0.op", lambda d: d["constraints"][0].update(op="≤"), "<="),
    ("constraints.0.op", lambda d: d["constraints"][0].update(op="max"), ">="),
    ("criteria.0.input.type", lambda d: rent(d).update(type="numeric"), "number"),
    ("criteria.0.input.type", lambda d: rent(d).update(type="range"), "levels"),
    # 重点检查的情况第 4 条：把"是/否"写成了布尔输入。
    ("criteria.1.input.type", lambda d: light(d).update(type="boolean"), "两个档位"),
    ("criteria.1.input.type", lambda d: light(d).update(type=["levels"]), "levels"),
    ("criteria.1.input.type", lambda d: light(d).update(type=3), "levels"),
]


@pytest.mark.parametrize(
    ("loc", "mutate", "hint"), FIXED, ids=[f"{i}-{c[0]}" for i, c in enumerate(FIXED)]
)
def test_fixed_values(problem_dict: dict[str, Any], loc: str, mutate: Mutation, hint: str) -> None:
    mutate(problem_dict)
    assert found(problem_dict) == [("P107", loc)]
    f = only(problem_dict)
    assert hint in f.message + f.fix, f


def test_a_yes_or_no_field_instead_of_levels(problem_dict: dict[str, Any]) -> None:
    # 重点检查的情况第 4 条的另一种写法：输入写成了 {"type": "levels", "has_elevator": true}。
    problem_dict["criteria"][1]["input"] = {"type": "levels", "value": True}
    assert found(problem_dict) == [
        ("P104", "criteria.1.input.levels"),
        ("P105", "criteria.1.input.value"),
    ]


# ---- 多条发现 ----


def test_every_structural_problem_is_reported(problem_dict: dict[str, Any]) -> None:
    problem_dict["weights"] = {"rent": 1}
    del problem_dict["title"]
    rent(problem_dict)["bad"]["value"] = "110000"
    light(problem_dict)["levels"][1]["score"] = 5
    problem_dict["constraints"][0]["op"] = "<"
    problem_dict["sources"][0]["url"] = None
    assert found(problem_dict) == [
        ("P104", "title"),
        ("P105", "criteria.1.input.levels.1.score"),
        ("P105", "weights"),
        ("P106", "criteria.0.input.bad.value"),
        ("P106", "sources.0.url"),
        ("P107", "constraints.0.op"),
    ]


def test_messages_show_values_safely(problem_dict: dict[str, Any]) -> None:
    problem_dict["language"] = "en" + chr(0x202E) + "x" * 500
    f = only(problem_dict)
    assert chr(0x202E) not in f.message and len(f.message) < 200


# ---- 结构和上限表对得上 ----


def leaves(cls_name: str, name: str, shape: Shape) -> list[tuple[str, Shape]]:
    if shape.kind == "list" and shape.item is not None:
        return leaves(cls_name, name, shape.item)
    return [(f"{cls_name}.{name}", shape)]


def all_fields() -> list[tuple[str, Shape, bool]]:
    return [
        (f"{cls.__name__}.{name}", field_shape(cls, name), info.is_required())
        for cls in CLASSES
        for name, info in cls.model_fields.items()
    ]


def test_classes_are_everything_reachable_from_the_root() -> None:
    seen: list[type] = []

    def visit(shape: Shape) -> None:
        if shape.kind == "list" and shape.item is not None:
            visit(shape.item)
        for cls in ([shape.model] if shape.model else []) + [m for _, m in shape.members]:
            if cls not in seen:
                seen.append(cls)
                for name in cls.model_fields:
                    visit(field_shape(cls, name))

    visit(Shape(kind="object", model=ProblemFile))
    assert set(seen) == set(CLASSES) and len(CLASSES) == len(set(CLASSES))
    assert CLASSES[0] is ProblemFile


def test_every_string_field_is_classified_exactly_once() -> None:
    # 新加一个字符串字段而不说明它受哪些规则约束，这个测试就会失败。
    groups = [
        set(limits.TEXTS),
        set(limits.IDENTIFIER_FIELDS),
        set(limits.DATE_FIELDS),
        set(limits.REFERENCE_FIELDS),
        {"ProblemFile.id"},
    ]
    strings = set()
    for key, shape, _ in all_fields():
        for leaf_key, leaf in leaves(*key.split("."), shape):
            if leaf.kind == "string":
                strings.add(leaf_key)
    for key in strings:
        assert sum(key in group for group in groups) == 1, key
    assert set().union(*groups) == strings


def test_every_list_has_a_count_limit() -> None:
    lists = {key for key, shape, _ in all_fields() if shape.kind == "list"}
    assert lists == set(limits.COUNTS) | {"Dependency.criteria"}


def test_optional_texts_are_the_optional_fields() -> None:
    for key, shape, required in all_fields():
        if shape.kind == "string" and key in limits.TEXTS:
            assert limits.TEXTS[key].required == required, key


def test_fixed_fields_are_the_ones_the_rules_name() -> None:
    fixed = {key: shape.values for key, shape, _ in all_fields() if shape.kind == "fixed"}
    assert fixed == {
        "ProblemFile.kind": ("problem",),
        "ProblemFile.spec_version": ("1.0",),
        "ProblemFile.model": ("choice",),
        "ProblemFile.language": ("zh-CN",),
        "NumberInput.type": ("number",),
        "LevelsInput.type": ("levels",),
        "Constraint.op": ("<=", ">="),
    }


def test_every_field_is_documented() -> None:
    assert set(zh.FIELD_DOCS) == {key for key, _, _ in all_fields()}
    assert all(text.strip() for text in zh.FIELD_DOCS.values())
    assert set(zh.CLASS_NAMES) == {cls.__name__ for cls in CLASSES}


def test_the_model_has_no_checks_of_its_own() -> None:
    # Pydantic 只管结构。唯一的例外是"恰好两个标识"，它是字段表里的类型。
    schema = json.dumps(ProblemFile.model_json_schema())
    for keyword in ("maxLength", "minLength", "pattern", "minimum", "maximum", "format"):
        assert keyword not in schema, keyword
    assert schema.count("minItems") == 1 and schema.count("maxItems") == 1
