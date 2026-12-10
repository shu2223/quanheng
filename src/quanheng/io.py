"""Reading and writing decision files."""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from quanheng import zh
from quanheng.allocation import zh as allocation_zh
from quanheng.allocation.draft import AllocationDraft, missing_inputs
from quanheng.allocation.model import AllocationModel
from quanheng.choice.draft import DecisionDraft, missing
from quanheng.choice.model import ChoiceModel
from quanheng.errors import ModelFileError
from quanheng.timing import zh as timing_zh
from quanheng.timing.model import TimingModel

_VALUE_ERROR_PREFIX = "Value error, "


def validation_issues(exc: ValidationError) -> list[tuple[str, str]]:
    """(location, message) for each problem, the location written like ``scores.a.rent``."""
    return [(loc, msg) for loc, msg, _ in validation_issue_details(exc)]


def validation_issue_details(exc: ValidationError) -> list[tuple[str, str, str]]:
    """(location, message, code) for each Pydantic validation error."""
    issues: list[tuple[str, str, str]] = []
    for err in exc.errors():
        msg = err["msg"].removeprefix(_VALUE_ERROR_PREFIX)
        loc = ".".join(str(part) for part in err["loc"])
        code = str(err.get("type", ""))
        issues.append((loc, msg, code))
    return issues


def _format_validation_error(path: Path, exc: ValidationError) -> str:
    lines = [zh.FILE_INVALID.format(path=path)]
    lines += [f"{loc}：{msg}" if loc else msg for loc, msg in validation_issues(exc)]
    return "\n".join(lines)


def _read_object(path: Path) -> tuple[str, dict[str, Any]]:
    """The text of a decision file, and the one JSON object it holds."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise ModelFileError(zh.FILE_NOT_FOUND.format(path=path)) from exc
    except OSError as exc:
        raise ModelFileError(zh.FILE_UNREADABLE.format(path=path, reason=exc)) from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ModelFileError(zh.FILE_NOT_UTF8.format(path=path)) from exc
    if not text.strip():
        raise ModelFileError(zh.FILE_EMPTY.format(path=path))
    try:
        data: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelFileError(zh.FILE_BAD_JSON.format(path=path, reason=exc)) from exc
    if not isinstance(data, dict):
        raise ModelFileError(zh.FILE_NOT_OBJECT.format(path=path))
    return text, data


def _choice_from_text(path: Path, text: str) -> ChoiceModel:
    try:
        return ChoiceModel.model_validate_json(text)
    except ValidationError as exc:
        gaps = _gaps_of_a_draft(text)
        if gaps:
            raise ModelFileError("\n".join([zh.FILE_UNFINISHED.format(path=path), *gaps])) from exc
        raise ModelFileError(_format_validation_error(path, exc)) from exc


def load_model(path: Path) -> ChoiceModel:
    text, data = _read_object(path)
    kind = data.get("kind", "choice")
    if kind != "choice":
        raise ModelFileError(zh.FILE_WRONG_KIND.format(path=path, kind=json.dumps(kind)))
    return _choice_from_text(path, text)


TIMING_KEYS = ("now", "wait", "drop", "rise", "unavailable", "plan_change")
ALLOCATION_KEYS = ("total", "categories")


def load_decision(path: Path) -> ChoiceModel | TimingModel | AllocationModel:
    """A decision file of any kind, told apart by `kind`; none written means choice."""
    text, data = _read_object(path)
    kind = data.get("kind", "choice")
    if kind == "timing":
        try:
            return TimingModel.model_validate_json(text)
        except ValidationError as exc:
            raise ModelFileError(_format_validation_error(path, exc)) from exc
    if kind == "allocation":
        try:
            return AllocationModel.model_validate_json(text)
        except ValidationError as exc:
            gaps = _allocation_gaps_of_a_draft(text)
            if gaps:
                raise ModelFileError(
                    "\n".join([zh.FILE_UNFINISHED.format(path=path), *gaps])
                ) from exc
            raise ModelFileError(_format_validation_error(path, exc)) from exc
    if kind != "choice":
        raise ModelFileError(zh.FILE_WRONG_KIND_ANY.format(path=path, kind=json.dumps(kind)))
    try:
        return _choice_from_text(path, text)
    except ModelFileError as exc:
        # A file missing `kind` that does not read as a choice may be another model kind.
        if "kind" not in data and any(key in data for key in TIMING_KEYS):
            raise ModelFileError(f"{timing_zh.LOOKS_LIKE_TIMING}\n{exc}") from exc
        if "kind" not in data and all(key in data for key in ALLOCATION_KEYS):
            raise ModelFileError(f"{allocation_zh.LOOKS_LIKE_ALLOCATION}\n{exc}") from exc
        raise


def _allocation_gaps_of_a_draft(text: str) -> list[str]:
    try:
        return missing_inputs(AllocationDraft.model_validate_json(text))
    except ValidationError:
        return []


def _gaps_of_a_draft(text: str) -> list[str]:
    """Where an unfinished decision draft still has gaps; empty when the text is not one."""
    try:
        return missing(DecisionDraft.model_validate_json(text))
    except ValidationError:
        return []


def dump_text(
    model: ChoiceModel | DecisionDraft | TimingModel | AllocationModel | AllocationDraft,
) -> str:
    """A decision or a draft as the text of its file: indented, Chinese as it is, LF at the end."""
    return json.dumps(model.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"


def save_model(
    model: ChoiceModel | DecisionDraft | TimingModel | AllocationModel | AllocationDraft,
    path: Path,
    *,
    overwrite: bool = True,
) -> None:
    """Write the file. With ``overwrite=False`` an existing file is left alone and reported."""
    try:
        data = dump_text(model).encode("utf-8")  # before the file is touched
    except UnicodeEncodeError as exc:
        raise ModelFileError(zh.FILE_NOT_ENCODABLE.format(path=path)) from exc
    try:
        with path.open("wb" if overwrite else "xb") as stream:
            stream.write(data)
    except FileExistsError as exc:
        raise ModelFileError(zh.DRAFT_EXISTS.format(path=path)) from exc
    except OSError as exc:
        raise ModelFileError(zh.FILE_CANNOT_WRITE.format(path=path, reason=exc)) from exc
