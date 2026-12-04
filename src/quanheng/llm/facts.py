"""The deterministic fact table handed to the explanation prompt (design 8.2).

Every placeholder expands to text that carries its own subject, so the model cannot
attach one option's numbers to another option. No decision title, description, notes,
raw cell inputs, sources, quotes, or reference anchors are included here.
"""

from dataclasses import dataclass

from quanheng.choice.explain import ChoiceExplanation, verdict_percent
from quanheng.choice.model import ChoiceModel
from quanheng.choice.result import ChoiceResult
from quanheng.llm.zh import explain as zh


@dataclass(frozen=True)
class Fact:
    """One placeholder entry available to the explanation prompt."""

    key: str
    meaning: str
    text: str


def fact_table(
    model: ChoiceModel, result: ChoiceResult, explanation: ChoiceExplanation
) -> list[Fact]:
    """Build the ordered fact table for `model`, `result`, and `explanation`."""
    facts: list[Fact] = [
        Fact(key="verdict", meaning=zh.MEANING_VERDICT, text=explanation.verdict),
        *(
            Fact(key=f"option.{o.id}", meaning=zh.MEANING_OPTION, text=o.name)
            for o in model.options
        ),
        *(
            Fact(
                key=f"criterion.{c.id}",
                meaning=zh.MEANING_CRITERION,
                text=zh.FACT_CRITERION.format(name=c.name),
            )
            for c in model.criteria
        ),
        Fact(
            key="count.options",
            meaning=zh.MEANING_COUNT_OPTIONS,
            text=zh.FACT_COUNT_OPTIONS.format(count=len(model.options)),
        ),
        Fact(
            key="count.criteria",
            meaning=zh.MEANING_COUNT_CRITERIA,
            text=zh.FACT_COUNT_CRITERIA.format(count=len(model.criteria)),
        ),
        *(
            Fact(
                key=f"win_rate.{o.id}",
                meaning=zh.MEANING_WIN_RATE,
                text=zh.FACT_WIN_RATE.format(
                    option=o.name,
                    rate=verdict_percent(result.win_rates.get(o.id, 0.0), result.meta.thresholds),
                ),
            )
            for o in model.options
        ),
        *(
            Fact(
                key=f"feasibility.{n}",
                meaning=zh.MEANING_FEASIBILITY.format(n=n),
                text=line,
            )
            for n, line in enumerate(explanation.feasibility, start=1)
        ),
    ]

    weights = model.weights.normalized()
    for c in model.criteria:
        facts.append(
            Fact(
                key=f"weight.{c.id}",
                meaning=zh.MEANING_WEIGHT,
                text=zh.FACT_WEIGHT.format(criterion=c.name, weight=weights.get(c.id, 0.0)),
            )
        )

    option_names = {o.id: o.name for o in model.options}
    winner_id = result.verdict.winner
    runner_up_id = result.verdict.runner_up
    if explanation.why is not None and winner_id is not None and runner_up_id is not None:
        leader_name = option_names.get(winner_id)
        second_name = option_names.get(runner_up_id)
        if leader_name is not None and second_name is not None:
            for line in explanation.why.lines:
                facts.append(
                    Fact(
                        key=f"contribution.{line.criterion}",
                        meaning=zh.MEANING_CONTRIBUTION,
                        text=zh.FACT_CONTRIBUTION.format(
                            leader=leader_name,
                            second=second_name,
                            criterion=line.name,
                            diff=line.text,
                        ),
                    )
                )

    if explanation.tipping is not None:
        for n, item in enumerate(explanation.tipping.items, start=1):
            facts.append(
                Fact(
                    key=f"tipping.{n}",
                    meaning=zh.MEANING_TIPPING.format(n=n),
                    text=item.text,
                )
            )

    if explanation.info is not None:
        for n, item in enumerate(explanation.info.items, start=1):
            facts.append(
                Fact(
                    key=f"info.{n}",
                    meaning=zh.MEANING_INFO.format(n=n),
                    text=item.text,
                )
            )

    for n, note in enumerate(explanation.notes, start=1):
        facts.append(
            Fact(
                key=f"note.{n}",
                meaning=zh.MEANING_NOTE.format(n=n),
                text=note,
            )
        )

    facts.append(
        Fact(
            key="samples",
            meaning=zh.MEANING_SAMPLES,
            text=zh.FACT_SAMPLES.format(samples=result.meta.samples),
        )
    )
    return facts
