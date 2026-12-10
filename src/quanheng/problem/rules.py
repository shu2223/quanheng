"""The rule registry, and what a check reports.

Every rule the specification states is listed here once. The checker may report nothing that
is not in this table, and the specification document is generated from it.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from quanheng._base import Model
from quanheng.problem import chars, zh

Level = Literal["error", "warning"]
Phase = Literal["reading", "structure", "content"]


@dataclass(frozen=True)
class Rule:
    id: str  # "P" and three digits, never reused
    level: Level
    phase: Phase
    statement: str
    reason: str


def _phase(rule_id: str) -> Phase:
    return {"0": "reading", "1": "structure"}.get(rule_id[1], "content")  # type: ignore[return-value]


def _level(rule_id: str) -> Level:
    return "warning" if rule_id[1] == "9" else "error"


RULE_IDS: tuple[str, ...] = (
    "P000",
    "P001",
    "P002",
    "P003",
    "P004",
    "P005",
    "P006",
    "P007",
    "P008",
    "P009",
    "P101",
    "P102",
    "P103",
    "P104",
    "P105",
    "P106",
    "P107",
    "P201",
    "P202",
    "P203",
    "P204",
    "P205",
    "P301",
    "P302",
    "P303",
    "P304",
    "P401",
    "P402",
    "P403",
    "P404",
    "P501",
    "P502",
    "P503",
    "P601",
    "P602",
    "P603",
    "P604",
    "P701",
    "P702",
    "P703",
    "P704",
    "P705",
    "P706",
    "P707",
    "P901",
    "P902",
    "P903",
    "P904",
    "P905",
)


RULES: dict[str, Rule] = {
    rule_id: Rule(rule_id, _level(rule_id), _phase(rule_id), *zh.RULE_TEXT[rule_id])
    for rule_id in RULE_IDS
}


class Finding(Model):
    rule: str
    level: Level
    loc: str  # like "criteria.0.input.bad.basis.quotes.0.source"; empty for the whole file
    message: str  # what is wrong at this place
    fix: str  # how to put it right


class Report(Model):
    findings: list[Finding]

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "warning"]

    @property
    def ok(self) -> bool:
        """No error-level finding. Says nothing about whether the content is right."""
        return not self.errors


def finding(rule_id: str, loc: str, message: str, fix: str) -> Finding:
    """A finding of a registered rule; the level comes from the registry."""
    return Finding(rule=rule_id, level=RULES[rule_id].level, loc=loc, message=message, fix=fix)


_PLAIN_KEY = re.compile(r"[A-Za-z0-9_-]{1,64}")


def loc_text(parts: Iterable[str | int]) -> str:
    """A location written with dots. Keys come from an untrusted file: odd ones are quoted."""
    return ".".join(
        str(part) if isinstance(part, int) or _PLAIN_KEY.fullmatch(part) else chars.show(part)
        for part in parts
    )
