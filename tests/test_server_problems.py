import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem import limits
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.server import problems
from quanheng.server.problems import (
    NotCompliant,
    ProblemNotFound,
    ProblemStore,
    same_version_twins,
)

VALID = Path(__file__).parent.parent / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
PHONE = (VALID / "buy-a-used-phone.problem.json").read_bytes()


def encode(problem: dict[str, Any], **layout: Any) -> bytes:
    return json.dumps(problem, ensure_ascii=False, **layout).encode("utf-8")


def hash_of(data: bytes) -> str:
    problem, _ = load_bytes(data)
    assert problem is not None
    return content_hash(problem)


@pytest.fixture
def store(tmp_path: Path) -> ProblemStore:
    return ProblemStore(tmp_path)


def test_add_keeps_the_bytes_as_imported_under_the_content_hash(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    data = b"\xef\xbb\xbf" + encode(problem_dict, indent=4)  # with a BOM, oddly indented
    stored, created = store.add(data)
    assert created is True
    assert stored.hash == hash_of(data)
    assert stored.problem.id == "rent-one-room-tokyo"
    assert stored.warnings == []
    path = tmp_path / "problems" / f"{stored.hash}.problem.json"
    assert path.read_bytes() == data
    assert store.raw(stored.hash) == data
    assert store.get(stored.hash) == stored


def test_the_same_content_laid_out_differently_is_one_problem(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    first = encode(problem_dict, indent=2)
    stored, created = store.add(first)
    again, created_again = store.add(encode(problem_dict, sort_keys=True, separators=(",", ":")))
    assert (created, created_again) == (True, False)
    assert again == stored
    assert [p.name for p in (tmp_path / "problems").iterdir()] == [f"{stored.hash}.problem.json"]
    assert store.raw(stored.hash) == first  # the first import is the one kept


def test_same_id_and_version_with_other_content_are_both_kept_and_marked(
    store: ProblemStore, problem_dict: dict[str, Any]
) -> None:
    # 重点检查的情况第 5 条：改了一轮，忘了加版本号。
    original, _ = store.add(encode(problem_dict))
    edited, created = store.add(encode({**problem_dict, "summary": "改过一轮，忘了加版本号。"}))
    newer, _ = store.add(encode({**problem_dict, "version": 2}))
    other, _ = store.add(PHONE)
    assert created is True
    listed = store.list_all()
    assert {s.hash for s in listed} == {original.hash, edited.hash, newer.hash, other.hash}
    assert same_version_twins(listed) == {original.hash, edited.hash}


def test_a_file_with_errors_is_refused_with_its_findings_and_nothing_is_written(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    problem_dict["criteria"][0]["input"]["good"]["basis"]["quotes"] = [
        {"source": "s9", "text": "x"}
    ]
    with pytest.raises(NotCompliant) as refused:
        store.add(encode(problem_dict))
    assert [(f.rule, f.loc) for f in refused.value.report.errors] == [
        ("P601", "criteria.0.input.good.basis.quotes.0.source")
    ]
    assert not (tmp_path / "problems").exists()
    assert store.list_all() == []


@pytest.mark.parametrize(
    ("data", "rule"),
    [
        (b"", "P009"),
        (b"\xff\xfe", "P001"),
        (b"```json\n{}\n```", "P003"),
        (b"[]", "P004"),
        (b" " * (limits.MAX_BYTES + 1), "P002"),
    ],
)
def test_what_cannot_even_be_read_is_refused_the_same_way(
    store: ProblemStore, data: bytes, rule: str
) -> None:
    with pytest.raises(NotCompliant) as refused:
        store.add(data)
    assert [f.rule for f in refused.value.report.findings] == [rule]


def test_reminders_do_not_stop_an_import_and_are_kept(
    store: ProblemStore, problem_dict: dict[str, Any]
) -> None:
    problem_dict["excluded"] = []
    stored, created = store.add(encode(problem_dict))
    assert created is True
    assert [f.rule for f in stored.warnings] == ["P903"]
    assert [f.rule for f in store.get(stored.hash).warnings] == ["P903"]


def test_delete_moves_the_file_to_the_trash(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    data = encode(problem_dict)
    stored, _ = store.add(data)
    store.delete(stored.hash)
    assert store.list_all() == []
    with pytest.raises(ProblemNotFound):
        store.get(stored.hash)
    with pytest.raises(ProblemNotFound):
        store.raw(stored.hash)
    with pytest.raises(ProblemNotFound):
        store.delete(stored.hash)
    trashed = list((tmp_path / "trash" / "problems").glob(f"{stored.hash}-*.problem.json"))
    assert len(trashed) == 1
    assert trashed[0].read_bytes() == data
    # Importing it again brings it back.
    assert store.add(data)[1] is True


def test_the_loser_of_two_deletes_finds_nothing_there(
    store: ProblemStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 两个请求同时删同一份文件：先到的移走了它，后到的看到的是"没有这份文件"，不是别的错误。
    stored, _ = store.add(PHONE)
    real = os.replace

    def lose(src: str | Path, dst: str | Path) -> None:
        Path(src).unlink()  # the other request moved it between this one's look and its move
        real(src, dst)

    monkeypatch.setattr(os, "replace", lose)
    with pytest.raises(ProblemNotFound):
        store.delete(stored.hash)
    assert list((tmp_path / "trash" / "problems").iterdir()) == []  # and nothing half-made


def test_two_copies_trashed_in_the_same_second_are_both_kept(
    store: ProblemStore,
    tmp_path: Path,
    problem_dict: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(time, "strftime", lambda _format: "20261201-093000")
    layouts = [encode(problem_dict, indent=indent) for indent in (None, 2, 4)]
    for data in layouts:
        stored, created = store.add(data)
        assert created is True
        store.delete(stored.hash)
    trashed = sorted(p.name for p in (tmp_path / "trash" / "problems").iterdir())
    # The time is still what a name says; a number is added only when the name is taken.
    assert trashed == [
        f"{stored.hash}-20261201-093000-2.problem.json",
        f"{stored.hash}-20261201-093000-3.problem.json",
        f"{stored.hash}-20261201-093000.problem.json",
    ]
    kept = [(tmp_path / "trash" / "problems" / name).read_bytes() for name in trashed]
    assert kept == [layouts[1], layouts[2], layouts[0]]


def files_under(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    "spelling",
    [
        # Not 64 hexadecimal digits in lower case, though no file is behind these.
        "",
        "abc",
        "{kept:.63}",
        "{kept}0",
        "g" * 64,
        "../" + "a" * 61,
        "a" * 60 + "/../",
        "{kept}\n",
        "{kept}.problem.json",
        # The file that is in the library, reached by another spelling of its place.
        "{KEPT}",  # hexadecimal digits are written in lower case; many file systems do not care
        "./{kept}",
        "../problems/{kept}",
        "..\\problems\\{kept}",  # a path on Windows
        # Compliant files that are not in the library, each where a traversal would reach it.
        "notes",  # in the folder of the library, not under a hash
        "sub/{other}",
        "../{other}",
        "../elsewhere/{other}",
        "..\\elsewhere\\{other}",
        "{root}/elsewhere/{other}",  # an absolute path
        "../trash/problems/{trashed}",  # a problem that was deleted
        "..\\trash\\problems\\{trashed}",
    ],
)
def test_nothing_but_its_hash_reaches_a_problem(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any], spelling: str
) -> None:
    # 防止路径穿越：标识只能是哈希。别的写法即使真能拼出一份文件的路径——库里那份、回收站里的、
    # 数据目录别处的合规文件——也一律当作不存在：不给看，不列出，不移动。
    kept, _ = store.add(encode(problem_dict))
    other, _ = store.add(PHONE)
    store.delete(other.hash)
    (trashed,) = (tmp_path / "trash" / "problems").iterdir()
    for place in (
        tmp_path / "problems" / "notes.problem.json",
        tmp_path / "problems" / "sub" / f"{other.hash}.problem.json",
        tmp_path / f"{other.hash}.problem.json",
        tmp_path / "elsewhere" / f"{other.hash}.problem.json",
    ):
        place.parent.mkdir(exist_ok=True)
        place.write_bytes(PHONE)
    before = files_under(tmp_path)
    assert len(before) == 6

    name = spelling.format(
        kept=kept.hash,
        KEPT=kept.hash.upper(),
        other=other.hash,
        trashed=trashed.name.removesuffix(".problem.json"),
        root=tmp_path.as_posix(),
    )
    for call in (store.get, store.raw, store.delete):
        with pytest.raises(ProblemNotFound):
            call(name)
    assert files_under(tmp_path) == before  # nothing was moved, nothing was made
    assert [s.hash for s in store.list_all()] == [kept.hash]
    assert store.get(kept.hash) == kept


def test_files_that_cannot_be_read_or_no_longer_comply_are_skipped(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    good, _ = store.add(encode(problem_dict))
    folder = tmp_path / "problems"
    broken = "b" * 64
    (folder / f"{broken}.problem.json").write_text("{not json", encoding="utf-8")
    # Compliant, but not the content its name says it is: somebody edited it in place.
    renamed = "c" * 64
    (folder / f"{renamed}.problem.json").write_bytes(PHONE)
    no_longer = "d" * 64
    (folder / f"{no_longer}.problem.json").write_bytes(encode({**problem_dict, "weights": {}}))
    (folder / "notes.problem.json").write_bytes(PHONE)
    (folder / f"{'e' * 64}.json").write_bytes(PHONE)
    (folder / f"{'f' * 64}.problem.json").mkdir()

    assert [s.hash for s in store.list_all()] == [good.hash]
    for missing in (broken, renamed, no_longer, "f" * 64):
        with pytest.raises(ProblemNotFound):
            store.get(missing)

    # A file that is in the way of an import does not stop it.
    phone, created = store.add(PHONE)
    assert created is True
    assert {s.hash for s in store.list_all()} == {good.hash, phone.hash}


def test_an_unreadable_file_under_the_right_name_is_replaced_by_an_import(
    store: ProblemStore, tmp_path: Path
) -> None:
    folder = tmp_path / "problems"
    folder.mkdir()
    path = folder / f"{hash_of(PHONE)}.problem.json"
    path.write_text("{not json", encoding="utf-8")
    stored, created = store.add(PHONE)
    assert created is True
    assert path.read_bytes() == PHONE
    assert store.get(stored.hash).problem.id == "buy-a-used-phone"


def test_list_is_most_recently_imported_first(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    older, _ = store.add(encode(problem_dict))
    newer, _ = store.add(PHONE)
    folder = tmp_path / "problems"
    os.utime(folder / f"{older.hash}.problem.json", (1_700_000_000, 1_700_000_000))
    os.utime(folder / f"{newer.hash}.problem.json", (1_800_000_000, 1_800_000_000))
    listed = store.list_all()
    assert [s.hash for s in listed] == [newer.hash, older.hash]
    assert listed[1].imported_at == "2023-11-14T22:13:20.000+00:00"


def test_nothing_is_left_behind_when_a_write_fails(
    store: ProblemStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise OSError("disk full")

    for name in ("replace", "link", "rename"):  # whichever puts the file in its place
        monkeypatch.setattr(os, name, fail)
    with pytest.raises(OSError, match="disk full"):
        store.add(PHONE)
    assert list((tmp_path / "problems").iterdir()) == []


# ---- 每次列出、打开、导入，不必把每份文件重新校验一遍 ----


def counting_checks(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """The bytes the store has the checker check, from now on."""
    checked: list[bytes] = []
    real = problems.load_bytes

    def load(data: bytes) -> Any:
        checked.append(data)
        return real(data)

    monkeypatch.setattr(problems, "load_bytes", load)
    return checked


def test_a_stored_file_is_checked_again_only_when_its_bytes_change(
    store: ProblemStore,
    tmp_path: Path,
    problem_dict: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked = counting_checks(monkeypatch)
    rent, _ = store.add(encode(problem_dict))
    phone, _ = store.add(PHONE)
    assert len(checked) == 2  # each import is checked once, the file it writes not again
    checked.clear()
    for _ in range(3):
        assert {s.hash for s in store.list_all()} == {rent.hash, phone.hash}
        assert store.get(rent.hash) == rent
        assert store.add(PHONE) == (phone, False)
    assert checked == [PHONE] * 3  # only what was sent to be imported

    # Edited in place to the same length, its time put back: no longer what its name says.
    path = tmp_path / "problems" / f"{rent.hash}.problem.json"
    data, before = path.read_bytes(), path.stat()
    edited = data.replace("比较几套".encode(), "对比几套".encode(), 1)
    assert len(edited) == len(data) and edited != data
    path.write_bytes(edited)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    with pytest.raises(ProblemNotFound):
        store.get(rent.hash)
    assert [s.hash for s in store.list_all()] == [phone.hash]

    # Put back as it was, it is there again; replaced by other bytes, or removed, it is not.
    path.write_bytes(data)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert store.get(rent.hash) == rent
    (tmp_path / "other").write_bytes(PHONE)
    os.replace(tmp_path / "other", path)
    with pytest.raises(ProblemNotFound):
        store.get(rent.hash)
    path.unlink()
    with pytest.raises(ProblemNotFound):
        store.get(rent.hash)
    assert [s.hash for s in store.list_all()] == [phone.hash]


# ---- 同一份内容同时导入两次：先写成的算数 ----


def test_of_two_imports_of_one_content_at_once_the_first_to_finish_is_kept(
    tmp_path: Path, problem_dict: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two services on one data directory, or two requests at once: while the first is writing,
    # the second writes the same content, laid out differently, and finishes first.
    first, second = ProblemStore(tmp_path), ProblemStore(tmp_path)
    mine, theirs = encode(problem_dict, indent=2), encode(problem_dict, indent=4)
    real_fsync = os.fsync
    meanwhile: list[tuple[Any, bool]] = []

    def fsync(fd: int) -> None:
        real_fsync(fd)
        if not meanwhile and os.fstat(fd).st_size == len(mine):  # the first one's file
            meanwhile.append(second.add(theirs))

    monkeypatch.setattr(os, "fsync", fsync)
    stored, created = first.add(mine)
    ((other, other_created),) = meanwhile
    assert (other_created, created) == (True, False)  # exactly one of them made it
    assert stored == other
    path = tmp_path / "problems" / f"{stored.hash}.problem.json"
    assert path.read_bytes() == theirs  # the bytes of the one that finished first
    assert [p.name for p in path.parent.iterdir()] == [path.name]  # nothing else left


# ---- 打开、列出、删除，认的是同一样东西 ----


def test_what_cannot_be_opened_cannot_be_deleted_either(
    store: ProblemStore, tmp_path: Path, problem_dict: dict[str, Any]
) -> None:
    # Under a hash name, but not a problem of the library: it is not there for any of them.
    good, _ = store.add(encode(problem_dict))
    folder = tmp_path / "problems"
    (folder / f"{'b' * 64}.problem.json").write_text("{not json", encoding="utf-8")
    (folder / f"{'c' * 64}.problem.json").write_bytes(PHONE)  # not the content its name says
    (folder / f"{'f' * 64}.problem.json").mkdir()
    names = ["b" * 64, "c" * 64, "f" * 64]
    if sys.platform != "win32":  # making a symbolic link there needs rights users lack
        # Compliant, and the content its name says, but kept somewhere else.
        (tmp_path / "elsewhere.json").write_bytes(PHONE)
        (folder / f"{hash_of(PHONE)}.problem.json").symlink_to(tmp_path / "elsewhere.json")
        names.append(hash_of(PHONE))
    before = files_under(tmp_path)
    links = sorted(p.name for p in folder.iterdir() if p.is_symlink())

    for name in names:
        for call in (store.get, store.raw, store.delete):
            with pytest.raises(ProblemNotFound):
                call(name)
    assert [s.hash for s in store.list_all()] == [good.hash]
    assert files_under(tmp_path) == before  # nothing was moved
    assert sorted(p.name for p in folder.iterdir() if p.is_symlink()) == links
    assert not (tmp_path / "trash").exists()

    # An import of the right content puts the file where the link was, and leaves the other
    # file alone.
    if sys.platform != "win32":
        phone, created = store.add(PHONE)
        assert created and not (folder / f"{phone.hash}.problem.json").is_symlink()
        assert (tmp_path / "elsewhere.json").read_bytes() == PHONE
