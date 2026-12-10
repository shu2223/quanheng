"""Atomic file writes and safe moves to trash on the local disk."""

import errno
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

# A file system without hard links says so with one of these.
_NO_LINKS = frozenset({errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK})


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


def _replace_with_retry(src: Path | str, dst: Path) -> None:
    """`os.replace`, waiting out a brief Windows hold (a scanner, a reader) on `dst`."""
    for delay in (0.005, 0.01, 0.02, 0.05, 0.1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if sys.platform != "win32":
                raise
            time.sleep(delay)
    os.replace(src, dst)


def read_regular(path: Path, max_bytes: int) -> tuple[bytes, float] | None:
    """The bytes of the regular file at `path` and its modification time; else None.

    A symbolic link is not followed. At most `max_bytes + 1` bytes are read, so a caller can
    tell a file that is too large without reading all of it. The time is that of the file
    that was read, not of whatever is at `path` a moment later.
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
            data = stream.read(max_bytes + 1)
    except OSError:
        return None
    return data, status.st_mtime


def write_atomic(path: Path, data: bytes) -> None:
    """Write a file so that a crash never leaves half of it: a temporary file, then a rename.

    The content is on the disk before the rename, and the rename after it, so after a power
    cut the file is either what it was or what was written, whole.
    """
    tmp = _temporary(path.parent, data)
    try:
        _replace_with_retry(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    _flush_folder(path.parent)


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
        _replace_with_retry(path, target)  # onto the empty file just made, and onto nothing else
    except OSError:
        target.unlink(missing_ok=True)
        if path.exists():
            raise
        return False
    return True
