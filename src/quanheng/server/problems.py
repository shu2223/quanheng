"""Problem files kept on this machine: each one the bytes that were imported.

A problem file is known by the hash of its content (`quanheng.problem.identity`), and that is
its file name: ``problems/<hash>.problem.json``. Nothing gets in without passing the checker,
and what is read back is checked again, so a file that was edited in place, or that a later
version of the rules no longer accepts, is simply not there: it is not listed, cannot be
opened, and cannot be deleted. The same goes for anything under a hash name that is not a
regular file, a symbolic link among them, which is never followed. An import of the content
the name says puts the file in its place.

Checking a file takes milliseconds, and a list shows every file. So the result of checking
the bytes of each file is kept, and used again for as long as the file holds exactly those
bytes: every read compares them, by their SHA-256, with what was checked.
"""

import hashlib
import os
import re
import stat
import sys
import threading
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from quanheng.problem import limits
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.model import ProblemFile
from quanheng.problem.rules import Finding, Report
from quanheng.server.store import iso_time, move_to_trash, write_atomic, write_new

SUFFIX = ".problem.json"
_HASH = re.compile(r"[0-9a-f]{64}")


class ProblemNotFound(Exception):
    pass


class NotCompliant(Exception):
    """The bytes are not a compliant problem file; the report says why."""

    def __init__(self, report: Report) -> None:
        self.report = report
        super().__init__("not a compliant problem file")


@dataclass(frozen=True)
class StoredProblem:
    hash: str
    imported_at: str  # ISO 8601, UTC
    problem: ProblemFile
    warnings: list[Finding]  # the reminders of the check; a stored file has no errors


@dataclass(frozen=True)
class _Checked:
    """What the checker made of the bytes of one file."""

    digest: bytes  # SHA-256 of the bytes
    # The problem, when the bytes are a compliant problem file whose content is the one the
    # file's name says; None otherwise.
    problem: ProblemFile | None
    warnings: list[Finding]


def same_version_twins(problems: Iterable[StoredProblem]) -> set[str]:
    """The hashes of problems that share `id` and `version` with another one.

    Their content differs, or they would be one problem: somebody changed the file and
    forgot to raise the version.
    """
    problems = list(problems)
    count = Counter((p.problem.id, p.problem.version) for p in problems)
    return {p.hash for p in problems if count[p.problem.id, p.problem.version] > 1}


def _read_regular(path: Path) -> tuple[bytes, float] | None:
    """The bytes of the regular file at `path` and its modification time; else None.

    A symbolic link is not followed. More bytes than a problem file may have are not read:
    such a file is no problem of the library anyway.
    """
    if sys.platform == "win32" and os.path.islink(path):  # Windows has no O_NOFOLLOW
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as stream:
            status = os.fstat(stream.fileno())
            if not stat.S_ISREG(status.st_mode):
                return None
            data = stream.read(limits.MAX_BYTES + 1)
    except OSError:
        return None
    return data, status.st_mtime


class ProblemStore:
    def __init__(self, root: Path) -> None:
        self.dir = root / "problems"
        self.trash = root / "trash" / "problems"
        # By file name. A file is checked again only when its bytes are other bytes.
        self._checked: dict[str, _Checked] = {}
        self._checked_lock = threading.Lock()
        # Imports and deletes of this store, one at a time: between the look at a file and
        # what is done to it, no other request of this service changes it.
        self._lock = threading.Lock()

    def _path(self, problem_hash: str) -> Path:
        # The hash is the only thing a path is ever built from.
        if not _HASH.fullmatch(problem_hash):
            raise ProblemNotFound
        return self.dir / f"{problem_hash}{SUFFIX}"

    def _remember(self, name: str, checked: _Checked | None) -> None:
        with self._checked_lock:
            if checked is None:
                self._checked.pop(name, None)
            else:
                self._checked[name] = checked

    def _check(self, path: Path, data: bytes, digest: bytes) -> _Checked:
        problem, report = load_bytes(data)
        if problem is not None and content_hash(problem) != path.name.removesuffix(SUFFIX):
            problem = None
        return _Checked(digest=digest, problem=problem, warnings=report.warnings)

    def _read(self, path: Path) -> StoredProblem | None:
        """The problem in this file, if it is still what its name says it is."""
        found = _read_regular(path)
        if found is None:
            self._remember(path.name, None)
            return None
        data, mtime = found
        digest = hashlib.sha256(data).digest()
        with self._checked_lock:
            checked = self._checked.get(path.name)
        if checked is None or checked.digest != digest:
            checked = self._check(path, data, digest)
            self._remember(path.name, checked)
        if checked.problem is None:
            return None
        return StoredProblem(
            hash=path.name.removesuffix(SUFFIX),
            imported_at=iso_time(mtime),
            problem=checked.problem,
            warnings=checked.warnings,
        )

    def add(self, data: bytes) -> tuple[StoredProblem, bool]:
        """Check the bytes and keep them; the second value says whether they were new.

        Raises `NotCompliant` with the report when the check finds an error. Content that is
        already here, however it is laid out this time, is left as it was first imported. Of
        two imports of one content at once, here or in another service on the same data
        directory, the one that finishes writing first is kept, and the other is told that
        the content was there already.
        """
        problem, report = load_bytes(data)
        if problem is None:
            raise NotCompliant(report)
        path = self._path(content_hash(problem))
        with self._lock:
            existing = self._read(path)
            if existing is not None:
                return existing, False
            if not write_new(path, data):
                existing = self._read(path)
                if existing is not None:  # another import of it finished first
                    return existing, False
                write_atomic(path, data)  # what was in the way is no problem of the library
            # These very bytes were just checked; the file is not checked a second time.
            digest = hashlib.sha256(data).digest()
            self._remember(path.name, _Checked(digest, problem, report.warnings))
            stored = self._read(path)
        if stored is None:  # the file vanished between the write and the read
            raise ProblemNotFound
        return stored, True

    def list_all(self) -> list[StoredProblem]:
        """Every problem that is readable and compliant, most recently imported first."""
        if not self.dir.is_dir():
            return []
        items: list[StoredProblem] = []
        seen: set[str] = set()
        for path in self.dir.glob(f"*{SUFFIX}"):
            if not _HASH.fullmatch(path.name.removesuffix(SUFFIX)):
                continue
            seen.add(path.name)
            stored = self._read(path)
            if stored is not None:
                items.append(stored)
        with self._checked_lock:  # what was checked of files that are gone is let go
            for name in self._checked.keys() - seen:
                del self._checked[name]
        items.sort(key=lambda s: (s.imported_at, s.hash), reverse=True)
        return items

    def get(self, problem_hash: str) -> StoredProblem:
        stored = self._read(self._path(problem_hash))
        if stored is None:
            raise ProblemNotFound
        return stored

    def raw(self, problem_hash: str) -> bytes:
        """The bytes as they were imported."""
        self.get(problem_hash)  # only what `get` would return can be fetched
        found = _read_regular(self._path(problem_hash))
        if found is None:
            raise ProblemNotFound
        return found[0]

    def delete(self, problem_hash: str) -> None:
        """Move the file to ``trash/problems/`` rather than deleting it.

        Only what `get` would return: anything else under a hash name is not there, and is
        left where it is.
        """
        path = self._path(problem_hash)
        with self._lock:
            self.get(problem_hash)
            if not move_to_trash(path, self.trash, problem_hash, SUFFIX):
                raise ProblemNotFound
            self._remember(path.name, None)
