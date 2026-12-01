"""Phase three: every rule that is about what the file says rather than how it is shaped.

One function per rule, listed in `CHECKS`. A function yields the place, the message and the
fix; the rule id is attached here, so no function can report under another rule's number.
The file is walked once into a `Subject`, which every rule then reads.
"""

import datetime
import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from quanheng._base import Model
from quanheng.problem import chars, limits, zh
from quanheng.problem.model import Criterion, LevelsInput, NumberInput, ProblemFile, Quote
from quanheng.problem.reading import Loc
from quanheng.problem.rules import Finding, finding, loc_text

Issue = tuple[Loc, str, str]  # where, what is wrong, how to fix it

_PROBLEM_ID = re.compile(limits.PROBLEM_ID_PATTERN)
_IDENTIFIER = re.compile(limits.IDENTIFIER_PATTERN)
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_NOT_ID_CHAR = re.compile(r"[^a-z0-9-]")
_NOT_LOWER_ID_CHAR = re.compile(r"[^A-Za-z0-9-]")  # capitals get a message of their own
_NOT_IDENTIFIER_CHAR = re.compile(r"[^A-Za-z0-9_-]")
_MAX_SHOWN = 3  # how many offending characters a message lists
_MAX_KNOWN = 10  # how many identifiers a fix offers before it says "and N more"


@dataclass(frozen=True)
class Leaf:
    """One value of the file: where it is, which field holds it, what it is."""

    loc: Loc
    key: str  # "Owner.field", as in `limits`
    value: Any  # a string, a number, a boolean, None, or a list (then its items follow)


_FIELDS: dict[type[Model], tuple[tuple[str, str], ...]] = {}


def _fields(cls: type[Model]) -> tuple[tuple[str, str], ...]:
    """The fields of a class with their keys, looked up once per class."""
    if cls not in _FIELDS:
        _FIELDS[cls] = tuple((name, f"{cls.__name__}.{name}") for name in cls.model_fields)
    return _FIELDS[cls]


def _leaves(node: Model, loc: Loc = ()) -> Iterator[Leaf]:
    for name, key in _fields(type(node)):
        yield from _visit(getattr(node, name), (*loc, name), key)


def _visit(value: Any, loc: Loc, key: str) -> Iterator[Leaf]:
    if isinstance(value, Model):
        yield from _leaves(value, loc)
        return
    yield Leaf(loc, key, value)
    if isinstance(value, list):
        for i, item in enumerate(value):
            yield from _visit(item, (*loc, i), key)


@dataclass(frozen=True)
class Subject:
    """A problem file together with every value in it, walked once for all the rules."""

    problem: ProblemFile
    leaves: tuple[Leaf, ...]

    def texts(self) -> Iterator[tuple[Leaf, limits.Text]]:
        for leaf in self.leaves:
            if isinstance(leaf.value, str) and leaf.key in limits.TEXTS:
                yield leaf, limits.TEXTS[leaf.key]


Check = Callable[[Subject], Iterator[Issue]]


def _number(value: float) -> str:
    """A number as an author would write it."""
    if math.isfinite(value) and value == int(value) and abs(value) < 1e16:
        return str(int(value))
    return repr(value)


def _shown(values: list[str]) -> str:
    return zh.LIST_SEPARATOR.join(chars.show(v) for v in values)


def _known(values: list[str]) -> str:
    """Identifiers an author may point at; a long list is cut so that a message stays short."""
    listed = _shown(values[:_MAX_KNOWN])
    if len(values) > _MAX_KNOWN:
        return zh.KNOWN_MORE.format(listed=listed, count=len(values))
    return listed


def _numbers(problem: ProblemFile) -> Iterator[tuple[int, Criterion, NumberInput]]:
    for i, criterion in enumerate(problem.criteria):
        if isinstance(criterion.input, NumberInput):
            yield i, criterion, criterion.input


def _by_id(problem: ProblemFile) -> dict[str, Criterion]:
    """Criteria by identifier; when an identifier is repeated (P204), the first one counts."""
    found: dict[str, Criterion] = {}
    for criterion in problem.criteria:
        found.setdefault(criterion.id, criterion)
    return found


# ---- 标识 ----


def _slug(text: str) -> str:
    slug = re.sub(r"-{2,}", "-", _NOT_ID_CHAR.sub("-", text.lower())).strip("-")
    slug = slug[: limits.PROBLEM_ID_MAX].strip("-")
    return slug if _PROBLEM_ID.fullmatch(slug) else zh.PROBLEM_ID_EXAMPLE


def _id_problems(value: str, low: int, high: int, bad: re.Pattern[str]) -> list[str]:
    problems: list[str] = []
    if not value:
        return [zh.ID_EMPTY]
    if len(value) < low:
        problems.append(zh.ID_TOO_SHORT.format(length=len(value), low=low))
    if len(value) > high:
        problems.append(zh.ID_TOO_LONG.format(length=len(value), high=high))
    odd = list(dict.fromkeys(bad.findall(value)))
    if odd:
        problems.append(zh.ID_BAD_CHARS.format(chars=_shown(odd[:_MAX_SHOWN])))
    return problems


def _p201(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    value = problem.id
    if _PROBLEM_ID.fullmatch(value):
        return
    problems = _id_problems(value, limits.PROBLEM_ID_MIN, limits.PROBLEM_ID_MAX, _NOT_LOWER_ID_CHAR)
    if value != value.lower():
        problems.append(zh.ID_UPPERCASE)
    if value.startswith("-") or value.endswith("-"):
        problems.append(zh.ID_HYPHEN_EDGE)
    message = zh.BAD_PROBLEM_ID.format(actual=chars.show(value), problems="，".join(problems))
    fix = zh.BAD_PROBLEM_ID_FIX.format(
        suggestion=_slug(value), low=limits.PROBLEM_ID_MIN, high=limits.PROBLEM_ID_MAX
    )
    yield ("id",), message, fix


def _p202(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    if problem.version < limits.MIN_VERSION:
        message = zh.VERSION_TOO_SMALL.format(actual=problem.version, low=limits.MIN_VERSION)
        yield ("version",), message, zh.VERSION_TOO_SMALL_FIX


def _p203(subject: Subject) -> Iterator[Issue]:
    for leaf in subject.leaves:
        if leaf.key not in limits.IDENTIFIER_FIELDS or _IDENTIFIER.fullmatch(leaf.value):
            continue
        problems = _id_problems(leaf.value, 1, limits.IDENTIFIER_MAX, _NOT_IDENTIFIER_CHAR)
        suggestion = _NOT_IDENTIFIER_CHAR.sub("_", leaf.value).strip("_")[: limits.IDENTIFIER_MAX]
        if not _IDENTIFIER.fullmatch(suggestion):
            position = next(part for part in reversed(leaf.loc) if isinstance(part, int))
            suggestion = f"{zh.IDENTIFIER_PREFIXES[leaf.key]}{position + 1}"
        message = zh.BAD_IDENTIFIER.format(
            actual=chars.show(leaf.value), problems="，".join(problems)
        )
        fix = zh.BAD_IDENTIFIER_FIX.format(
            suggestion=suggestion,
            high=limits.IDENTIFIER_MAX,
            names=zh.IDENTIFIER_NAME_HINTS[leaf.key],
        )
        yield leaf.loc, message, fix


def _groups(problem: ProblemFile, field: str, level_field: str) -> Iterator[list[tuple[Loc, str]]]:
    """Values that must differ from one another: criteria, the levels of each, sources."""
    yield [(("criteria", i, field), getattr(c, field)) for i, c in enumerate(problem.criteria)]
    for i, criterion in enumerate(problem.criteria):
        if isinstance(criterion.input, LevelsInput):
            yield [
                (("criteria", i, "input", "levels", j, level_field), getattr(level, level_field))
                for j, level in enumerate(criterion.input.levels)
            ]


def _repeats(group: list[tuple[Loc, str]]) -> Iterator[tuple[Loc, str, Loc]]:
    """Each value that already occurred earlier in the group, with where it first did."""
    first: dict[str, Loc] = {}
    for loc, value in group:
        if value in first:
            yield loc, value, first[value]
        else:
            first[value] = loc


def _p204(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    groups = list(_groups(problem, "id", "id"))
    groups.append([(("sources", i, "id"), s.id) for i, s in enumerate(problem.sources)])
    for group in groups:
        for loc, value, first in _repeats(group):
            message = zh.DUPLICATE_ID.format(actual=chars.show(value), first=loc_text(first))
            yield loc, message, zh.DUPLICATE_ID_FIX


def _p205(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    for group in _groups(problem, "name", "label"):
        # A blank name is P301's business; two blanks are not also duplicates.
        named = [(loc, value.strip()) for loc, value in group if value.strip()]
        for loc, value, first in _repeats(named):
            message = zh.DUPLICATE_NAME.format(actual=chars.show(value), first=loc_text(first))
            yield loc, message, zh.DUPLICATE_NAME_FIX


# ---- 文字 ----


def _p301(subject: Subject) -> Iterator[Issue]:
    for leaf, spec in subject.texts():
        if spec.required and not leaf.value.strip():
            doc = zh.FIELD_DOCS[leaf.key]
            in_list = isinstance(leaf.loc[-1], int)
            fix = (zh.BLANK_ITEM_FIX if in_list else zh.BLANK_TEXT_FIX).format(doc=doc)
            yield leaf.loc, zh.BLANK_TEXT if leaf.value else zh.EMPTY_TEXT, fix


def _p302(subject: Subject) -> Iterator[Issue]:
    for leaf, spec in subject.texts():
        if len(leaf.value) > spec.max_len:
            message = zh.TOO_LONG.format(length=len(leaf.value), limit=spec.max_len)
            hint = zh.TOO_LONG_HINTS.get(leaf.key, "")
            yield leaf.loc, message, zh.TOO_LONG_FIX.format(limit=spec.max_len, hint=hint)


def _describe(char: str) -> str:
    name = zh.CHAR_NAMES.get(ord(char)) or zh.CHAR_KINDS[chars.kind_of(char) or "control"]
    return zh.CHAR_DESCRIBED.format(code=chars.code_point(char), name=name)


def listed_bad_chars(text: str) -> str | None:
    """The first few characters of the text that no text may hold, described; None if none."""
    found = chars.first_disallowed(text, limit=_MAX_SHOWN + 1)
    if not found:
        return None
    listed = zh.LIST_SEPARATOR.join(_describe(char) for char in found[:_MAX_SHOWN])
    if len(found) > _MAX_SHOWN:
        listed = zh.BAD_CHARS_MORE.format(chars=listed)
    return listed


def _p303(subject: Subject) -> Iterator[Issue]:
    for leaf, spec in subject.texts():
        # A line break is fine in a multi-line text and is P304's business in a single-line one.
        text = leaf.value.replace("\n", "")
        if not spec.multiline:
            text = text.replace("\r", "")
        listed = listed_bad_chars(text)
        if listed is not None:
            yield leaf.loc, zh.BAD_CHARS.format(chars=listed), zh.BAD_CHARS_FIX


def _p304(subject: Subject) -> Iterator[Issue]:
    for leaf, spec in subject.texts():
        if not spec.multiline and ("\n" in leaf.value or "\r" in leaf.value):
            yield leaf.loc, zh.NEWLINE_IN_SINGLE_LINE, zh.NEWLINE_IN_SINGLE_LINE_FIX


# ---- 数量 ----


def _p401(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    low, high = limits.COUNTS["ProblemFile.criteria"]
    count = len(problem.criteria)
    if count < low:
        yield ("criteria",), zh.NO_CRITERIA.format(low=low), zh.NO_CRITERIA_FIX
    elif count > high:
        fix = zh.TOO_MANY_CRITERIA_FIX.format(warn=limits.WARN_CRITERIA_ABOVE)
        yield ("criteria",), zh.TOO_MANY_CRITERIA.format(count=count, high=high), fix


def _p402(subject: Subject) -> Iterator[Issue]:
    low, high = limits.COUNTS["LevelsInput.levels"]
    for leaf in subject.leaves:
        if leaf.key != "LevelsInput.levels" or not isinstance(leaf.value, list):
            continue
        count = len(leaf.value)
        if count < low:
            yield leaf.loc, zh.TOO_FEW_LEVELS.format(count=count, low=low), zh.TOO_FEW_LEVELS_FIX
        elif count > high:
            message = zh.TOO_MANY_LEVELS.format(count=count, high=high)
            yield leaf.loc, message, zh.TOO_MANY_LEVELS_FIX


def _p403(subject: Subject) -> Iterator[Issue]:
    own_rule = ("ProblemFile.criteria", "LevelsInput.levels")  # P401 and P402
    for leaf in subject.leaves:
        if not isinstance(leaf.value, list) or leaf.key in own_rule:
            continue
        limit = limits.COUNTS[leaf.key][1] if leaf.key in limits.COUNTS else None
        if limit is not None and len(leaf.value) > limit:
            message = zh.TOO_MANY_ITEMS.format(count=len(leaf.value), limit=limit)
            yield leaf.loc, message, zh.TOO_MANY_ITEMS_FIX.format(limit=limit)


def _p404(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    if len(problem.scope.applies_to) < limits.COUNTS["Scope.applies_to"][0]:
        yield ("scope", "applies_to"), zh.NO_APPLIES_TO, zh.NO_APPLIES_TO_FIX


# ---- 数字 ----


def _in_range(value: float) -> bool:
    return math.isfinite(value) and abs(value) <= limits.MAX_ABS_NUMBER


def _p501(subject: Subject) -> Iterator[Issue]:
    for leaf in subject.leaves:
        value = leaf.value
        if isinstance(value, bool) or not isinstance(value, int | float) or _in_range(value):
            continue
        fix = zh.VERSION_NUMBER_FIX if leaf.key == "ProblemFile.version" else zh.NUMBER_FIX
        if math.isfinite(value):
            yield leaf.loc, zh.NUMBER_TOO_LARGE.format(actual=f"{float(value):.6g}"), fix
        else:
            yield leaf.loc, zh.NUMBER_NOT_FINITE, fix


def _p502(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    for i, _, number in _numbers(problem):
        bad, good = number.bad.value, number.good.value
        if _in_range(bad) and _in_range(good) and bad == good:
            message = zh.SAME_ANCHORS.format(value=_number(bad))
            yield ("criteria", i, "input"), message, zh.SAME_ANCHORS_FIX


def _p503(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    for i, _, number in _numbers(problem):
        typical = number.typical
        if typical is None or not (_in_range(typical.low) and _in_range(typical.high)):
            continue
        if not typical.low < typical.high:
            message = zh.BAD_TYPICAL.format(low=_number(typical.low), high=_number(typical.high))
            yield ("criteria", i, "input", "typical"), message, zh.BAD_TYPICAL_FIX


# ---- 资料和引文 ----


def _quotes(problem: ProblemFile) -> Iterator[tuple[Loc, Quote]]:
    for i, _, number in _numbers(problem):
        parts = [("bad", number.bad.basis), ("good", number.good.basis)]
        if number.typical is not None:
            parts.append(("typical", number.typical.basis))
        for name, basis in parts:
            for j, quote in enumerate(basis.quotes):
                yield ("criteria", i, "input", name, "basis", "quotes", j), quote


def _p601(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    known = list(dict.fromkeys(source.id for source in problem.sources))
    fix = zh.UNKNOWN_SOURCE_NONE_FIX
    if known:
        fix = zh.UNKNOWN_SOURCE_FIX.format(known=_known(known))
    listed = set(known)
    for loc, quote in _quotes(problem):
        if quote.source in listed:
            continue
        message = zh.UNKNOWN_SOURCE.format(actual=chars.show(quote.source))
        yield (*loc, "source"), message, fix


def _p602(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    for i, source in enumerate(problem.sources):
        if source.url is None or source.url.startswith(limits.URL_PREFIXES):
            continue
        message = zh.BAD_URL.format(actual=chars.show(source.url)) if source.url else zh.EMPTY_URL
        yield ("sources", i, "url"), message, zh.BAD_URL_FIX


def _date(text: str) -> datetime.date | None:
    match = _DATE.fullmatch(text)
    if match is None:
        return None
    try:
        return datetime.date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def _p603(subject: Subject) -> Iterator[Issue]:
    for leaf in subject.leaves:
        if leaf.key not in limits.DATE_FIELDS or _date(leaf.value) is not None:
            continue
        shown = chars.show(leaf.value)
        if _DATE.fullmatch(leaf.value):
            yield leaf.loc, zh.NO_SUCH_DATE.format(actual=shown), zh.NO_SUCH_DATE_FIX
        else:
            yield leaf.loc, zh.BAD_DATE_FORMAT.format(actual=shown), zh.BAD_DATE_FORMAT_FIX


def _p604(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    created = _date(problem.authoring.created)
    if created is None:
        return
    for i, source in enumerate(problem.sources):
        accessed = _date(source.accessed)
        if accessed is not None and accessed > created:
            message = zh.ACCESSED_AFTER_CREATED.format(
                accessed=source.accessed, created=problem.authoring.created
            )
            yield ("sources", i, "accessed"), message, zh.ACCESSED_AFTER_CREATED_FIX


# ---- 引用关系 ----


def _p701(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    numbers = [criterion.id for _, criterion, _ in _numbers(problem)]
    fix = zh.NO_NUMBER_CRITERIA_FIX
    if numbers:
        fix = zh.UNKNOWN_CONSTRAINT_CRITERION_FIX.format(known=_known(numbers))
    criteria = _by_id(problem)
    for i, constraint in enumerate(problem.constraints):
        if constraint.criterion not in criteria:
            message = zh.UNKNOWN_CONSTRAINT_CRITERION.format(
                actual=chars.show(constraint.criterion)
            )
            yield ("constraints", i, "criterion"), message, fix


def _p702(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    criteria = _by_id(problem)
    for i, constraint in enumerate(problem.constraints):
        criterion = criteria.get(constraint.criterion)
        if criterion is not None and isinstance(criterion.input, LevelsInput):
            message = zh.CONSTRAINT_ON_LEVELS.format(actual=chars.show(constraint.criterion))
            yield ("constraints", i, "criterion"), message, zh.CONSTRAINT_ON_LEVELS_FIX


def _p703(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    criteria = _by_id(problem)
    for i, constraint in enumerate(problem.constraints):
        criterion = criteria.get(constraint.criterion)
        if criterion is None or not isinstance(criterion.input, NumberInput):
            continue
        bad, good = criterion.input.bad.value, criterion.input.good.value
        if not (_in_range(bad) and _in_range(good)) or bad == good:
            continue  # P501 or P502 already says so; the direction is undefined
        expected = "<=" if good < bad else ">="
        if constraint.op != expected:
            message = zh.WRONG_DIRECTION.format(
                name=chars.show(criterion.name),
                good=_number(good),
                bad=_number(bad),
                relation=zh.SMALLER if good < bad else zh.LARGER,
                expected=chars.show(expected),
                actual=chars.show(constraint.op),
            )
            fix = zh.WRONG_DIRECTION_FIX.format(
                expected=chars.show(expected), meaning=zh.OP_MEANINGS[expected]
            )
            yield ("constraints", i, "op"), message, fix


def _p704(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    group: list[tuple[Loc, str]] = [
        (("constraints", i), c.criterion) for i, c in enumerate(problem.constraints)
    ]
    for loc, value, first in _repeats(group):
        message = zh.SECOND_CONSTRAINT.format(actual=chars.show(value), first=loc_text(first))
        yield (*loc, "criterion"), message, zh.SECOND_CONSTRAINT_FIX


def _p705(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    criteria = _by_id(problem)
    fix = zh.UNKNOWN_DEPENDENCY_CRITERION_FIX.format(known=_known(list(criteria)))
    for i, dependency in enumerate(problem.dependencies):
        for j, criterion_id in enumerate(dependency.criteria):
            if criterion_id not in criteria:
                message = zh.UNKNOWN_DEPENDENCY_CRITERION.format(actual=chars.show(criterion_id))
                yield ("dependencies", i, "criteria", j), message, fix


def _p706(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    for i, dependency in enumerate(problem.dependencies):
        first, second = dependency.criteria
        if first == second:
            message = zh.SELF_DEPENDENCY.format(actual=chars.show(first))
            yield ("dependencies", i, "criteria"), message, zh.SELF_DEPENDENCY_FIX


def _p707(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    seen: dict[frozenset[str], int] = {}
    for i, dependency in enumerate(problem.dependencies):
        pair = frozenset(dependency.criteria)
        if len(pair) < limits.DEPENDENCY_SIZE:
            continue  # the same criterion twice is P706's business
        if pair in seen:
            first, second = dependency.criteria
            message = zh.SAME_PAIR.format(
                a=chars.show(first),
                b=chars.show(second),
                first=loc_text(("dependencies", seen[pair])),
            )
            yield ("dependencies", i, "criteria"), message, zh.SAME_PAIR_FIX
        else:
            seen[pair] = i


# ---- 提醒 ----


def _p901(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    count = len(problem.criteria)
    # More than the hard limit is P401, an error; one message about the count is enough.
    if limits.WARN_CRITERIA_ABOVE < count <= limits.COUNTS["ProblemFile.criteria"][1]:
        message = zh.MANY_CRITERIA.format(count=count, warn=limits.WARN_CRITERIA_ABOVE)
        yield ("criteria",), message, zh.MANY_CRITERIA_FIX


def _p902(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    quoted = {quote.source for _, quote in _quotes(problem)}
    for i, source in enumerate(problem.sources):
        if source.id not in quoted:
            message = zh.UNUSED_SOURCE.format(actual=chars.show(source.id))
            yield ("sources", i), message, zh.UNUSED_SOURCE_FIX


def _p903(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    if not problem.excluded:
        yield ("excluded",), zh.NOTHING_EXCLUDED, zh.NOTHING_EXCLUDED_FIX


def _p904(subject: Subject) -> Iterator[Issue]:
    for leaf in subject.leaves:
        if leaf.key in limits.KEYWORD_FIELDS and isinstance(leaf.value, str):
            words = [word for word in zh.RANKING_WORDS if word in leaf.value]
            if words:
                yield leaf.loc, zh.RANKING_WORD.format(words=_shown(words)), zh.RANKING_WORD_FIX


def _p905(subject: Subject) -> Iterator[Issue]:
    problem = subject.problem
    if not problem.sources:
        yield ("sources",), zh.NO_SOURCES, zh.NO_SOURCES_FIX


CHECKS: dict[str, Check] = {
    "P201": _p201,
    "P202": _p202,
    "P203": _p203,
    "P204": _p204,
    "P205": _p205,
    "P301": _p301,
    "P302": _p302,
    "P303": _p303,
    "P304": _p304,
    "P401": _p401,
    "P402": _p402,
    "P403": _p403,
    "P404": _p404,
    "P501": _p501,
    "P502": _p502,
    "P503": _p503,
    "P601": _p601,
    "P602": _p602,
    "P603": _p603,
    "P604": _p604,
    "P701": _p701,
    "P702": _p702,
    "P703": _p703,
    "P704": _p704,
    "P705": _p705,
    "P706": _p706,
    "P707": _p707,
    "P901": _p901,
    "P902": _p902,
    "P903": _p903,
    "P904": _p904,
    "P905": _p905,
}


def check_content(problem: ProblemFile) -> list[Finding]:
    """The findings of every content rule, in rule order."""
    subject = Subject(problem, tuple(_leaves(problem)))
    return [
        finding(rule_id, loc_text(loc), message, fix)
        for rule_id, check in CHECKS.items()
        for loc, message, fix in check(subject)
    ]
