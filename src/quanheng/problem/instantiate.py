"""From a problem file to the draft of a decision.

What happens to each part of the file follows the table in section 6.4 of the design. The
rule behind it: nothing in the file reaches a computation unseen. Reference values and the
order of levels are copied with the mark "suggested by the problem file, unconfirmed", and
the engine refuses to compute until the user has confirmed each. Suggested constraints are
not copied. Everything that is a preference (weights, the scores of the levels in between,
capping at "good") starts from a convention that favours nothing.
"""

from quanheng import zh
from quanheng.choice.draft import (
    DecisionDraft,
    DraftExact,
    DraftQuantity,
    DraftRange,
)
from quanheng.choice.model import (
    LEVEL_BAD,
    LEVEL_GOOD,
    SCHEMA_VERSION,
    AnchorOrigins,
    BasisQuote,
    BasisSnapshot,
    Criterion,
    Dependency,
    Level,
    Option,
    ProblemRef,
    QuoteSource,
    SuggestedAnchor,
    SuggestedOrder,
)
from quanheng.errors import InstantiateError
from quanheng.problem import limits
from quanheng.problem import model as pf
from quanheng.problem.content import listed_bad_chars
from quanheng.weights import WeightSpec

MIN_OPTIONS, MAX_OPTIONS = 2, 20
# A problem file has no field for the name of an option. The nearest thing it has is the name
# of a factor that was left out: a short single line that says what a thing is called.
OPTION_NAME = limits.TEXTS["Excluded.name"]
DEFAULT_WEIGHT = 50.0


def _name_fault(name: str, n: int) -> str | None:
    """What is wrong with the name of the n-th option, already stripped; None if nothing is.

    What is left of a name after stripping is held to the rules of a single-line text of a
    problem file.
    """
    if not name:
        return zh.DRAFT_OPTION_BLANK.format(n=n)
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate, as a mis-encoded argument leaves it
        return zh.DRAFT_OPTION_UNREADABLE.format(n=n)
    if "\n" in name or "\r" in name:  # P304
        return zh.DRAFT_OPTION_NEWLINE.format(n=n)
    bad = listed_bad_chars(name)  # P303
    if bad is not None:
        return zh.DRAFT_OPTION_BAD_CHARS.format(n=n, chars=bad)
    if len(name) > OPTION_NAME.max_len:  # P302
        return zh.DRAFT_OPTION_TOO_LONG.format(n=n, length=len(name), limit=OPTION_NAME.max_len)
    return None


def option_name_problem(name: str) -> str | None:
    """What is wrong with this as the name of one option, in words; None if it will do.

    The same rules a new decision holds every name to. Whether two names are the same is
    not judged here: that takes the other names.
    """
    return _name_fault(name.strip(), 1)


def _options(names: list[str]) -> list[Option]:
    if not MIN_OPTIONS <= len(names) <= MAX_OPTIONS:
        raise InstantiateError(
            zh.DRAFT_OPTION_COUNT.format(low=MIN_OPTIONS, high=MAX_OPTIONS, count=len(names))
        )
    # What surrounds a name is dropped, as the checker does before it compares two names
    # (P205).
    cleaned = [name.strip() for name in names]
    for i, name in enumerate(cleaned):
        n = i + 1
        fault = _name_fault(name, n)
        if fault is not None:
            raise InstantiateError(fault)
        if name in cleaned[:i]:
            first = cleaned.index(name) + 1
            raise InstantiateError(zh.DRAFT_OPTION_DUPLICATE.format(n=n, first=first, name=name))
    return [Option(id=f"o{i}", name=name) for i, name in enumerate(cleaned, start=1)]


def _suggested(anchor: pf.Anchor, sources: dict[str, pf.Source]) -> SuggestedAnchor:
    """A suggested reference value with its basis, the quotes carrying their source along."""
    quotes = [
        BasisQuote(
            text=quote.text,
            source=QuoteSource(
                title=sources[quote.source].title,
                url=sources[quote.source].url,
                publisher=sources[quote.source].publisher,
                accessed=sources[quote.source].accessed,
            ),
        )
        for quote in anchor.basis.quotes
    ]
    return SuggestedAnchor(
        origin="problem",
        suggested=anchor.value,
        basis=BasisSnapshot(reason=anchor.basis.reason, quotes=quotes),
        state="unconfirmed",
    )


def _criterion(source: pf.Criterion, sources: dict[str, pf.Source]) -> Criterion:
    given = source.input
    if isinstance(given, pf.NumberInput):
        return Criterion(
            id=source.id,
            name=source.name,
            unit=given.unit,
            bad=given.bad.value,
            good=given.good.value,
            from_problem=source.id,
            anchors=AnchorOrigins(
                bad=_suggested(given.bad, sources), good=_suggested(given.good, sources)
            ),
        )
    steps = len(given.levels) - 1
    return Criterion(
        id=source.id,
        name=source.name,
        bad=LEVEL_BAD,
        good=LEVEL_GOOD,
        from_problem=source.id,
        # Equal steps are a convention, not something the file says; the user may move them.
        levels=[
            Level(id=level.id, label=level.label, score=LEVEL_GOOD * i / steps)
            for i, level in enumerate(given.levels)
        ],
        level_order=SuggestedOrder(
            origin="problem", suggested=[level.id for level in given.levels], state="unconfirmed"
        ),
    )


def _empty_cell(source: pf.Criterion) -> DraftQuantity:
    given = source.input
    if isinstance(given, pf.NumberInput):
        value = DraftRange() if given.usually_uncertain else DraftExact()
        return DraftQuantity(value=value, unit=given.unit)
    return DraftQuantity(value=DraftExact())


def instantiate(problem: pf.ProblemFile, hash: str, option_names: list[str]) -> DecisionDraft:
    """The draft of a decision about `option_names`, built from a checked problem file.

    `problem` must have passed the checker and `hash` is its content hash. Raises
    `InstantiateError` unless there are 2 to 20 names, none twice, each a single line of
    allowed characters that is neither blank nor longer than a name may be.
    """
    options = _options(option_names)
    sources = {source.id: source for source in problem.sources}
    return DecisionDraft(
        schema_version=SCHEMA_VERSION,
        title=problem.title,
        problem=ProblemRef(id=problem.id, version=problem.version, hash=hash, title=problem.title),
        options=options,
        criteria=[_criterion(c, sources) for c in problem.criteria],
        dependencies=[
            Dependency(criteria=list(d.criteria), note=d.note) for d in problem.dependencies
        ],
        scores={o.id: {c.id: _empty_cell(c) for c in problem.criteria} for o in options},
        weights=WeightSpec(values={c.id: DEFAULT_WEIGHT for c in problem.criteria}),
    )
