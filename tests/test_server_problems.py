import json
import os
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem import limits
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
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


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "abc",
        "a" * 63,
        "a" * 65,
        "A" * 64,  # hexadecimal digits are written in lower case
        "g" * 64,
        "../" + "a" * 61,
        "a" * 60 + "/../",
        "a" * 64 + ".problem.json",
        "a" * 64 + "\n",
    ],
)
def test_anything_but_64_hexadecimal_digits_does_not_exist(
    store: ProblemStore, tmp_path: Path, bad: str
) -> None:
    # 防止路径穿越：标识只能是哈希，别的写法一律当作不存在，连文件系统都不碰。
    (tmp_path / "problems").mkdir()
    for call in (store.get, store.raw, store.delete):
        with pytest.raises(ProblemNotFound):
            call(bad)
    assert not (tmp_path / "trash").exists()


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

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.add(PHONE)
    assert list((tmp_path / "problems").iterdir()) == []
