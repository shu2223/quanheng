"""Decisions saved on this machine: one JSON decision file per decision."""

import json
import os
import re
import secrets
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_BYTES = 1_000_000
_ID = re.compile(r"^[a-z0-9]{12}$")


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


@dataclass(frozen=True)
class Stored:
    id: str
    updated_at: str
    model: dict[str, Any]


def _encode(model: dict[str, Any]) -> bytes:
    try:
        data = (json.dumps(model, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except UnicodeEncodeError as exc:
        raise Unencodable from exc
    if len(data) > MAX_BYTES:
        raise TooLarge
    return data


def write_atomic(path: Path, data: bytes) -> None:
    """Write a file so that a crash never leaves half of it: a temporary file, then a rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def move_to_trash(path: Path, trash: Path, name: str, suffix: str) -> bool:
    """Move a file into `trash` as ``<name>-<time><suffix>``; False when it is no longer there.

    Nothing already in the trash is ever replaced: the name is taken first, by creating it,
    and when it is taken already (the same thing was trashed within the second) a number is
    added. The file is no longer there when another request moved it first.
    """
    trash.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = trash / f"{name}-{stamp}{suffix}"
    copies = 1
    while True:
        try:
            os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            copies += 1
            target = trash / f"{name}-{stamp}-{copies}{suffix}"
    try:
        os.replace(path, target)  # onto the empty file just made, and onto nothing else
    except OSError:
        target.unlink(missing_ok=True)
        if path.exists():
            raise
        return False
    return True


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
        try:
            data = json.loads(path.read_bytes().decode("utf-8-sig"))
            mtime = path.stat().st_mtime
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise NotFound from exc
        if not isinstance(data, dict):
            raise NotFound
        return Stored(id=path.stem, updated_at=iso_time(mtime), model=data)

    def list_all(self) -> list[Stored]:
        """Every readable decision, most recently saved first; unreadable files are skipped."""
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
        return self._read(self._path(decision_id))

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
