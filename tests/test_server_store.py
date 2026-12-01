import errno
import os
import stat
import sys
from pathlib import Path

import pytest

from quanheng.server.problems import ProblemStore
from quanheng.server.store import DecisionStore, write_atomic

VALID = Path(__file__).parent.parent / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
PHONE = (VALID / "buy-a-used-phone.problem.json").read_bytes()
FOLDER_TOO = sys.platform != "win32"  # Windows has no way to flush a folder, nor a need to


def record_the_disk(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """What reaches the disk, in order: each flush (of a file or a folder) and each rename."""
    events: list[tuple[str, str]] = []
    real_fsync, real_replace, real_link, real_rename = os.fsync, os.replace, os.link, os.rename

    def fsync(fd: int) -> None:
        events.append(("flush", "folder" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file"))
        real_fsync(fd)

    def replace(src: str | Path, dst: str | Path) -> None:
        events.append(("rename", Path(dst).name))
        real_replace(src, dst)

    def link(src: str | Path, dst: str | Path) -> None:
        events.append(("rename", Path(dst).name))
        real_link(src, dst)

    def rename(src: str | Path, dst: str | Path) -> None:
        events.append(("rename", Path(dst).name))
        real_rename(src, dst)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(os, "rename", rename)
    return events


def on_disk(name: str) -> list[tuple[str, str]]:
    return [("flush", "file"), ("rename", name), *([("flush", "folder")] if FOLDER_TOO else [])]


def test_a_write_reaches_the_disk_before_the_rename_and_the_folder_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 先把内容写到盘上再改名，改名之后再把目录写到盘上：断电之后，要么是旧文件，要么是完整的新文件。
    events = record_the_disk(monkeypatch)
    write_atomic(tmp_path / "x.json", b"{}")
    assert events == on_disk("x.json")
    assert (tmp_path / "x.json").read_bytes() == b"{}"


def test_both_stores_write_through_to_the_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = record_the_disk(monkeypatch)
    decision = DecisionStore(tmp_path).create({"title": "x"})
    assert events == on_disk(f"{decision.id}.json")
    events.clear()
    problem, created = ProblemStore(tmp_path).add(PHONE)
    assert created
    assert events == on_disk(f"{problem.hash}.problem.json")


def test_where_there_are_no_hard_links_a_new_file_is_still_written_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Some file systems (FAT, exFAT, some network drives) have no hard links.
    def no_links(*_: object) -> None:
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "link", no_links)
    store = ProblemStore(tmp_path)
    stored, created = store.add(PHONE)
    assert created and store.add(PHONE) == (stored, False)
    folder = tmp_path / "problems"
    assert [p.name for p in folder.iterdir()] == [f"{stored.hash}.problem.json"]
    assert (folder / f"{stored.hash}.problem.json").read_bytes() == PHONE
