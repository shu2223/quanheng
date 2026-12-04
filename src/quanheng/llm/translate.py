"""Natural-language what-if translation: target table, prompt, W1-W6 checks, single retry."""

import time
from typing import Literal

from pydantic import ValidationError

from quanheng._base import Model
from quanheng.choice.explain import explain_changes
from quanheng.choice.model import ChoiceModel, Criterion, Option
from quanheng.errors import PatchError, QuanhengError
from quanheng.llm.chat import ChatClient, Message
from quanheng.llm.errors import OutputRejected, Unreachable
from quanheng.llm.reply import json_object
from quanheng.llm.wording import reads_as_amount, reads_as_factor
from quanheng.llm.zh import translate as zh
from quanheng.quantity import Exact, Quantity, Range
from quanheng.whatif import PatchOp, apply_patch

_MAX_OPS = 5
_MAX_QUOTE_CHARS = 200
_MAX_REPLY_CHARS = 4000


class Translated(Model):
    """One validated patch operation with its verbatim quote and engine before/after line."""

    op: PatchOp
    quote: str
    text: str


class _RawOp(Model):
    target: str
    op: Literal["set", "scale", "shift"]
    value: float | None = None
    level: str | None = None
    quote: str


def _plain(x: float) -> str:
    return f"{x:,.0f}" if x.is_integer() else f"{x:,}"


def _quantity_text(quantity: Quantity) -> str:
    value = quantity.value
    if isinstance(value, Exact):
        return _plain(value.value)
    if isinstance(value, Range):
        return f"{_plain(value.low)}–{_plain(value.high)}"
    return f"{_plain(value.low)}–{_plain(value.high)}，最可能 {_plain(value.mode)}"


def _unit_suffix(unit: str) -> str:
    return zh.UNIT_SUFFIX.format(unit=unit) if unit else ""


def _target_lines(model: ChoiceModel) -> list[str]:
    """Build the safe target table: only names, ids, current cell/weight/constraint values."""
    lines: list[str] = []
    crit_by_id = {c.id: c for c in model.criteria}

    for opt in model.options:
        for crit in model.criteria:
            target = f"scores.{opt.id}.{crit.id}"
            cell = model.scores[opt.id][crit.id]
            if cell.level is not None and crit.levels is not None:
                held = crit.level(cell.level)
                held_label = held.label if held is not None else cell.level
                levels_text = zh.LIST_COMMA.join(
                    zh.LEVEL_ITEM.format(id=lvl.id, label=lvl.label) for lvl in crit.levels
                )
                lines.append(
                    zh.SCORE_LEVEL_ROW.format(
                        target=target,
                        option=opt.name,
                        criterion=crit.name,
                        current_id=cell.level,
                        current_label=held_label,
                        levels=levels_text,
                    )
                )
            else:
                lines.append(
                    zh.SCORE_NUMBER_ROW.format(
                        target=target,
                        option=opt.name,
                        criterion=crit.name,
                        value=_quantity_text(cell),
                        unit=_unit_suffix(crit.unit),
                    )
                )

    if len(model.criteria) > 1:
        norm = model.weights.normalized()
        for crit in model.criteria:
            lines.append(
                zh.WEIGHT_ROW.format(
                    target=f"weights.{crit.id}",
                    criterion=crit.name,
                    weight=f"{norm[crit.id]:.2f}",
                )
            )

    for idx, constraint in enumerate(model.constraints):
        crit = crit_by_id[constraint.criterion]
        lines.append(
            zh.CONSTRAINT_ROW.format(
                target=f"constraints.{idx}.threshold",
                criterion=crit.name,
                op=constraint.op,
                threshold=_plain(constraint.threshold),
                unit=_unit_suffix(crit.unit),
            )
        )

    return lines


def messages(
    question: str,
    model: ChoiceModel,
    *,
    rejected: OutputRejected | None = None,
) -> list[Message]:
    """Prompt messages for translating `question` against `model`.

    Excludes title, description, option notes, sources/quotes, anchors, dependencies, and results.
    """
    user_content = zh.USER_PROMPT.format(
        targets="\n".join(_target_lines(model)),
        question=question,
    )
    if rejected is not None:
        user_content += zh.RETRY_NOTE.format(rule=rejected.rule, reason=rejected.reason)
    return [
        Message(role="system", content=zh.SYSTEM_PROMPT),
        Message(role="user", content=user_content),
    ]


def _check_target_and_quote(
    patch_op: PatchOp,
    quote: str,
    model: ChoiceModel,
    options_by_id: dict[str, Option],
    criteria_by_id: dict[str, Criterion],
) -> None:
    """Verify target existence (W2) and that `quote` names the target (W5)."""
    parts = patch_op.target.split(".")
    head = parts[0]

    if head == "scores" and len(parts) == 3:
        oid, cid = parts[1], parts[2]
        opt = options_by_id.get(oid)
        crit = criteria_by_id.get(cid)
        if opt is None or crit is None or oid not in model.scores or cid not in model.scores[oid]:
            raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
        lvl = None
        if patch_op.level is not None:
            if crit.levels is None:
                raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
            lvl = crit.level(patch_op.level)
            if lvl is None:
                raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
        if opt.name not in quote or crit.name not in quote:
            raise OutputRejected("W5", zh.REJECTED_W5_SCORE)
        if lvl is not None and lvl.label not in quote:
            raise OutputRejected("W5", zh.REJECTED_W5_LEVEL)
        return

    if head == "weights" and len(parts) == 2:
        cid = parts[1]
        crit = criteria_by_id.get(cid)
        if crit is None or cid not in model.weights.values:
            raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
        if crit.name not in quote or "权重" not in quote:
            raise OutputRejected("W5", zh.REJECTED_W5_WEIGHT)
        return

    if head == "constraints" and len(parts) == 3 and parts[2] == "threshold":
        idx_str = parts[1]
        if not (
            idx_str.isascii()
            and idx_str.isdigit()
            and (idx_str == "0" or not idx_str.startswith("0"))
        ):
            raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
        idx = int(idx_str)
        if idx >= len(model.constraints):
            raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
        crit = criteria_by_id.get(model.constraints[idx].criterion)
        if crit is None:
            raise OutputRejected("W2", zh.REJECTED_W2_TARGET)
        if crit.name not in quote or not any(kw in quote for kw in zh.CONSTRAINT_KEYWORDS):
            raise OutputRejected("W5", zh.REJECTED_W5_CONSTRAINT)
        return

    raise OutputRejected("W2", zh.REJECTED_W2_TARGET)


def settle(reply: str, question: str, model: ChoiceModel) -> list[Translated]:
    """Validate the model's JSON reply against W1-W6 and compute before/after texts via W2."""
    obj = json_object(reply, max_chars=_MAX_REPLY_CHARS)
    if set(obj.keys()) != {"ops"} or not isinstance(obj["ops"], list) or len(obj["ops"]) > _MAX_OPS:
        raise OutputRejected("W1", zh.REJECTED_W1_SHAPE)

    raw_items = obj["ops"]
    if not raw_items:
        return []

    patch_ops: list[PatchOp] = []
    quotes: list[str] = []
    seen_targets: set[str] = set()
    options_by_id = {o.id: o for o in model.options}
    criteria_by_id = {c.id: c for c in model.criteria}

    for item in raw_items:
        try:
            raw = _RawOp.model_validate(item)
            patch_op = PatchOp(target=raw.target, op=raw.op, value=raw.value, level=raw.level)
        except ValidationError:
            raise OutputRejected("W1", zh.REJECTED_W1_ITEM) from None

        if patch_op.target in seen_targets:
            raise OutputRejected("W3", zh.REJECTED_W3_DUPLICATE)
        seen_targets.add(patch_op.target)

        quote = raw.quote.strip()
        if not (1 <= len(quote) <= _MAX_QUOTE_CHARS) or quote not in question:
            raise OutputRejected("W4", zh.REJECTED_W4_QUOTE)

        _check_target_and_quote(patch_op, quote, model, options_by_id, criteria_by_id)

        if patch_op.value is not None:
            if patch_op.op == "scale":
                if not reads_as_factor(patch_op.value, quote):
                    raise OutputRejected("W6", zh.REJECTED_W6_FACTOR)
            elif not reads_as_amount(patch_op.value, quote):
                raise OutputRejected("W6", zh.REJECTED_W6_AMOUNT)

        patch_ops.append(patch_op)
        quotes.append(quote)

    try:
        _, changes = apply_patch(model, patch_ops)
    except (PatchError, ValidationError, QuanhengError):
        raise OutputRejected("W2", zh.REJECTED_W2_APPLY) from None

    texts = explain_changes(model, changes)
    return [
        Translated(op=patch_op, quote=quote, text=text)
        for patch_op, quote, text in zip(patch_ops, quotes, texts, strict=True)
    ]


def translate(
    client: ChatClient,
    model: ChoiceModel,
    question: str,
    *,
    budget: float,
) -> list[Translated]:
    """Translate `question` into validated what-if ops, retrying at most once on OutputRejected."""
    deadline = time.monotonic() + budget
    rejected: OutputRejected | None = None
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if rejected is not None:
                raise rejected
            raise Unreachable("timeout")
        reply = client.complete(
            messages(question, model, rejected=rejected),
            deadline=remaining,
        )
        try:
            return settle(reply, question, model)
        except OutputRejected as exc:
            rejected = exc
            if attempt == 1:
                raise
    assert rejected is not None
    raise rejected
