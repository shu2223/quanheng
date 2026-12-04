"""Decisions saved on this machine: one JSON decision file per decision."""

import json
import os
import re
import secrets
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quanheng.files import (
    move_to_trash as move_to_trash,
)
from quanheng.files import (
    write_atomic as write_atomic,
)
from quanheng.files import (
    write_new as write_new,
)

MAX_BYTES = 1_000_000
_ID = re.compile(r"^[a-z0-9]{12}$")
# A lone surrogate gets into JSON text only as an escape: "\ud800" to "\udfff".
_ESCAPED_SURROGATE = re.compile(r"\\u[dD][89a-fA-F]")
_SURROGATE = re.compile("[\U0000d800-\U0000dfff]")
_REPLACEMENT = "\U0000fffd"


def default_data_dir() -> Path:
    """The per-user data directory; ``QUANHENG_DATA_DIR`` overrides it."""
    override = os.environ.get("QUANHENG_DATA_DIR")
    if override:
        return Path(override)
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "quanheng"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "quanheng"
    return Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "quanheng"


class NotFound(Exception):
    pass


class TooLarge(Exception):
    pass


class Unencodable(Exception):
    """The decision holds text that no UTF-8 file can: a lone surrogate."""


class Unreadable(Exception):
    """The decision file is there, but its text is mis-encoded, so it cannot be opened."""


@dataclass(frozen=True)
class Stored:
    id: str
    updated_at: str
    # With `garbled`, what is left of the file once every mis-encoded character is the
    # replacement character: enough to name it in a list, never to open or compute with.
    model: dict[str, Any]
    garbled: bool = False


def _mend(value: Any) -> tuple[Any, bool]:
    """`value` with every lone surrogate replaced, and whether there was one."""
    if isinstance(value, str):
        mended = _SURROGATE.sub(_REPLACEMENT, value)
        return mended, mended != value
    if isinstance(value, list):
        items = [_mend(item) for item in value]
        return [item for item, _ in items], any(changed for _, changed in items)
    if isinstance(value, dict):
        pairs = [(_mend(key), _mend(item)) for key, item in value.items()]
        changed = any(k[1] or v[1] for k, v in pairs)
        return {k[0]: v[0] for k, v in pairs}, changed
    return value, False


def _encode(model: dict[str, Any]) -> bytes:
    try:
        data = (json.dumps(model, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Unencodable from exc
    if len(data) > MAX_BYTES:
        raise TooLarge
    return data


def iso_time(mtime: float) -> str:
    """A file's modification time as ISO 8601, UTC, to the millisecond."""
    return datetime.fromtimestamp(mtime, UTC).isoformat(timespec="milliseconds")


class DecisionStore:
    def __init__(self, root: Path) -> None:
        self.dir = root / "decisions"
        self.trash = root / "trash"

    def _path(self, decision_id: str) -> Path:
        if not _ID.match(decision_id):
            raise NotFound
        return self.dir / f"{decision_id}.json"

    def _read(self, path: Path) -> Stored:
        """The decision in this file; NotFound when it holds no JSON object at all.

        A file whose text is mis-encoded, bytes that are not UTF-8 or an escaped lone
        surrogate (the service writes neither; a file placed by hand may hold them), is
        read all the same, with the replacement character in their place, and marked
        `garbled`: it can be listed and named, not opened.
        """
        try:
            raw = path.read_bytes()
            mtime = path.stat().st_mtime
        except OSError as exc:
            raise NotFound from exc
        garbled = False
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text, garbled = raw.decode("utf-8-sig", errors="replace"), True
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise NotFound from exc
        if not isinstance(data, dict):
            raise NotFound
        if _ESCAPED_SURROGATE.search(text):
            data, mended = _mend(data)
            garbled = garbled or mended
        return Stored(id=path.stem, updated_at=iso_time(mtime), model=data, garbled=garbled)

    def list_all(self) -> list[Stored]:
        """Every decision, most recently saved first.

        Files that hold no JSON object are skipped. Mis-encoded ones are listed, `garbled`.
        """
        if not self.dir.is_dir():
            return []
        items: list[Stored] = []
        for path in self.dir.glob("*.json"):
            if not _ID.match(path.stem):
                continue
            try:
                items.append(self._read(path))
            except NotFound:
                continue
        items.sort(key=lambda s: (s.updated_at, s.id), reverse=True)
        return items

    def get(self, decision_id: str) -> Stored:
        """The decision; `Unreadable` when its file is mis-encoded."""
        stored = self._read(self._path(decision_id))
        if stored.garbled:
            raise Unreadable
        return stored

    def create(self, model: dict[str, Any]) -> Stored:
        data = _encode(model)
        while True:
            decision_id = secrets.token_hex(6)
            path = self._path(decision_id)
            if not path.exists():
                break
        write_atomic(path, data)
        return self.get(decision_id)

    def save(self, decision_id: str, model: dict[str, Any]) -> Stored:
        path = self._path(decision_id)
        if not path.is_file():
            raise NotFound
        write_atomic(path, _encode(model))
        return self.get(decision_id)

    def delete(self, decision_id: str) -> None:
        """Move the file to ``trash/`` rather than deleting it, so it can be recovered."""
        path = self._path(decision_id)
        if not path.is_file():
            raise NotFound
        if not move_to_trash(path, self.trash, decision_id, ".json"):
            raise NotFound
