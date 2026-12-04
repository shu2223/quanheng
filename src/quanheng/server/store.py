"""Decisions saved on this machine: one JSON decision file per decision."""

import errno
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


def _flush_folder(folder: Path) -> None:
    """Make a rename in `folder` survive a power cut, where the system has a way to.

    Windows has none (a folder cannot be opened for it) and needs none; some file systems
    elsewhere refuse it as well.
    """
    if sys.platform == "win32":
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP):
            raise
    finally:
        os.close(fd)


def _temporary(folder: Path, data: bytes) -> str:
    """A new file in `folder` under a temporary name, holding `data` on the disk."""
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return tmp


def write_atomic(path: Path, data: bytes) -> None:
    """Write a file so that a crash never leaves half of it: a temporary file, then a rename.

    The content is on the disk before the rename, and the rename after it, so after a power
    cut the file is either what it was or what was written, whole.
    """
    tmp = _temporary(path.parent, data)
    try:
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    _flush_folder(path.parent)


# A file system without hard links says so with one of these.
_NO_LINKS = frozenset({errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK})


def write_new(path: Path, data: bytes) -> bool:
    """Write a file that is not there yet, as atomically as `write_atomic`.

    False, and nothing written, when something is at `path` already: of two writers of one
    new file, the first keeps what it wrote. Where the file system has no hard links, the
    check and the rename are two steps; whoever calls this then has to keep two writers of
    one path from running at once.
    """
    tmp = _temporary(path.parent, data)
    try:
        if sys.platform == "win32":
            os.rename(tmp, path)  # never replaces a file on Windows
        else:
            try:
                os.link(tmp, path)  # never replaces; the temporary name is removed below
            except OSError as exc:
                if isinstance(exc, FileExistsError) or exc.errno not in _NO_LINKS:
                    raise
                if os.path.lexists(path):
                    return False
                os.replace(tmp, path)
    except FileExistsError:
        return False
    finally:
        Path(tmp).unlink(missing_ok=True)
    _flush_folder(path.parent)
    return True


def _replace_into_trash(src: Path, dst: Path) -> None:
    """`os.replace`, waiting out a brief Windows hold on the empty `dst` just made."""
    for delay in (0.005, 0.01, 0.02, 0.05, 0.1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if sys.platform != "win32":
                raise
            time.sleep(delay)
    os.replace(src, dst)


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
        _replace_into_trash(path, target)  # onto the empty file just made, and onto nothing else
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
