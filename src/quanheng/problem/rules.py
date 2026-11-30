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


RULES: dict[str, Rule] = {
    rule_id: Rule(rule_id, _level(rule_id), _phase(rule_id), statement, reason)
    for rule_id, (statement, reason) in zh.RULE_TEXT.items()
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
