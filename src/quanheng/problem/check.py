"""The checker: three phases, a fixed order of findings, and no exception for any input.

A phase with an error-level finding stops the ones after it, so one root problem does not
bury the report under its consequences.
"""

from pathlib import Path

from quanheng.problem import limits, zh
from quanheng.problem.content import check_content
from quanheng.problem.model import ProblemFile
from quanheng.problem.reading import read, too_large
from quanheng.problem.rules import RULES, Finding, Report, finding
from quanheng.problem.structure import validate


def _order(found: Finding) -> tuple[list[tuple[int, int, str]], str, str]:
    """By place, list positions compared as numbers, then by rule."""
    place = [
        (0, int(part), "") if part.isascii() and part.isdigit() else (1, 0, part)
        for part in found.loc.split(".")
    ]
    return place, found.rule, found.message


def _report(findings: list[Finding]) -> Report:
    return Report(findings=sorted(findings, key=_order))


def _internal_error(exc: Exception) -> Report:
    message = zh.INTERNAL.format(kind=type(exc).__name__)
    return Report(findings=[finding("P000", "", message, zh.INTERNAL_FIX)])


def _run(data: bytes) -> tuple[ProblemFile | None, Report]:
    parsed, findings = read(data)
    if parsed is None:
        return None, _report(findings)
    problem, findings = validate(parsed)
    if problem is None:
        return None, _report(findings)
    report = _report(check_content(problem))
    return (problem if report.ok else None), report


def load_bytes(data: bytes) -> tuple[ProblemFile | None, Report]:
    """The problem file in these bytes together with its report; no file when it has errors."""
    try:
        return _run(data)
    except Exception as exc:  # the last line of defence: a finding, never a traceback
        return None, _internal_error(exc)


def check_bytes(data: bytes) -> Report:
    return load_bytes(data)[1]


def load_path(path: Path) -> tuple[ProblemFile | None, Report]:
    """The problem file at this path with its report. A path that cannot be read is a finding."""
    try:
        if path.is_dir():
            reason = zh.UNREADABLE_IS_DIRECTORY
        else:
            with path.open("rb") as stream:
                data = stream.read(limits.MAX_BYTES + 1)  # never more than the limit allows
            if len(data) > limits.MAX_BYTES:
                size = max(path.stat().st_size, len(data))
                return None, Report(findings=[too_large(size)])
            return load_bytes(data)
    except FileNotFoundError:
        reason = zh.UNREADABLE_NOT_FOUND
    except PermissionError:
        reason = zh.UNREADABLE_NO_PERMISSION
    except OSError as exc:
        reason = zh.UNREADABLE_OTHER.format(kind=type(exc).__name__)
    except Exception as exc:
        return None, _internal_error(exc)
    message = zh.UNREADABLE.format(reason=reason)
    return None, Report(findings=[finding("P000", "", message, zh.UNREADABLE_FIX)])


def check_path(path: Path) -> Report:
    """Check a file on disk. A path that cannot be read is a finding too."""
    return load_path(path)[1]


def summary(report: Report) -> str:
    """The checker's closing sentence: what it makes of the file as a whole.

    It counts every finding of the report, however many of them are shown.
    """
    errors, warnings = len(report.errors), len(report.warnings)
    if any(f.rule == "P000" for f in report.findings):
        return zh.SUMMARY_NOT_CHECKED
    if errors:
        counts = (
            zh.SUMMARY_COUNTS.format(errors=errors, warnings=warnings)
            if warnings
            else zh.SUMMARY_ERRORS_ONLY.format(errors=errors)
        )
        return counts + zh.SUMMARY_FAILED[RULES[report.errors[0].rule].phase]
    if warnings:
        return zh.SUMMARY_WARNED.format(warnings=warnings)
    return zh.SUMMARY_CLEAN


def shorten(report: Report, limit: int) -> Report:
    """At most `limit` findings, errors before reminders, kept in the report's order.

    One slip repeated through a long list can fill a report with thousands of findings that
    all say the same. Whoever shows a report may cut it; the errors are the last to go.
    """
    if len(report.findings) <= limit:
        return report
    kept = {id(found) for found in [*report.errors, *report.warnings][:limit]}
    return Report(findings=[found for found in report.findings if id(found) in kept])


def render_text(report: Report, *, limit: int | None = None) -> str:
    """The report as an author reads it: each finding with its fix, then one line of summary.

    With `limit`, no more findings than that are written out, and a line says how many were
    left out. The summary always counts the whole report.
    """
    shown = report.findings if limit is None else shorten(report, limit).findings
    blocks = [
        "\n".join(
            [
                f"{found.rule} {zh.LEVEL_NAMES[found.level]} {found.loc or zh.WHOLE_FILE}",
                f"  {found.message}",
                f"  {zh.FIX_LABEL}{found.fix}",
            ]
        )
        for found in shown
    ]
    hidden = len(report.findings) - len(shown)
    if hidden:
        blocks.append(zh.MORE_FINDINGS.format(count=hidden))
    return "\n\n".join([*blocks, summary(report)])
