import math
import re
from collections.abc import Sequence

from pydantic import Field

from quanheng import zh
from quanheng._base import Model
from quanheng.choice.model import (
    BasisQuote,
    ChoiceModel,
    Criterion,
    SuggestedAnchor,
    SuggestedOrder,
)
from quanheng.choice.result import ChoiceResult, Thresholds, TippingPoint
from quanheng.quantity import Exact, Quantity, Range
from quanheng.whatif import Change, WhatIfResult

MAX_TIPPING = 5
MAX_INFO = 3
MIN_INFO_SHARE = 0.01


def fmt_number(x: float) -> str:
    r = float(f"{x:.4g}")
    if abs(r) >= 1000:
        return f"{round(r):,}"
    if r.is_integer():
        return str(int(r))
    return f"{r:g}"


def _whole_percent(p: float) -> int:
    return int(f"{p * 100:.0f}")


def fmt_percent(p: float) -> str:
    """A share as a whole percent that never rounds onto 0% or 100% unless it is exactly that."""
    if p == 0:
        return "0%"
    if p == 1:
        return "100%"
    if p < 0.005:
        return "<1%"
    if p >= 0.995:
        return ">99%"
    # 0.005 * 100 is exactly 0.5 in binary, which rounds half to even, i.e. to 0.
    return f"{max(_whole_percent(p), 1)}%"


def verdict_percent(p: float, thresholds: Thresholds) -> str:
    """The verdict's win rate; never rounded up onto a level threshold that p is below."""
    shown = _whole_percent(p)
    for threshold in (thresholds.clear, thresholds.leaning):
        if p < threshold <= shown / 100:
            return f"{math.floor(p * 1000) / 10:.1f}%"
    return fmt_percent(p)


def _unit(unit: str) -> str:
    return f" {unit}" if unit else ""


def _option_name(model: ChoiceModel, option_id: str) -> str:
    return next(o.name for o in model.options if o.id == option_id)


def _criterion(model: ChoiceModel, criterion_id: str) -> Criterion:
    return next(c for c in model.criteria if c.id == criterion_id)


def _level_label(criterion: Criterion, level_id: str) -> str:
    """The name of a level as the user reads it; the id itself if the level is gone."""
    level = criterion.level(level_id)
    return level.label if level is not None else level_id


def _inline(text: str) -> str:
    """Text a problem file's author wrote, on one line: a sentence here is one line."""
    return re.sub(r"\s*\n\s*", " ", text.strip())


def _numbers_text(nums: list[float]) -> str:
    if len(nums) == 1:
        return fmt_number(nums[0])
    if len(nums) == 2:
        return zh.RANGE_TEXT.format(low=fmt_number(nums[0]), high=fmt_number(nums[1]))
    return zh.THREE_POINT_TEXT.format(
        low=fmt_number(nums[0]), mode=fmt_number(nums[1]), high=fmt_number(nums[2])
    )


def _quantity_text(q: Quantity) -> str:
    v = q.value
    if isinstance(v, Exact):
        return _numbers_text([v.value])
    if isinstance(v, Range):
        return _numbers_text([v.low, v.high])
    return _numbers_text([v.low, v.mode, v.high])


class Line(Model):
    """One sentence of an explanation, optionally about one input of the model."""

    text: str
    target: str | None = None  # e.g. "scores.a.rent" or "weights.rent"


class ContributionLine(Model):
    criterion: str
    name: str
    diff: float  # leader's contribution minus the runner-up's, at central values
    text: str  # the diff as shown, e.g. "+0.15"


class WhySection(Model):
    title: str
    lines: list[ContributionLine]
    note: str | None = None


class Section(Model):
    """A titled list: `items` are about single inputs, `notes` summarise the rest."""

    title: str
    items: list[Line]
    notes: list[str]


class OriginLine(Model):
    """Where one reference value, or one order of levels, came from."""

    target: str  # "criteria.rent.bad" or "criteria.light.level_order"
    text: str
    reason: str | None = None  # the problem file's reason for a value it suggested
    quotes: list[str] = Field(default_factory=list)  # each one says it is unverified


class OriginSection(Model):
    title: str
    items: list[OriginLine]


class ChoiceExplanation(Model):
    """Every sentence the engine says about a result, in display order.

    The interface shows these sentences as they are; the text explanation is built from them.
    """

    title: str
    verdict: str
    reminder: str
    feasibility: list[str]
    why: WhySection | None
    tipping: Section | None
    info: Section | None
    gaps: Section | None
    notes: list[str]
    assumptions: Section
    origins: OriginSection | None = None  # only for a decision built from a problem file
    meta: str


class WhatIfExplanation(Model):
    changes: list[str]
    before: str
    after: str
    flipped: str


def _verdict_line(model: ChoiceModel, result: ChoiceResult) -> str:
    v = result.verdict
    if v.level == "mostly_infeasible" or v.winner is None:
        return zh.VERDICT_INFEASIBLE.format(p=fmt_percent(result.none_feasible_share))
    err = f"±{1.96 * v.std_error * 100:.1f}%"
    template = zh.VERDICT_TOSS_UP if v.level == "toss_up" else zh.VERDICT_DECISIVE
    return template.format(
        level=zh.LEVEL_NAMES[v.level],
        winner=_option_name(model, v.winner),
        p=verdict_percent(v.win_rate, result.meta.thresholds),
        err=err,
    )


def _feasibility_lines(model: ChoiceModel, result: ChoiceResult) -> list[str]:
    lines: list[str] = []
    if result.none_feasible_share > 0 and result.verdict.level != "mostly_infeasible":
        lines.append(zh.SOME_INFEASIBLE.format(p=fmt_percent(result.none_feasible_share)))
    for o in model.options:
        share = result.feasibility.get(o.id, 1.0)
        if share < 1:
            lines.append(zh.OPTION_INFEASIBLE.format(option=o.name, p=fmt_percent(1 - share)))
    return lines


def _why_section(model: ChoiceModel, result: ChoiceResult) -> WhySection | None:
    winner_id = result.verdict.winner
    second_id = result.verdict.runner_up
    if winner_id is None or second_id is None:
        return None
    lines: list[ContributionLine] = []
    for c in model.criteria:
        diff = result.contributions[winner_id][c.id] - result.contributions[second_id][c.id]
        lines.append(ContributionLine(criterion=c.id, name=c.name, diff=diff, text=f"{diff:+.2f}"))
    lines.sort(key=lambda line: -abs(line.diff))  # stable on criterion order
    title = zh.CONTRIB_TITLE.format(
        leader=_option_name(model, winner_id), second=_option_name(model, second_id)
    )
    note: str | None = None
    central_id = result.central_leader
    if central_id is not None and any(w.code == "central_disagrees" for w in result.warnings):
        note = zh.CENTRAL_DISAGREES.format(option=_option_name(model, central_id))
    return WhySection(title=title, lines=lines, note=note)


def _tipping_line(model: ChoiceModel, t: TippingPoint) -> str:
    assert t.flips_at is not None
    # Equal means pinning the input at its central value already flips: there is no direction.
    at_current = t.flips_at == t.current
    direction = zh.BELOW if t.flips_at < t.current else zh.ABOVE
    parts = t.target.split(".")
    if parts[0] == "weights":
        criterion = _criterion(model, parts[1]).name
        value = f"{t.flips_at:.2f}"
        if at_current:
            return zh.TIPPING_WEIGHT_AT_CURRENT.format(criterion=criterion, value=value)
        return zh.TIPPING_WEIGHT.format(
            criterion=criterion, direction=direction, value=value, current=f"{t.current:.2f}"
        )
    crit = _criterion(model, parts[2])
    option = _option_name(model, parts[1])
    held = model.scores[parts[1]][parts[2]].level
    if t.level is not None and held is not None and crit.levels is not None:
        # A cell that holds a level is told in the names of its levels, never in scores.
        # "Or worse" is said only when the engine found it so: there are levels beyond the
        # reported one, and every one of them flips the verdict too.
        order = [level.id for level in crit.levels]
        beyond = ""
        if t.and_beyond:
            worse = order.index(t.level) < order.index(held)
            beyond = zh.OR_WORSE if worse else zh.OR_BETTER
        return zh.TIPPING_LEVEL.format(
            option=option,
            criterion=crit.name,
            level=_level_label(crit, t.level),
            beyond=beyond,
            current=_level_label(crit, held),
        )
    value = fmt_number(t.flips_at)
    if at_current:
        return zh.TIPPING_SCORE_AT_CURRENT.format(
            option=option, criterion=crit.name, value=value, unit=_unit(crit.unit)
        )
    return zh.TIPPING_SCORE.format(
        option=option,
        criterion=crit.name,
        direction=direction,
        value=value,
        unit=_unit(crit.unit),
        stated=_quantity_text(model.scores[parts[1]][parts[2]]),
    )


def _tipping_section(model: ChoiceModel, result: ChoiceResult) -> Section:
    with_value = [t for t in result.tipping_points if t.flips_at is not None]
    without = len(result.tipping_points) - len(with_value)
    items = [Line(text=_tipping_line(model, t), target=t.target) for t in with_value[:MAX_TIPPING]]
    notes: list[str] = []
    hidden = len(with_value) - MAX_TIPPING
    if hidden > 0:
        notes.append(zh.TIPPING_MORE.format(k=hidden))
    if not with_value:
        notes.append(zh.TIPPING_NONE)
    elif without:
        notes.append(zh.TIPPING_REST.format(n=without))
    return Section(title=zh.TIPPING_TITLE, items=items, notes=notes)


def _info_section(model: ChoiceModel, result: ChoiceResult) -> Section:
    winner = result.verdict.winner
    shown = [i for i in result.info_values if i.share >= MIN_INFO_SHARE][:MAX_INFO]
    if not shown or winner is None:
        return Section(title=zh.INFO_TITLE, items=[], notes=[zh.INFO_NONE])
    leader = _option_name(model, winner)
    items: list[Line] = []
    for info in shown:
        parts = info.target.split(".")
        low = fmt_percent(info.leader_win_rate_low)
        high = fmt_percent(info.leader_win_rate_high)
        if parts[0] == "weights":
            text = zh.INFO_WEIGHT.format(
                criterion=_criterion(model, parts[1]).name, leader=leader, low=low, high=high
            )
        else:
            text = zh.INFO_SCORE.format(
                option=_option_name(model, parts[1]),
                criterion=_criterion(model, parts[2]).name,
                leader=leader,
                low=low,
                high=high,
            )
        items.append(Line(text=text, target=info.target))
    return Section(title=zh.INFO_TITLE, items=items, notes=[])


def _gap_section(model: ChoiceModel, result: ChoiceResult) -> Section:
    items: list[Line] = []
    for g in result.constraint_gaps:
        constraint = model.constraints[g.index]
        crit = _criterion(model, g.criterion)
        option = _option_name(model, g.nearest_option)
        threshold = fmt_number(constraint.threshold)
        target = f"constraints.{g.index}.threshold"
        if g.gap == 0:  # met at central values; it is the samples that mostly fail it
            text = zh.GAP_LINE_CENTRAL_MET.format(
                criterion=crit.name, op=constraint.op, threshold=threshold, option=option
            )
        else:
            text = zh.GAP_LINE.format(
                criterion=crit.name,
                op=constraint.op,
                threshold=threshold,
                option=option,
                gap=fmt_number(g.gap),
                unit=_unit(crit.unit),
            )
        items.append(Line(text=text, target=target))
    return Section(title=zh.GAP_TITLE, items=items, notes=[])


def _notes(model: ChoiceModel, result: ChoiceResult) -> list[str]:
    lines: list[str] = []
    for w in result.warnings:
        if w.code == "outside_anchors" and w.target is not None:
            parts = w.target.split(".")
            lines.append(
                zh.OUTSIDE_ANCHORS.format(
                    option=_option_name(model, parts[1]),
                    criterion=_criterion(model, parts[2]).name,
                )
            )
    if any(w.code == "poor_consistency" for w in result.warnings):
        lines.append(zh.POOR_CONSISTENCY_NOTE)
    return lines


def _assumption_lines(model: ChoiceModel) -> list[str]:
    lines = list(zh.ASSUMPTION_LINES)
    if any(c.levels is not None for c in model.criteria):
        lines.append(zh.ASSUMPTION_LEVEL_SCORES)
    for dependency in model.dependencies:
        a, b = (_criterion(model, cid).name for cid in dependency.criteria)
        lines.append(zh.ASSUMPTION_DEPENDENCY.format(a=a, b=b, note=_inline(dependency.note)))
    return lines


def _quote_line(quote: BasisQuote) -> str:
    source = quote.source
    details = [source.publisher, source.url or ""]
    details.append(zh.ORIGIN_QUOTE_ACCESSED.format(date=source.accessed))
    shown = zh.ORIGIN_QUOTE_SOURCE.format(
        title=source.title, details=zh.LIST_COMMA.join(d for d in details if d)
    )
    return zh.ORIGIN_QUOTE.format(text=_inline(quote.text), source=shown)


def _origin_section(model: ChoiceModel) -> OriginSection | None:
    """What a problem file suggested, what became of it, and the reasons it gave.

    The reasons and quotes are the file author's words. Nothing checked the quotes against
    their sources, and each line says so.
    """
    items: list[OriginLine] = []
    for c in model.criteria:
        if c.anchors is not None:
            sides = (("bad", c.bad, c.anchors.bad), ("good", c.good, c.anchors.good))
            for side, value, origin in sides:
                if not isinstance(origin, SuggestedAnchor):
                    continue
                text = zh.ORIGIN_ANCHOR[origin.state].format(
                    criterion=c.name,
                    side=zh.SIDE_NAMES[side],
                    value=fmt_number(value),
                    unit=_unit(c.unit),
                    suggested=fmt_number(origin.suggested),
                )
                items.append(
                    OriginLine(
                        target=f"criteria.{c.id}.{side}",
                        text=text,
                        reason=_inline(origin.basis.reason),
                        quotes=[_quote_line(q) for q in origin.basis.quotes],
                    )
                )
        if c.levels is not None and isinstance(c.level_order, SuggestedOrder):
            text = zh.ORIGIN_ORDER[c.level_order.state].format(
                criterion=c.name,
                order=zh.LEVEL_ARROW.join(level.label for level in c.levels),
                suggested=zh.LEVEL_ARROW.join(
                    _level_label(c, level_id) for level_id in c.level_order.suggested
                ),
            )
            items.append(OriginLine(target=f"criteria.{c.id}.level_order", text=text))
    return OriginSection(title=zh.ORIGINS_TITLE, items=items) if items else None


def _meta_line(model: ChoiceModel, result: ChoiceResult) -> str:
    m = result.meta
    line = zh.META_LINE.format(
        samples=fmt_number(m.samples),
        seed=str(m.seed),
        engine=m.engine_version,
        numpy=m.numpy_version,
    )
    if model.problem is not None:
        line += zh.META_PROBLEM.format(id=model.problem.id, version=model.problem.version)
    return line


def explain_sections(model: ChoiceModel, result: ChoiceResult) -> ChoiceExplanation:
    infeasible = result.verdict.level == "mostly_infeasible"
    return ChoiceExplanation(
        title=model.title,
        verdict=_verdict_line(model, result),
        reminder=zh.REMINDER,
        feasibility=_feasibility_lines(model, result),
        why=None if infeasible else _why_section(model, result),
        tipping=None if infeasible else _tipping_section(model, result),
        info=None if infeasible else _info_section(model, result),
        gaps=_gap_section(model, result) if infeasible else None,
        notes=_notes(model, result),
        assumptions=Section(title=zh.ASSUMPTIONS_TITLE, items=[], notes=_assumption_lines(model)),
        origins=_origin_section(model),
        meta=_meta_line(model, result),
    )


def _bulleted(section: Section) -> list[str]:
    return [
        section.title,
        *(zh.BULLET + line.text for line in section.items),
        *(zh.BULLET + note for note in section.notes),
    ]


def render_text(e: ChoiceExplanation) -> str:
    """The plain-text explanation the command line prints."""
    blocks = [[e.title, e.verdict, e.reminder, *e.feasibility]]
    if e.gaps is not None:
        blocks.append(_bulleted(e.gaps))
    if e.why is not None:
        why = [e.why.title]
        why.extend(
            zh.INDENT + zh.CONTRIB_LINE.format(criterion=line.name, diff=line.text)
            for line in e.why.lines
        )
        if e.why.note is not None:
            why.append(e.why.note)
        blocks.append(why)
    if e.tipping is not None:
        blocks.append(_bulleted(e.tipping))
    if e.info is not None:
        info = [e.info.title]
        info.extend(
            zh.NUMBERED.format(n=n) + line.text for n, line in enumerate(e.info.items, start=1)
        )
        info.extend(zh.INDENT + note for note in e.info.notes)
        blocks.append(info)
    blocks.append(e.notes)
    blocks.append(_bulleted(e.assumptions))
    if e.origins is not None:
        origins = [e.origins.title]
        for item in e.origins.items:
            origins.append(zh.BULLET + item.text)
            if item.reason is not None:
                origins.append(zh.DETAIL + zh.ORIGIN_REASON.format(reason=item.reason))
            origins.extend(zh.DETAIL + quote for quote in item.quotes)
        blocks.append(origins)
    blocks.append([e.meta])
    return "\n\n".join("\n".join(b) for b in blocks if b)


def explain_choice(model: ChoiceModel, result: ChoiceResult) -> str:
    return render_text(explain_sections(model, result))


def _change_line(model: ChoiceModel, change: Change) -> str:
    parts = change.target.split(".")
    before, after = change.before, change.after
    if parts[0] == "weights":
        name = zh.WHATIF_WEIGHT_TARGET.format(criterion=_criterion(model, parts[1]).name)
        b, a = f"{before[0]:.2f}", f"{after[0]:.2f}"
    elif parts[0] == "constraints":
        crit_id = model.constraints[int(parts[1])].criterion
        name = zh.WHATIF_CONSTRAINT_TARGET.format(criterion=_criterion(model, crit_id).name)
        b, a = fmt_number(before[0]), fmt_number(after[0])
    else:
        crit = _criterion(model, parts[2])
        name = zh.WHATIF_SCORE_TARGET.format(
            option=_option_name(model, parts[1]), criterion=crit.name
        )
        if change.before_level is not None and change.after_level is not None:
            b, a = _level_label(crit, change.before_level), _level_label(crit, change.after_level)
        else:
            b, a = _numbers_text(before), _numbers_text(after)
    return zh.WHATIF_CHANGE.format(target=name, before=b, after=a)


def explain_changes(model: ChoiceModel, changes: Sequence[Change]) -> list[str]:
    """Each change as the sentence a what-if shows for it: what, before, after. No solving."""
    return [_change_line(model, c) for c in changes]


def explain_whatif_sections(model: ChoiceModel, whatif: WhatIfResult) -> WhatIfExplanation:
    return WhatIfExplanation(
        changes=[_change_line(model, c) for c in whatif.changes],
        before=_verdict_line(model, whatif.before),
        after=_verdict_line(model, whatif.after),
        flipped=zh.WHATIF_FLIPPED if whatif.winner_changed else zh.WHATIF_NOT_FLIPPED,
    )


def explain_whatif(model: ChoiceModel, whatif: WhatIfResult) -> str:
    e = explain_whatif_sections(model, whatif)
    lines = [*e.changes, zh.WHATIF_BEFORE.format(verdict=e.before)]
    lines.append(zh.WHATIF_AFTER.format(verdict=e.after))
    lines.append(e.flipped)
    return "\n".join(lines)
