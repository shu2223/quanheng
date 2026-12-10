import json
import re
import unicodedata
from pathlib import Path

import pytest
from pydantic import ValidationError

from quanheng.problem import chars, limits, zh
from quanheng.problem.rules import RULES, Finding, Report, Rule, finding, loc_text

SNAPSHOT = Path(__file__).parent / "data" / "problem-rules-1.json"

# The rule table of the plan (docs/superpowers/plans/2026-11-30-problem-files.md), id -> level.
PLAN_TABLE = {
    **{f"P00{i}": "error" for i in range(10)},
    **{f"P10{i}": "error" for i in range(1, 8)},
    **{f"P20{i}": "error" for i in range(1, 6)},
    **{f"P30{i}": "error" for i in range(1, 5)},
    **{f"P40{i}": "error" for i in range(1, 5)},
    **{f"P50{i}": "error" for i in range(1, 4)},
    **{f"P60{i}": "error" for i in range(1, 5)},
    **{f"P70{i}": "error" for i in range(1, 8)},
    **{f"P90{i}": "warning" for i in range(1, 6)},
}


def test_ids_are_well_formed_and_texts_are_filled() -> None:
    for key, rule in RULES.items():
        assert isinstance(rule, Rule)
        assert key == rule.id and re.fullmatch(r"P[0-9]{3}", rule.id)
        assert rule.statement.strip() and rule.reason.strip()
        assert "{" not in rule.statement and "{" not in rule.reason  # every placeholder filled


def test_registry_is_exactly_the_plan_table() -> None:
    from quanheng.problem import zh as problem_zh
    from quanheng.problem.rules import RULE_IDS

    assert {rule.id: rule.level for rule in RULES.values()} == PLAN_TABLE
    assert set(problem_zh.RULE_TEXT) == set(RULE_IDS)
    assert list(RULES) == list(RULE_IDS)


def test_phase_follows_the_number() -> None:
    for rule in RULES.values():
        expected = {"0": "reading", "1": "structure"}.get(rule.id[1], "content")
        assert rule.phase == expected, rule.id


def test_only_content_rules_can_be_warnings() -> None:
    for rule in RULES.values():
        assert (rule.level == "warning") == rule.id.startswith("P9"), rule.id


def test_error_rules_match_the_snapshot() -> None:
    # 快照只能在升主版本时改（设计 7.5）：同一个主版本内，已经合规的文件永远合规。
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["spec_major"] == limits.SPEC_MAJOR
    errors = sorted(rule.id for rule in RULES.values() if rule.level == "error")
    assert errors == snapshot["error_rules"]


def test_rules_are_frozen() -> None:
    with pytest.raises(AttributeError):
        RULES["P001"].level = "warning"  # type: ignore[misc]


def test_finding_takes_its_level_from_the_registry() -> None:
    f = finding("P601", "criteria.0.input.bad.basis.quotes.0.source", "说明", "改法")
    assert f == Finding(
        rule="P601",
        level="error",
        loc="criteria.0.input.bad.basis.quotes.0.source",
        message="说明",
        fix="改法",
    )
    assert finding("P903", "excluded", "说明", "改法").level == "warning"
    with pytest.raises(KeyError):
        finding("P999", "", "说明", "改法")


def test_finding_allows_no_extra_fields() -> None:
    with pytest.raises(ValidationError):
        Finding.model_validate(
            {"rule": "P001", "level": "error", "loc": "", "message": "m", "fix": "f", "x": 1}
        )


def test_report_is_ok_without_errors() -> None:
    warning = finding("P903", "excluded", "说明", "改法")
    error = finding("P401", "criteria", "说明", "改法")
    assert Report(findings=[]).ok
    assert Report(findings=[warning]).ok
    assert not Report(findings=[warning, error]).ok
    assert Report(findings=[warning, error]).errors == [error]
    assert Report(findings=[warning, error]).warnings == [warning]


def test_report_round_trips_through_json() -> None:
    report = Report(findings=[finding("P903", "excluded", "说明", "改法")])
    assert Report.model_validate_json(report.model_dump_json()) == report


# ---- 位置的写法 ----


def test_loc_text_joins_with_dots() -> None:
    assert loc_text(()) == ""
    assert loc_text(("criteria", 0, "input", "bad")) == "criteria.0.input.bad"


def test_loc_text_quotes_keys_that_are_not_plain() -> None:
    # 键来自不可信的文件：带点、空白、看不见的字符或者太长的键要加引号并转义。
    assert loc_text(("a.b",)) == '"a.b"'
    assert loc_text(("criteria", 0, "名称")) == 'criteria.0."名称"'
    assert loc_text(("x\U0000200by",)) == '"x\\u200By"'
    assert loc_text(("k" * 200,)) == '"' + "k" * 40 + '…"'
    assert loc_text(("",)) == '""'


# ---- 上限 ----


def test_global_limits_are_the_ones_in_the_plan() -> None:
    assert limits.MAX_BYTES == 262_144
    assert limits.MAX_DEPTH == 32
    assert limits.MAX_NUMBER_CHARS == 32
    assert limits.MAX_ABS_NUMBER == 1e15
    assert (limits.PROBLEM_ID_MIN, limits.PROBLEM_ID_MAX) == (3, 64)
    assert limits.IDENTIFIER_MAX == 32
    assert limits.WARN_CRITERIA_ABOVE == 7


def test_text_limits_are_the_field_table_of_the_plan() -> None:
    single = {
        "ProblemFile.title": 80,
        "Scope.applies_to": 120,
        "Scope.not_for": 120,
        "Scope.assumptions": 120,
        "Authoring.author": 100,
        "Options.noun": 10,
        "Source.title": 200,
        "Source.url": 500,
        "Source.publisher": 100,
        "Criterion.name": 20,
        "NumberInput.unit": 20,
        "Level.label": 20,
        "Constraint.prompt": 100,
        "Excluded.name": 40,
    }
    multi = {
        "ProblemFile.summary": 400,
        "Options.guidance": 400,
        "Criterion.definition": 400,
        "Criterion.why": 400,
        "Criterion.how_to_get": 400,
        "Level.description": 200,
        "Basis.reason": 400,
        "Quote.text": 500,
        "Constraint.reason": 300,
        "Dependency.note": 300,
        "Excluded.reason": 300,
    }
    assert {k: t.max_len for k, t in limits.TEXTS.items() if not t.multiline} == single
    assert {k: t.max_len for k, t in limits.TEXTS.items() if t.multiline} == multi
    optional = {k for k, t in limits.TEXTS.items() if not t.required}
    assert optional == {"Source.url", "Source.publisher", "NumberInput.unit", "Level.description"}


def test_count_limits_are_the_field_table_of_the_plan() -> None:
    assert limits.COUNTS == {
        "ProblemFile.criteria": (1, 10),
        "LevelsInput.levels": (2, 7),
        "Scope.applies_to": (1, 10),
        "Scope.not_for": (0, 10),
        "Scope.assumptions": (0, 10),
        "ProblemFile.sources": (0, 50),
        "ProblemFile.constraints": (0, 10),
        "ProblemFile.dependencies": (0, 45),
        "ProblemFile.excluded": (0, 20),
        "Basis.quotes": (0, 3),
    }


def test_keyword_list_is_the_one_in_the_plan() -> None:
    assert zh.RANKING_WORDS == (
        "最重要",
        "最关键",
        "首要",
        "建议选",
        "推荐选",
        "应该选",
        "优先选",
        "必选",
        "更值得",
    )
    assert set(limits.KEYWORD_FIELDS) == {
        "ProblemFile.summary",
        "Options.guidance",
        "Criterion.definition",
        "Criterion.why",
        "Criterion.how_to_get",
        "Level.description",
        "Basis.reason",
        "Constraint.reason",
        "Dependency.note",
    }


def test_statements_quote_the_limits_they_enforce() -> None:
    assert f"{limits.MAX_BYTES:,}" in RULES["P002"].statement
    assert str(limits.MAX_DEPTH) in RULES["P006"].statement
    assert str(limits.MAX_NUMBER_CHARS) in RULES["P007"].statement
    assert str(limits.COUNTS["ProblemFile.criteria"][1]) in RULES["P401"].statement
    assert str(limits.COUNTS["LevelsInput.levels"][1]) in RULES["P402"].statement
    assert str(limits.WARN_CRITERIA_ABOVE) in RULES["P901"].statement


# ---- 字符 ----


@pytest.mark.parametrize(
    ("char", "kind"),
    [
        ("\t", "control"),
        ("\r", "control"),
        ("\n", "control"),
        ("\x00", "control"),
        ("\x85", "control"),
        ("\U0000200b", "format"),  # 零宽空格
        ("\U0000200d", "format"),  # 零宽连接符
        ("\U0000202e", "format"),  # 从右到左的强制控制符
        ("\U00002066", "format"),
        ("\U0000feff", "format"),
        ("\U000000ad", "format"),
        ("\U00002028", "separator"),
        ("\U00002029", "separator"),
        ("\U0000e000", "private"),
        ("\U000f0000", "private"),
        ("\ud800", "surrogate"),
        ("\U00000378", "unassigned"),
        ("\U0000ffff", "unassigned"),
        ("\U000e0080", "unassigned"),
    ],
)
def test_disallowed_characters(char: str, kind: str) -> None:
    assert chars.kind_of(char) == kind
    assert chars.first_disallowed(f"好{char}的") == [char]


ALLOWED = [*" aZ9-_，。！“”…—·￥$%‰°㎡", "\U00003000", "\U000000a0", "中", "𠀀", "é", "😀"]


@pytest.mark.parametrize("char", ALLOWED)
def test_allowed_characters(char: str) -> None:
    assert chars.kind_of(char) is None
    assert chars.first_disallowed(f"好{char}的") == []


def test_first_disallowed_lists_each_character_once_in_order() -> None:
    text = "a\U0000200bb\tc\U0000200bd\U0000202ee\x00"
    assert chars.first_disallowed(text) == ["\U0000200b", "\t", "\U0000202e"]
    assert chars.first_disallowed(text, limit=5) == ["\U0000200b", "\t", "\U0000202e", "\x00"]


def test_show_escapes_and_truncates() -> None:
    assert chars.show("s9") == '"s9"'
    assert chars.show('a"b\\c') == '"a\\"b\\\\c"'
    assert chars.show("a\U0000200bb\nc") == '"a\\u200Bb\\nc"'
    assert chars.show("\U000e0001") == '"\\U000E0001"'
    assert chars.show("字" * 100) == '"' + "字" * 40 + '…"'
    assert chars.show("字" * 100, limit=3) == '"字字字…"'


def test_code_point_name() -> None:
    assert chars.code_point("\U0000200b") == "U+200B"
    assert chars.code_point("\U000e0001") == "U+E0001"


def test_pinned_table_matches_the_unicode_database_it_was_built_from() -> None:
    # 表是从 Unicode 的某个固定版本生成的，所以同一份文件在哪个 Python 上校验结果都一样。
    # 只有运行时的 Unicode 版本刚好相同才能整张表比对。
    if unicodedata.unidata_version != chars.UNICODE_VERSION:
        pytest.skip(f"runtime has Unicode {unicodedata.unidata_version}")
    assert chars.ranges_from_runtime() == chars.RANGES


def test_pinned_table_agrees_with_the_runtime_on_stable_categories() -> None:
    # 控制字符、私用区、代理区、行和段分隔符的归类在 Unicode 各版本里不会变。
    stable = {"Cc": "control", "Co": "private", "Cs": "surrogate", "Zl": "separator"}
    stable["Zp"] = "separator"
    for cp in range(0x110000):
        category = unicodedata.category(chr(cp))
        if category in stable:
            assert chars.kind_of(chr(cp)) == stable[category], hex(cp)
        elif category[0] in "LN":
            # 运行时已经分配的字母和数字，在更新的固定版本里一定也是可见字符。
            assert chars.kind_of(chr(cp)) is None, hex(cp)
