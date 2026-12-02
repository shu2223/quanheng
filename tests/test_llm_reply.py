import json

import pytest

from quanheng.llm.errors import OutputRejected
from quanheng.llm.reply import json_object, json_text


def test_a_bare_object_is_found() -> None:
    assert json_object('{"ops": []}', max_chars=100) == {"ops": []}


@pytest.mark.parametrize(
    "reply",
    [
        '```json\n{"a": 1}\n```',
        '好的，下面是结果：\n{"a": 1}\n希望有帮助。',
        '<think>先想一想 {不是 JSON}</think>\n{"a": 1}',
        '<THINK>\n{"b": 2}\n</THINK>{"a": 1}',
        'x = {"a": 1}',
    ],
)
def test_the_object_is_found_inside_a_fence_or_after_thinking_aloud(reply: str) -> None:
    assert json_object(reply, max_chars=100) == {"a": 1}


def test_the_first_object_is_the_one() -> None:
    assert json_object('{"a": 1} {"a": 2}', max_chars=100) == {"a": 1}


def test_an_array_or_a_number_is_no_object() -> None:
    for reply in ("[1, 2]", "42", '"text"', "", "没有 JSON", "{ 不是 json"):
        with pytest.raises(OutputRejected) as caught:
            json_object(reply, max_chars=100)
        assert caught.value.rule == "R1"


@pytest.mark.parametrize("reply", ['{"a": NaN}', '{"a": Infinity}', '{"a": -Infinity}'])
def test_not_a_number_is_refused(reply: str) -> None:
    with pytest.raises(OutputRejected) as caught:
        json_object(reply, max_chars=100)
    assert caught.value.rule == "R2"


def test_a_key_written_twice_is_refused_at_any_depth() -> None:
    for reply in ('{"a": 1, "a": 2}', '{"x": {"a": 1, "a": 2}}', '{"x": [{"a": 1, "a": 2}]}'):
        with pytest.raises(OutputRejected) as caught:
            json_object(reply, max_chars=100)
        assert caught.value.rule == "R2"


def test_the_text_is_returned_as_written_for_whoever_reads_it_next() -> None:
    # The drafting check hands this text to the problem-file reader, which reports duplicate
    # keys and NaN itself: they must still be there.
    assert json_text('```\n{"a": 1, "a": NaN}\n```', max_chars=100) == '{"a": 1, "a": NaN}'


def test_an_object_that_is_too_long_is_refused() -> None:
    big = json.dumps({"a": "x" * 200})
    with pytest.raises(OutputRejected) as caught:
        json_text(big, max_chars=100)
    assert caught.value.rule == "R1"
    assert json_text(big, max_chars=300) == big


def test_a_reply_far_longer_than_any_object_may_be_is_not_searched() -> None:
    with pytest.raises(OutputRejected):
        json_text("x" * 50_000 + '{"a": 1}', max_chars=100)


def test_many_opening_braces_do_not_cost_their_square() -> None:
    with pytest.raises(OutputRejected):
        json_text("{" * 5_000, max_chars=10_000)


def test_nesting_too_deep_to_read_is_refused_not_raised() -> None:
    deep = '{"a":' * 100_000 + "1" + "}" * 100_000
    with pytest.raises(OutputRejected):
        json_object(deep, max_chars=2_000_000)


def test_nothing_of_the_reply_is_kept_in_the_error() -> None:
    with pytest.raises(OutputRejected) as caught:
        json_object("秘密的内容，不是 JSON", max_chars=100)
    assert "秘密" not in str(caught.value)
    assert "秘密" not in caught.value.reason
