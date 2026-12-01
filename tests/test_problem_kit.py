import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quanheng.errors import QuanhengError
from quanheng.problem import chars, limits, zh
from quanheng.problem.check import check_bytes, render_text
from quanheng.problem.kit import kit_files, render_spec, schema, write_kit
from quanheng.problem.model import CLASSES
from quanheng.problem.rules import RULES

ROOT = Path(__file__).parent.parent
PACKAGED = ROOT / "src" / "quanheng" / "problem" / "kit"
CHECKED_IN = ROOT / "docs" / "problem-kit"
Limits = Callable[..., dict[str, Any]]


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "quanheng", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def tree(directory: Path) -> dict[str, bytes]:
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


# ---- 写出的套件 ----


def test_the_kit_has_every_file_the_design_lists(tmp_path: Path) -> None:
    written = write_kit(tmp_path / "kit")
    names = sorted(path.relative_to(tmp_path / "kit").as_posix() for path in written)
    assert names == sorted(tree(tmp_path / "kit")) == sorted(kit_files())
    top = {name.split("/")[0] for name in names}
    assert top == {"SPEC.md", "schema.json", "AUTHORING.md", "examples"}
    assert sum(name.startswith("examples/valid/") for name in names) == 3
    assert "examples/invalid/expected.json" in names
    assert "examples/warnings/expected.json" in names
    assert not any("template" in name for name in names)


def test_written_examples_are_the_packaged_ones(tmp_path: Path) -> None:
    write_kit(tmp_path)
    assert tree(tmp_path / "examples") == tree(PACKAGED / "examples")
    assert (tmp_path / "AUTHORING.md").read_bytes() == (PACKAGED / "AUTHORING.md").read_bytes()


def test_writing_twice_gives_the_same_bytes(tmp_path: Path) -> None:
    write_kit(tmp_path / "a")
    write_kit(tmp_path / "b")
    assert tree(tmp_path / "a") == tree(tmp_path / "b")


def test_text_files_use_lf_and_end_with_a_newline() -> None:
    for name, data in kit_files().items():
        assert b"\r" not in data, name
        if name.startswith("examples/invalid/P0"):
            continue  # some of these are broken on purpose, one is empty
        assert data.endswith(b"\n"), name
        data.decode("utf-8")


def test_a_directory_that_is_not_empty_is_refused(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(QuanhengError):
        write_kit(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["notes.txt"]  # nothing written


def test_force_overwrites_kit_files_and_leaves_the_rest(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("mine", encoding="utf-8")
    (tmp_path / "SPEC.md").write_text("old", encoding="utf-8")
    write_kit(tmp_path, force=True)
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "SPEC.md").read_bytes() == kit_files()["SPEC.md"]


def test_an_empty_or_missing_directory_is_fine(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    assert write_kit(tmp_path / "empty")
    assert write_kit(tmp_path / "a" / "b" / "c")


def test_a_file_in_the_way_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "kit"
    target.write_text("x", encoding="utf-8")
    for force in (False, True):
        with pytest.raises(QuanhengError):
            write_kit(target, force=force)
    assert target.read_text(encoding="utf-8") == "x"


# ---- 仓库里的那一份 ----


def test_the_checked_in_kit_is_what_the_code_generates() -> None:
    # 过期了就运行：uv run quanheng problem kit docs/problem-kit --force
    # （多出来的旧文件要手动删掉，--force 不删任何东西。）
    assert sorted(tree(CHECKED_IN)) == sorted(kit_files())
    for name, data in kit_files().items():
        assert (CHECKED_IN / name).read_bytes() == data, name


def test_ci_fails_when_the_checked_in_kit_is_stale() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "quanheng problem kit docs/problem-kit --force" in workflow
    assert "git diff --exit-code -- docs/problem-kit" in workflow


# ---- 规范文档 ----


def test_the_spec_is_final() -> None:
    # 规范 1.0 在第三部分（问题库和按问题填表）做完时定稿，不再标"草案"。
    first_lines = render_spec().split("\n")[:4]
    assert first_lines[0] == f"# 权衡问题文件规范 {limits.SPEC_VERSION}"
    assert f"{limits.SPEC_VERSION} 已经定稿" in first_lines[2]
    for name, data in kit_files().items():
        if name.endswith(".md"):
            assert "草案" not in data.decode("utf-8"), name


def test_no_placeholder_is_left_in_the_spec() -> None:
    assert not re.search(r"\{\{[A-Z_]*\}\}", render_spec()) and "@@" not in render_spec()


def test_rule_tables_in_the_spec_are_exactly_the_registry() -> None:
    rows = re.findall(
        r"^\| (P[0-9]{3}) \| (.+?) \| (.+?) \| (.+?) \|$", render_spec(), re.MULTILINE
    )
    assert [row[0] for row in rows] == list(RULES)  # none missing, none extra, in order
    for rule_id, level, statement, reason in rows:
        rule = RULES[rule_id]
        assert level == zh.LEVEL_NAMES[rule.level]
        assert statement == rule.statement and reason == rule.reason


def test_the_spec_names_the_three_phases_in_order() -> None:
    spec = render_spec()
    positions = [spec.index(f"### {zh.PHASE_NAMES[phase]}") for phase in zh.PHASE_NAMES]
    assert positions == sorted(positions)


def test_every_field_is_in_the_spec_with_its_limits() -> None:
    spec = render_spec()
    for cls in CLASSES:
        heading = f"### {zh.CLASS_NAMES[cls.__name__]}"
        assert heading in spec
        section = spec[spec.index(heading) :].split("\n### ")[0]
        rows = dict(re.findall(r"^\| `(\w+)` \| (.+) \|$", section, re.MULTILINE))
        assert list(rows) == list(cls.model_fields)
        for name, info in cls.model_fields.items():
            key = f"{cls.__name__}.{name}"
            row = rows[name]
            assert zh.FIELD_DOCS[key] in row
            assert ("| 是 |" in f"| {row} |") == info.is_required(), key
            if key in limits.TEXTS:
                assert f"{limits.TEXTS[key].max_len} 个字符" in row, key
                assert ("多行" in row) == limits.TEXTS[key].multiline, key
            if key in limits.COUNTS:
                assert str(limits.COUNTS[key][1]) in row, key


def test_the_spec_states_the_global_limits() -> None:
    spec = render_spec()
    for text in (
        f"{limits.MAX_BYTES:,} 字节",
        f"{limits.MAX_DEPTH} 层",
        f"{limits.MAX_NUMBER_CHARS} 个字符",
        f"Unicode {chars.UNICODE_VERSION}",
    ):
        assert text in spec
    for word in zh.RANKING_WORDS:
        assert word in spec


def test_the_example_in_the_spec_is_the_one_of_the_design(problem_dict: dict[str, Any]) -> None:
    block = re.search(r"```json\n(.*?)\n```", render_spec(), re.DOTALL)
    assert block is not None
    assert json.loads(block.group(1)) == problem_dict
    assert check_bytes(block.group(1).encode("utf-8")).findings == []


def test_the_spec_says_what_the_design_requires() -> None:
    spec = render_spec()
    assert "符合 `schema.json` 不等于合规" in spec
    assert "确认后才能计算" in spec  # 每样内容的去向
    assert "校验只管形式" in spec
    assert "quanheng problem check" in spec


def test_the_finding_shown_in_the_spec_is_real(problem_dict: dict[str, Any]) -> None:
    # 规范里示范的那条发现，就是校验器对那份文件的原话。
    problem_dict["criteria"][0]["input"]["bad"]["basis"]["quotes"][0]["source"] = "s9"
    (found,) = check_bytes(json.dumps(problem_dict).encode()).findings
    shown = f"{found.rule} 错误 {found.loc}\n  {found.message}\n  改法：{found.fix}"
    assert shown in render_spec()


@pytest.mark.parametrize("name", ["README.md", "README.zh-CN.md"])
def test_the_output_shown_in_the_readme_is_real(name: str, problem_dict: dict[str, Any]) -> None:
    problem_dict["criteria"][0]["input"]["bad"]["basis"]["quotes"][0]["source"] = "s9"
    output = render_text(check_bytes(json.dumps(problem_dict).encode()))
    assert output in (ROOT / name).read_text(encoding="utf-8")


# ---- 编写指南 ----


def test_the_authoring_guide_covers_what_the_design_asks() -> None:
    guide = (PACKAGED / "AUTHORING.md").read_text(encoding="utf-8")
    assert "符合 `schema.json` 不等于合规，只有校验命令说了算" in guide
    assert "quanheng problem check" in guide
    assert "校验器不检查" in guide
    # 作者必须自己把关的清单。
    for item in ("重复计算", "定义清楚", "从差到好", "排序和推荐", "如实"):
        assert item in guide, item
    # 角色：不给权重，不给档位的分数，不排序，不推荐。
    for item in ("权重", "档位的分数", "推荐", "排序", "假设", "不要编造"):
        assert item in guide, item
    assert "{{" not in guide


def test_numbers_in_the_authoring_guide_match_the_limits() -> None:
    guide = (PACKAGED / "AUTHORING.md").read_text(encoding="utf-8")
    low, high = limits.COUNTS["LevelsInput.levels"]
    assert f"{low} 到 {high} 档" in guide
    assert f"不超过 {limits.WARN_CRITERIA_ABOVE} 条" in guide
    assert f"最多 {limits.COUNTS['ProblemFile.criteria'][1]} 条" in guide
    assert f"名称不超过 {limits.TEXTS['Criterion.name'].max_len} 个字符" in guide
    assert limits.TEXTS["Criterion.name"].max_len == limits.TEXTS["Level.label"].max_len
    mentioned = set(re.findall(r"P[0-9]{3}", guide))
    assert mentioned and mentioned <= set(RULES)


# ---- 模式 ----

KNOWN_KEYWORDS = {
    "$schema",
    "$defs",
    "$ref",
    "title",
    "description",
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "const",
    "enum",
    "oneOf",
    "default",
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "pattern",
    "minimum",
    "maximum",
}
TYPES: dict[str, Callable[[Any], bool]] = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
}


def violations(
    node: dict[str, Any], value: Any, root: dict[str, Any], where: str = ""
) -> list[str]:
    """A small JSON Schema validator for exactly the keywords the generated schema uses."""
    assert set(node) <= KNOWN_KEYWORDS, set(node) - KNOWN_KEYWORDS
    found: list[str] = []
    if "$ref" in node:
        assert node["$ref"].startswith("#/$defs/")
        found += violations(
            root["$defs"][node["$ref"].removeprefix("#/$defs/")], value, root, where
        )
    if "oneOf" in node:
        matching = [
            option for option in node["oneOf"] if not violations(option, value, root, where)
        ]
        if len(matching) != 1:
            found.append(f"{where}: matches {len(matching)} of oneOf")
    if "const" in node and value != node["const"]:
        found.append(f"{where}: not {node['const']!r}")
    if "enum" in node and value not in node["enum"]:
        found.append(f"{where}: not one of {node['enum']!r}")
    if "type" in node and not TYPES[node["type"]](value):
        return [*found, f"{where}: not {node['type']}"]
    if isinstance(value, dict) and "properties" in node:
        assert node["additionalProperties"] is False
        found += [f"{where}.{key}: missing" for key in node.get("required", []) if key not in value]
        for key, item in value.items():
            if key not in node["properties"]:
                found.append(f"{where}.{key}: not allowed")
            else:
                found += violations(node["properties"][key], item, root, f"{where}.{key}")
    if isinstance(value, list):
        if len(value) < node.get("minItems", 0) or len(value) > node.get("maxItems", len(value)):
            found.append(f"{where}: wrong number of items")
        for i, item in enumerate(value):
            found += violations(node.get("items", {}), item, root, f"{where}.{i}")
    if isinstance(value, str):
        if len(value) < node.get("minLength", 0) or len(value) > node.get("maxLength", len(value)):
            found.append(f"{where}: wrong length")
        if "pattern" in node and not re.search(node["pattern"], value):
            found.append(f"{where}: does not match {node['pattern']}")
    if TYPES["number"](value) and not node.get("minimum", value) <= value <= node.get(
        "maximum", value
    ):
        found.append(f"{where}: out of range")
    return found


def conforms(value: Any) -> list[str]:
    return violations(schema(), value, schema())


def walk(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, dict):
        return [node, *[found for value in node.values() for found in walk(value)]]
    if isinstance(node, list):
        return [found for value in node for found in walk(value)]
    return []


def test_the_schema_is_a_json_schema_of_the_2020_dialect() -> None:
    generated = schema()
    assert generated["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert generated["type"] == "object" and limits.SPEC_VERSION in generated["title"]
    assert "不等于合规" in generated["description"]
    assert json.loads(kit_files()["schema.json"]) == generated
    assert set(generated["$defs"]) == {cls.__name__ for cls in CLASSES} - {"ProblemFile"}
    for node in walk(generated):
        if "properties" in node:  # every object is closed and its fields are described
            assert node["additionalProperties"] is False and node["description"]
            assert all(prop.get("description") for prop in node["properties"].values())
    assert '"null"' not in json.dumps(generated)  # optional fields are left out, never null


def test_every_valid_example_conforms_to_the_schema() -> None:
    for path in sorted((PACKAGED / "examples" / "valid").glob("*.json")):
        assert conforms(json.loads(path.read_bytes())) == [], path.name


def test_the_example_of_the_design_conforms_to_the_schema(problem_dict: dict[str, Any]) -> None:
    assert conforms(problem_dict) == []


@pytest.mark.parametrize("kind", ["number", "levels"])
def test_the_schema_is_no_stricter_than_the_rules(kind: str, at_the_limits: Limits) -> None:
    # 各项上限同时取到的合规文件也符合模式：模式里的限制没有比规则更严的。
    assert conforms(at_the_limits(kind)) == []


def test_warning_examples_conform_to_the_schema() -> None:
    for path in sorted((PACKAGED / "examples" / "warnings").glob("P*.json")):
        assert conforms(json.loads(path.read_bytes())) == [], path.name


def test_structural_errors_do_not_conform_to_the_schema() -> None:
    for path in sorted((PACKAGED / "examples" / "invalid").glob("P10[1-7]-*.json")):
        assert conforms(json.loads(path.read_bytes())) != [], path.name


def test_conforming_to_the_schema_is_not_compliance() -> None:
    # 模式表达不了跨字段的规则：这些文件符合模式，但不合规。
    examples = PACKAGED / "examples" / "invalid"
    cross_field = ["P204", "P205", "P502", "P503", "P601", "P604", "P701", "P702", "P703"]
    cross_field += ["P704", "P705", "P706", "P707"]
    for rule in cross_field:
        (path,) = examples.glob(f"{rule}-*.json")
        data = path.read_bytes()
        assert conforms(json.loads(data)) == [], path.name
        assert not check_bytes(data).ok


def test_the_schema_carries_the_limits_of_the_rules() -> None:
    generated = schema()
    top = generated["properties"]
    defs = generated["$defs"]
    assert top["title"]["maxLength"] == limits.TEXTS["ProblemFile.title"].max_len
    assert top["title"]["minLength"] == 1
    assert top["id"]["pattern"] == f"^{limits.PROBLEM_ID_PATTERN}$"
    assert top["version"]["minimum"] == limits.MIN_VERSION
    assert top["criteria"]["minItems"] == 1 and top["criteria"]["maxItems"] == 10
    assert "minItems" not in top["sources"] and top["sources"]["maxItems"] == 50
    assert defs["Scope"]["properties"]["applies_to"]["items"]["maxLength"] == 120
    assert defs["Criterion"]["properties"]["id"]["pattern"] == f"^{limits.IDENTIFIER_PATTERN}$"
    assert defs["NumberInput"]["properties"]["unit"]["maxLength"] == 20
    assert "minLength" not in defs["NumberInput"]["properties"]["unit"]  # optional text
    assert defs["Anchor"]["properties"]["value"]["maximum"] == limits.MAX_ABS_NUMBER
    assert defs["Dependency"]["properties"]["criteria"]["minItems"] == 2
    assert defs["Authoring"]["properties"]["created"]["pattern"].startswith("^[0-9]{4}-")
    assert defs["Source"]["properties"]["url"]["pattern"] == "^https?://"
    lengths = {
        f"{name}.{field}": prop.get("maxLength", prop.get("items", {}).get("maxLength"))
        for name, node in [("ProblemFile", generated), *defs.items()]
        for field, prop in node["properties"].items()
    }
    assert {key: value for key, value in lengths.items() if value is not None} == {
        key: text.max_len for key, text in limits.TEXTS.items()
    }


# ---- 命令 ----


def test_schema_command_prints_the_schema() -> None:
    p = run("problem", "schema")
    assert p.returncode == 0 and p.stderr == ""
    assert json.loads(p.stdout) == schema()
    assert p.stdout.encode("utf-8") == kit_files()["schema.json"]


def test_kit_command_writes_the_kit(tmp_path: Path) -> None:
    target = tmp_path / "kit"
    p = run("problem", "kit", str(target))
    assert p.returncode == 0 and p.stderr == ""
    assert "AUTHORING.md" in p.stdout  # says where to start reading
    assert tree(target) == kit_files()


def test_kit_command_refuses_a_directory_that_is_not_empty(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("mine", encoding="utf-8")
    p = run("problem", "kit", str(tmp_path))
    assert p.returncode == 2 and p.stdout == ""
    assert "--force" in p.stderr and "Traceback" not in p.stderr
    assert sorted(path.name for path in tmp_path.iterdir()) == ["notes.txt"]

    p = run("problem", "kit", str(tmp_path), "--force")
    assert p.returncode == 0 and (tmp_path / "SPEC.md").is_file()
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"


def test_kit_command_with_a_file_in_the_way(tmp_path: Path) -> None:
    target = tmp_path / "kit"
    target.write_text("x", encoding="utf-8")
    p = run("problem", "kit", str(target), "--force")
    assert p.returncode == 2 and "Traceback" not in p.stderr and p.stderr.strip()


def test_the_examples_of_a_written_kit_check_as_expected(tmp_path: Path) -> None:
    # 从写出的套件出发走一遍：这就是作者手里的东西。
    target = tmp_path / "kit"
    assert run("problem", "kit", str(target)).returncode == 0
    valid = sorted((target / "examples" / "valid").glob("*.problem.json"))
    assert len(valid) == 3
    for path in valid:
        p = run("problem", "check", str(path))
        assert p.returncode == 0 and "没有错误，也没有提醒" in p.stdout, path.name
    p = run("problem", "check", str(target / "examples" / "invalid" / "P105-weights.problem.json"))
    assert p.returncode == 2 and p.stdout.startswith("P105 错误 weights\n")
