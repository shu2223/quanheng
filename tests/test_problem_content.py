import copy
import re
from collections.abc import Callable
from typing import Any

import pytest

from quanheng.problem import limits, zh
from quanheng.problem.content import CHECKS, check_content
from quanheng.problem.rules import RULES, Finding
from quanheng.problem.structure import validate

Mutation = Callable[[dict[str, Any]], Any]

ZWSP = chr(0x200B)  # 零宽空格
RLO = chr(0x202E)  # 从右到左的强制控制符
PRIVATE = chr(0xE000)  # 私用区
UNASSIGNED = chr(0x0378)
LINE_SEPARATOR = chr(0x2028)
IDEOGRAPHIC_SPACE = chr(0x3000)


def findings_of(data: dict[str, Any]) -> list[Finding]:
    problem, structural = validate(data)
    assert problem is not None, structural
    findings = check_content(problem)
    for f in findings:
        assert RULES[f.rule].phase == "content" and f.level == RULES[f.rule].level
        assert f.message.strip() and f.fix.strip()
    return findings


def issues(data: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((f.rule, f.loc) for f in findings_of(data))


def errors(data: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((f.rule, f.loc) for f in findings_of(data) if f.level == "error")


def the(data: dict[str, Any], rule: str) -> Finding:
    (found,) = [f for f in findings_of(data) if f.rule == rule]
    return found


def rent(d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = d["criteria"][0]["input"]
    return result


def light(d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = d["criteria"][1]["input"]
    return result


def unlink(d: dict[str, Any]) -> None:
    """Drop what points at criteria and sources, so their ids can change freely."""
    d["constraints"] = []
    d["dependencies"] = []


def levels_criterion(i: int) -> dict[str, Any]:
    return {
        "id": f"extra{i}",
        "name": f"附加准则{i}",
        "definition": "附加的一条分档准则。",
        "why": "用来凑数量。",
        "how_to_get": "自己判断。",
        "input": {
            "type": "levels",
            "levels": [{"id": "low", "label": "低"}, {"id": "high", "label": "高"}],
        },
    }


def number_criterion(i: int) -> dict[str, Any]:
    return {
        "id": f"num{i}",
        "name": f"数值准则{i}",
        "definition": "附加的一条数值准则。",
        "why": "用来凑数量。",
        "how_to_get": "自己量。",
        "input": {
            "type": "number",
            "bad": {"value": 0, "basis": {"reason": "下端。"}},
            "good": {"value": 10, "basis": {"reason": "上端。"}},
        },
    }


def with_criteria(d: dict[str, Any], count: int) -> dict[str, Any]:
    """The example with exactly `count` criteria."""
    d["criteria"] = (d["criteria"] + [levels_criterion(i) for i in range(count)])[:count]
    if count < 2:
        unlink(d)
    return d


# ---- 登记表和检查一一对应 ----


def test_every_content_rule_has_exactly_one_check() -> None:
    assert list(CHECKS) == sorted(r.id for r in RULES.values() if r.phase == "content")


def test_the_design_example_has_no_findings(problem_dict: dict[str, Any]) -> None:
    assert issues(problem_dict) == []


def test_check_content_does_not_change_the_problem(problem_dict: dict[str, Any]) -> None:
    problem, _ = validate(problem_dict)
    assert problem is not None
    before = problem.model_copy(deep=True)
    check_content(problem)
    assert problem == before


# ---- P201 问题的标识 ----


@pytest.mark.parametrize(
    "value",
    ["ab", "", "a" * 65, "Rent-Tokyo", "rent_tokyo", "rent tokyo", "租房", "-rent", "rent-", "a.b"],
)
def test_bad_problem_id(problem_dict: dict[str, Any], value: str) -> None:
    problem_dict["id"] = value
    assert issues(problem_dict) == [("P201", "id")]
    # 重点检查的情况第 3 条：改法里给出一个可用的例子。
    suggestion = re.search(r'"([^"]+)"', the(problem_dict, "P201").fix)
    assert suggestion and re.fullmatch(limits.PROBLEM_ID_PATTERN, suggestion.group(1))


@pytest.mark.parametrize("value", ["abc", "a" * 64, "a-b", "r2d2", "0ab", "a--b", "2026-rent"])
def test_good_problem_id(problem_dict: dict[str, Any], value: str) -> None:
    problem_dict["id"] = value
    assert issues(problem_dict) == []


def test_the_suggested_id_is_made_from_the_bad_one(problem_dict: dict[str, Any]) -> None:
    problem_dict["id"] = "Rent One_Room  Tokyo"
    found = the(problem_dict, "P201")
    assert '"rent-one-room-tokyo"' in found.fix
    assert "大写" in found.message and '"_"' in found.message and '"R"' not in found.message


def test_the_message_says_what_is_wrong_with_the_id(problem_dict: dict[str, Any]) -> None:
    for value, part in (("ab", "2"), ("a" * 65, "65"), ("-rent", "连字符"), ("租房", '"租"')):
        problem_dict["id"] = value
        assert part in the(problem_dict, "P201").message, value


# ---- P202 版本号 ----


@pytest.mark.parametrize("value", [0, -1, -(10**6)])
def test_version_below_one(problem_dict: dict[str, Any], value: int) -> None:
    problem_dict["version"] = value
    assert issues(problem_dict) == [("P202", "version")]


@pytest.mark.parametrize("value", [1, 2, 10**6])
def test_version_from_one(problem_dict: dict[str, Any], value: int) -> None:
    problem_dict["version"] = value
    assert issues(problem_dict) == []


# ---- P203 标识的格式 ----

BAD_IDENTIFIERS = ["房租", "rent price", "", "a" * 33, "rent.price", "rent/price", "é", " rent"]
GOOD_IDENTIFIERS = ["a" * 32, "A_b-1", "1", "_", "-", "Rent"]


@pytest.mark.parametrize("value", BAD_IDENTIFIERS)
def test_bad_identifier_of_a_criterion(problem_dict: dict[str, Any], value: str) -> None:
    unlink(problem_dict)
    problem_dict["criteria"][0]["id"] = value
    assert issues(problem_dict) == [("P203", "criteria.0.id")]
    suggestion = re.search(r'"([^"]+)"', the(problem_dict, "P203").fix)
    assert suggestion and re.fullmatch(limits.IDENTIFIER_PATTERN, suggestion.group(1))


@pytest.mark.parametrize("value", BAD_IDENTIFIERS)
def test_bad_identifier_of_a_level(problem_dict: dict[str, Any], value: str) -> None:
    light(problem_dict)["levels"][1]["id"] = value
    assert issues(problem_dict) == [("P203", "criteria.1.input.levels.1.id")]


@pytest.mark.parametrize("value", BAD_IDENTIFIERS)
def test_bad_identifier_of_a_source(problem_dict: dict[str, Any], value: str) -> None:
    problem_dict["sources"][0]["id"] = value
    for basis in (rent(problem_dict)["bad"]["basis"], rent(problem_dict)["typical"]["basis"]):
        basis["quotes"][0]["source"] = value
    assert issues(problem_dict) == [("P203", "sources.0.id")]


@pytest.mark.parametrize("value", GOOD_IDENTIFIERS)
def test_good_identifiers(problem_dict: dict[str, Any], value: str) -> None:
    unlink(problem_dict)
    problem_dict["criteria"][0]["id"] = value
    light(problem_dict)["levels"][1]["id"] = value
    problem_dict["sources"][0]["id"] = value
    for basis in (rent(problem_dict)["bad"]["basis"], rent(problem_dict)["typical"]["basis"]):
        basis["quotes"][0]["source"] = value
    assert issues(problem_dict) == []


def test_a_chinese_identifier_is_told_where_the_name_goes(problem_dict: dict[str, Any]) -> None:
    # 重点检查的情况第 3 条：标识写成了中文。
    unlink(problem_dict)
    problem_dict["criteria"][0]["id"] = "房租"
    assert "name" in the(problem_dict, "P203").fix


# ---- P204 标识不重复 ----


def test_duplicate_criterion_ids(problem_dict: dict[str, Any]) -> None:
    unlink(problem_dict)
    problem_dict["criteria"][1]["id"] = "rent"
    assert issues(problem_dict) == [("P204", "criteria.1.id")]
    assert "criteria.0.id" in the(problem_dict, "P204").message


def test_duplicate_level_ids_within_a_criterion(problem_dict: dict[str, Any]) -> None:
    light(problem_dict)["levels"][2]["id"] = "dark"
    assert issues(problem_dict) == [("P204", "criteria.1.input.levels.2.id")]


def test_duplicate_source_ids(problem_dict: dict[str, Any]) -> None:
    problem_dict["sources"].append(copy.deepcopy(problem_dict["sources"][0]))
    assert issues(problem_dict) == [("P204", "sources.1.id")]


def test_three_of_the_same_id_are_two_findings(problem_dict: dict[str, Any]) -> None:
    light(problem_dict)["levels"][1]["id"] = "dark"
    light(problem_dict)["levels"][2]["id"] = "dark"
    assert issues(problem_dict) == [
        ("P204", "criteria.1.input.levels.1.id"),
        ("P204", "criteria.1.input.levels.2.id"),
    ]


def test_ids_may_repeat_across_scopes(problem_dict: dict[str, Any]) -> None:
    # 档位的标识只在自己的准则里不重复；准则、档位、资料之间互不相干；大小写不同就是不同。
    problem_dict["criteria"].append(levels_criterion(0))
    problem_dict["criteria"][2]["input"]["levels"][0]["id"] = "dark"
    light(problem_dict)["levels"][1]["id"] = "rent"
    problem_dict["sources"][0]["id"] = "rent"
    for basis in (rent(problem_dict)["bad"]["basis"], rent(problem_dict)["typical"]["basis"]):
        basis["quotes"][0]["source"] = "rent"
    problem_dict["criteria"][2]["id"] = "Rent"
    assert issues(problem_dict) == []


# ---- P205 名称不重复 ----


def test_duplicate_criterion_names(problem_dict: dict[str, Any]) -> None:
    problem_dict["criteria"][1]["name"] = "房租"
    assert issues(problem_dict) == [("P205", "criteria.1.name")]


def test_names_that_differ_only_in_surrounding_space_are_duplicates(
    problem_dict: dict[str, Any],
) -> None:
    problem_dict["criteria"][1]["name"] = " 房租 "
    assert issues(problem_dict) == [("P205", "criteria.1.name")]


def test_duplicate_level_labels_within_a_criterion(problem_dict: dict[str, Any]) -> None:
    light(problem_dict)["levels"][2]["label"] = "阴天要开灯"
    assert issues(problem_dict) == [("P205", "criteria.1.input.levels.2.label")]


def test_names_may_repeat_across_scopes(problem_dict: dict[str, Any]) -> None:
    problem_dict["criteria"].append(levels_criterion(0))
    problem_dict["criteria"][2]["input"]["levels"][0]["label"] = "全天明亮"
    problem_dict["criteria"][2]["input"]["levels"][1]["label"] = "房租"
    assert issues(problem_dict) == []


# ---- 文字：P301 到 P304 对每个文字字段都成立 ----

Setter = Callable[[dict[str, Any], str], Any]

TEXT_FIELDS: dict[str, tuple[str, Setter]] = {
    "ProblemFile.title": ("title", lambda d, t: d.update(title=t)),
    "ProblemFile.summary": ("summary", lambda d, t: d.update(summary=t)),
    "Scope.applies_to": (
        "scope.applies_to.1",
        lambda d, t: d["scope"]["applies_to"].__setitem__(1, t),
    ),
    "Scope.not_for": ("scope.not_for.0", lambda d, t: d["scope"]["not_for"].__setitem__(0, t)),
    "Scope.assumptions": (
        "scope.assumptions.0",
        lambda d, t: d["scope"]["assumptions"].__setitem__(0, t),
    ),
    "Authoring.author": ("authoring.author", lambda d, t: d["authoring"].update(author=t)),
    "Options.noun": ("options.noun", lambda d, t: d["options"].update(noun=t)),
    "Options.guidance": ("options.guidance", lambda d, t: d["options"].update(guidance=t)),
    "Source.title": ("sources.0.title", lambda d, t: d["sources"][0].update(title=t)),
    "Source.url": ("sources.0.url", lambda d, t: d["sources"][0].update(url=t)),
    "Source.publisher": ("sources.0.publisher", lambda d, t: d["sources"][0].update(publisher=t)),
    "Criterion.name": ("criteria.0.name", lambda d, t: d["criteria"][0].update(name=t)),
    "Criterion.definition": (
        "criteria.0.definition",
        lambda d, t: d["criteria"][0].update(definition=t),
    ),
    "Criterion.why": ("criteria.1.why", lambda d, t: d["criteria"][1].update(why=t)),
    "Criterion.how_to_get": (
        "criteria.1.how_to_get",
        lambda d, t: d["criteria"][1].update(how_to_get=t),
    ),
    "NumberInput.unit": ("criteria.0.input.unit", lambda d, t: rent(d).update(unit=t)),
    "Level.label": (
        "criteria.1.input.levels.0.label",
        lambda d, t: light(d)["levels"][0].update(label=t),
    ),
    "Level.description": (
        "criteria.1.input.levels.2.description",
        lambda d, t: light(d)["levels"][2].update(description=t),
    ),
    "Basis.reason": (
        "criteria.0.input.good.basis.reason",
        lambda d, t: rent(d)["good"]["basis"].update(reason=t),
    ),
    "Quote.text": (
        "criteria.0.input.bad.basis.quotes.0.text",
        lambda d, t: rent(d)["bad"]["basis"]["quotes"][0].update(text=t),
    ),
    "Constraint.prompt": (
        "constraints.0.prompt",
        lambda d, t: d["constraints"][0].update(prompt=t),
    ),
    "Constraint.reason": (
        "constraints.0.reason",
        lambda d, t: d["constraints"][0].update(reason=t),
    ),
    "Dependency.note": ("dependencies.0.note", lambda d, t: d["dependencies"][0].update(note=t)),
    "Excluded.name": ("excluded.0.name", lambda d, t: d["excluded"][0].update(name=t)),
    "Excluded.reason": ("excluded.0.reason", lambda d, t: d["excluded"][0].update(reason=t)),
}
ALL_TEXTS = sorted(TEXT_FIELDS)
SINGLE_LINE = [key for key in ALL_TEXTS if not limits.TEXTS[key].multiline]
MULTI_LINE = [key for key in ALL_TEXTS if limits.TEXTS[key].multiline]
REQUIRED_TEXTS = [key for key in ALL_TEXTS if limits.TEXTS[key].required]
OPTIONAL_TEXTS = [key for key in ALL_TEXTS if not limits.TEXTS[key].required]


def text_of(key: str, length: int, char: str = "字") -> str:
    """A text of this many code points that the field accepts apart from its length."""
    if key == "Source.url":
        return "https://" + "a" * (length - len("https://"))
    return char * length


def put(d: dict[str, Any], key: str, text: str) -> str:
    loc, setter = TEXT_FIELDS[key]
    setter(d, text)
    return loc


def test_the_cases_cover_every_text_field() -> None:
    assert set(TEXT_FIELDS) == set(limits.TEXTS)


@pytest.mark.parametrize("key", REQUIRED_TEXTS)
@pytest.mark.parametrize("blank", ["", "   ", " \n ", IDEOGRAPHIC_SPACE])
def test_required_text_is_blank(problem_dict: dict[str, Any], key: str, blank: str) -> None:
    if "\n" in blank and not limits.TEXTS[key].multiline:
        blank = "  "
    loc = put(problem_dict, key, blank)
    assert issues(problem_dict) == [("P301", loc)]


@pytest.mark.parametrize("key", REQUIRED_TEXTS)
def test_required_text_of_one_character(problem_dict: dict[str, Any], key: str) -> None:
    put(problem_dict, key, "一")
    assert issues(problem_dict) == []


@pytest.mark.parametrize("key", [k for k in OPTIONAL_TEXTS if k != "Source.url"])
def test_optional_text_may_be_empty(problem_dict: dict[str, Any], key: str) -> None:
    put(problem_dict, key, "")
    assert issues(problem_dict) == []


@pytest.mark.parametrize("key", ALL_TEXTS)
def test_text_of_exactly_the_limit(problem_dict: dict[str, Any], key: str) -> None:
    put(problem_dict, key, text_of(key, limits.TEXTS[key].max_len))
    assert issues(problem_dict) == []


@pytest.mark.parametrize("key", ALL_TEXTS)
def test_text_one_over_the_limit(problem_dict: dict[str, Any], key: str) -> None:
    limit = limits.TEXTS[key].max_len
    loc = put(problem_dict, key, text_of(key, limit + 1))
    assert issues(problem_dict) == [("P302", loc)]
    message = the(problem_dict, "P302").message
    assert str(limit) in message and str(limit + 1) in message


def test_length_counts_code_points_not_bytes(problem_dict: dict[str, Any]) -> None:
    # "𠀀" 是一个码位，UTF-8 里占四个字节，UTF-16 里占两个单元。
    put(problem_dict, "ProblemFile.title", "𠀀" * 80)
    assert issues(problem_dict) == []
    put(problem_dict, "ProblemFile.title", "𠀀" * 81)
    assert issues(problem_dict) == [("P302", "title")]


@pytest.mark.parametrize("key", ALL_TEXTS)
def test_invisible_character_in_any_text(problem_dict: dict[str, Any], key: str) -> None:
    loc = put(problem_dict, key, text_of(key, 5) + ZWSP + "a")
    assert issues(problem_dict) == [("P303", loc)]
    assert "U+200B" in the(problem_dict, "P303").message


@pytest.mark.parametrize(
    ("char", "name"),
    [
        ("\t", "U+0009"),
        ("\x00", "U+0000"),
        ("\x1b", "U+001B"),
        ("\x7f", "U+007F"),
        (ZWSP, "U+200B"),
        (chr(0x200D), "U+200D"),
        (RLO, "U+202E"),
        (chr(0x2066), "U+2066"),
        (chr(0xFEFF), "U+FEFF"),
        (chr(0xAD), "U+00AD"),
        (PRIVATE, "U+E000"),
        (UNASSIGNED, "U+0378"),
        (LINE_SEPARATOR, "U+2028"),
        (chr(0x2029), "U+2029"),
        (chr(0xFFFF), "U+FFFF"),
    ],
)
@pytest.mark.parametrize("key", ["Criterion.name", "Criterion.definition"])
def test_disallowed_characters(
    problem_dict: dict[str, Any], key: str, char: str, name: str
) -> None:
    loc = put(problem_dict, key, f"月{char}租")
    assert issues(problem_dict) == [("P303", loc)]
    found = the(problem_dict, "P303")
    assert name in found.message and char not in found.message + found.fix


@pytest.mark.parametrize(
    "char", [" ", IDEOGRAPHIC_SPACE, chr(0xA0), "é", "😀", "𠀀", "①", "㎡", "—"]
)
def test_visible_characters_and_spaces_are_allowed(problem_dict: dict[str, Any], char: str) -> None:
    put(problem_dict, "Criterion.name", f"月{char}租")
    put(problem_dict, "Criterion.definition", f"每月{char}的租金")
    assert issues(problem_dict) == []


def test_carriage_return_in_a_multiline_text(problem_dict: dict[str, Any]) -> None:
    # 多行字段的换行只能是 \n。
    put(problem_dict, "ProblemFile.summary", "第一行\r\n第二行")
    assert issues(problem_dict) == [("P303", "summary")]
    assert "U+000D" in the(problem_dict, "P303").message


def test_several_bad_characters_are_one_finding(problem_dict: dict[str, Any]) -> None:
    put(problem_dict, "ProblemFile.summary", f"a{ZWSP}b{RLO}c\td{PRIVATE}e{ZWSP}")
    assert issues(problem_dict) == [("P303", "summary")]
    message = the(problem_dict, "P303").message
    assert "U+200B" in message and "U+202E" in message and "U+0009" in message


@pytest.mark.parametrize("key", SINGLE_LINE)
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_newline_in_a_single_line_text(
    problem_dict: dict[str, Any], key: str, newline: str
) -> None:
    loc = put(problem_dict, key, text_of(key, 5) + newline + "b")
    assert issues(problem_dict) == [("P304", loc)]


@pytest.mark.parametrize("key", MULTI_LINE)
def test_newline_in_a_multiline_text(problem_dict: dict[str, Any], key: str) -> None:
    put(problem_dict, key, "第一行\n第二行\n\n第四行")
    assert issues(problem_dict) == []


def test_a_text_can_break_several_rules_at_once(problem_dict: dict[str, Any]) -> None:
    put(problem_dict, "ProblemFile.title", "字" * 80 + "\n" + ZWSP)
    assert issues(problem_dict) == [("P302", "title"), ("P303", "title"), ("P304", "title")]


# ---- P401 准则的数量 ----


def test_no_criteria(problem_dict: dict[str, Any]) -> None:
    assert errors(with_criteria(problem_dict, 0)) == [("P401", "criteria")]


@pytest.mark.parametrize("count", [1, 2, 7, 10])
def test_criteria_within_the_limit(problem_dict: dict[str, Any], count: int) -> None:
    assert errors(with_criteria(problem_dict, count)) == []


def test_eleven_criteria(problem_dict: dict[str, Any]) -> None:
    assert issues(with_criteria(problem_dict, 11)) == [("P401", "criteria")]  # and no P901
    assert "11" in the(problem_dict, "P401").message


# ---- P402 档位的数量 ----


def set_levels(d: dict[str, Any], count: int) -> None:
    light(d)["levels"] = [{"id": f"l{i}", "label": f"第{i}档"} for i in range(count)]


@pytest.mark.parametrize("count", [0, 1, 8, 20])
def test_levels_outside_the_limit(problem_dict: dict[str, Any], count: int) -> None:
    # 重点检查的情况第 4 条：档位只有一个。
    set_levels(problem_dict, count)
    assert issues(problem_dict) == [("P402", "criteria.1.input.levels")]
    assert str(count) in the(problem_dict, "P402").message


@pytest.mark.parametrize("count", [2, 3, 7])
def test_levels_within_the_limit(problem_dict: dict[str, Any], count: int) -> None:
    set_levels(problem_dict, count)
    assert issues(problem_dict) == []


# ---- P403、P404 列表的数量 ----


def source(i: int) -> dict[str, Any]:
    return {"id": f"x{i}", "title": f"（虚构）资料 {i}", "accessed": "2026-11-01"}


def quote(i: int) -> dict[str, Any]:
    return {"source": "s1", "text": f"第 {i} 句。"}


def grow_constraints(d: dict[str, Any], count: int) -> None:
    d["criteria"] = [number_criterion(i) for i in range(10)]
    d["dependencies"] = []
    d["constraints"] = [
        {"criterion": f"num{i % 10}", "op": ">=", "prompt": "至少多少？", "reason": "底线。"}
        for i in range(count)
    ]


def grow_dependencies(d: dict[str, Any], count: int) -> None:
    d["criteria"] = [number_criterion(i) for i in range(10)]
    d["constraints"] = []
    pairs = [(a, b) for a in range(10) for b in range(a + 1, 10)]
    pairs.append((1, 0))  # the 46th can only repeat a pair
    d["dependencies"] = [
        {"criteria": [f"num{a}", f"num{b}"], "note": "有关联。"} for a, b in pairs[:count]
    ]


GROW: dict[str, tuple[str, Callable[[dict[str, Any], int], Any]]] = {
    "ProblemFile.sources": (
        "sources",
        lambda d, n: d.update(sources=d["sources"] + [source(i) for i in range(n - 1)]),
    ),
    "Scope.applies_to": (
        "scope.applies_to",
        lambda d, n: d["scope"].update(applies_to=[f"情况 {i}" for i in range(n)]),
    ),
    "Scope.not_for": (
        "scope.not_for",
        lambda d, n: d["scope"].update(not_for=[f"情况 {i}" for i in range(n)]),
    ),
    "Scope.assumptions": (
        "scope.assumptions",
        lambda d, n: d["scope"].update(assumptions=[f"假设 {i}" for i in range(n)]),
    ),
    "ProblemFile.constraints": ("constraints", grow_constraints),
    "ProblemFile.dependencies": ("dependencies", grow_dependencies),
    "ProblemFile.excluded": (
        "excluded",
        lambda d, n: d.update(
            excluded=[{"name": f"因素 {i}", "reason": "写不出取数方法。"} for i in range(n)]
        ),
    ),
    "Basis.quotes": (
        "criteria.0.input.good.basis.quotes",
        lambda d, n: rent(d)["good"]["basis"].update(quotes=[quote(i) for i in range(n)]),
    ),
}


def test_the_cases_cover_every_list_with_a_limit() -> None:
    assert set(GROW) == set(limits.COUNTS) - {"ProblemFile.criteria", "LevelsInput.levels"}


@pytest.mark.parametrize("key", sorted(GROW))
def test_list_of_exactly_the_limit(problem_dict: dict[str, Any], key: str) -> None:
    _, grow = GROW[key]
    grow(problem_dict, limits.COUNTS[key][1])
    assert errors(problem_dict) == []


@pytest.mark.parametrize("key", sorted(GROW))
def test_list_one_over_the_limit(problem_dict: dict[str, Any], key: str) -> None:
    loc, grow = GROW[key]
    limit = limits.COUNTS[key][1]
    grow(problem_dict, limit + 1)
    assert ("P403", loc) in errors(problem_dict)
    message = the(problem_dict, "P403").message
    assert str(limit) in message and str(limit + 1) in message
    if key not in ("ProblemFile.constraints", "ProblemFile.dependencies"):
        # 这两个列表超过上限时必然重复，另有 P704、P707。
        assert errors(problem_dict) == [("P403", loc)]


def test_applies_to_is_empty(problem_dict: dict[str, Any]) -> None:
    problem_dict["scope"]["applies_to"] = []
    assert issues(problem_dict) == [("P404", "scope.applies_to")]


def test_applies_to_with_one_item(problem_dict: dict[str, Any]) -> None:
    problem_dict["scope"]["applies_to"] = ["一个人住"]
    assert issues(problem_dict) == []


# ---- P501 数字的范围 ----


def number_setters() -> dict[str, Callable[[dict[str, Any], Any], Any]]:
    return {
        "criteria.0.input.bad.value": lambda d, v: rent(d)["bad"].update(value=v),
        "criteria.0.input.good.value": lambda d, v: rent(d)["good"].update(value=v),
        "criteria.0.input.typical.low": lambda d, v: rent(d)["typical"].update(low=v),
        "criteria.0.input.typical.high": lambda d, v: rent(d)["typical"].update(high=v),
    }


@pytest.mark.parametrize("loc", sorted(number_setters()))
@pytest.mark.parametrize(
    "value", [1.0000001e15, -1.0000001e15, 1e16, 1e300, float("inf"), -float("inf"), 10**15 + 1]
)
def test_number_out_of_range(problem_dict: dict[str, Any], loc: str, value: float) -> None:
    number_setters()[loc](problem_dict, value)
    assert ("P501", loc) in issues(problem_dict)
    assert [rule for rule, _ in issues(problem_dict)].count("P501") == 1


@pytest.mark.parametrize("value", [1e15, -1e15, 10**15, 0, -0.0, 1e-300, 0.1])
def test_number_at_the_edge_of_the_range(problem_dict: dict[str, Any], value: float) -> None:
    rent(problem_dict)["bad"]["value"] = value
    del rent(problem_dict)["typical"], problem_dict["constraints"]
    assert issues(problem_dict) == []


def test_version_is_a_number_too(problem_dict: dict[str, Any]) -> None:
    problem_dict["version"] = 10**15
    assert issues(problem_dict) == []
    problem_dict["version"] = 10**15 + 1
    assert issues(problem_dict) == [("P501", "version")]


def test_infinite_anchors_are_only_out_of_range(problem_dict: dict[str, Any]) -> None:
    # 两个参照值都读成了无穷大：报两条 P501，不再连带报"差和好相等"。
    rent(problem_dict)["bad"]["value"] = float("inf")
    rent(problem_dict)["good"]["value"] = float("inf")
    rent(problem_dict)["typical"]["low"] = float("inf")
    rent(problem_dict)["typical"]["high"] = float("inf")
    assert {rule for rule, _ in issues(problem_dict)} == {"P501"}


# ---- P502、P503 ----


@pytest.mark.parametrize(
    ("bad", "good"), [(70000, 70000), (70000, 70000.0), (0, -0.0), (1e15, 1e15)]
)
def test_bad_equals_good(problem_dict: dict[str, Any], bad: float, good: float) -> None:
    rent(problem_dict)["bad"]["value"] = bad
    rent(problem_dict)["good"]["value"] = good
    del rent(problem_dict)["typical"], problem_dict["constraints"]
    assert issues(problem_dict) == [("P502", "criteria.0.input")]


@pytest.mark.parametrize(("bad", "good"), [(70000, 70000.5), (0, 1e-9), (1, -1), (-5, -6)])
def test_bad_differs_from_good(problem_dict: dict[str, Any], bad: float, good: float) -> None:
    rent(problem_dict)["bad"]["value"] = bad
    rent(problem_dict)["good"]["value"] = good
    del rent(problem_dict)["typical"], problem_dict["constraints"]
    assert issues(problem_dict) == []


@pytest.mark.parametrize(("low", "high"), [(70000, 70000), (120000, 70000), (0, -0.0), (1, 0.999)])
def test_typical_range_is_not_a_range(
    problem_dict: dict[str, Any], low: float, high: float
) -> None:
    rent(problem_dict)["typical"].update(low=low, high=high)
    assert issues(problem_dict) == [("P503", "criteria.0.input.typical")]


@pytest.mark.parametrize(("low", "high"), [(70000, 70000.5), (-2, -1), (0, 1e-9)])
def test_typical_range(problem_dict: dict[str, Any], low: float, high: float) -> None:
    rent(problem_dict)["typical"].update(low=low, high=high)
    assert issues(problem_dict) == []


def test_typical_goes_low_to_high_whichever_end_is_good(problem_dict: dict[str, Any]) -> None:
    # 房租是越小越好，常见范围仍然是下限在前。
    assert rent(problem_dict)["good"]["value"] < rent(problem_dict)["bad"]["value"]
    assert rent(problem_dict)["typical"]["low"] < rent(problem_dict)["typical"]["high"]
    assert issues(problem_dict) == []


# ---- P601 引文指向的资料 ----


def test_quote_points_at_a_missing_source(problem_dict: dict[str, Any]) -> None:
    rent(problem_dict)["bad"]["basis"]["quotes"][0]["source"] = "s9"
    assert issues(problem_dict) == [("P601", "criteria.0.input.bad.basis.quotes.0.source")]
    found = the(problem_dict, "P601")
    assert '"s9"' in found.message and '"s1"' in found.fix


def test_quote_in_a_typical_range_points_at_a_missing_source(problem_dict: dict[str, Any]) -> None:
    rent(problem_dict)["typical"]["basis"]["quotes"][0]["source"] = "S1"  # ids are case-sensitive
    assert issues(problem_dict) == [("P601", "criteria.0.input.typical.basis.quotes.0.source")]


def test_quotes_without_any_sources(problem_dict: dict[str, Any]) -> None:
    problem_dict["sources"] = []
    assert issues(problem_dict) == [
        ("P601", "criteria.0.input.bad.basis.quotes.0.source"),
        ("P601", "criteria.0.input.typical.basis.quotes.0.source"),
        ("P905", "sources"),
    ]


# ---- P602 网址 ----


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.org/a",
        "example.org/rent",
        "www.example.org",
        "HTTP://EXAMPLE.ORG",
        "Https://example.org",
        " https://example.org",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "data:text/html,x",
        "//example.org",
        "http:/example.org",
        "",
    ],
)
def test_bad_url(problem_dict: dict[str, Any], url: str) -> None:
    problem_dict["sources"][0]["url"] = url
    assert issues(problem_dict) == [("P602", "sources.0.url")]


@pytest.mark.parametrize(
    "url", ["http://a", "https://example.org/a?b=c#d", "https://例子.测试/路径"]
)
def test_good_url(problem_dict: dict[str, Any], url: str) -> None:
    problem_dict["sources"][0]["url"] = url
    assert issues(problem_dict) == []


def test_a_source_needs_no_url(problem_dict: dict[str, Any]) -> None:
    del problem_dict["sources"][0]["url"]
    assert issues(problem_dict) == []


# ---- P603 日期 ----

BAD_DATES = [
    "2026/11/30",
    "2026-1-5",
    "20261130",
    "2026-11-31",
    "2026-02-29",  # 2026 is not a leap year
    "2100-02-29",  # nor is 2100
    "2026-13-01",
    "2026-00-10",
    "2026-11-00",
    "0000-01-01",
    "2026-11-30T00:00:00",
    " 2026-11-30",
    "2026-11-30\n",
    "２０２６-11-30",
    "2026年11月30日",
    "Nov 30, 2026",
    "",
]


@pytest.mark.parametrize("value", BAD_DATES)
def test_bad_writing_date(problem_dict: dict[str, Any], value: str) -> None:
    problem_dict["authoring"]["created"] = value
    assert issues(problem_dict) == [("P603", "authoring.created")]  # and no P604


@pytest.mark.parametrize("value", BAD_DATES)
def test_bad_access_date(problem_dict: dict[str, Any], value: str) -> None:
    problem_dict["sources"][0]["accessed"] = value
    assert issues(problem_dict) == [("P603", "sources.0.accessed")]


@pytest.mark.parametrize("value", ["2024-02-29", "2000-02-29", "2026-12-31", "9999-12-31"])
def test_real_dates(problem_dict: dict[str, Any], value: str) -> None:
    problem_dict["authoring"]["created"] = value
    problem_dict["sources"][0]["accessed"] = value
    assert issues(problem_dict) == []


# ---- P604 查阅日期不晚于写作日期 ----


def test_accessed_on_the_day_of_writing(problem_dict: dict[str, Any]) -> None:
    problem_dict["sources"][0]["accessed"] = problem_dict["authoring"]["created"]
    assert issues(problem_dict) == []


def test_accessed_after_writing(problem_dict: dict[str, Any]) -> None:
    problem_dict["authoring"]["created"] = "2026-11-30"
    problem_dict["sources"][0]["accessed"] = "2026-12-01"
    assert issues(problem_dict) == [("P604", "sources.0.accessed")]
    message = the(problem_dict, "P604").message
    assert "2026-12-01" in message and "2026-11-30" in message


def test_dates_compare_as_dates(problem_dict: dict[str, Any]) -> None:
    problem_dict["authoring"]["created"] = "2026-10-01"
    problem_dict["sources"][0]["accessed"] = "2026-09-30"
    assert issues(problem_dict) == []


# ---- P701 到 P704 硬约束 ----


def test_constraint_on_a_missing_criterion(problem_dict: dict[str, Any]) -> None:
    problem_dict["constraints"][0]["criterion"] = "price"
    assert issues(problem_dict) == [("P701", "constraints.0.criterion")]
    assert '"rent"' in the(problem_dict, "P701").fix  # names what can be pointed at


def test_constraint_on_a_levels_criterion(problem_dict: dict[str, Any]) -> None:
    problem_dict["constraints"][0]["criterion"] = "light"
    assert issues(problem_dict) == [("P702", "constraints.0.criterion")]


def test_constraint_against_the_direction_when_less_is_better(problem_dict: dict[str, Any]) -> None:
    problem_dict["constraints"][0]["op"] = ">="
    assert issues(problem_dict) == [("P703", "constraints.0.op")]
    assert '"<="' in the(problem_dict, "P703").fix


def test_constraint_against_the_direction_when_more_is_better(
    problem_dict: dict[str, Any],
) -> None:
    rent(problem_dict)["bad"]["value"], rent(problem_dict)["good"]["value"] = 70000, 110000
    assert issues(problem_dict) == [("P703", "constraints.0.op")]
    assert '">="' in the(problem_dict, "P703").fix
    problem_dict["constraints"][0]["op"] = ">="
    assert issues(problem_dict) == []


def test_two_constraints_on_one_criterion(problem_dict: dict[str, Any]) -> None:
    problem_dict["constraints"].append(copy.deepcopy(problem_dict["constraints"][0]))
    assert issues(problem_dict) == [("P704", "constraints.1.criterion")]


def test_one_constraint_per_criterion_is_fine(problem_dict: dict[str, Any]) -> None:
    problem_dict["criteria"].append(number_criterion(0))
    problem_dict["constraints"].append(
        {"criterion": "num0", "op": ">=", "prompt": "至少多少？", "reason": "底线。"}
    )
    assert issues(problem_dict) == []


# ---- P705 到 P707 关联 ----


def test_dependency_on_a_missing_criterion(problem_dict: dict[str, Any]) -> None:
    problem_dict["dependencies"][0]["criteria"] = ["rent", "size"]
    assert issues(problem_dict) == [("P705", "dependencies.0.criteria.1")]


def test_dependency_on_two_missing_criteria(problem_dict: dict[str, Any]) -> None:
    problem_dict["dependencies"][0]["criteria"] = ["area", "size"]
    assert issues(problem_dict) == [
        ("P705", "dependencies.0.criteria.0"),
        ("P705", "dependencies.0.criteria.1"),
    ]


def test_dependency_of_a_criterion_on_itself(problem_dict: dict[str, Any]) -> None:
    problem_dict["dependencies"][0]["criteria"] = ["rent", "rent"]
    assert issues(problem_dict) == [("P706", "dependencies.0.criteria")]


def test_the_same_pair_twice(problem_dict: dict[str, Any]) -> None:
    problem_dict["dependencies"].append(
        {"criteria": ["light", "rent"], "note": "反过来又写了一遍。"}
    )
    assert issues(problem_dict) == [("P707", "dependencies.1.criteria")]


def test_pairs_that_share_one_criterion_are_fine(problem_dict: dict[str, Any]) -> None:
    problem_dict["criteria"].append(levels_criterion(0))
    problem_dict["dependencies"].append({"criteria": ["rent", "extra0"], "note": "也有关联。"})
    assert issues(problem_dict) == []


# ---- 提醒 ----


@pytest.mark.parametrize("count", [1, 7])
def test_up_to_seven_criteria_no_reminder(problem_dict: dict[str, Any], count: int) -> None:
    assert issues(with_criteria(problem_dict, count)) == []


@pytest.mark.parametrize("count", [8, 10])
def test_more_than_seven_criteria(problem_dict: dict[str, Any], count: int) -> None:
    assert issues(with_criteria(problem_dict, count)) == [("P901", "criteria")]
    assert the(problem_dict, "P901").level == "warning"


def test_source_that_is_never_quoted(problem_dict: dict[str, Any]) -> None:
    problem_dict["sources"].append(source(0))
    assert issues(problem_dict) == [("P902", "sources.1")]


def test_source_quoted_only_for_a_typical_range_counts(problem_dict: dict[str, Any]) -> None:
    rent(problem_dict)["bad"]["basis"]["quotes"] = []
    assert issues(problem_dict) == []


@pytest.mark.parametrize("mutate", [lambda d: d.update(excluded=[]), lambda d: d.pop("excluded")])
def test_nothing_excluded(problem_dict: dict[str, Any], mutate: Mutation) -> None:
    mutate(problem_dict)
    assert issues(problem_dict) == [("P903", "excluded")]


def test_no_sources(problem_dict: dict[str, Any]) -> None:
    del problem_dict["sources"]
    rent(problem_dict)["bad"]["basis"]["quotes"] = []
    rent(problem_dict)["typical"]["basis"]["quotes"] = []
    assert issues(problem_dict) == [("P905", "sources")]  # and no P902


@pytest.mark.parametrize("word", zh.RANKING_WORDS)
def test_each_ranking_word(problem_dict: dict[str, Any], word: str) -> None:
    put(problem_dict, "Criterion.why", f"这一项{word}，别的都可以让步。")
    assert issues(problem_dict) == [("P904", "criteria.1.why")]
    found = the(problem_dict, "P904")
    assert found.level == "warning" and word in found.message and "误报" in found.message


@pytest.mark.parametrize("key", sorted(limits.KEYWORD_FIELDS))
def test_ranking_words_are_looked_for_in_each_explanatory_field(
    problem_dict: dict[str, Any], key: str
) -> None:
    loc = put(problem_dict, key, "这是最重要的一项，建议选它。")
    assert issues(problem_dict) == [("P904", loc)]


@pytest.mark.parametrize("key", sorted(set(limits.TEXTS) - limits.KEYWORD_FIELDS - {"Source.url"}))
def test_ranking_words_elsewhere_are_not_looked_for(problem_dict: dict[str, Any], key: str) -> None:
    text = "最重要的"
    put(problem_dict, key, text[: limits.TEXTS[key].max_len])
    assert "P904" not in [rule for rule, _ in issues(problem_dict)]


@pytest.mark.parametrize(
    "sentence",
    [
        "这一项很重要，因为租期内每个月都要付。",
        "重要的不是最低价，而是付得起。",
        "选房时不必首先看朝向。",
        "这是必须自己去现场看的一项。",
    ],
)
def test_sentences_that_should_not_be_flagged(problem_dict: dict[str, Any], sentence: str) -> None:
    put(problem_dict, "Criterion.why", sentence)
    assert issues(problem_dict) == []
