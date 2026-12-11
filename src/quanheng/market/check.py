"""Three-phase strict checker for Market Pack 1.0."""

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from quanheng.market import limits, zh
from quanheng.market.model import (
    ListingsMarketPack,
    MarketFinding,
    MarketReport,
    PriceSeriesMarketPack,
)
from quanheng.market.transitions import pair_transitions

_ID_RE = re.compile(limits.ID_PATTERN)
_RECORD_ID_RE = re.compile(limits.RECORD_ID_PATTERN)
_DATE_RE = re.compile(limits.DATE_PATTERN)

ParsedPack = ListingsMarketPack | PriceSeriesMarketPack


def _finding(
    rule: str,
    loc: str,
    message: str,
    fix: str,
    *,
    severity: str = "error",
) -> MarketFinding:
    sev: Literal["error", "warning"] = "warning" if severity == "warning" else "error"
    return MarketFinding(rule=rule, severity=sev, loc=loc, message=message, fix=fix)


def _order(found: MarketFinding) -> tuple[int, list[tuple[int, int, str]], str, str]:
    sev_rank = 0 if found.severity == "error" else 1
    place = [
        (0, int(part), "") if part.isascii() and part.isdigit() else (1, 0, part)
        for part in found.loc.split(".")
        if part
    ]
    return sev_rank, place, found.rule, found.message


def _report(findings: list[MarketFinding]) -> MarketReport:
    return MarketReport(findings=sorted(findings, key=_order))


def _check_depth(value: Any, depth: int = 1) -> bool:
    if depth > limits.MAX_DEPTH:
        return False
    if isinstance(value, dict):
        return all(_check_depth(v, depth + 1) for v in value.values())
    if isinstance(value, list):
        return all(_check_depth(v, depth + 1) for v in value)
    return True


def _reject_constant(token: str) -> Any:
    raise ValueError(f"不允许非数字常量 {token}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f'重复字段 "{k}"')
        out[k] = v
    return out


def _is_valid_date(text: str) -> bool:
    if not _DATE_RE.fullmatch(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _phase1_read(data: bytes) -> tuple[dict[str, Any] | None, list[MarketFinding]]:
    if len(data) > limits.MAX_BYTES:
        return None, [
            _finding(
                "M001",
                "",
                zh.TOO_LARGE.format(size=len(data), limit=limits.MAX_BYTES),
                zh.TOO_LARGE_FIX,
            )
        ]
    if b"\x00" in data:
        return None, [_finding("M002", "", zh.BAD_ENCODING, zh.BAD_ENCODING_FIX)]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None, [_finding("M002", "", zh.BAD_ENCODING, zh.BAD_ENCODING_FIX)]
    if text.startswith("\ufeff"):
        text = text.removeprefix("\ufeff")
    try:
        parsed = json.loads(
            text,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicate_keys,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        return None, [
            _finding(
                "M003",
                "",
                zh.BAD_JSON.format(reason=str(exc)),
                zh.BAD_JSON_FIX,
            )
        ]
    if not _check_depth(parsed):
        return None, [
            _finding(
                "M003",
                "",
                zh.TOO_DEEP.format(limit=limits.MAX_DEPTH),
                zh.TOO_DEEP_FIX,
            )
        ]
    if not isinstance(parsed, dict):
        return None, [_finding("M004", "", zh.NOT_OBJECT, zh.NOT_OBJECT_FIX)]
    return parsed, []


def _phase2_validate(raw: dict[str, Any]) -> tuple[ParsedPack | None, list[MarketFinding]]:
    findings: list[MarketFinding] = []
    if raw.get("kind") != "market":
        findings.append(_finding("M101", "kind", zh.KIND_BAD, zh.KIND_BAD_FIX))
    if raw.get("spec") != limits.SPEC_VERSION:
        findings.append(_finding("M102", "spec", zh.SPEC_BAD, zh.SPEC_BAD_FIX))
    mode = raw.get("mode")
    if mode not in ("listings", "price_series"):
        findings.append(_finding("M103", "mode", zh.MODE_BAD, zh.MODE_BAD_FIX))
    if "language" in raw and raw.get("language") != "zh-CN":
        findings.append(_finding("M104", "language", zh.LANGUAGE_BAD, zh.LANGUAGE_BAD_FIX))
    if findings:
        return None, findings

    cls = ListingsMarketPack if mode == "listings" else PriceSeriesMarketPack
    try:
        pack = cls.model_validate(raw)
    except ValidationError as exc:
        out: list[MarketFinding] = []
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"])
            msg = str(err["msg"]).removeprefix("Value error, ")
            out.append(_finding("M105", loc, msg, zh.STRUCTURE_FIX))
        return None, out
    return pack, []


def _check_common(pack: ParsedPack) -> list[MarketFinding]:
    findings: list[MarketFinding] = []
    if not _ID_RE.fullmatch(pack.id):
        findings.append(_finding("M201", "id", zh.ID_BAD, zh.ID_BAD_FIX))
    if pack.version < 1:
        findings.append(_finding("M201", "version", zh.VERSION_BAD, zh.VERSION_BAD_FIX))
    title = pack.title.strip()
    if not title or len(title) > limits.MAX_TITLE_LEN:
        findings.append(
            _finding(
                "M201",
                "title",
                zh.TITLE_BAD.format(limit=limits.MAX_TITLE_LEN),
                zh.TITLE_BAD_FIX,
            )
        )
    if not _is_valid_date(pack.collected_at):
        findings.append(_finding("M201", "collected_at", zh.DATE_BAD, zh.DATE_BAD_FIX))
    return findings


def _check_listings(pack: ListingsMarketPack) -> list[MarketFinding]:
    findings: list[MarketFinding] = []
    if not (limits.MIN_CRITERIA <= len(pack.criteria) <= limits.MAX_CRITERIA):
        findings.append(
            _finding(
                "M301",
                "criteria",
                zh.CRITERIA_COUNT.format(
                    low=limits.MIN_CRITERIA, high=limits.MAX_CRITERIA, count=len(pack.criteria)
                ),
                zh.CRITERIA_COUNT_FIX,
            )
        )
    seen_cids: set[str] = set()
    seen_cnames: set[str] = set()
    for i, c in enumerate(pack.criteria):
        if not _ID_RE.fullmatch(c.id):
            findings.append(_finding("M301", f"criteria.{i}.id", zh.ID_BAD, zh.ID_BAD_FIX))
        if c.id in seen_cids:
            findings.append(
                _finding(
                    "M301",
                    f"criteria.{i}.id",
                    zh.CRITERION_DUP_ID.format(id=c.id),
                    zh.CRITERION_DUP_FIX,
                )
            )
        seen_cids.add(c.id)
        cname = c.name.strip()
        if not cname or cname in seen_cnames:
            findings.append(
                _finding(
                    "M301",
                    f"criteria.{i}.name",
                    zh.CRITERION_DUP_NAME.format(name=c.name),
                    zh.CRITERION_DUP_FIX,
                )
            )
        seen_cnames.add(cname)

    if not (limits.MIN_LISTINGS <= len(pack.records) <= limits.MAX_LISTINGS):
        findings.append(
            _finding(
                "M302",
                "records",
                zh.RECORDS_COUNT.format(
                    low=limits.MIN_LISTINGS, high=limits.MAX_LISTINGS, count=len(pack.records)
                ),
                zh.RECORDS_COUNT_FIX,
            )
        )
    seen_rids: set[str] = set()
    for i, rec in enumerate(pack.records):
        if not _RECORD_ID_RE.fullmatch(rec.id):
            findings.append(
                _finding(
                    "M302",
                    f"records.{i}.id",
                    zh.RECORD_ID_BAD.format(id=rec.id),
                    zh.RECORD_FIX,
                )
            )
        if rec.id in seen_rids:
            findings.append(
                _finding(
                    "M302",
                    f"records.{i}.id",
                    zh.RECORD_DUP_ID.format(id=rec.id),
                    zh.RECORD_FIX,
                )
            )
        seen_rids.add(rec.id)
        if not rec.name.strip():
            findings.append(
                _finding("M302", f"records.{i}.name", zh.RECORD_NAME_BLANK, zh.RECORD_FIX)
            )
        for key in rec.values:
            if key not in seen_cids:
                findings.append(
                    _finding(
                        "M303",
                        f"records.{i}.values.{key}",
                        zh.UNKNOWN_CRITERION.format(cid=key),
                        zh.UNKNOWN_CRITERION_FIX,
                    )
                )

    if any(f.severity == "error" for f in findings):
        return findings

    missing_total = 0
    for i, c in enumerate(pack.criteria):
        vals = [rec.values.get(c.id) for rec in pack.records]
        non_null = [float(v) for v in vals if v is not None]
        missing_total += len(pack.records) - len(non_null)
        if len(non_null) < 2:
            findings.append(
                _finding(
                    "M303",
                    f"criteria.{i}",
                    zh.TOO_FEW_VALUES.format(name=c.name),
                    zh.TOO_FEW_VALUES_FIX,
                )
            )
        elif len(set(non_null)) == 1:
            findings.append(
                _finding(
                    "M902",
                    f"criteria.{i}",
                    zh.FLAT_CRITERION_WARN.format(name=c.name),
                    zh.FLAT_CRITERION_WARN_FIX,
                    severity="warning",
                )
            )
    if missing_total > 0:
        findings.append(
            _finding(
                "M901",
                "records",
                zh.MISSING_VALUES_WARN.format(count=missing_total),
                zh.MISSING_VALUES_WARN_FIX,
                severity="warning",
            )
        )
    return findings


def _check_price_series(pack: PriceSeriesMarketPack) -> list[MarketFinding]:
    findings: list[MarketFinding] = []
    if not pack.item.strip():
        findings.append(_finding("M401", "item", zh.ITEM_BLANK, zh.ITEM_BLANK_FIX))
    if pack.horizon_days is not None and not (
        limits.MIN_HORIZON_DAYS <= pack.horizon_days <= limits.MAX_HORIZON_DAYS
    ):
        findings.append(
            _finding(
                "M401",
                "horizon_days",
                zh.HORIZON_BAD.format(low=limits.MIN_HORIZON_DAYS, high=limits.MAX_HORIZON_DAYS),
                zh.HORIZON_BAD_FIX,
            )
        )
    if not (limits.MIN_SERIES <= len(pack.series) <= limits.MAX_SERIES):
        findings.append(
            _finding(
                "M402",
                "series",
                zh.SERIES_COUNT.format(
                    low=limits.MIN_SERIES, high=limits.MAX_SERIES, count=len(pack.series)
                ),
                zh.SERIES_COUNT_FIX,
            )
        )

    seen_dates: set[tuple[str, str]] = set()
    available_count = 0
    for i, pt in enumerate(pack.series):
        if not _is_valid_date(pt.observed_at):
            findings.append(
                _finding("M402", f"series.{i}.observed_at", zh.DATE_BAD, zh.DATE_BAD_FIX)
            )
        else:
            key = (pt.group, pt.observed_at)
            if key in seen_dates:
                findings.append(
                    _finding(
                        "M402",
                        f"series.{i}.observed_at",
                        zh.DUP_OBSERVED_AT.format(group=pt.group or "默认", date=pt.observed_at),
                        zh.DUP_OBSERVED_AT_FIX,
                    )
                )
            seen_dates.add(key)

        if pt.available:
            if pt.price is None or pt.price <= 0:
                findings.append(
                    _finding("M403", f"series.{i}.price", zh.PRICE_REQUIRED, zh.PRICE_REQUIRED_FIX)
                )
            else:
                available_count += 1
        elif pt.price is not None:
            findings.append(
                _finding("M403", f"series.{i}.price", zh.PRICE_FORBIDDEN, zh.PRICE_FORBIDDEN_FIX)
            )

    if any(f.severity == "error" for f in findings):
        return findings

    transitions = pair_transitions(pack.series, pack.horizon_days)
    if available_count < 2 or len(transitions) < 1:
        findings.append(_finding("M404", "series", zh.NO_TRANSITIONS, zh.NO_TRANSITIONS_FIX))
    elif len(transitions) < limits.LOW_SAMPLE_TRANSITIONS:
        findings.append(
            _finding(
                "M903",
                "series",
                zh.LOW_TRANSITIONS_WARN.format(
                    count=len(transitions), limit=limits.LOW_SAMPLE_TRANSITIONS
                ),
                zh.LOW_TRANSITIONS_WARN_FIX,
                severity="warning",
            )
        )
    return findings


def _run(data: bytes) -> tuple[ParsedPack | None, MarketReport]:
    raw, phase1_findings = _phase1_read(data)
    if raw is None:
        return None, _report(phase1_findings)
    pack, phase2_findings = _phase2_validate(raw)
    if pack is None:
        return None, _report(phase2_findings)
    phase3_findings = _check_common(pack)
    if isinstance(pack, ListingsMarketPack):
        phase3_findings.extend(_check_listings(pack))
    else:
        phase3_findings.extend(_check_price_series(pack))
    report = _report(phase3_findings)
    return (pack if report.ok else None), report


def load_bytes(data: bytes) -> tuple[ParsedPack | None, MarketReport]:
    """Validate raw bytes as a market pack, returning (pack_or_none, report)."""
    try:
        return _run(data)
    except Exception as exc:
        return None, MarketReport(
            findings=[
                _finding(
                    "M000",
                    "",
                    zh.INTERNAL.format(kind=type(exc).__name__),
                    zh.INTERNAL_FIX,
                )
            ]
        )


def check_bytes(data: bytes) -> MarketReport:
    return load_bytes(data)[1]


def load_path(path: Path) -> tuple[ParsedPack | None, MarketReport]:
    try:
        if path.is_dir():
            reason = zh.UNREADABLE_IS_DIRECTORY
        else:
            with path.open("rb") as stream:
                data = stream.read(limits.MAX_BYTES + 1)
            if len(data) > limits.MAX_BYTES:
                return None, MarketReport(
                    findings=[
                        _finding(
                            "M001",
                            "",
                            zh.TOO_LARGE.format(size=len(data), limit=limits.MAX_BYTES),
                            zh.TOO_LARGE_FIX,
                        )
                    ]
                )
            return load_bytes(data)
    except FileNotFoundError:
        reason = zh.UNREADABLE_NOT_FOUND
    except PermissionError:
        reason = zh.UNREADABLE_NO_PERMISSION
    except OSError as exc:
        reason = zh.UNREADABLE_OTHER.format(kind=type(exc).__name__)
    return None, MarketReport(
        findings=[
            _finding("M000", "", zh.UNREADABLE.format(reason=reason), zh.UNREADABLE_FIX)
        ]
    )


def check_path(path: Path) -> MarketReport:
    return load_path(path)[1]


def summary(report: MarketReport) -> str:
    errors, warnings = len(report.errors), len(report.warnings)
    if any(f.rule == "M000" for f in report.findings):
        return zh.SUMMARY_NOT_CHECKED
    if errors:
        return (
            zh.SUMMARY_ERRORS_WARNED.format(errors=errors, warnings=warnings)
            if warnings
            else zh.SUMMARY_ERRORS.format(errors=errors)
        )
    if warnings:
        return zh.SUMMARY_WARNED.format(warnings=warnings)
    return zh.SUMMARY_CLEAN


def shorten(report: MarketReport, limit: int) -> MarketReport:
    if len(report.findings) <= limit:
        return report
    kept = {id(found) for found in [*report.errors, *report.warnings][:limit]}
    return MarketReport(findings=[found for found in report.findings if id(found) in kept])


def render_text(report: MarketReport, *, limit: int | None = None) -> str:
    shown = shorten(report, limit) if limit is not None else report
    lines: list[str] = []
    for f in shown.findings:
        sev = zh.ERROR_LABEL if f.severity == "error" else zh.WARNING_LABEL
        loc = f" {f.loc}" if f.loc else ""
        lines.append(f"{f.rule} {sev}{loc}")
        lines.append(f"  {f.message}")
        lines.append(f"{zh.FIX_PREFIX}{f.fix}")
    if lines:
        lines.append("")
    lines.append(summary(report))
    return "\n".join(lines) + "\n"
