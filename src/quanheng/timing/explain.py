"""The sentences the engine says about a timing result, in display order (design 6.5, 7, 9.1).

The interface shows these sentences as they are, and the text explanation is built from them:
neither writes a verdict of its own, nor the reminder that a share is no chance of anything.
"""

from collections.abc import Callable
from typing import Literal

from quanheng import zh as common
from quanheng._base import Model
from quanheng.patch import Change
from quanheng.robustness import InfoValue
from quanheng.text import (
    Line,
    Section,
    bulleted,
    fmt_money,
    fmt_number,
    fmt_percent,
    fmt_rate,
    format_numbers,
    format_quantity,
    verdict_percent,
)
from quanheng.timing import zh
from quanheng.timing.evaluate import TIE_REL_TOL
from quanheng.timing.model import TimingModel
from quanheng.timing.result import TimingResult, TimingTippingPoint, TimingWarning
from quanheng.timing.whatif import TimingWhatIfResult

MAX_TIPPING = 5
MAX_INFO = 3
MIN_INFO_SHARE = 0.01
SHOWN_CHANCE = 1e-9  # a thing that may happen with less chance than this is left out of the text

Kind = Literal["probability", "ratio", "money"]

ASSUMPTION_SENTENCES = {
    "independent_inputs": common.ASSUMPTION_INDEPENDENT,
    "uniform_range": common.ASSUMPTION_UNIFORM_RANGE,
    "triangular_three_point": common.ASSUMPTION_TRIANGULAR_THREE_POINT,
    "expected_cost": zh.ASSUMPTION_EXPECTED_COST,
    "single_time_point": zh.ASSUMPTION_SINGLE_TIME_POINT,
    "exclusive_outcomes": zh.ASSUMPTION_EXCLUSIVE_OUTCOMES,
    "own_estimates": zh.ASSUMPTION_OWN_ESTIMATES,
    "no_waiting_cost": zh.ASSUMPTION_NO_WAITING_COST,
    "waiting_cost_is_yours": zh.ASSUMPTION_WAITING_COST_IS_YOURS,
}


class TimingOutcomeRow(Model):
    outcome: str
    label: str
    probability: str  # as written, with its range
    now: str
    wait: str
    text: str  # the whole line, as the command line prints it


class TimingOutcomesSection(Model):
    title: str
    note: str
    rows: list[TimingOutcomeRow]


class TimingTermLine(Model):
    term: str
    name: str
    value: float  # positive speaks for the way that leads
    text: str


class TimingWhySection(Model):
    title: str
    heading: str = ""
    subtitle: str = ""
    lines: list[TimingTermLine]


class TimingInputInfo(Model):
    target: str
    name: str
    kind: Kind
    stated: str  # what the file says it is now


class TimingExplanation(Model):
    """Every sentence the engine says about a result, in display order."""

    title: str
    verdict: str
    verdict_headline: str = ""
    verdict_detail: str = ""
    reminder: str
    caveats: list[str]
    costs: Section
    outcomes: TimingOutcomesSection
    why: TimingWhySection | None
    tipping: Section | None
    info: Section | None
    notes: list[str]
    assumptions: Section
    inputs: list[TimingInputInfo]
    meta: str


class TimingWhatIfExplanation(Model):
    changes: list[str]
    before: str
    after: str
    flipped: str
    notes: list[str]


class _Words:
    """How a model's numbers are written: its unit, its names, and each input's kind."""

    def __init__(self, model: TimingModel) -> None:
        self.model = model
        self.unit = f" {model.unit}" if model.unit else ""
        self.now = model.now.name.strip()
        self.wait = model.wait_name.strip()

    def name_of(self, way: str) -> str:
        return self.now if way == "now" else self.wait

    def kind(self, target: str) -> Kind:
        if target.endswith(".probability"):
            return "probability"
        return "ratio" if self.model.is_relative(target) else "money"

    def money(self, x: float) -> str:
        return f"{fmt_money(x)}{self.unit}"

    def plain(self, target: str) -> Callable[[float], str]:
        """A number of this input without its unit or its 'share of the price'."""
        return fmt_money if self.kind(target) == "money" else fmt_rate

    def value(self, target: str, x: float) -> str:
        """A value of the input, said in full: 15,534 日元; 39.89%; 现价的 7.405%."""
        kind = self.kind(target)
        if kind == "money":
            return self.money(x)
        if kind == "ratio":
            return zh.TIPPING_RELATIVE.format(value=fmt_rate(x))
        return fmt_rate(x)

    def stated(self, target: str) -> str:
        """What the file says the input is, without a unit (as the tipping sentences say it)."""
        quantity = self.model.quantity(target)
        assert quantity is not None
        text = format_quantity(quantity, self.plain(target))
        if self.kind(target) == "ratio":
            return zh.TIPPING_RELATIVE.format(value=text)
        return text

    def stated_in_full(self, target: str) -> str:
        if target == "wait.cost" and self.model.wait_cost_omitted:
            return zh.INPUT_OMITTED
        quantity = self.model.quantity(target)
        assert quantity is not None
        if self.kind(target) == "money":
            return format_quantity(quantity, self.money)
        return self.stated(target)


def _differs(low: float, high: float) -> bool:
    return high - low > TIE_REL_TOL * max(abs(low), abs(high))


def _with_range(text: str, low: float, high: float, plain: Callable[[float], str]) -> str:
    if not _differs(low, high):
        return text
    return text + zh.RANGE_IN_BRACKETS.format(low=plain(low), high=plain(high))


def verdict_line(model: TimingModel, result: TimingResult) -> str:
    words = _Words(model)
    v = result.verdict
    if v.level == "fixed":
        if v.winner is None:
            return zh.VERDICT_FIXED_SAME.format(a=words.now, b=words.wait)
        return zh.VERDICT_FIXED.format(winner=words.name_of(v.winner))
    samples = fmt_number(result.meta.samples)
    if v.winner is None:
        return zh.VERDICT_TOSS_UP_EQUAL.format(samples=samples, a=words.now, b=words.wait)
    error = f"±{1.96 * v.std_error * 100:.1f}%"
    template = zh.VERDICT_TOSS_UP if v.level == "toss_up" else zh.VERDICT_DECISIVE
    return template.format(
        level=common.LEVEL_NAMES.get(v.level, ""),
        winner=words.name_of(v.winner),
        samples=samples,
        p=verdict_percent(v.win_rate, result.meta.thresholds),
        err=error,
    )


def _cost_section(model: TimingModel, result: TimingResult) -> Section:
    words = _Words(model)
    now, wait = result.costs["now"], result.costs["wait"]
    items: list[Line] = []
    for name, spread in ((words.now, now), (words.wait, wait)):
        mean = words.money(spread.mean)
        if _differs(spread.p5, spread.p95):
            text = zh.COST_LINE.format(
                name=name,
                mean=mean,
                low=fmt_money(spread.p5),
                high=fmt_money(spread.p95),
                unit=words.unit,
            )
        else:
            text = zh.COST_LINE_NO_RANGE.format(name=name, mean=mean)
        items.append(Line(text=text))
    scale = max(abs(now.mean), abs(wait.mean))
    tolerance = TIE_REL_TOL * scale

    def saved(x: float) -> str:
        if abs(x) <= tolerance:
            return zh.SAVINGS_EQUAL
        template = zh.SAVES if x > 0 else zh.COSTS_MORE
        return template.format(amount=words.money(abs(x)))

    s = result.savings
    mean = (
        zh.SAVINGS_MEAN_SAME
        if abs(s.mean) <= tolerance
        else zh.SAVINGS_MEAN.format(phrase=saved(s.mean))
    )
    if _differs(s.p5, s.p95):
        text = zh.SAVINGS_LINE.format(
            wait=words.wait, now=words.now, mean=mean, low=saved(s.p5), high=saved(s.p95)
        )
    else:
        text = zh.SAVINGS_LINE_NO_RANGE.format(wait=words.wait, now=words.now, mean=mean)
    items.append(Line(text=text))
    return Section(title=zh.COSTS_TITLE, items=items, notes=[])


def _outcomes_section(model: TimingModel, result: TimingResult) -> TimingOutcomesSection:
    words = _Words(model)
    rows: list[TimingOutcomeRow] = []
    for o in result.outcomes:
        if o.probability <= SHOWN_CHANCE:
            continue
        chance = _with_range(
            fmt_rate(o.probability), o.probability_low, o.probability_high, fmt_rate
        )
        now = _with_range(words.money(o.now), o.now_low, o.now_high, fmt_money)
        wait = _with_range(words.money(o.wait), o.wait_low, o.wait_high, fmt_money)
        label = zh.OUTCOME_LABELS[o.outcome]
        text = zh.OUTCOME_LINE.format(
            label=label,
            probability=chance,
            now_name=words.now,
            now=now,
            wait_name=words.wait,
            wait=wait,
        )
        rows.append(
            TimingOutcomeRow(
                outcome=o.outcome, label=label, probability=chance, now=now, wait=wait, text=text
            )
        )
    return TimingOutcomesSection(title=zh.OUTCOMES_TITLE, note=zh.OUTCOMES_NOTE, rows=rows)


def _why_section(model: TimingModel, result: TimingResult) -> TimingWhySection | None:
    winner = result.verdict.winner
    if winner is None:
        return None
    words = _Words(model)
    other = "wait" if winner == "now" else "now"
    tolerance = TIE_REL_TOL * max(abs(result.costs["now"].mean), abs(result.costs["wait"].mean))
    lines: list[TimingTermLine] = []
    for t in result.terms:
        # What speaks for waiting is what speaks against buying now, and the other way round.
        value = t.value if winner == "wait" else -t.value
        if abs(value) <= tolerance:
            continue
        sign = "+" if value > 0 else "-"
        lines.append(
            TimingTermLine(
                term=t.term,
                name=zh.TERM_NAMES[t.term],
                value=value,
                text=f"{sign}{fmt_money(abs(value))}",
            )
        )
    lines.sort(key=lambda line: -abs(line.value))  # stable: ties keep the order of 6.1
    title = zh.WHY_TITLE.format(winner=words.name_of(winner), other=words.name_of(other))
    heading, _, rest = title.partition("（")
    subtitle = rest.removesuffix("）") if rest else ""
    return TimingWhySection(title=title, heading=heading, subtitle=subtitle, lines=lines)


def _tipping_line(model: TimingModel, point: TimingTippingPoint) -> str:
    assert point.flips_at is not None
    words = _Words(model)
    name = zh.INPUT_NAMES[point.target]
    gap = "" if words.kind(point.target) == "ratio" else " "
    if point.target == "wait.cost" and model.wait_cost_omitted:
        stated = zh.TIPPING_STATED_OMITTED
    else:
        stated = zh.TIPPING_STATED.format(gap=gap, value=words.stated(point.target))
    if point.flips_at == point.current:
        return zh.TIPPING_AT_CURRENT.format(
            name=name, gap=gap, value=words.value(point.target, point.flips_at)
        )
    if point.until is not None:
        low, high = sorted((point.flips_at, point.until))
        return zh.TIPPING_BETWEEN.format(
            name=name,
            low=words.value(point.target, low),
            high=words.value(point.target, high),
            stated=stated,
        )
    direction = common.BELOW if point.flips_at < point.current else common.ABOVE
    return zh.TIPPING_BEYOND.format(
        name=name,
        direction=direction,
        gap=gap,
        value=words.value(point.target, point.flips_at),
        stated=stated,
    )


def _tipping_section(model: TimingModel, result: TimingResult) -> Section:
    with_value = [p for p in result.tipping_points if p.flips_at is not None]
    without = len(result.tipping_points) - len(with_value)
    items = [Line(text=_tipping_line(model, p), target=p.target) for p in with_value[:MAX_TIPPING]]
    notes: list[str] = []
    hidden = len(with_value) - MAX_TIPPING
    if hidden > 0:
        notes.append(zh.TIPPING_MORE.format(k=hidden))
    if not with_value:
        notes.append(zh.TIPPING_NONE)
    elif without:
        notes.append(zh.TIPPING_REST.format(n=without))
    return Section(title=zh.TIPPING_TITLE, items=items, notes=notes)


def _info_section(model: TimingModel, result: TimingResult) -> Section:
    winner = result.verdict.winner
    shown: list[InfoValue] = [i for i in result.info_values if i.share >= MIN_INFO_SHARE][:MAX_INFO]
    if not shown or winner is None:
        return Section(title=zh.INFO_TITLE, items=[], notes=[zh.INFO_NONE])
    leader = _Words(model).name_of(winner)
    items = [
        Line(
            text=zh.INFO_LINE.format(
                name=zh.INPUT_NAMES[i.target],
                leader=leader,
                low=fmt_percent(i.leader_win_rate_low),
                high=fmt_percent(i.leader_win_rate_high),
            ),
            target=i.target,
        )
        for i in shown
    ]
    return Section(title=zh.INFO_TITLE, items=items, notes=[])


def _sentence(model: TimingModel, code: str) -> str:
    words = _Words(model)
    if code == "no_uncertainty":
        return zh.NO_UNCERTAINTY
    if code == "loss_above_price":
        return zh.LOSS_ABOVE_PRICE
    if code == "unavailable_below_price":
        return zh.UNAVAILABLE_BELOW_PRICE
    if code == "rebook_cheaper":
        return zh.REBOOK_CHEAPER.format(now=words.now)
    return zh.RISE_ABOVE_ALTERNATIVE.format(wait=words.wait)


def _point_estimate(targets: list[str]) -> str:
    names = zh.NAMES_COMMA.join(zh.INPUT_NAMES[t] for t in targets)
    return zh.POINT_ESTIMATE.format(names=names)


def _mean_disagrees(model: TimingModel, result: TimingResult) -> str:
    words = _Words(model)
    winner = result.verdict.winner
    other = "now" if winner == "wait" else "wait"
    return zh.MEAN_DISAGREES.format(
        other=words.name_of(other), amount=words.money(abs(result.savings.mean))
    )


def caveats_and_notes(model: TimingModel, result: TimingResult) -> tuple[list[str], list[str]]:
    """The reminders that go with the verdict, and the ones that come after it (7.6)."""
    codes = [w.code for w in result.warnings]
    caveats: list[str] = []
    if "no_uncertainty" in codes:
        caveats.append(_sentence(model, "no_uncertainty"))
    else:  # the reminder about single values is only for results that do vary
        points = [w.target for w in result.warnings if w.code == "point_estimate" and w.target]
        if points:
            caveats.append(_point_estimate(points))
    if "mean_disagrees" in codes:
        caveats.append(_mean_disagrees(model, result))
    later = (
        "loss_above_price",
        "unavailable_below_price",
        "rebook_cheaper",
        "rise_above_alternative",
    )
    notes = [_sentence(model, c) for c in later if c in codes]
    return caveats, notes


def _inputs(model: TimingModel) -> list[TimingInputInfo]:
    words = _Words(model)
    return [
        TimingInputInfo(
            target=t,
            name=zh.INPUT_NAMES[t],
            kind=words.kind(t),
            stated=words.stated_in_full(t),
        )
        for t in model.inputs()
    ]


def _meta_line(result: TimingResult) -> str:
    m = result.meta
    return common.META_LINE.format(
        samples=fmt_number(m.samples),
        seed=str(m.seed),
        engine=m.engine_version,
        numpy=m.numpy_version,
    )


def explain_timing_sections(model: TimingModel, result: TimingResult) -> TimingExplanation:
    winner = result.verdict.winner
    fixed = result.verdict.level == "fixed"
    caveats, notes = caveats_and_notes(model, result)
    verdict = verdict_line(model, result)
    verdict_headline, _, verdict_detail = verdict.partition("\u3000")
    return TimingExplanation(
        title=model.title,
        verdict=verdict,
        verdict_headline=verdict_headline,
        verdict_detail=verdict_detail,
        reminder=zh.REMINDER_FIXED if fixed else zh.REMINDER,
        caveats=caveats,
        costs=_cost_section(model, result),
        outcomes=_outcomes_section(model, result),
        why=_why_section(model, result),
        tipping=None if winner is None else _tipping_section(model, result),
        info=None if winner is None else _info_section(model, result),
        notes=notes,
        assumptions=Section(
            title=common.ASSUMPTIONS_TITLE,
            items=[],
            notes=[ASSUMPTION_SENTENCES[code] for code in result.assumptions],
        ),
        inputs=_inputs(model),
        meta=_meta_line(result),
    )


def render_timing_text(e: TimingExplanation) -> str:
    """The plain-text explanation the command line prints."""
    blocks = [[e.title, e.verdict, e.reminder, *e.caveats], bulleted(e.costs)]
    outcomes = [e.outcomes.title, *(common.BULLET + row.text for row in e.outcomes.rows)]
    outcomes.append(common.BULLET + e.outcomes.note)
    blocks.append(outcomes)
    if e.why is not None:
        why = [e.why.title]
        why.extend(common.INDENT + f"{line.name} {line.text}" for line in e.why.lines)
        blocks.append(why)
    if e.tipping is not None:
        blocks.append(bulleted(e.tipping))
    if e.info is not None:
        info = [e.info.title]
        info.extend(
            common.NUMBERED.format(n=n) + line.text for n, line in enumerate(e.info.items, start=1)
        )
        info.extend(common.INDENT + note for note in e.info.notes)
        blocks.append(info)
    blocks.append(e.notes)
    blocks.append(bulleted(e.assumptions))
    blocks.append([e.meta])
    return "\n\n".join("\n".join(b) for b in blocks if b)


def explain_timing(model: TimingModel, result: TimingResult) -> str:
    return render_timing_text(explain_timing_sections(model, result))


# ---- what-if ----


def _change_line(model: TimingModel, change: Change) -> str:
    words = _Words(model)
    plain = words.plain(change.target)

    def side(numbers: list[float]) -> str:
        text = format_numbers(numbers, plain)
        if words.kind(change.target) == "ratio":
            return zh.WHATIF_RATIO.format(value=text)
        return text

    return common.WHATIF_CHANGE.format(
        target=zh.INPUT_NAMES[change.target], before=side(change.before), after=side(change.after)
    )


def explain_timing_changes(model: TimingModel, changes: list[Change]) -> list[str]:
    """Each change as the sentence a what-if shows for it: what, before, after. No solving."""
    return [_change_line(model, c) for c in changes]


def _flipped(whatif: TimingWhatIfResult) -> str:
    before, after = whatif.before.verdict.winner, whatif.after.verdict.winner
    if before is not None and after is not None and before != after:
        return common.WHATIF_FLIPPED
    if (before is None) != (after is None):
        return zh.WHATIF_CHANGED
    return common.WHATIF_NOT_FLIPPED


def _new_notes(model: TimingModel, whatif: TimingWhatIfResult) -> list[str]:
    old = {(w.code, w.target) for w in whatif.before.warnings}
    fresh: list[TimingWarning] = [w for w in whatif.after.warnings if (w.code, w.target) not in old]
    sentences: list[str] = []
    points = [w.target for w in fresh if w.code == "point_estimate" and w.target]
    for w in fresh:
        if w.code == "point_estimate":
            continue
        if w.code == "mean_disagrees":
            sentences.append(_mean_disagrees(model, whatif.after))
        else:
            sentences.append(_sentence(model, w.code))
    if points and not any(w.code == "no_uncertainty" for w in whatif.after.warnings):
        sentences.append(_point_estimate(points))
    notes = [zh.WHATIF_NEW_NOTE.format(note=s) for s in sentences]
    for change in whatif.changes:
        if len(change.before) > 1 and len(change.after) == 1:
            notes.append(zh.WHATIF_NOW_FIXED.format(name=zh.INPUT_NAMES[change.target]))
    return notes


def explain_timing_whatif_sections(
    model: TimingModel, whatif: TimingWhatIfResult
) -> TimingWhatIfExplanation:
    return TimingWhatIfExplanation(
        changes=explain_timing_changes(model, whatif.changes),
        before=verdict_line(model, whatif.before),
        after=verdict_line(model, whatif.after),
        flipped=_flipped(whatif),
        notes=_new_notes(model, whatif),
    )


def explain_timing_whatif(model: TimingModel, whatif: TimingWhatIfResult) -> str:
    e = explain_timing_whatif_sections(model, whatif)
    lines = [*e.changes, common.WHATIF_BEFORE.format(verdict=e.before)]
    lines.append(common.WHATIF_AFTER.format(verdict=e.after))
    lines.append(e.flipped)
    lines.extend(e.notes)
    return "\n".join(lines)
