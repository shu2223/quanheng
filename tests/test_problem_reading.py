import json

import pytest

from quanheng.problem import limits, zh
from quanheng.problem.reading import read
from quanheng.problem.rules import RULES, Finding

BOM = b"\xef\xbb\xbf"
LONE = "\\ud800"  # six ASCII characters: a JSON escape for a surrogate with no partner


def rules_of(findings: list[Finding]) -> list[str]:
    return [f.rule for f in findings]


def expect(data: bytes, rule: str) -> Finding:
    """The file is rejected in the reading phase with exactly this one finding."""
    value, findings = read(data)
    assert value is None
    assert rules_of(findings) == [rule], findings
    (only,) = findings
    assert only.level == "error" and RULES[only.rule].phase == "reading"
    assert only.message.strip() and only.fix.strip()
    return only


# ---- 读得进来的 ----


def test_a_plain_object_is_read() -> None:
    assert read(b'{"a": [1, 2.5, "x", true, {"b": -3e2}]}') == (
        {"a": [1, 2.5, "x", True, {"b": -300.0}]},
        [],
    )


def test_a_file_with_bom_is_read() -> None:
    assert read(BOM + '{"名称": "房租"}'.encode()) == ({"名称": "房租"}, [])


def test_surrounding_whitespace_is_fine() -> None:
    assert read(b'\n\n  {"a": 1}\n\n') == ({"a": 1}, [])


def test_a_paired_surrogate_escape_is_one_character() -> None:
    assert read(b'{"a": "\\ud83d\\ude00"}') == ({"a": "\U0001f600"}, [])


def test_brackets_and_digits_inside_strings_do_not_count() -> None:
    text = json.dumps({"a": "[{" * 100 + "9" * 100, 'k"[': '\\"[[[['})
    value, findings = read(text.encode())
    assert findings == [] and value == json.loads(text)


# ---- P009 空文件 ----


@pytest.mark.parametrize("data", [b"", b"   \n\t\r\n", BOM, BOM + b"  \n"])
def test_empty_file(data: bytes) -> None:
    assert expect(data, "P009").loc == ""


# ---- P002 大小 ----


def padded(size: int) -> bytes:
    body = b'{"a": 1}'
    return body + b" " * (size - len(body))


def test_a_file_of_exactly_the_limit_is_read() -> None:
    data = padded(limits.MAX_BYTES)
    assert len(data) == limits.MAX_BYTES
    assert read(data) == ({"a": 1}, [])


def test_a_file_one_byte_over_the_limit() -> None:
    found = expect(padded(limits.MAX_BYTES + 1), "P002")
    assert "262,145" in found.message and "262,144" in found.message


def test_size_is_checked_before_anything_else() -> None:
    expect(b"\xff" * (limits.MAX_BYTES + 1), "P002")


# ---- P001 编码 ----


@pytest.mark.parametrize(
    "data",
    [
        b'{"a": "\xff"}',
        b'{"a": "\xed\xa0\x80"}',  # a surrogate encoded directly, which UTF-8 forbids
        b'{"a": "\xe4\xb8"}',  # a character cut in the middle
    ],
)
def test_not_utf8(data: bytes) -> None:
    assert expect(data, "P001").loc == ""


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-32"])
def test_utf16_and_utf32_are_named(encoding: str) -> None:
    found = expect('{"名称": "房租"}'.encode(encoding), "P001")
    assert "UTF-16" in found.message or "UTF-32" in found.message


def test_ascii_saved_as_utf16_without_a_bom_is_named_too() -> None:
    # 每个字节都是合法的 UTF-8，所以读得进来，只是到处是空字符：按 P003 报，并点出原因。
    found = expect('{"kind": "problem"}'.encode("utf-16-le"), "P003")
    assert "UTF-16" in found.message and "UTF-8" in found.fix


def test_gbk_is_not_utf8() -> None:
    expect('{"名称": "房租"}'.encode("gbk"), "P001")


# ---- P003 不是严格的 JSON（重点检查的情况第 1 条） ----


@pytest.mark.parametrize(
    ("text", "hint"),
    [
        ('```json\n{"a": 1}\n```', "代码块"),
        ('```\n{"a": 1}\n```\n', "代码块"),
        ('这是你要的问题文件：\n{"a": 1}', "之前"),
        ('{"a": 1}\n以上就是全部内容。', "之后"),
        ('{"a": 1} // 月租金', "注释"),
        ('{\n  // 月租金\n  "a": 1\n}', "注释"),
        ('{"a": 1, /* 说明 */ "b": 2}', "注释"),
        ('{"a": 1,}', "逗号"),
        ('{"a": [1, 2,]}', "逗号"),
        ('{"a": [1, 2\n,\n ]}', "逗号"),
        ("{'a': 1}", "单引号"),
        ("{\"a\": 'x'}", "单引号"),
        ('{"a": True}', "true"),
        ('{"a": None}', "None"),
        ('{"a": NaN}', "NaN"),
        ('{"a": Infinity}', "Infinity"),
        ('{"a": -Infinity}', "Infinity"),
        ("{a: 1}", "双引号"),
        ('{"a": "第一行\n第二行"}', "\\n"),
        ('{"a": "x\ty"}', "制表符"),
        ('{"a": 1', "没有结束"),
        ('{"a": "x}', "没有结束"),
        ('{"a": [1, 2}', ""),
        ('{"a" 1}', "冒号"),
        ('{"a": 1 "b": 2}', "逗号"),
        ('{"a": 01}', ""),
        ('{"a": .5}', ""),
        ('{"a": +1}', ""),
        ('{"a": "\\x41"}', "反斜杠"),
        ('{"a": "\\u12"}', "反斜杠"),
        ("{", ""),
        ("}", ""),
        ("问题文件", ""),
    ],
)
def test_not_strict_json(text: str, hint: str) -> None:
    found = expect(text.encode(), "P003")
    assert found.loc == ""
    assert hint in found.message + found.fix, found
    assert "行" in found.message  # says where


def test_the_message_does_not_blame_slashes_inside_strings() -> None:
    found = expect(b'{"url": "https://example.org/a", "b": }', "P003")
    assert zh.JSON_HINT_COMMENT[0] not in found.message
    assert zh.JSON_HINT_COMMENT[1] not in found.fix


def test_the_message_does_not_say_the_same_thing_twice() -> None:
    # 新一些的 Python 自己就会说"多了一个逗号"，这时不再把它当作"最可能的原因"重复一遍。
    found = expect(b'{"a": 1,}', "P003")
    assert found.message.count(zh.JSON_HINT_TRAILING_COMMA[0]) <= 1
    assert zh.JSON_HINT_TRAILING_COMMA[1] in found.fix


def test_the_parser_text_is_not_shown_raw() -> None:
    # 解析器的英文报错换成中文说明；认不出的情况也不把英文原样丢给作者。
    for text in ('{"a": 1,}', "{'a': 1}", '{"a" 1}', "{", '{"a": [1 2]}'):
        found = expect(text.encode(), "P003")
        assert "Expecting" not in found.message and "delimiter" not in found.message


# ---- P004 最外层不是对象 ----


@pytest.mark.parametrize("text", ["[]", '"x"', "3", "true", "null", '[{"kind": "problem"}]'])
def test_outermost_is_not_an_object(text: str) -> None:
    assert expect(text.encode(), "P004").loc == ""


def test_an_object_wrapped_in_a_list_gets_a_pointed_fix() -> None:
    assert "[" in expect(b'[{"kind": "problem"}]', "P004").fix


# ---- P005 重复的键 ----


def test_duplicate_key_at_the_top() -> None:
    found = expect(b'{"title": "a", "id": "x", "title": "b"}', "P005")
    assert found.loc == "title" and '"title"' in found.message


def test_duplicate_key_in_nested_objects() -> None:
    text = '{"criteria": [{"id": "a"}, {"id": "b", "input": {"type": "x", "type": "y"}}]}'
    assert expect(text.encode(), "P005").loc == "criteria.1.input.type"


def test_every_duplicate_is_reported_once() -> None:
    text = '{"a": 1, "a": 2, "a": 3, "b": {"c": 1, "c": 2}, "d": [{"e": 1, "e": 1}]}'
    value, findings = read(text.encode())
    assert value is None
    assert [(f.rule, f.loc) for f in findings] == [
        ("P005", "a"),
        ("P005", "b.c"),
        ("P005", "d.0.e"),
    ]
    assert "3" in findings[0].message  # how many times


def test_duplicates_inside_the_value_that_loses_are_still_reported() -> None:
    value, findings = read(b'{"a": {"x": 1, "x": 2}, "a": 5}')
    assert value is None
    assert sorted((f.rule, f.loc) for f in findings) == [("P005", "a"), ("P005", "a.x")]


def test_keys_that_differ_only_in_case_are_not_duplicates() -> None:
    assert read(b'{"a": 1, "A": 2}') == ({"a": 1, "A": 2}, [])


# ---- P006 嵌套 ----


def nested(levels: int, opening: str = "[", closing: str = "]") -> bytes:
    """An object holding `levels - 1` further levels: `levels` levels in all."""
    inner = opening * (levels - 1) + closing * (levels - 1)
    return ('{"a": ' + (inner or "1") + "}").encode()


def test_nesting_of_exactly_the_limit_is_read() -> None:
    value, findings = read(nested(limits.MAX_DEPTH))
    assert findings == [] and value is not None


def test_nesting_one_level_over_the_limit() -> None:
    assert expect(nested(limits.MAX_DEPTH + 1), "P006").loc == ""


def test_nested_objects_count_like_lists() -> None:
    text = '{"a": ' * limits.MAX_DEPTH + "1" + "}" * limits.MAX_DEPTH
    assert read(text.encode())[1] == []
    text = '{"a": ' * (limits.MAX_DEPTH + 1) + "1" + "}" * (limits.MAX_DEPTH + 1)
    expect(text.encode(), "P006")


def test_two_hundred_thousand_levels_do_not_reach_the_parser() -> None:
    expect(b"[" * 200_000, "P006")
    expect(b"[" * 100_000 + b"]" * 100_000, "P006")
    expect(b'{"a":' * 43_000, "P006")


# ---- P007 数字的写法 ----


def test_a_number_of_exactly_the_limit_is_read() -> None:
    digits = "1" * limits.MAX_NUMBER_CHARS
    value, findings = read(f'{{"a": {digits}}}'.encode())
    assert findings == [] and value == {"a": int(digits)}


@pytest.mark.parametrize(
    "number",
    [
        "1" * (limits.MAX_NUMBER_CHARS + 1),
        "-" + "1" * limits.MAX_NUMBER_CHARS,
        "0." + "3" * (limits.MAX_NUMBER_CHARS - 1),
        "1e" + "0" * (limits.MAX_NUMBER_CHARS - 2) + "5",
        "9" * 5000,
        "1." + "0" * 100_000,
    ],
)
def test_a_number_written_too_long(number: str) -> None:
    found = expect(f'{{"a": [1, {number}]}}'.encode(), "P007")
    assert found.loc == "" and str(len(number)) in found.message


def test_a_number_that_overflows_is_left_to_the_content_rules() -> None:
    # 1e999 是合法的 JSON，写法也不长；它太大这件事由 P501 判定。
    value, findings = read(b'{"a": 1e999}')
    assert findings == [] and value == {"a": float("inf")}


# ---- P008 孤立的代理字符 ----


def test_lone_surrogate_in_a_value() -> None:
    found = expect(f'{{"a": ["x", "好{LONE}的"]}}'.encode(), "P008")
    assert found.loc == "a.1" and "D800" in found.message


def test_lone_surrogate_in_a_key() -> None:
    found = expect(f'{{"a": {{"k{LONE}": 1}}}}'.encode(), "P008")
    assert found.loc == 'a."k\\uD800"'
    found.model_dump_json().encode("utf-8")  # the finding itself can be written out


def test_low_surrogate_without_a_high_one() -> None:
    expect(b'{"a": "\\udc00"}', "P008")


# ---- 多条发现 ----


def test_findings_of_the_same_walk_are_reported_together() -> None:
    value, findings = read(f'[{{"a": 1, "a": "{LONE}"}}]'.encode())
    assert value is None
    assert sorted(rules_of(findings)) == ["P004", "P005", "P008"]
