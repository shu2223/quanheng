"""Problem files kept on this machine: each one the bytes that were imported.

A problem file is known by the hash of its content (`quanheng.problem.identity`), and that is
its file name: ``problems/<hash>.problem.json``. Nothing gets in without passing the checker,
and what is read back is checked again, so a file that was edited in place, or that a later
version of the rules no longer accepts, is simply not there.
"""

import os
import re
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.model import ProblemFile
from quanheng.problem.rules import Finding, Report
from quanheng.server.store import iso_time, write_atomic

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


def same_version_twins(problems: Iterable[StoredProblem]) -> set[str]:
    """The hashes of problems that share `id` and `version` with another one.

    Their content differs, or they would be one problem: somebody changed the file and
    forgot to raise the version.
    """
    problems = list(problems)
    count = Counter((p.problem.id, p.problem.version) for p in problems)
    return {p.hash for p in problems if count[p.problem.id, p.problem.version] > 1}


class ProblemStore:
    def __init__(self, root: Path) -> None:
        self.dir = root / "problems"
        self.trash = root / "trash" / "problems"

    def _path(self, problem_hash: str) -> Path:
        # The hash is the only thing a path is ever built from.
        if not _HASH.fullmatch(problem_hash):
            raise ProblemNotFound
        return self.dir / f"{problem_hash}{SUFFIX}"

    def _read(self, path: Path) -> StoredProblem | None:
        """The problem in this file, if it is still what its name says it is."""
        try:
            data = path.read_bytes()
            mtime = path.stat().st_mtime
        except OSError:
            return None
        problem, report = load_bytes(data)
        problem_hash = path.name.removesuffix(SUFFIX)
        if problem is None or content_hash(problem) != problem_hash:
            return None
        return StoredProblem(
            hash=problem_hash,
            imported_at=iso_time(mtime),
            problem=problem,
            warnings=report.warnings,
        )

    def add(self, data: bytes) -> tuple[StoredProblem, bool]:
        """Check the bytes and keep them; the second value says whether they were new.

        Raises `NotCompliant` with the report when the check finds an error. Content that is
        already here, however it is laid out this time, is left as it was first imported.
        """
        problem, report = load_bytes(data)
        if problem is None:
            raise NotCompliant(report)
        path = self._path(content_hash(problem))
        existing = self._read(path)
        if existing is not None:
            return existing, False
        write_atomic(path, data)
        stored = self._read(path)
        if stored is None:  # the file vanished between the write and the read
            raise ProblemNotFound
        return stored, True

    def list_all(self) -> list[StoredProblem]:
        """Every problem that is readable and compliant, most recently imported first."""
        if not self.dir.is_dir():
            return []
        items: list[StoredProblem] = []
        for path in self.dir.glob(f"*{SUFFIX}"):
            if not _HASH.fullmatch(path.name.removesuffix(SUFFIX)):
                continue
            stored = self._read(path)
            if stored is not None:
                items.append(stored)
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
        try:
            return self._path(problem_hash).read_bytes()
        except OSError as exc:
            raise ProblemNotFound from exc

    def delete(self, problem_hash: str) -> None:
        """Move the file to ``trash/problems/`` rather than deleting it."""
        path = self._path(problem_hash)
        if not path.is_file():
            raise ProblemNotFound
        self.trash.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        os.replace(path, self.trash / f"{problem_hash}-{stamp}{SUFFIX}")
