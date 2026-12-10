import pytest

from quanheng.llm import wording
from quanheng.llm.wording import (
    foreign_char,
    numbers_in,
    numeral_in,
    quantity_word_in,
    reads_as_amount,
    reads_as_factor,
    verdict_word_in,
)

# ---------- E3: the characters a model's own words may use ----------


def test_chinese_and_its_punctuation_and_spaces_are_all_a_model_may_write() -> None:
    assert (
        foreign_char("主要的原因是通勤，而房租抵消了其中的大部分；（见上）“这样”——好吗？") is None
    )
    assert foreign_char(" 和 ") is None


@pytest.mark.parametrize(
    ("text", "char"),
    [
        ("胜出率是 84", "8"),
        ("胜出率是８４", "８"),  # full-width digits
        ("大约 ninety percent", "n"),
        ("第Ⅳ项", "Ⅳ"),
        ("第④项", "④"),
        ("八成﹪", "﹪"),
        ("九成%", "%"),
        ("万分之‱", "‱"),
        ("见 http", "h"),
        ("<b>", "<"),
        ("占位符 {", "{"),
        ("一行\n两行", "\n"),
        ("㏨", "㏨"),  # a telegraph symbol for a day of the month
        ("好‮", "‮"),  # a bidirectional override
        ("１", "１"),
        ("½", "½"),
        ("a", "a"),
        ("=", "="),
    ],
)
def test_anything_else_is_foreign(text: str, char: str) -> None:
    assert foreign_char(text) == char


# ---------- E4: numerals written in Chinese ----------


@pytest.mark.parametrize(
    "text",
    [
        "八成的情况",
        "十次里有九次",
        "两个候选",
        "三条准则",
        "涨了两倍",
        "百分之八十",
        "三十五",
        "九割",
        "玖成",
        "廿",
        "兩倍",
        "萬",
        "第一",
        "七比三",
        "〇",
    ],
)
def test_a_chinese_numeral_is_found(text: str) -> None:
    assert numeral_in(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "有一些差别",
        "看一下",
        "和上面一样",
        "一起看",
        "一直如此",
        "不一定",
        "一般来说",
        "一旦确认",
        "一方面",
        "另一边",
        "差一点",
        "统一的口径",
        "唯一的区别",
        "同一条准则",
        "进一步确认",
        "原因之一",
        "万一出错",
        "千万留意",
        "没有数字的一句话".replace("一句话", "句子"),
    ],
)
def test_words_that_hold_a_numeral_and_state_no_number_pass(text: str) -> None:
    assert numeral_in(text) is None


def test_a_numeral_beside_such_a_word_is_still_found() -> None:
    assert numeral_in("一定有八成") == "八"
    assert numeral_in("万一有两个") == "两"


# ---------- E5, E6 ----------


@pytest.mark.parametrize(
    "text",
    [
        "减半",
        "一半",
        "成倍增长",
        "翻番",
        "几成把握",
        "多数情况下",
        "少数情况",
        "每次都",
        "总是",
        "从不",
        "几乎都",
    ],
)
def test_words_for_a_quantity_are_found(text: str) -> None:
    assert quantity_word_in(text) is not None


def test_ordinary_words_are_not_quantities() -> None:
    assert quantity_word_in("主要的原因是通勤，房租抵消了其中的大部分") is None
    assert quantity_word_in("这项成立，已经完成") is None  # 成 alone is no quantity


@pytest.mark.parametrize(
    "text",
    [
        "明确",
        "倾向于",
        "难分高下",
        "胜出",
        "获胜",
        "赢了",
        "会输",
        "领先",
        "落后",
        "占优",
        "占上风",
        "更好",
        "更优",
        "更差",
        "更值",
        "划算",
        "最好",
        "最优",
        "最佳",
        "首选",
        "不如另一个",
        "应该选",
        "该选",
        "就选它",
        "我会选",
        "建议选",
        "推荐选",
        "最重要",
        "肯定",
        "必然",
        "绝对",
        "毫无疑问",
        "毋庸置疑",
        "稳赢",
        "必胜",
        "保证",
        "万无一失",
    ],
)
def test_words_for_who_wins_and_what_to_choose_are_found(text: str) -> None:
    assert verdict_word_in(text) is not None


def test_connecting_words_are_not_verdicts() -> None:
    assert verdict_word_in("主要的原因是通勤，而房租抵消了其中的大部分，所以值得先核对这项") is None
    assert verdict_word_in("候选之间的差别来自这里") is None  # 选 alone is no advice


def test_a_space_does_not_hide_a_word() -> None:
    assert quantity_word_in("多 数情况") == "多数"
    assert verdict_word_in("最终胜 出") == "胜出"
    assert verdict_word_in("建 议 选它") == "建议选"
    assert verdict_word_in("主要的原因是 通勤，所以值得先核对这项") is None


def test_the_first_word_in_the_text_is_the_one_reported() -> None:
    assert verdict_word_in("先说领先，再说胜出") == "领先"


# ---------- W6, F3: the numbers a person wrote ----------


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
    ("said", "factor"),
    [
        ("涨 20%", 1.2),
        ("降 15%", 0.85),
        ("打八折", 0.8),
        ("涨两成", 1.2),
        ("降三成", 0.7),
        ("翻倍", 2.0),
        ("涨一倍", 2.0),
        ("两倍", 2.0),
        ("减半", 0.5),
        ("变成原来的 60%", 0.6),
        ("乘以 1.5", 1.5),
    ],
)
def test_a_factor_that_reads_from_what_was_said(said: str, factor: float) -> None:
    assert reads_as_factor(factor, said)


@pytest.mark.parametrize(
    ("said", "factor"),
    [("涨 20%", 3.0), ("涨 20%", 1.5), ("涨 20%", 2.0), ("打八折", 0.5), ("", 1.2)],
)
def test_a_factor_nobody_stated(said: str, factor: float) -> None:
    assert not reads_as_factor(factor, said)


def test_a_factor_is_never_zero_or_negative() -> None:
    assert not reads_as_factor(0.0, "降 100%")
    assert not reads_as_factor(-0.5, "降 150%")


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


def test_the_lists_hold_no_word_twice_and_idioms_are_longest_first() -> None:
    for words in (
        wording.QUANTITY_WORDS,
        wording.OUTCOME_WORDS,
        wording.ADVICE_WORDS,
        wording.IDIOMS,
    ):
        assert len(set(words)) == len(words)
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


@pytest.mark.parametrize(
    ("said", "factor"),
    [
        ("涨 20%", 3.0),  # 1 + 20/10: the reading of 成, not of %
        ("涨 20%", 2.0),
        ("涨 20%", 20.0),  # a percentage is never the bare number
        ("涨 20%", 21.0),
        ("涨两成", 1.02),
        ("涨两成", 3.0),
        ("打八折", 1.8),
        ("打八五折", 8.5),
        ("两倍", 1.2),
        ("乘以 1.5", 2.5),
        ("加 5000", 1.5),
    ],
)
def test_a_number_has_only_the_readings_of_its_own_kind(said: str, factor: float) -> None:
    assert not reads_as_factor(factor, said)


def test_a_share_written_as_a_percentage_is_an_amount() -> None:
    assert reads_as_amount(0.3, "权重设为 30%")
    assert reads_as_amount(65.0, "价格是 65%")  # a criterion whose unit is %
    assert not reads_as_amount(3000.0, "权重设为 30%")
    assert not reads_as_amount(2.0, "两倍")


def test_very_is_not_ten() -> None:
    assert numbers_in("十分接近") == []
    assert numeral_in("十分接近") is None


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
