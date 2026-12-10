import pytest

from quanheng.llm import wording
from quanheng.llm.wording import numbers_in, reads_as_amount

# ---------- F3: the numbers a person wrote ----------


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("A 的房租涨 20%", [20.0]),
        ("A 的房租涨２０％", [20.0]),
        ("月租 7.8 万", [7.8, 10_000.0]),
        ("1,200 元", [1200.0]),
        ("打八折", [8.0]),
        ("涨两成", [2.0]),
        ("三百五", [350.0]),
        ("三百零五", [305.0]),
        ("一万二", [12_000.0]),
        ("两千五百", [2500.0]),
        ("二十五", [25.0]),
        ("十五分钟", [15.0]),
        ("一百二十五万", [1_250_000.0]),
        ("二〇二五年", [2025.0]),
        ("减半", [0.5]),
        ("翻倍", [2.0]),
        ("翻番", [2.0]),
        ("加倍", [2.0]),
        ("涨一倍", [1.0]),
        ("叁仟", [3000.0]),
        ("廿五", [25.0]),
        ("通勤 30 分钟，房租 30 万", [30.0, 10_000.0]),  # each number once
    ],
)
def test_the_numbers_a_text_states(text: str, numbers: list[float]) -> None:
    assert numbers_in(text) == numbers


@pytest.mark.parametrize(
    "text", ["我更看重通勤一点", "再便宜一些", "看一下", "更看重通勤", "", "没有数"]
)
def test_a_text_that_states_no_number(text: str) -> None:
    assert numbers_in(text) == []


@pytest.mark.parametrize(
    ("said", "amount"),
    [
        ("月租 7.8 万", 78_000.0),
        ("加 5000", 5000.0),
        ("减 5000", -5000.0),  # the sign is the direction
        ("3 千", 3000.0),
        ("三千五", 3500.0),
        ("设为 0", 0.0),
        ("30 分钟", 30.0),
        ("1.2 亿", 120_000_000.0),
    ],
)
def test_an_amount_that_reads_from_what_was_said(said: str, amount: float) -> None:
    assert reads_as_amount(amount, said)


@pytest.mark.parametrize(
    ("said", "amount"),
    [
        ("月租 7.8 万", 50_000.0),
        ("月租 7.8 万", 7.9),
        ("一个半小时", 90.0),  # a conversion is not a reading
        ("30 分钟", 0.5),  # nor is this one
        ("", 5.0),
    ],
)
def test_an_amount_nobody_stated(said: str, amount: float) -> None:
    assert not reads_as_amount(amount, said)


def test_the_idioms_list_has_no_word_twice_and_is_longest_first() -> None:
    assert len(set(wording.IDIOMS)) == len(wording.IDIOMS)
    lengths = [len(word) for word in wording.IDIOMS]
    assert lengths == sorted(lengths, reverse=True)
    # Every idiom holds a numeral; otherwise it has no business in the list.
    assert all(any(char in wording.NUMERALS for char in word) for word in wording.IDIOMS)


def test_what_a_number_is_a_number_of_is_read_from_what_stands_beside_it() -> None:
    from quanheng.llm.wording import Stated, stated_in

    assert stated_in("涨 20%") == [Stated(20.0, "percent")]
    assert stated_in("百分之二十") == [Stated(20.0, "percent")]
    assert stated_in("涨两成") == [Stated(2.0, "tenth")]
    assert stated_in("打八五折") == [Stated(85.0, "discount")]
    assert stated_in("1.5 倍") == [Stated(1.5, "times")]
    assert stated_in("翻倍") == [Stated(2.0, "times")]
    assert stated_in("减半") == [Stated(0.5, "plain")]
    assert stated_in("加 5000") == [Stated(5000.0, "plain")]


def test_a_share_written_as_a_percentage_is_an_amount() -> None:
    assert reads_as_amount(0.3, "权重设为 30%")
    assert reads_as_amount(65.0, "价格是 65%")  # a criterion whose unit is %
    assert not reads_as_amount(3000.0, "权重设为 30%")
    assert not reads_as_amount(2.0, "两倍")


def test_very_is_not_ten() -> None:
    assert numbers_in("十分接近") == []


# ---------- an amount is read as written, not as any power of ten of it ----------


def test_a_bare_number_is_not_a_power_of_ten_of_itself() -> None:
    assert reads_as_amount(5000.0, "公寓A 月租 5000 元")
    assert not reads_as_amount(50_000.0, "公寓A 月租 5000 元")
    assert not reads_as_amount(500_000_000_000.0, "公寓A 月租 5000 元")


def test_a_unit_that_is_written_scales_the_number_before_it_and_stands_alone_for_nothing() -> None:
    assert reads_as_amount(78_000.0, "月租 7.8 万")
    assert reads_as_amount(7.8, "月租 7.8 万")
    assert not reads_as_amount(10_000.0, "月租 7.8 万")  # the unit alone is no number
    assert reads_as_amount(3000.0, "3 千")
    assert reads_as_amount(3500.0, "三千五")


def test_with_the_sign_asked_for_a_minus_must_have_been_written() -> None:
    assert reads_as_amount(-15.0, "基金A 亏损 -15%", match_sign=True)
    assert not reads_as_amount(15.0, "基金A 亏损 -15%", match_sign=True)
    assert not reads_as_amount(-15.0, "基金A 亏损 15%", match_sign=True)
    assert reads_as_amount(-5000.0, "负 5000", match_sign=True)
    assert reads_as_amount(30.0, "通勤 20-30 分钟", match_sign=True)  # a range, not a minus
    assert reads_as_amount(0.0, "设为 0", match_sign=True)
    # Left alone, as before, the sign is the direction of a change.
    assert reads_as_amount(-5000.0, "减 5000")


def test_idiom_stripping_preserves_adjacent_chinese_numerals_and_time_units() -> None:
    assert reads_as_amount(30.0, "方案A通勤三十分钟")
    assert not reads_as_amount(3.0, "方案A通勤三十分钟")
    assert reads_as_amount(10.0, "十分钟")
    assert reads_as_amount(11000.0, "租金一万一千元")
    assert reads_as_amount(20_000_000.0, "预算两千万元")
    assert numbers_in("十分满意") == []
    assert numbers_in("万一涨价") == []


def test_comma_separated_numbers_do_not_merge_adjacent_amounts() -> None:
    assert numbers_in("公寓A,4500,30") == [4500.0, 30.0]
    assert numbers_in("租金5000,6000") == [5000.0, 6000.0]
    assert reads_as_amount(4500.0, "公寓A,4500,30")
    assert reads_as_amount(30.0, "公寓A,4500,30")
    assert not reads_as_amount(450030.0, "公寓A,4500,30")
    assert reads_as_amount(1_200_000.0, "预算 1,200,000 元")
