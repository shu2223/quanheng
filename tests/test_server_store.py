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


def test_a_write_waits_out_a_brief_hold_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A scanner or a reader may hold the file for a moment; the rename is tried again.
    monkeypatch.setattr(sys, "platform", "win32")
    real_replace, refusals = os.replace, [2]

    def replace(src: str | Path, dst: str | Path) -> None:
        if refusals[0] > 0:
            refusals[0] -= 1
            raise PermissionError(errno.EACCES, "in use")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    write_atomic(tmp_path / "x.json", b"{}")
    assert refusals[0] == 0 and (tmp_path / "x.json").read_bytes() == b"{}"


def test_a_decision_file_larger_than_a_decision_may_be_is_not_read(tmp_path: Path) -> None:
    from quanheng.server.store import MAX_BYTES, NotFound

    store = DecisionStore(tmp_path)
    kept = store.create({"title": "x"})
    big = store.dir / "0123456789ab.json"
    big.write_bytes(b'{"title": "' + b"x" * MAX_BYTES + b'"}')
    with pytest.raises(NotFound):
        store.get("0123456789ab")
    assert [d.id for d in store.list_all()] == [kept.id]


def test_a_symbolic_link_is_not_followed(tmp_path: Path) -> None:
    from quanheng.server.store import NotFound

    store = DecisionStore(tmp_path)
    store.create({"title": "x"})
    secret = tmp_path / "elsewhere.json"
    secret.write_text('{"title": "not a decision of this store"}', encoding="utf-8")
    link = store.dir / "0123456789ab.json"
    try:
        link.symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("this system does not let a test make a symbolic link")
    with pytest.raises(NotFound):
        store.get("0123456789ab")


def test_saves_and_deletes_from_many_threads_leave_whole_files(tmp_path: Path) -> None:
    import json
    import threading

    from quanheng.server.store import NotFound

    store = DecisionStore(tmp_path)
    ids = [store.create({"title": str(i)}).id for i in range(4)]

    def work(decision_id: str, n: int) -> None:
        for k in range(8):
            try:
                store.save(decision_id, {"title": f"{n}-{k}"})
            except NotFound:
                return

    threads = [threading.Thread(target=work, args=(i, n)) for n, i in enumerate(ids * 2)]
    deleter = threading.Thread(target=lambda: store.delete(ids[0]))
    for t in threads:
        t.start()
    deleter.start()
    for t in [*threads, deleter]:
        t.join()
    for path in store.dir.glob("*.json"):
        assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
    assert ids[0] not in {d.id for d in store.list_all()}


def test_store_rejects_id_with_trailing_newline(tmp_path: Path) -> None:
    from quanheng.server.store import DecisionStore, NotFound

    store = DecisionStore(tmp_path)
    created = store.create({"title": "ok"})
    with pytest.raises(NotFound):
        store.get(f"{created.id}\n")
