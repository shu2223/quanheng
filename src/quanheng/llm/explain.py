"""Explanation prompts, guardrails (E1-E7), and single-pass segment assembly (design 8)."""

import re
import time
from collections.abc import Callable, Sequence
from typing import Literal

from quanheng._base import Model
from quanheng.choice.explain import ChoiceExplanation
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult
from quanheng.llm.chat import ChatClient, Message
from quanheng.llm.errors import OutputRejected, Unreachable
from quanheng.llm.facts import Fact, fact_table
from quanheng.llm.reply import json_object
from quanheng.llm.wording import foreign_char, numeral_in, quantity_word_in, verdict_word_in
from quanheng.llm.zh import explain as zh

_MAX_REPLY_CHARS = 4000
_MAX_PARAGRAPHS = 3
_MAX_PARAGRAPH_CHARS = 300
_PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")


class Segment(Model):
    """One piece of an explanation paragraph: model-written prose or a code-filled fact."""

    kind: Literal["text", "fact"]
    text: str
    key: str | None = None


def messages(facts: Sequence[Fact], *, rejected: OutputRejected | None = None) -> list[Message]:
    """Build the system and user messages for the explanation call from `facts` only."""
    rows = [zh.USER_ROW.format(key=f.key, meaning=f.meaning, text=f.text) for f in facts]
    user_parts = [zh.USER_HEADER, *rows, zh.USER_FOOTER]
    user_content = "\n".join(user_parts)
    if rejected is not None:
        user_content += zh.USER_RETRY.format(rule=rejected.rule, reason=rejected.reason)
    return [
        Message(role="system", content=zh.SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def _extract_paragraphs(reply: str) -> list[str]:
    obj = json_object(reply, max_chars=_MAX_REPLY_CHARS)
    if set(obj.keys()) != {"paragraphs"}:
        raise OutputRejected("E1", zh.REJECTED_E1_FIELDS)
    paragraphs = obj["paragraphs"]
    if not isinstance(paragraphs, list) or not 1 <= len(paragraphs) <= _MAX_PARAGRAPHS:
        raise OutputRejected("E1", zh.REJECTED_E1_COUNT)
    for paragraph in paragraphs:
        if (
            not isinstance(paragraph, str)
            or not paragraph.strip()
            or len(paragraph) > _MAX_PARAGRAPH_CHARS
        ):
            raise OutputRejected("E1", zh.REJECTED_E1_ITEM)
    return paragraphs


def _outside_pieces(paragraph: str, fact_map: dict[str, Fact]) -> list[str]:
    """Verify placeholders (E2) and return all text spans outside `{{...}}`."""
    pieces: list[str] = []
    pos = 0
    for match in _PLACEHOLDER.finditer(paragraph):
        key = match.group(1)
        if key not in fact_map:
            raise OutputRejected("E2", zh.REJECTED_E2_UNKNOWN_PLACEHOLDER)
        if match.start() > pos:
            pieces.append(paragraph[pos : match.start()])
        pos = match.end()
    if pos < len(paragraph):
        pieces.append(paragraph[pos:])
    return pieces


def _assemble(paragraph: str, fact_map: dict[str, Fact]) -> list[Segment]:
    """Split `paragraph` into prose and filled facts in one pass without re-scanning facts."""
    segments: list[Segment] = []
    pos = 0
    for match in _PLACEHOLDER.finditer(paragraph):
        if match.start() > pos:
            segments.append(Segment(kind="text", text=paragraph[pos : match.start()]))
        key = match.group(1)
        segments.append(Segment(kind="fact", text=fact_map[key].text, key=key))
        pos = match.end()
    if pos < len(paragraph):
        segments.append(Segment(kind="text", text=paragraph[pos:]))
    return segments


def _names_written_in(piece: str, names: Sequence[str]) -> bool:
    bare = piece.replace(" ", "")
    return any(
        name and (name in piece or (name.replace(" ", "") and name.replace(" ", "") in bare))
        for name in names
    )


def settle(reply: str, facts: Sequence[Fact], names: Sequence[str]) -> list[list[Segment]]:
    """Validate `reply` against rules E1-E7 and return segmented paragraphs.

    Raises `OutputRejected` if any rule fails. Never re-scans filled fact text.
    """
    paragraphs = _extract_paragraphs(reply)
    fact_map = {f.key: f for f in facts}
    all_outside = [_outside_pieces(p, fact_map) for p in paragraphs]

    checks: tuple[tuple[Callable[[str], bool], str, str], ...] = (
        (lambda piece: foreign_char(piece) is not None, "E3", zh.REJECTED_E3_FOREIGN_CHAR),
        (lambda piece: numeral_in(piece) is not None, "E4", zh.REJECTED_E4_NUMERAL),
        (lambda piece: quantity_word_in(piece) is not None, "E5", zh.REJECTED_E5_QUANTITY),
        (lambda piece: verdict_word_in(piece) is not None, "E6", zh.REJECTED_E6_VERDICT),
        (lambda piece: _names_written_in(piece, names), "E7", zh.REJECTED_E7_NAME),
    )
    for failed, rule, reason in checks:
        for pieces in all_outside:
            for piece in pieces:
                if failed(piece):
                    raise OutputRejected(rule, reason)

    return [_assemble(p, fact_map) for p in paragraphs]


def _forbidden_names(model: ChoiceModel) -> list[str]:
    names = [o.name for o in model.options]
    names.extend(c.name for c in model.criteria)
    for c in model.criteria:
        if c.levels is not None:
            names.extend(level.label for level in c.levels)
    return names


def explain(
    client: ChatClient,
    model: ChoiceModel,
    result: ChoiceResult,
    explanation: ChoiceExplanation,
    *,
    budget: float,
) -> list[list[Segment]]:
    """Ask `client` for a supplementary explanation and validate it, retrying once on rejection."""
    end = time.monotonic() + budget
    facts = fact_table(model, result, explanation)
    names = _forbidden_names(model)

    remaining = min(budget, end - time.monotonic())
    if remaining <= 0:
        raise Unreachable("timeout")

    reply = client.complete(messages(facts), deadline=remaining)
    try:
        return settle(reply, facts, names)
    except OutputRejected as exc:
        remaining = min(budget, end - time.monotonic())
        if remaining <= 0:
            raise
        retry_reply = client.complete(messages(facts, rejected=exc), deadline=remaining)
        return settle(retry_reply, facts, names)
