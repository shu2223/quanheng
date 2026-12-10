"""Extracting candidate options and numeric cell values from text: prompts and rules F1–F7.

The model suggests options (filtered by verbatim presence in `text` and `option_name_problem`)
and numeric cell values with optional quotes. Every cell enters unconfirmed, classified strictly
as `"quoted"` only when all F3 checks pass, or downgraded to `"llm_inferred"` with a fixed
code-written reason. `recheck` re-runs F1 and F3–F6 when creating a decision from `filled`.
"""

import time
from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from quanheng._base import Model
from quanheng.choice.draft import DecisionDraft, DraftQuantity
from quanheng.errors import InstantiateError
from quanheng.llm.chat import ChatClient, Message
from quanheng.llm.errors import OutputRejected
from quanheng.llm.reply import json_object
from quanheng.llm.wording import reads_as_amount
from quanheng.llm.zh import fill as zh
from quanheng.problem.instantiate import MAX_OPTIONS, MIN_OPTIONS, option_name_problem
from quanheng.problem.model import NumberInput, ProblemFile
from quanheng.quantity import Exact, LlmInferred, Quoted, Range, ThreePoint

_MAX_REPLY_CHARS = 65_536
_MAX_QUOTE_CHARS = 200

CellValue = Annotated[Exact | Range | ThreePoint, Field(discriminator="kind")]


class _RawOption(Model):
    name: str


class _RawCell(Model):
    option: int
    criterion: str
    value: CellValue
    quote: str | None = None


class _RawReply(Model):
    options: list[_RawOption]
    cells: list[_RawCell]


class SubmittedCell(Model):
    """A filled cell submitted when instantiating a decision (F7)."""

    option: int
    found: str
    criterion: str
    value: CellValue
    quote: str | None = None


class FoundCell(Model):
    """A checked cell produced by `settle` or `recheck` (never `user_input`, never confirmed)."""

    option: int
    found: str
    criterion: str
    value: CellValue
    quote: str | None = None
    source: Literal["quoted", "llm_inferred"]
    reason: str | None = None


class Found(Model):
    """Options and classified cells extracted from user text."""

    options: list[str]
    cells: list[FoundCell]


def _numeric_criteria(problem: ProblemFile) -> dict[str, NumberInput]:
    return {c.id: c.input for c in problem.criteria if isinstance(c.input, NumberInput)}


def _value_numbers(value: CellValue) -> tuple[float, ...]:
    if isinstance(value, Exact):
        return (value.value,)
    if isinstance(value, Range):
        return (value.low, value.high)
    return (value.low, value.mode, value.high)


def _classify(
    *,
    text: str,
    found: str,
    value: CellValue,
    quote: str | None,
) -> tuple[Literal["quoted", "llm_inferred"], str | None, str | None]:
    """Apply F3–F4 to classify a cell as `'quoted'` or `'llm_inferred'`."""
    q = quote.strip() if quote is not None else ""
    if not q:
        return "llm_inferred", None, zh.REASON_NO_QUOTE
    if len(q) > _MAX_QUOTE_CHARS:
        return "llm_inferred", None, zh.REASON_QUOTE_TOO_LONG
    if q not in text:
        return "llm_inferred", None, zh.REASON_QUOTE_NOT_FOUND
    if not found or found not in text or option_name_problem(found) is not None:
        return "llm_inferred", None, zh.REASON_OPTION_NOT_IN_TEXT
    if found not in q:
        return "llm_inferred", None, zh.REASON_OPTION_NOT_IN_QUOTE
    # The option's own name may hold a number (2号线, 方案1): it is no value of a cell.
    said = q.replace(found, " ")
    if any(not reads_as_amount(num, said, match_sign=True) for num in _value_numbers(value)):
        return "llm_inferred", None, zh.REASON_NUMBER_MISMATCH
    return "quoted", q, None


def messages(
    text: str, problem: ProblemFile, *, rejected: OutputRejected | None = None
) -> list[Message]:
    """Build prompt messages sending ONLY text, options guidance, and numeric criteria."""
    criterion_lines: list[str] = []
    for c in problem.criteria:
        if isinstance(c.input, NumberInput):
            criterion_lines.append(
                zh.CRITERION_LINE.format(
                    id=c.id,
                    name=c.name,
                    unit=c.input.unit or zh.NO_UNIT,
                    definition=c.definition,
                    how_to_get=c.how_to_get,
                )
            )
    criteria_block = "\n".join(criterion_lines) if criterion_lines else zh.NO_NUMERIC_CRITERIA
    user = zh.USER_PROMPT.format(
        noun=problem.options.noun,
        guidance=problem.options.guidance,
        criteria=criteria_block,
        text=text,
    )
    if rejected is not None:
        user += zh.RETRY_NOTE.format(rule=rejected.rule, reason=rejected.reason)
    return [Message(role="system", content=zh.SYSTEM_PROMPT), Message(role="user", content=user)]


def settle(reply: str, text: str, problem: ProblemFile) -> Found:
    """Validate model reply against rules F1–F6."""
    obj = json_object(reply, max_chars=_MAX_REPLY_CHARS)
    try:
        raw = _RawReply.model_validate(obj)
    except ValidationError:
        raise OutputRejected("F1", zh.REJECTED_SHAPE) from None

    numeric_ids = set(_numeric_criteria(problem))
    option_len = len(raw.options)
    seen_cells: set[tuple[int, str]] = set()
    for cell in raw.cells:
        if cell.criterion not in numeric_ids:
            raise OutputRejected("F1", zh.REJECTED_CRITERION)
        if isinstance(cell.option, bool) or not (0 <= cell.option < option_len):
            raise OutputRejected("F1", zh.REJECTED_OPTION_INDEX)
        key = (cell.option, cell.criterion)
        if key in seen_cells:
            raise OutputRejected("F1", zh.REJECTED_DUPLICATE_CELL)
        seen_cells.add(key)

    # F2: keep only valid, unique option names that appear verbatim in `text`.
    kept_options: list[str] = []
    seen_names: set[str] = set()
    old_to_new: dict[int, int] = {}
    for idx, raw_opt in enumerate(raw.options):
        name = raw_opt.name.strip()
        if (
            name in text
            and option_name_problem(name) is None
            and name not in seen_names
            and len(kept_options) < MAX_OPTIONS
        ):
            old_to_new[idx] = len(kept_options)
            kept_options.append(name)
            seen_names.add(name)

    if len(kept_options) < MIN_OPTIONS:
        return Found(options=[], cells=[])

    # F3–F6: classify remaining cells.
    cells: list[FoundCell] = []
    for cell in raw.cells:
        if cell.option not in old_to_new:
            continue
        new_idx = old_to_new[cell.option]
        found_name = kept_options[new_idx]
        source, clean_quote, reason = _classify(
            text=text, found=found_name, value=cell.value, quote=cell.quote
        )
        cells.append(
            FoundCell(
                option=new_idx,
                found=found_name,
                criterion=cell.criterion,
                value=cell.value,
                quote=clean_quote,
                source=source,
                reason=reason,
            )
        )
    return Found(options=kept_options, cells=cells)


def recheck(
    text: str,
    option_count: int,
    cells: Sequence[SubmittedCell],
    problem: ProblemFile,
) -> list[FoundCell]:
    """Re-run F1 and F3–F6 on submitted cells when instantiating a decision (F7)."""
    numeric_ids = set(_numeric_criteria(problem))
    seen_cells: set[tuple[int, str]] = set()
    found_by_option: dict[int, str] = {}
    for cell in cells:
        if isinstance(cell.option, bool) or not (0 <= cell.option < option_count):
            raise InstantiateError(zh.REJECTED_OPTION_INDEX)
        if cell.criterion not in numeric_ids:
            raise InstantiateError(zh.REJECTED_CRITERION)
        key = (cell.option, cell.criterion)
        if key in seen_cells:
            raise InstantiateError(zh.REJECTED_DUPLICATE_CELL)
        seen_cells.add(key)
        found = cell.found.strip()
        prev_found = found_by_option.get(cell.option)
        if prev_found is not None and prev_found != found:
            raise InstantiateError(zh.REJECTED_CONFLICTING_FOUND)
        found_by_option[cell.option] = found

    checked: list[FoundCell] = []
    for cell in cells:
        found = cell.found.strip()
        source, clean_quote, reason = _classify(
            text=text, found=found, value=cell.value, quote=cell.quote
        )
        checked.append(
            FoundCell(
                option=cell.option,
                found=found,
                criterion=cell.criterion,
                value=cell.value,
                quote=clean_quote,
                source=source,
                reason=reason,
            )
        )
    return checked


def fill(client: ChatClient, text: str, problem: ProblemFile, *, budget: float) -> Found:
    """Extract options and numeric cells, retrying at most once on `OutputRejected`."""
    start = time.monotonic()
    try:
        reply = client.complete(messages(text, problem), deadline=budget)
        return settle(reply, text, problem)
    except OutputRejected as rejected:
        remaining = budget - (time.monotonic() - start)
        if remaining <= 0:
            raise
        retry_reply = client.complete(
            messages(text, problem, rejected=rejected), deadline=remaining
        )
        return settle(retry_reply, text, problem)


def apply_filled_to_draft(
    draft: DecisionDraft,
    problem: ProblemFile,
    text: str,
    cells: Sequence[SubmittedCell],
) -> None:
    """Re-check LLM-extracted cells and attach them to `draft` unconfirmed."""
    checked_cells = recheck(text, len(draft.options), cells, problem)
    units = {c.id: c.input.unit for c in problem.criteria if isinstance(c.input, NumberInput)}
    for cell in checked_cells:
        opt_id = draft.options[cell.option].id
        cell_source = (
            Quoted(quote=cell.quote)
            if cell.source == "quoted" and cell.quote is not None
            else LlmInferred(reason=cell.reason or "")
        )
        draft.scores[opt_id][cell.criterion] = DraftQuantity.model_validate(
            {
                "value": cell.value.model_dump(),
                "unit": units[cell.criterion],
                "source": cell_source.model_dump(),
                "confirmed": False,
                "level": None,
            }
        )
    if not draft.description and text.strip():
        draft.description = text
