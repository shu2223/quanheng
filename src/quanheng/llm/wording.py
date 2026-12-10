"""What a model's own words may hold, and what numbers a person's words state.

Two things live here because the four checks of this layer share them:

- An explanation is the only place where a model's own sentences are shown. They may hold
  Chinese characters, Chinese punctuation and spaces, and nothing else; no numeral, no word
  for a quantity, no word for who wins (design 8.4, rules E3 to E6).
- A change a model translates, and a value it reads from a text, must be a number the
  person wrote. `stated_in` reads the numbers out of a piece of text, and the two
  `reads_as_…` functions say whether a value is one of the few fixed readings of them
  (design 9.4 rule W6, 11.4 rule F3).

Everything here is a list or a table on purpose: the same answer on every Python version.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from quanheng import zh as engine_zh
from quanheng.problem import zh as problem_zh

# ---------- E3: the characters a model's own words may use ----------

# CJK Unified Ideographs and Extension A. Everything a Chinese sentence is written with.
_HAN = re.compile(r"[一-鿿㐀-䶿]")
PUNCTUATION = "，。；：、！？“”‘’（）《》—…·"
_ALLOWED = re.compile(rf"[一-鿿㐀-䶿{re.escape(PUNCTUATION)} ]")


def foreign_char(text: str) -> str | None:
    """The first character that is neither Chinese, nor Chinese punctuation, nor a space."""
    for char in text:
        if not _ALLOWED.fullmatch(char):
            return char
    return None


# ---------- E4: numerals written in Chinese ----------

_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4}
_DIGITS |= {"五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_BIG = {"万": 10**4, "亿": 10**8}
# Banker's and traditional forms, written as the plain ones they stand for.
_VARIANTS = {"壹": "一", "贰": "二", "貳": "二", "叁": "三", "參": "三", "肆": "四", "伍": "五"}
_VARIANTS |= {"陆": "六", "陸": "六", "柒": "七", "捌": "八", "玖": "九", "拾": "十"}
_VARIANTS |= {"佰": "百", "仟": "千", "萬": "万", "億": "亿", "兩": "两"}
_VARIANTS |= {"廿": "二十", "卅": "三十", "卌": "四十"}
NUMERALS = frozenset(_DIGITS) | frozenset(_UNITS) | frozenset(_BIG) | frozenset(_VARIANTS)

# Words that hold a numeral character and state no number. Longest first, so that a longer
# word is taken out whole before a shorter one inside it is looked for.
IDIOMS = (
    "进一步",
    "一方面",
    "一些",
    "一下",
    "一样",
    "一起",
    "一直",
    "一定",
    "一般",
    "一旦",
    "一边",
    "一点",
    "统一",
    "唯一",
    "同一",
    "之一",
    "万一",
    "千万",
    "十分",
)


def _without_idioms(text: str) -> str:
    for word in IDIOMS:
        text = text.replace(word, " " * len(word))
    return text


def numeral_in(text: str) -> str | None:
    """The first Chinese numeral in the text that is not part of a word that states no number."""
    for char in _without_idioms(text):
        if char in NUMERALS:
            return char
    return None


# ---------- E5, E6: words for a quantity, words for an outcome ----------

QUANTITY_WORDS = (
    "几乎都",
    "几成",
    "成倍",
    "多数",
    "少数",
    "每次",
    "总是",
    "从不",
    "半",
    "倍",
    "番",
)

# Who wins and who loses: only the engine's verdict sentence may say.
OUTCOME_WORDS = (
    "占上风",
    "胜出",
    "获胜",
    "领先",
    "落后",
    "占优",
    "更好",
    "更优",
    "更差",
    "更值",
    "划算",
    "最好",
    "最优",
    "最佳",
    "首选",
    "不如",
    "更强",
    "优势",
    "压倒",
    "淘汰",
    "赢",
    "输",
)
# Deciding for the person, and vouching for the result.
ADVICE_WORDS = (
    *problem_zh.RANKING_WORDS,
    "该选",
    "就选",
    "直接选",
    "果断选",
    "我会选",
    "毫无疑问",
    "毋庸置疑",
    "万无一失",
    "肯定",
    "必然",
    "绝对",
    "稳赢",
    "必胜",
    "保证",
)


def _first_of(words: Sequence[str], text: str) -> str | None:
    # A space is a character a model may write, so "胜 出" must read as "胜出".
    for candidate in (text, text.replace(" ", "")):
        found = [(candidate.find(word), word) for word in words if word in candidate]
        if found:
            return min(found)[1]
    return None


def quantity_word_in(text: str) -> str | None:
    """The first word in the text that states a quantity without a numeral."""
    return _first_of(QUANTITY_WORDS, text)


def verdict_word_in(text: str) -> str | None:
    """The first word that says who wins, how sure that is, or what to choose."""
    levels = tuple(engine_zh.LEVEL_NAMES.values())
    return _first_of((*levels, *OUTCOME_WORDS, *ADVICE_WORDS), text)


# ---------- W6, F3: the numbers a person wrote ----------

_FULL_WIDTH = str.maketrans("０１２３４５６７８９．，％", "0123456789.,%")
_CHINESE = "".join(sorted(set(_DIGITS) | set(_UNITS) | set(_BIG)))
_NUMBER = rf"(?:\d[\d,]*(?:\.\d+)?|[{_CHINESE}]+)"
# A number, with "百分之" before it or one of % 成 折 倍 after it when it has one.
_STATED = re.compile(rf"(?P<per>百分之)?\s*(?P<number>{_NUMBER})\s*(?P<mark>[%成折倍])?")
_DOUBLING = ("翻倍", "翻番", "加倍")

Kind = Literal["plain", "percent", "tenth", "discount", "times"]


@dataclass(frozen=True)
class Stated:
    """A number as a person wrote it: its value, and what it was a number of."""

    value: float
    kind: Kind


def _plain(text: str) -> str:
    for variant, plain in _VARIANTS.items():
        text = text.replace(variant, plain)
    return text


def _read_chinese(run: str) -> float:
    """The value of a run of Chinese numerals: 二十 is 20, 三百五 is 350, 二〇二五 is 2025."""
    if not any(char in _UNITS or char in _BIG for char in run):
        return float(int("".join(str(_DIGITS[char]) for char in run)))
    total = 0  # what the 万 and 亿 already read add up to
    section = 0  # what is being read below the next 万 or 亿
    digit: int | None = None
    last_unit = 1  # the unit read last; a digit left over counts a tenth of it
    after_zero = False
    for char in run:
        if char in _DIGITS:
            if _DIGITS[char] == 0:
                after_zero = True
                digit = None
            else:
                digit = _DIGITS[char]
        elif char in _UNITS:
            section += (digit if digit is not None else 1) * _UNITS[char]  # 十五 is 15
            digit, last_unit, after_zero = None, _UNITS[char], False
        else:
            section += digit or 0
            total += (section or 1) * _BIG[char]  # 万 alone is 10000
            section, digit, last_unit, after_zero = 0, None, _BIG[char], False
    if digit is not None:
        # 三百五 is 350 and 一万二 is 12000: a digit left at the end counts for the unit below
        # the last one said, unless a 零 came between (三百零五 is 305).
        section += digit * (1 if after_zero or last_unit == 1 else last_unit // 10)
    return float(total + section)


_MARKS: dict[str, Kind] = {"%": "percent", "成": "tenth", "折": "discount", "倍": "times"}


def stated_in(text: str) -> list[Stated]:
    """The numbers a piece of text states, each once, in the order they are first written.

    Arabic numerals with their decimals, full-width ones too; runs of Chinese numerals read
    by place; 半 as a plain 0.5; 翻倍, 翻番 and 加倍 as "2 times". Words that hold a numeral
    and state no number (一点, 一些 and the like) are taken out first. What a number is a
    number of is read from what stands right beside it: 百分之 before, or % 成 折 倍 after.
    """
    text = _plain(_without_idioms(text).translate(_FULL_WIDTH))
    found: list[Stated] = []

    def add(value: float, kind: Kind) -> None:
        stated = Stated(value, kind)
        if math.isfinite(value) and stated not in found:
            found.append(stated)

    for match in _STATED.finditer(text):
        written = match.group("number")
        value = float(written.replace(",", "")) if written[0].isdigit() else _read_chinese(written)
        mark = match.group("mark")
        add(value, "percent" if match.group("per") else _MARKS[mark] if mark else "plain")
    if "半" in text:
        add(0.5, "plain")
    if any(word in text for word in _DOUBLING):
        add(2.0, "times")
    return found


def numbers_in(text: str) -> list[float]:
    """The values of the numbers a piece of text states, each once."""
    values: list[float] = []
    for stated in stated_in(text):
        if stated.value not in values:
            values.append(stated.value)
    return values


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _factors(stated: Stated) -> tuple[float, ...]:
    n = stated.value
    if stated.kind == "percent":  # 涨 20%、降 15%、原来的 60%
        return (1 + n / 100, 1 - n / 100, n / 100)
    if stated.kind == "tenth":  # 涨两成、降三成
        return (1 + n / 10, 1 - n / 10, n / 10)
    if stated.kind == "discount":  # 八折 is 0.8, 八五折 is 0.85
        return (n / 10 if n < 10 else n / 100,)
    if stated.kind == "times":  # 两倍 is 2, 涨一倍 is 2 as well
        return (n, 1 + n)
    return (n,)


_SCALE_UNITS = {"十": 10.0, "百": 100.0, "千": 1_000.0, "万": 10_000.0, "亿": 100_000_000.0}
_AMOUNT_TABLE = str.maketrans("０１２３４５６７８９．，％－−", "0123456789.,%--")
# A minus is a sign only when no digit stands right before it: 20-30 is a range.
_AMOUNT = re.compile(
    r"(?P<neg>(?<![\d.,])(?<![\d.,] )-|负)?\s*(?P<per>百分之)?\s*"
    rf"(?P<number>\d[\d,]*(?:\.\d+)?|[{_CHINESE}]+)\s*"
    r"(?:(?P<mark>[%成折倍])|(?P<scale>[十百千万亿]))?"
)


def _amount_readings(text: str) -> list[tuple[float, bool]]:
    """What each number a text states can be read as an amount: (magnitude, written negative).

    A bare number is only itself; it is a power of ten of itself only when the unit says so
    (7.8 万 is 78000, 3 千 is 3000). A lone unit with no number before it is no number at all.
    """
    text = _plain(_without_idioms(text).translate(_AMOUNT_TABLE))
    found: list[tuple[float, bool]] = []

    def add(value: float, negative: bool) -> None:
        if math.isfinite(value) and (value, negative) not in found:
            found.append((value, negative))

    for match in _AMOUNT.finditer(text):
        written = match.group("number")
        digits = written[0].isdigit()
        if not digits and all(char in _SCALE_UNITS for char in written) and len(written) == 1:
            continue
        n = float(written.replace(",", "")) if digits else _read_chinese(written)
        negative = match.group("neg") is not None
        mark = match.group("mark")
        if match.group("per") or mark == "%":
            add(n / 100, negative)
            add(n, negative)
        elif mark == "成":
            add(n / 10, negative)
        elif mark in ("折", "倍"):
            continue
        else:
            add(n, negative)
            scale = match.group("scale")
            if scale is not None:
                add(n * _SCALE_UNITS[scale], negative)
    if "半" in text:
        add(0.5, False)
    return found


def reads_as_factor(value: float, said: str) -> bool:
    """Whether "multiply by `value`" is a reading of a number `said` states.

    Which readings a number has depends on what it was a number of: a percentage reads as
    that share or as one plus or minus it, a number of 成 as tenths, 折 as the price left,
    倍 as that many times or that many more, and a bare number only as itself.
    """
    return any(r > 0 and _same(value, r) for stated in stated_in(said) for r in _factors(stated))


def reads_as_amount(value: float, said: str, *, match_sign: bool = False) -> bool:
    """Whether `value`, as an amount, is a reading of a number `said` states.

    A bare number reads as itself, and as a multiple of ten of itself only where a unit says
    so (7.8 万 is 78000); a percentage as that share or as itself. By default the sign is the
    direction of a change and is not read. With `match_sign` it is: a number is negative
    only when the text wrote a minus, and positive only when it did not.
    """
    for magnitude, negative in _amount_readings(said):
        if not _same(abs(value), magnitude):
            continue
        if not match_sign or value == 0.0 or (value < 0.0) == negative:
            return True
    return False
