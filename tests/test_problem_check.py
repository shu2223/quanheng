import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from quanheng.cli import main
from quanheng.problem import content, limits, reading, structure
from quanheng.problem.check import check_bytes, check_path, load_bytes, render_text, shorten
from quanheng.problem.model import ProblemFile
from quanheng.problem.rules import RULES, Finding, Report, finding


def encode(data: dict[str, Any]) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def pairs(report: Report) -> list[tuple[str, str]]:
    return [(f.rule, f.loc) for f in report.findings]


# ---- 三个阶段 ----


def test_the_design_example_is_clean(problem_dict: dict[str, Any]) -> None:
    report = check_bytes(encode(problem_dict))
    assert report == Report(findings=[]) and report.ok


def test_warnings_do_not_make_a_file_fail(problem_dict: dict[str, Any]) -> None:
    problem_dict["excluded"] = []
    report = check_bytes(encode(problem_dict))
    assert pairs(report) == [("P903", "excluded")] and report.ok


def test_a_reading_error_stops_the_later_phases(problem_dict: dict[str, Any]) -> None:
    # 重复的键是读取阶段的错误；缺 title 是结构的，标识不合格是内容的，都不再报。
    del problem_dict["title"]
    problem_dict["id"] = "租房"
    text = encode(problem_dict).decode("utf-8")
    text = text.replace('"kind": "problem",', '"kind": "problem", "kind": "problem",', 1)
    report = check_bytes(text.encode("utf-8"))
    assert pairs(report) == [("P005", "kind")]


def test_a_structure_error_stops_the_content_phase(problem_dict: dict[str, Any]) -> None:
    del problem_dict["title"]
    problem_dict["id"] = "租房"
    problem_dict["excluded"] = []
    assert pairs(check_bytes(encode(problem_dict))) == [("P104", "title")]


def test_content_errors_and_warnings_come_together(problem_dict: dict[str, Any]) -> None:
    problem_dict["id"] = "租房"
    problem_dict["excluded"] = []
    report = check_bytes(encode(problem_dict))
    assert pairs(report) == [("P903", "excluded"), ("P201", "id")] and not report.ok


@pytest.mark.parametrize(
    "data",
    [b"", b"\xff\xfe", b"[]", b"{", b'{"kind": "problem"}', b'{"kind": "choice", "title": "x"}'],
)
def test_every_finding_belongs_to_one_phase(data: bytes) -> None:
    report = check_bytes(data)
    assert not report.ok
    assert len({RULES[f.rule].phase for f in report.findings}) == 1


# ---- 顺序固定 ----


def test_the_same_file_gives_the_same_output_twice(problem_dict: dict[str, Any]) -> None:
    problem_dict["title"] = "标题" * 50 + "\n"
    problem_dict["id"] = "X"
    problem_dict["excluded"] = []
    problem_dict["sources"] += [
        {"id": f"x{i}", "title": "（虚构）资料", "accessed": "2026-13-01"} for i in range(12)
    ]
    data = encode(problem_dict)
    first, second = check_bytes(data), check_bytes(data)
    assert first.model_dump_json() == second.model_dump_json()
    assert render_text(first) == render_text(second)
    assert len(first.findings) > 20


def test_findings_are_sorted_by_place_then_rule(problem_dict: dict[str, Any]) -> None:
    problem_dict["title"] = "标题" * 50 + "\n"  # P302 and P304 at the same place
    problem_dict["sources"] += [
        {"id": f"x{i}", "title": "（虚构）资料", "accessed": "2026-11-01"} for i in range(11)
    ]
    problem_dict["authoring"]["author"] = ""
    report = check_bytes(encode(problem_dict))
    assert pairs(report) == [
        ("P301", "authoring.author"),
        *[("P902", f"sources.{i}") for i in range(1, 12)],  # 2 before 10: by number
        ("P302", "title"),
        ("P304", "title"),
    ]


def test_key_order_in_the_file_does_not_change_the_report(problem_dict: dict[str, Any]) -> None:
    problem_dict["id"] = "X"
    problem_dict["version"] = 0
    problem_dict["title"] = ""
    backwards = dict(reversed(list(problem_dict.items())))
    assert check_bytes(encode(problem_dict)) == check_bytes(encode(backwards))


# ---- 兜底 ----


def boom(*args: Any, **kwargs: Any) -> Any:
    raise RuntimeError("boom: /secret/path")


def test_a_crash_in_a_content_rule_becomes_one_finding(
    problem_dict: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(content.CHECKS, "P301", boom)
    report = check_bytes(encode(problem_dict))
    assert pairs(report) == [("P000", "")] and not report.ok
    only = report.findings[0]
    assert "RuntimeError" in only.message and "boom" not in only.message + only.fix
    assert "Traceback" not in render_text(report)


@pytest.mark.parametrize(
    ("module", "name"), [(reading, "_scan"), (structure, "_header"), (content, "_leaves")]
)
def test_a_crash_in_any_phase_becomes_one_finding(
    problem_dict: dict[str, Any], monkeypatch: pytest.MonkeyPatch, module: Any, name: str
) -> None:
    monkeypatch.setattr(module, name, boom)
    assert pairs(check_bytes(encode(problem_dict))) == [("P000", "")]


@pytest.mark.parametrize("error", [RecursionError(), MemoryError(), KeyError("x"), ValueError()])
def test_any_exception_is_caught(
    problem_dict: dict[str, Any], monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail(problem: ProblemFile) -> Any:
        raise error

    monkeypatch.setitem(content.CHECKS, "P905", fail)
    assert pairs(check_bytes(encode(problem_dict))) == [("P000", "")]


def test_the_command_survives_a_crash(
    problem_dict: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "a.problem.json"
    path.write_bytes(encode(problem_dict))
    monkeypatch.setitem(content.CHECKS, "P301", boom)
    assert main(["problem", "check", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out.startswith("P000 错误")
    assert "Traceback" not in captured.out + captured.err and "boom" not in captured.out


# ---- 文字输出 ----


def test_text_output_is_the_format_of_the_design() -> None:
    report = Report(
        findings=[
            finding(
                "P601",
                "criteria.0.input.bad.basis.quotes.0.source",
                '引文指向的资料 "s9" 不在资料清单里。',
                "在 sources 里补上这条资料，或者把 source 改成已有的标识。",
            )
        ]
    )
    assert render_text(report).split("\n\n")[0] == (
        "P601 错误 criteria.0.input.bad.basis.quotes.0.source\n"
        '  引文指向的资料 "s9" 不在资料清单里。\n'
        "  改法：在 sources 里补上这条资料，或者把 source 改成已有的标识。"
    )


def test_text_output_of_a_whole_file_finding_and_a_warning() -> None:
    report = Report(
        findings=[
            finding("P009", "", "文件是空的。", "写入内容。"),
            finding("P903", "excluded", "a", "b"),
        ]
    )
    blocks = render_text(report).split("\n\n")
    assert blocks[0].splitlines()[0] == "P009 错误 （整份文件）"
    assert blocks[1].splitlines()[0] == "P903 提醒 excluded"
    assert len(blocks) == 3  # two findings and the summary


def test_summary_says_how_many_and_what_it_means(problem_dict: dict[str, Any]) -> None:
    clean = render_text(check_bytes(encode(problem_dict)))
    assert "没有错误" in clean and "合规" in clean
    # 反目标：不能把"通过校验"说成"内容正确"。
    assert "形式" in clean and "\n\n" not in clean

    problem_dict["excluded"] = []
    warned = render_text(check_bytes(encode(problem_dict))).split("\n\n")[-1]
    assert "没有错误" in warned and "1 条提醒" in warned and "形式" in warned

    problem_dict["id"] = "X"
    problem_dict["version"] = 0
    failed = render_text(check_bytes(encode(problem_dict))).split("\n\n")[-1]
    assert "2 个错误" in failed and "1 条提醒" in failed and "不合规" in failed


def test_summary_says_that_later_rules_were_not_checked(problem_dict: dict[str, Any]) -> None:
    reading_summary = render_text(check_bytes(b"{")).split("\n\n")[-1]
    assert "读取" in reading_summary and "再校验" in reading_summary
    del problem_dict["title"]
    structure_summary = render_text(check_bytes(encode(problem_dict))).split("\n\n")[-1]
    assert "结构" in structure_summary and "再校验" in structure_summary


def test_text_output_has_no_trailing_whitespace(problem_dict: dict[str, Any]) -> None:
    problem_dict["id"] = "X"
    text = render_text(check_bytes(encode(problem_dict)))
    assert all(line == line.rstrip() for line in text.split("\n")) and not text.endswith("\n")


# ---- 读文件 ----


def test_check_path_reads_a_file(problem_dict: dict[str, Any], tmp_path: Path) -> None:
    path = tmp_path / "a.problem.json"
    path.write_bytes(encode(problem_dict))
    assert check_path(path) == Report(findings=[])


def unreadable(report: Report) -> Finding:
    assert pairs(report) == [("P000", "")] and not report.ok
    return report.findings[0]


def test_a_missing_file_is_a_finding(tmp_path: Path) -> None:
    found = unreadable(check_path(tmp_path / "nope.problem.json"))
    assert "找不到" in found.message and "路径" in found.fix


def test_a_directory_is_a_finding(tmp_path: Path) -> None:
    assert "文件夹" in unreadable(check_path(tmp_path)).message


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_a_file_without_read_permission_is_a_finding(
    problem_dict: dict[str, Any], tmp_path: Path
) -> None:
    path = tmp_path / "a.problem.json"
    path.write_bytes(encode(problem_dict))
    path.chmod(0)
    try:
        if os.access(path, os.R_OK):
            pytest.skip("running as a user who can read anything")
        assert "权限" in unreadable(check_path(path)).message
    finally:
        path.chmod(0o600)


def test_an_unreadable_path_and_a_crash_read_differently(tmp_path: Path) -> None:
    found = unreadable(check_path(tmp_path / "nope.problem.json"))
    assert "内部" not in found.message and "缺陷" not in found.fix


def test_a_large_file_is_reported_with_its_real_size(tmp_path: Path) -> None:
    path = tmp_path / "big.problem.json"
    path.write_bytes(b" " * 1_000_000)
    report = check_path(path)
    assert pairs(report) == [("P002", "")]
    assert "1,000,000" in report.findings[0].message


def test_a_file_of_exactly_the_limit_is_read_whole(
    problem_dict: dict[str, Any], tmp_path: Path
) -> None:
    data = encode(problem_dict)
    path = tmp_path / "a.problem.json"
    path.write_bytes(data + b" " * (limits.MAX_BYTES - len(data)))
    assert check_path(path) == Report(findings=[])


# ---- 取得模型 ----


def test_load_bytes_gives_the_model_only_without_errors(problem_dict: dict[str, Any]) -> None:
    problem, report = load_bytes(encode(problem_dict))
    assert isinstance(problem, ProblemFile) and report.findings == []

    problem_dict["excluded"] = []
    problem, report = load_bytes(encode(problem_dict))
    assert isinstance(problem, ProblemFile) and pairs(report) == [("P903", "excluded")]

    problem_dict["id"] = "X"
    problem, report = load_bytes(encode(problem_dict))
    assert problem is None and not report.ok

    assert load_bytes(b"{")[0] is None


def test_a_report_can_be_cut_short_keeping_the_errors(problem_dict: dict[str, Any]) -> None:
    problem_dict["summary"] = "最重要的一点。"  # a reminder besides the errors below
    problem_dict["criteria"][0]["name"] = ""
    problem_dict["criteria"][1]["name"] = ""
    problem_dict["criteria"][1]["why"] = ""
    report = check_bytes(json.dumps(problem_dict, ensure_ascii=False).encode("utf-8"))
    assert [f.rule for f in report.findings] == ["P301", "P301", "P301", "P904"]
    assert shorten(report, 4) is report
    assert shorten(report, 9) is report
    assert [f.loc for f in shorten(report, 2).findings] == ["criteria.0.name", "criteria.1.name"]
    assert shorten(report, 0).findings == []

    full = render_text(report)
    assert render_text(report, limit=4) == full
    cut = render_text(report, limit=2)
    assert cut.count("改法：") == 2
    assert "另有 2 条发现没有列出。先改上面这些，再校验一次。" in cut
    assert cut.splitlines()[-1] == full.splitlines()[-1]  # the summary counts everything


def test_cutting_a_report_keeps_errors_ahead_of_reminders(problem_dict: dict[str, Any]) -> None:
    problem_dict["excluded"] = []  # P903, a reminder at the top of the file
    problem_dict["sources"][0]["url"] = "ftp://example.org"  # P602, an error further down
    report = check_bytes(json.dumps(problem_dict, ensure_ascii=False).encode("utf-8"))
    assert [f.rule for f in report.findings] == ["P903", "P602"]
    assert [f.rule for f in shorten(report, 1).findings] == ["P602"]
