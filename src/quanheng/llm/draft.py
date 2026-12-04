"""In-app problem drafting: prompts and rules D1–D4.

The model drafts a problem file from a plain-language description, or replies `{"cannot": true}`
if the text is not a discrete choice among alternatives. Code stamps the identity (`id`,
`version`, `authoring`), strips `sources` and `quotes`, and hands the serialized text to the
same `check_bytes` validator used when importing files.
"""

import json
from datetime import date

from quanheng._base import Model
from quanheng.llm.chat import ChatClient, Message
from quanheng.llm.errors import OutputRejected
from quanheng.llm.reply import json_text
from quanheng.llm.zh import draft as zh
from quanheng.problem import limits
from quanheng.problem import reading as problem_reading
from quanheng.problem.check import check_bytes
from quanheng.problem.content import listed_bad_chars
from quanheng.problem.kit import kit_files
from quanheng.problem.rules import Finding, Report

_MAX_REVISION_ERRORS = 50
_EXAMPLE_KEY = "examples/warnings/P905-no-sources.problem.json"


class Drafted(Model):
    """Result of one drafting attempt (or `cannot=True` when not a discrete choice)."""

    cannot: bool
    text: str | None = None
    report: Report | None = None


def _format_errors(errors: list[Finding]) -> str:
    lines: list[str] = []
    for found in errors[:_MAX_REVISION_ERRORS]:
        loc = found.loc or zh.WHOLE_FILE_LOC
        lines.append(
            zh.ERROR_LINE.format(rule=found.rule, loc=loc, message=found.message, fix=found.fix)
        )
    return "\n".join(lines)


def messages(text: str, *, previous: Drafted | None = None) -> list[Message]:
    """Build the prompt messages for drafting (or revising) a problem file.

    Only public authoring kit files (`SPEC.md`, `AUTHORING.md`, and the source-free example)
    and the user's description are sent. On revision, only `previous.text` and error-level
    findings (at most 50, never warnings such as P905) are attached.
    """
    kit = kit_files()
    system = zh.SYSTEM_PROMPT.format(
        authoring=kit["AUTHORING.md"].decode("utf-8"),
        spec=kit["SPEC.md"].decode("utf-8"),
        example=kit[_EXAMPLE_KEY].decode("utf-8"),
    )
    if previous is None:
        user = zh.USER_PROMPT.format(text=text)
    else:
        errors = (
            previous.report.errors[:_MAX_REVISION_ERRORS] if previous.report is not None else []
        )
        formatted_errors = _format_errors(errors)
        if previous.text is not None:
            user = zh.REVISION_PROMPT.format(
                text=text, previous_text=previous.text, errors=formatted_errors
            )
        else:
            user = zh.REVISION_NO_TEXT_PROMPT.format(text=text, errors=formatted_errors)
    return [Message(role="system", content=system), Message(role="user", content=user)]


def _sanitize_author(model_name: str) -> str:
    clean = model_name.strip()
    if clean:
        try:
            clean.encode("utf-8")
        except UnicodeEncodeError:
            clean = ""
    if clean and "\n" not in clean and "\r" not in clean and listed_bad_chars(clean) is None:
        candidate = zh.DRAFT_AUTHOR_WITH_MODEL.format(model=clean)
        if len(candidate) <= limits.TEXTS["Authoring.author"].max_len:
            return candidate
    return zh.DRAFT_AUTHOR


def settle(reply: str, *, model_name: str, today: date, suffix: str) -> Drafted:
    """Apply defences D1–D4 to a model reply and run `check_bytes`."""
    raw = json_text(reply, max_chars=limits.MAX_BYTES)

    # D1: run phase-one reader first so duplicate keys, NaN/Infinity, and reading errors surface.
    parsed, _ = problem_reading.read(raw.encode("utf-8"))
    if parsed is None:
        return Drafted(cannot=False, text=raw, report=check_bytes(raw.encode("utf-8")))

    if len(parsed) == 1 and parsed.get("cannot") is True:
        return Drafted(cannot=True, text=None, report=None)

    # D2: stamp identity and sanitized author.
    parsed["id"] = f"llm-{today.isoformat()}-{suffix}"
    parsed["version"] = 1
    author = _sanitize_author(model_name)
    if isinstance(parsed.get("authoring"), dict):
        parsed["authoring"]["author"] = author
        parsed["authoring"]["created"] = today.isoformat()

    # D3: strip all sources and any basis quotes.
    parsed["sources"] = []
    if isinstance(parsed.get("criteria"), list):
        for criterion in parsed["criteria"]:
            if isinstance(criterion, dict) and isinstance(criterion.get("input"), dict):
                for key in ("bad", "good", "typical"):
                    part = criterion["input"].get(key)
                    if isinstance(part, dict) and isinstance(part.get("basis"), dict):
                        part["basis"].pop("quotes", None)

    # D4: serialize and validate with the standard checker.
    final_text = json.dumps(parsed, ensure_ascii=False, indent=2) + "\n"
    report = check_bytes(final_text.encode("utf-8"))
    return Drafted(cannot=False, text=final_text, report=report)


def draft(
    client: ChatClient,
    text: str,
    *,
    previous: str | None,
    model_name: str,
    today: date,
    suffix: str,
    deadline: float,
) -> Drafted:
    """Draft or revise a problem file in a single model call."""
    prev_drafted: Drafted | None = None
    if previous is not None:
        try:
            prev_drafted = settle(previous, model_name=model_name, today=today, suffix=suffix)
        except OutputRejected:
            prev_drafted = Drafted(
                cannot=False, text=previous, report=check_bytes(previous.encode("utf-8"))
            )
    reply = client.complete(messages(text, previous=prev_drafted), deadline=deadline)
    return settle(reply, model_name=model_name, today=today, suffix=suffix)
