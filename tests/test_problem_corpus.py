"""The example files of the authoring kit and what the checker says about each.

The files under ``examples/invalid`` and ``examples/warnings`` are generated from the table
below: the two-criteria example of the design document with one thing changed. To rewrite
them after changing the table, run ``uv run pytest tests/test_problem_corpus.py
--update-corpus``. The three files under ``examples/valid`` are written by hand.
"""

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem import limits
from quanheng.problem.check import check_bytes, check_path, load_bytes
from quanheng.problem.model import LevelsInput, NumberInput
from quanheng.problem.rules import RULES

EXAMPLES = Path(__file__).parent.parent / "src" / "quanheng" / "problem" / "kit" / "examples"
SUFFIX = ".problem.json"
Pairs = list[tuple[str, str]]


def dump(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def rent(d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = d["criteria"][0]["input"]
    return result


def light(d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = d["criteria"][1]["input"]
    return result


class Text(str):
    """The whole text of a file, for what cannot be said by changing the data."""

    __slots__ = ()


def edit(old: str, new: str) -> Callable[[dict[str, Any]], Text]:
    """Change the text of the file rather than its data: for what is not valid JSON."""

    def make(d: dict[str, Any]) -> Text:
        text = dump(d)
        assert text.count(old) >= 1, old
        return Text(text.replace(old, new, 1))

    return make


EXTRA_CRITERIA = [
    ("walk", "到车站的步行时间", "分钟", 15, 3, "从楼门口走到最近的车站检票口的时间。"),
    ("age", "房龄", "年", 30, 5, "从建成到现在的年数。"),
    ("floor", "楼层", "层", 1, 5, "房间所在的楼层。"),
    ("closet", "收纳空间", "平方米", 0.5, 2, "壁橱和储物间的面积之和。"),
    ("shop", "到超市的步行时间", "分钟", 15, 3, "从楼门口走到最近的超市的时间。"),
    ("upfront", "初期费用", "日元", 400000, 150000, "签约时一次付清的押金、礼金和中介费之和。"),
    ("internet", "网速", "Mbps", 50, 500, "合同写明的下行速度。"),
    ("stove", "灶眼数", "个", 1, 3, "厨房里灶眼的个数。"),
    ("balcony", "阳台面积", "平方米", 0, 4, "阳台的面积。"),
]


def add_criteria(count: int) -> Callable[[dict[str, Any]], None]:
    def make(d: dict[str, Any]) -> None:
        for key, name, unit, bad, good, definition in EXTRA_CRITERIA[:count]:
            d["criteria"].append(
                {
                    "id": key,
                    "name": name,
                    "definition": definition,
                    "why": "住进去之后经常会碰到。",
                    "how_to_get": "看房源页面，或者去看房时自己确认。",
                    "input": {
                        "type": "number",
                        "unit": unit,
                        "bad": {"value": bad, "basis": {"reason": "候选房源里偏差的水平。"}},
                        "good": {"value": good, "basis": {"reason": "候选房源里偏好的水平。"}},
                    },
                }
            )

    return make


def level_scores(d: dict[str, Any]) -> None:
    for level, score in zip(light(d)["levels"], (0, 5, 10), strict=True):
        level["score"] = score


def chinese_identifier(d: dict[str, Any]) -> None:
    d["criteria"][1]["id"] = "采光"
    d["dependencies"][0]["criteria"] = ["rent", "采光"]


def four_quotes(d: dict[str, Any]) -> None:
    rent(d)["bad"]["basis"]["quotes"] = [
        {"source": "s1", "text": f"（虚构的第 {i} 句）一居室的月租金多在 7 万至 12 万日元之间。"}
        for i in range(1, 5)
    ]


def no_sources(d: dict[str, Any]) -> None:
    del d["sources"]
    del rent(d)["bad"]["basis"]["quotes"], rent(d)["typical"]["basis"]["quotes"]


def constraint_on_levels(d: dict[str, Any]) -> None:
    d["constraints"][0] = {
        "criterion": "light",
        "op": ">=",
        "prompt": "采光最低能接受哪一档？",
        "reason": "太暗的房子住不下去。",
    }


@dataclass(frozen=True)
class Case:
    name: str  # the file name without its suffix; it starts with the rule the file shows
    about: str  # what was changed in the base file
    make: Callable[[dict[str, Any]], Any]  # changes the base in place, or returns the text
    expected: Pairs  # every finding the checker must report, in order


DEEP = "[" * limits.MAX_DEPTH + "]" * limits.MAX_DEPTH
LONG_NUMBER = "70000." + "0" * 27 + "1"
HALF_AN_EMOJI = "\\ud83c"
ZERO_WIDTH_SPACE = "\\u200b"

INVALID = [
    # ---- 读取 ----
    Case(
        "P003-markdown-fence",
        "整份文件包在 Markdown 的代码块（```json … ```）里。",
        lambda d: Text("```json\n" + dump(d) + "```\n"),
        [("P003", "")],
    ),
    Case(
        "P003-comment",
        "version 那一行的后面写了 // 注释。",
        edit('"version": 1,', '"version": 1, // 第一版'),
        [("P003", "")],
    ),
    Case(
        "P003-trailing-comma",
        "最外层最后一项的后面多了一个逗号。",
        lambda d: Text(dump(d).removesuffix("]\n}\n") + "],\n}\n"),
        [("P003", "")],
    ),
    Case(
        "P003-single-quotes",
        "kind 这一项的键和值用了单引号。",
        edit('"kind": "problem"', "'kind': 'problem'"),
        [("P003", "")],
    ),
    Case(
        "P003-nan",
        '"差"的参照值写成了 NaN。',
        edit('"value": 110000', '"value": NaN'),
        [("P003", "")],
    ),
    Case(
        "P003-truncated",
        "文件没有写完，在 constraints 之前就断了。",
        lambda d: Text(dump(d)[: dump(d).index('"constraints"')]),
        [("P003", "")],
    ),
    Case(
        "P004-list-at-top",
        "整个对象外面多包了一层 [ ]。",
        lambda d: Text("[\n" + dump(d).rstrip("\n") + "\n]\n"),
        [("P004", "")],
    ),
    Case(
        "P005-duplicate-key",
        "最外层写了两个 title。",
        edit('"language": "zh-CN",', '"language": "zh-CN",\n  "title": "租哪套房子？",'),
        [("P005", "title")],
    ),
    Case(
        "P006-too-deep",
        f"多了一个 notes，里面套了 {limits.MAX_DEPTH} 层列表，比上限多一层。",
        edit('"version": 1,', f'"version": 1,\n  "notes": {DEEP},'),
        [("P006", "")],
    ),
    Case(
        "P007-long-number",
        f'"好"的参照值写了 {len(LONG_NUMBER)} 个字符。',
        edit('"value": 70000', f'"value": {LONG_NUMBER}'),
        [("P007", "")],
    ),
    Case(
        "P008-lone-surrogate",
        "title 里有半个表情符号：只写了一对代理字符里的前一个。",
        edit('"title": "', f'"title": "{HALF_AN_EMOJI}'),
        [("P008", "title")],
    ),
    Case("P009-empty", "文件是空的，一个字节也没有。", lambda d: Text(""), [("P009", "")]),
    # ---- 结构 ----
    Case(
        "P101-decision-kind",
        'kind 写成了决策文件的 "choice"。',
        lambda d: d.update(kind="choice"),
        [("P101", "kind")],
    ),
    Case(
        "P102-version-as-number",
        "spec_version 写成了数字 1.0，没有加引号。",
        lambda d: d.update(spec_version=1.0),
        [("P102", "spec_version")],
    ),
    Case(
        "P103-newer-version",
        'spec_version 写成了校验器还不认识的 "2.0"。',
        lambda d: d.update(spec_version="2.0"),
        [("P103", "spec_version")],
    ),
    Case(
        "P104-missing-how-to-get",
        "第一条准则没有 how_to_get。",
        lambda d: d["criteria"][0].pop("how_to_get"),
        [("P104", "criteria.0.how_to_get")],
    ),
    Case(
        "P104-missing-basis",
        '"好"的参照值只有数字，没有依据。',
        lambda d: rent(d)["good"].pop("basis"),
        [("P104", "criteria.0.input.good.basis")],
    ),
    Case(
        "P105-weights",
        "最外层多了 weights，替使用者给了权重。",
        lambda d: d.update(weights={"rent": 60, "light": 40}),
        [("P105", "weights")],
    ),
    Case(
        "P105-level-scores",
        "每个档位都带了 score。",
        level_scores,
        [("P105", f"criteria.1.input.levels.{i}.score") for i in range(3)],
    ),
    Case(
        "P105-valid-range",
        "数值输入多了 min 和 max，想规定使用者能填的范围。",
        lambda d: rent(d).update(min=0, max=300000),
        [("P105", "criteria.0.input.max"), ("P105", "criteria.0.input.min")],
    ),
    Case(
        "P105-recommendation",
        "最外层多了 recommendation，替使用者做了推荐。",
        lambda d: d.update(recommendation="房租低的那套通常更合适。"),
        [("P105", "recommendation")],
    ),
    Case(
        "P106-number-as-string",
        '"差"的参照值加了引号，成了字符串。',
        lambda d: rent(d)["bad"].update(value="110000"),
        [("P106", "criteria.0.input.bad.value")],
    ),
    Case(
        "P106-null",
        "不需要的 typical 写成了 null，而不是省略。",
        lambda d: rent(d).update(typical=None),
        [("P106", "criteria.0.input.typical")],
    ),
    Case(
        "P106-string-for-list",
        "applies_to 只有一项，就直接写成了字符串。",
        lambda d: d["scope"].update(applies_to="一个人住"),
        [("P106", "scope.applies_to")],
    ),
    Case(
        "P107-yes-no-input",
        '把"是或否"写成了规范里没有的输入方式 boolean。',
        lambda d: d["criteria"][1].update(input={"type": "boolean"}),
        [("P107", "criteria.1.input.type")],
    ),
    Case(
        "P107-language",
        'language 写成了 "en-US"。',
        lambda d: d.update(language="en-US"),
        [("P107", "language")],
    ),
    # ---- 内容：标识 ----
    Case(
        "P201-id-with-spaces",
        "id 里有大写字母和空格。",
        lambda d: d.update(id="Rent One Room Tokyo"),
        [("P201", "id")],
    ),
    Case(
        "P202-version-zero",
        "version 写成了 0。",
        lambda d: d.update(version=0),
        [("P202", "version")],
    ),
    Case(
        "P203-chinese-identifier",
        "第二条准则的标识写成了中文（关联里也跟着写了中文）。",
        chinese_identifier,
        [("P203", "criteria.1.id")],
    ),
    Case(
        "P204-duplicate-level-id",
        "同一条准则里有两个档位的标识都是 dark。",
        lambda d: light(d)["levels"][2].update(id="dark"),
        [("P204", "criteria.1.input.levels.2.id")],
    ),
    Case(
        "P205-duplicate-name",
        '两条准则的名称都是"房租"。',
        lambda d: d["criteria"][1].update(name="房租"),
        [("P205", "criteria.1.name")],
    ),
    # ---- 内容：文字 ----
    Case(
        "P301-blank-definition",
        "第一条准则的 definition 只有一个空格。",
        lambda d: d["criteria"][0].update(definition=" "),
        [("P301", "criteria.0.definition")],
    ),
    Case(
        "P302-name-too-long",
        "准则的名称超过了 20 个字符：把定义写进了名称。",
        lambda d: d["criteria"][0].update(name="每月固定付给房东的全部费用，含租金和管理费"),
        [("P302", "criteria.0.name")],
    ),
    Case(
        "P303-zero-width-space",
        "summary 里有一个零宽空格（在文件里写成转义，否则看不见）。",
        edit("比较几套", f"比较{ZERO_WIDTH_SPACE}几套"),
        [("P303", "summary")],
    ),
    Case(
        "P303-tab",
        "options.guidance 里有一个制表符。",
        lambda d: d["options"].update(guidance="每个候选是一套房子：\t用小区名命名。"),
        [("P303", "options.guidance")],
    ),
    Case(
        "P304-newline-in-name",
        "准则的名称是单行字段，里面换了行。",
        lambda d: d["criteria"][0].update(name="房租\n（含管理费）"),
        [("P304", "criteria.0.name")],
    ),
    # ---- 内容：数量 ----
    Case("P401-eleven-criteria", "有 11 条准则。", add_criteria(9), [("P401", "criteria")]),
    Case(
        "P402-one-level",
        "分档准则只有一个档位。",
        lambda d: light(d).update(levels=[{"id": "ok", "label": "采光可以接受"}]),
        [("P402", "criteria.1.input.levels")],
    ),
    Case(
        "P403-four-quotes",
        "一条依据带了 4 条引文，最多 3 条。",
        four_quotes,
        [("P403", "criteria.0.input.bad.basis.quotes")],
    ),
    Case(
        "P404-empty-applies-to",
        "applies_to 是空列表。",
        lambda d: d["scope"].update(applies_to=[]),
        [("P404", "scope.applies_to")],
    ),
    # ---- 内容：数字 ----
    Case(
        "P501-number-too-large",
        '"差"的参照值是 10 的 16 次方。',
        lambda d: rent(d)["bad"].update(value=1e16),
        [("P501", "criteria.0.input.bad.value")],
    ),
    Case(
        "P502-same-anchors",
        '"差"和"好"都是 70000。',
        lambda d: rent(d)["bad"].update(value=70000),
        [("P502", "criteria.0.input")],
    ),
    Case(
        "P503-typical-reversed",
        '常见范围按"从差到好"写了，下限比上限大。',
        lambda d: rent(d)["typical"].update(low=120000, high=70000),
        [("P503", "criteria.0.input.typical")],
    ),
    # ---- 内容：资料和引文 ----
    Case(
        "P601-unknown-source",
        "引文指向资料清单里没有的 s9。",
        lambda d: rent(d)["bad"]["basis"]["quotes"][0].update(source="s9"),
        [("P601", "criteria.0.input.bad.basis.quotes.0.source")],
    ),
    Case(
        "P602-url-without-scheme",
        "网址没有写 https://。",
        lambda d: d["sources"][0].update(url="www.example.org/rent-2026"),
        [("P602", "sources.0.url")],
    ),
    Case(
        "P603-date-format",
        "写作日期用了斜线。",
        lambda d: d["authoring"].update(created="2026/11/30"),
        [("P603", "authoring.created")],
    ),
    Case(
        "P603-no-such-date",
        "查阅日期是 2 月 30 日。",
        lambda d: d["sources"][0].update(accessed="2026-02-30"),
        [("P603", "sources.0.accessed")],
    ),
    Case(
        "P604-accessed-after-created",
        "资料的查阅日期比写作日期晚。",
        lambda d: d["sources"][0].update(accessed="2026-12-05"),
        [("P604", "sources.0.accessed")],
    ),
    # ---- 内容：引用关系 ----
    Case(
        "P701-constraint-unknown-criterion",
        "硬约束指向不存在的准则 price。",
        lambda d: d["constraints"][0].update(criterion="price"),
        [("P701", "constraints.0.criterion")],
    ),
    Case(
        "P702-constraint-on-levels",
        "硬约束加在了分档准则上。",
        constraint_on_levels,
        [("P702", "constraints.0.criterion")],
    ),
    Case(
        "P703-constraint-wrong-direction",
        '房租越低越好，硬约束却写成了 ">="。',
        lambda d: d["constraints"][0].update(op=">="),
        [("P703", "constraints.0.op")],
    ),
    Case(
        "P704-two-constraints",
        "同一条准则上有两条硬约束。",
        lambda d: d["constraints"].append(
            {
                "criterion": "rent",
                "op": "<=",
                "prompt": "房租占收入的比例最高到多少？",
                "reason": "房租太高会挤占别的开支。",
            }
        ),
        [("P704", "constraints.1.criterion")],
    ),
    Case(
        "P705-dependency-unknown-criterion",
        "关联指向不存在的准则 size。",
        lambda d: d["dependencies"][0].update(criteria=["rent", "size"]),
        [("P705", "dependencies.0.criteria.1")],
    ),
    Case(
        "P706-dependency-on-itself",
        "关联的两头是同一条准则。",
        lambda d: d["dependencies"][0].update(criteria=["rent", "rent"]),
        [("P706", "dependencies.0.criteria")],
    ),
    Case(
        "P707-same-pair-twice",
        "同一对准则写了两条关联，只是顺序反过来。",
        lambda d: d["dependencies"].append(
            {"criteria": ["light", "rent"], "note": "房租高的房子采光通常更好。"}
        ),
        [("P707", "dependencies.1.criteria")],
    ),
]

WARNINGS = [
    Case("P901-ten-criteria", "有 10 条准则。", add_criteria(8), [("P901", "criteria")]),
    Case(
        "P902-unused-source",
        "资料清单里的 s2 没有被任何引文引用。",
        lambda d: d["sources"].append(
            {"id": "s2", "title": "（虚构）租房注意事项", "accessed": "2026-11-29"}
        ),
        [("P902", "sources.1")],
    ),
    Case(
        "P903-nothing-excluded",
        "没有写 excluded。",
        lambda d: d.pop("excluded"),
        [("P903", "excluded")],
    ),
    Case(
        "P904-ranking-words",
        '"为什么要比"里替使用者排了序，还给了推荐。',
        lambda d: d["criteria"][0].update(why="房租是最重要的一项，建议选最便宜的那套。"),
        [("P904", "criteria.0.why")],
    ),
    Case("P905-no-sources", "没有资料，也没有引文。", no_sources, [("P905", "sources")]),
]

GROUPS = {"invalid": INVALID, "warnings": WARNINGS}


def generated(cases: list[Case], base: dict[str, Any]) -> dict[str, bytes]:
    """Every file of one directory, as the table says it should be."""
    files: dict[str, bytes] = {}
    expected: dict[str, Any] = {}
    for case in cases:
        data = copy.deepcopy(base)
        made = case.make(data)
        text = made if isinstance(made, Text) else dump(data)
        files[case.name + SUFFIX] = text.encode("utf-8")
        expected[case.name + SUFFIX] = {
            "about": case.about,
            "findings": [{"rule": rule, "loc": loc} for rule, loc in case.expected],
        }
    files["expected.json"] = expected_text(expected).encode("utf-8")
    return files


def expected_text(expected: dict[str, Any]) -> str:
    """The list of expected findings as JSON, one finding per line so it reads as a table."""
    entries = []
    for name, entry in sorted(expected.items()):
        findings = ",\n".join(
            "      " + json.dumps(found, ensure_ascii=False) for found in entry["findings"]
        )
        entries.append(
            f"  {json.dumps(name)}: {{\n"
            f'    "about": {json.dumps(entry["about"], ensure_ascii=False)},\n'
            f'    "findings": [\n{findings}\n    ]\n'
            "  }"
        )
    return "{\n" + ",\n".join(entries) + "\n}\n"


def pairs(data: bytes) -> Pairs:
    return [(f.rule, f.loc) for f in check_bytes(data).findings]


def listed(group: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads((EXAMPLES / group / "expected.json").read_bytes())
    return result


# ---- 生成的文件和表一致 ----


@pytest.mark.parametrize("group", sorted(GROUPS))
def test_files_are_what_the_table_generates(
    group: str, problem_dict: dict[str, Any], request: pytest.FixtureRequest
) -> None:
    directory = EXAMPLES / group
    files = generated(GROUPS[group], problem_dict)
    if request.config.getoption("--update-corpus"):
        directory.mkdir(parents=True, exist_ok=True)
        for stale in directory.iterdir():
            if stale.name not in files:
                stale.unlink()
        for name, data in files.items():
            (directory / name).write_bytes(data)
    assert sorted(p.name for p in directory.iterdir()) == sorted(files)
    for name, data in files.items():
        assert (directory / name).read_bytes() == data, name


def test_names_are_unique_and_start_with_their_rule() -> None:
    names = [case.name for cases in GROUPS.values() for case in cases]
    assert len(names) == len(set(names))
    for cases in GROUPS.values():
        for case in cases:
            assert case.name[:4] in RULES and case.name[4] == "-"
            assert case.name[:4] in {rule for rule, _ in case.expected}, case.name
            assert case.about.strip()


# ---- 每份示例的发现和预期完全相同 ----


@pytest.mark.parametrize("case", INVALID, ids=[case.name for case in INVALID])
def test_invalid_example(case: Case) -> None:
    path = EXAMPLES / "invalid" / (case.name + SUFFIX)
    report = check_path(path)
    expected = listed("invalid")[path.name]["findings"]
    assert [{"rule": f.rule, "loc": f.loc} for f in report.findings] == expected
    assert [(f.rule, f.loc) for f in report.findings] == case.expected
    assert not report.ok and all(f.level == "error" for f in report.findings)
    assert load_bytes(path.read_bytes())[0] is None


@pytest.mark.parametrize("case", WARNINGS, ids=[case.name for case in WARNINGS])
def test_warning_example(case: Case) -> None:
    path = EXAMPLES / "warnings" / (case.name + SUFFIX)
    report = check_path(path)
    expected = listed("warnings")[path.name]["findings"]
    assert [{"rule": f.rule, "loc": f.loc} for f in report.findings] == expected
    assert report.ok and all(f.level == "warning" for f in report.findings)


def test_one_change_gives_one_kind_of_finding() -> None:
    # 每份示例只示范一条规则，没有连带出来的别的发现。
    for cases in GROUPS.values():
        for case in cases:
            assert {rule for rule, _ in case.expected} == {case.name[:4]}, case.name


# ---- 每条规则都有示例 ----


def test_rules_that_cannot_be_kept_as_text_files() -> None:
    assert pairs(b'{"title": "\xe7\xa7\x9f\xff"}') == [("P001", "")]
    assert pairs(b" " * (limits.MAX_BYTES + 1)) == [("P002", "")]


def test_every_error_rule_has_an_example() -> None:
    shown = {case.name[:4] for case in INVALID}
    # P001 和 P002 没法存成文本文件，由上一个测试现场构造；
    # P000 是校验器自己出错，不是文件能触发的（见 test_problem_check.py）。
    shown |= {"P000", "P001", "P002"}
    assert shown == {rule.id for rule in RULES.values() if rule.level == "error"}


def test_every_warning_rule_has_an_example() -> None:
    shown = {case.name[:4] for case in WARNINGS}
    assert shown == {rule.id for rule in RULES.values() if rule.level == "warning"}


# ---- 合规的示例 ----

VALID = sorted((EXAMPLES / "valid").glob("*" + SUFFIX))


def test_the_valid_examples_are_the_three_planned() -> None:
    assert [path.name.removesuffix(SUFFIX) for path in VALID] == [
        "buy-a-laptop",
        "buy-a-used-phone",
        "rent-one-room-tokyo",
    ]
    assert sorted(p.name for p in EXAMPLES.iterdir()) == ["invalid", "valid", "warnings"]
    assert len(list((EXAMPLES / "valid").iterdir())) == 3


@pytest.mark.parametrize("path", VALID, ids=[path.name for path in VALID])
def test_valid_example_has_no_findings_at_all(path: Path) -> None:
    # 提醒也不能有。
    problem, report = load_bytes(path.read_bytes())
    assert report.findings == [] and problem is not None
    assert problem.id == path.name.removesuffix(SUFFIX)
    assert check_path(path).findings == []


def loaded(name: str) -> Any:
    problem, _ = load_bytes((EXAMPLES / "valid" / (name + SUFFIX)).read_bytes())
    assert problem is not None
    return problem


def test_what_each_valid_example_shows(problem_dict: dict[str, Any]) -> None:
    # 设计里的租房示例扩充到 5 条准则，原来的两条一字不差。
    rent_problem = loaded("rent-one-room-tokyo")
    assert len(rent_problem.criteria) == 5
    raw = json.loads((EXAMPLES / "valid" / ("rent-one-room-tokyo" + SUFFIX)).read_bytes())
    by_id = {criterion["id"]: criterion for criterion in raw["criteria"]}
    assert [by_id["rent"], by_id["light"]] == problem_dict["criteria"]

    # 全部是数值准则。
    laptop = loaded("buy-a-laptop")
    assert all(isinstance(c.input, NumberInput) for c in laptop.criteria)
    assert any(source.url is None for source in laptop.sources)

    # 7 条准则（再多就有提醒），其中一条有 7 个档位（上限）。
    phone = loaded("buy-a-used-phone")
    assert len(phone.criteria) == limits.WARN_CRITERIA_ABOVE
    sizes = [len(c.input.levels) for c in phone.criteria if isinstance(c.input, LevelsInput)]
    assert max(sizes) == limits.COUNTS["LevelsInput.levels"][1]


def every_example() -> list[Path]:
    return sorted(EXAMPLES.rglob("*" + SUFFIX))


def test_made_up_sources_say_so() -> None:
    # 示例里的资料都是虚构的：标题里写明，网址用保留给示例的域名。
    seen = 0
    for path in every_example():
        try:
            data = json.loads(path.read_bytes())
        except ValueError:
            continue
        for source in data.get("sources", []) if isinstance(data, dict) else []:
            seen += 1
            assert source["title"].startswith("（虚构）"), path.name
            if "publisher" in source:
                assert source["publisher"].startswith("（虚构）"), path.name
            if source.get("url", "").startswith("http"):
                assert source["url"].startswith("https://example.org/"), path.name
    assert seen > 50


def test_example_files_end_with_one_newline_and_use_lf() -> None:
    for path in every_example():
        data = path.read_bytes()
        assert b"\r" not in data, path.name
        if data and not path.name.startswith("P003-truncated"):
            assert data.endswith(b"\n") and not data.endswith(b"\n\n"), path.name


# ---- 上限同时取到时仍然合规 ----


def at_the_limits(kind: str, char: str = "x") -> dict[str, Any]:
    """A file with every list as long and every text as long as the rules allow."""

    def text(key: str, tag: str = "") -> str:
        limit = limits.TEXTS[key].max_len
        return (tag + char * limit)[:limit]

    counts = {key: high for key, (_, high) in limits.COUNTS.items()}
    sources = [
        {
            "id": f"s{i}",
            "title": text("Source.title"),
            "url": ("https://" + "a" * 500)[:500],
            "publisher": text("Source.publisher"),
            "accessed": "2026-11-30",
        }
        for i in range(counts["ProblemFile.sources"])
    ]

    def basis(start: int) -> dict[str, Any]:
        quotes = [
            {"source": f"s{(start + j) % len(sources)}", "text": text("Quote.text")}
            for j in range(counts["Basis.quotes"])
        ]
        return {"reason": text("Basis.reason"), "quotes": quotes}

    def number(i: int) -> dict[str, Any]:
        return {
            "type": "number",
            "unit": text("NumberInput.unit"),
            "bad": {"value": -limits.MAX_ABS_NUMBER, "basis": basis(9 * i)},
            "good": {"value": limits.MAX_ABS_NUMBER, "basis": basis(9 * i + 3)},
            "typical": {
                "low": -limits.MAX_ABS_NUMBER,
                "high": limits.MAX_ABS_NUMBER,
                "basis": basis(9 * i + 6),
            },
            "usually_uncertain": True,
        }

    def levels() -> dict[str, Any]:
        return {
            "type": "levels",
            "levels": [
                {
                    "id": f"{j}".rjust(limits.IDENTIFIER_MAX, "l"),
                    "label": text("Level.label", f"{j}"),
                    "description": text("Level.description"),
                }
                for j in range(counts["LevelsInput.levels"])
            ],
        }

    count = counts["ProblemFile.criteria"]
    ids = [f"{i}".rjust(limits.IDENTIFIER_MAX, "c") for i in range(count)]
    criteria = [
        {
            "id": ids[i],
            "name": text("Criterion.name", f"{i}"),
            "definition": text("Criterion.definition"),
            "why": text("Criterion.why"),
            "how_to_get": text("Criterion.how_to_get"),
            "input": number(i) if kind == "number" else levels(),
        }
        for i in range(count)
    ]
    both = [(a, b) for a in range(count) for b in range(a + 1, count)]
    return {
        "kind": "problem",
        "spec_version": limits.SPEC_VERSION,
        "model": "choice",
        "id": "a" * limits.PROBLEM_ID_MAX,
        "version": 10**15,
        "language": "zh-CN",
        "title": text("ProblemFile.title"),
        "summary": text("ProblemFile.summary"),
        "scope": {
            key: [text(f"Scope.{key}")] * counts[f"Scope.{key}"]
            for key in ("applies_to", "not_for", "assumptions")
        },
        "authoring": {"author": text("Authoring.author"), "created": "2026-11-30"},
        "sources": sources,
        "options": {"noun": text("Options.noun"), "guidance": text("Options.guidance")},
        "criteria": criteria,
        "constraints": [
            {
                "criterion": ids[i],
                "op": ">=",
                "prompt": text("Constraint.prompt"),
                "reason": text("Constraint.reason"),
            }
            for i in range(counts["ProblemFile.constraints"] if kind == "number" else 0)
        ],
        "dependencies": [
            {"criteria": [ids[a], ids[b]], "note": text("Dependency.note")} for a, b in both
        ],
        "excluded": [
            {"name": text("Excluded.name"), "reason": text("Excluded.reason")}
            for _ in range(counts["ProblemFile.excluded"])
        ],
    }


@pytest.mark.parametrize("kind", ["number", "levels"])
def test_a_file_at_every_limit_at_once_has_no_errors(kind: str) -> None:
    # 各项上限同时取到（准则全是数值的，或者全是分档的），仍然是一份合规的文件。
    data = at_the_limits(kind)
    assert len(data["dependencies"]) == limits.COUNTS["ProblemFile.dependencies"][1]
    encoded = dump(data).encode("utf-8")
    assert len(encoded) <= limits.MAX_BYTES
    report = check_bytes(encoded)
    assert report.ok, report.errors[:3]
    assert {f.rule for f in report.findings} <= {"P901", "P902"}


def test_one_more_of_anything_at_the_limits_is_an_error() -> None:
    data = at_the_limits("number")
    data["excluded"].append(data["excluded"][0])
    assert ("P403", "excluded") in pairs(dump(data).encode("utf-8"))


def test_the_size_limit_binds_before_the_others_for_chinese_text() -> None:
    # 中文在 UTF-8 里每个字三个字节：所有文字都写满时，先撞上的是文件大小的上限。
    encoded = dump(at_the_limits("number", "字")).encode("utf-8")
    assert len(encoded) > limits.MAX_BYTES
    assert pairs(encoded) == [("P002", "")]
