"""The checker never raises, whatever it is given.

Two kinds of material, as the design asks: thousands of random changes to compliant files,
drawn from a fixed seed, and hostile files written by hand. Hypothesis is not used, for the
reason given in the plan of milestone 1a (its licence).
"""

import copy
import json
import random
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem import chars, limits
from quanheng.problem.check import check_bytes, load_bytes, render_text
from quanheng.problem.identity import canonical_bytes, content_hash
from quanheng.problem.rules import RULES, Report

VALID = sorted(
    (
        Path(__file__).parent.parent / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
    ).glob("*.problem.json")
)
SEED = 20261130
ROUNDS = 2000
SECONDS = 20.0  # far above what any input needs; a quadratic slip would take minutes
BOM = b"\xef\xbb\xbf"
LONE = chr(0xD800)

REPLACEMENTS: list[Any] = [
    None,
    True,
    False,
    0,
    -1,
    1.5,
    1e308,
    10**30,
    "",
    " ",
    "x",
    "字" * 600,
    "\x00",
    "a\nb",
    LONE,
    chr(0x202E),
    [],
    {},
    [1],
    ["a", None],
    {"a": 1},
    {"type": "number"},
    {"type": "levels", "levels": []},
    {"value": "1", "basis": None},
]


def judge(data: bytes) -> Report:
    """Check the bytes and assert everything that must hold for any input at all."""
    problem, report = load_bytes(data)
    for found in report.findings:
        rule = RULES[found.rule]  # only registered rules
        assert found.level == rule.level
        assert found.rule != "P000", found  # the last line of defence was not needed
        assert found.message and found.fix
        # 发现里的文字可以放心打印：没有文件带进来的看不见的字符，也不会无限长。
        assert chars.first_disallowed(found.loc + found.message + found.fix) == [], found
        assert len(found.message) + len(found.fix) < 1500, found
    phases = {RULES[found.rule].phase for found in report.findings}
    assert len(phases) <= 1  # an earlier phase with errors stops the later ones
    if phases - {"content"}:
        assert not report.ok and not report.warnings
    assert (problem is not None) == report.ok
    render_text(report).encode("utf-8")
    assert Report.model_validate_json(report.model_dump_json()) == report
    if problem is not None:
        # 通过校验的文件一定有身份，它的规范化形式仍然是同一份合规的文件。
        canonical = canonical_bytes(problem)
        again, second = load_bytes(canonical)
        assert again == problem and second == report
        assert content_hash(again) == content_hash(problem)
    return report


# ---- 随机改动 ----


def places(node: Any) -> list[tuple[Any, Any]]:
    """Every (container, key or index) in the data."""
    found: list[tuple[Any, Any]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            found.append((node, key))
            found += places(value)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found.append((node, i))
            found += places(value)
    return found


def encode(rng: random.Random, data: Any) -> bytes:
    ascii_only = rng.random() < 0.5
    text = json.dumps(data, ensure_ascii=ascii_only, indent=rng.choice([None, 2]))
    return text.encode("utf-8", "surrogatepass")


def delete_a_key(rng: random.Random, data: Any, raw: bytes) -> bytes:
    container, key = rng.choice(places(data))
    del container[key]
    return encode(rng, data)


def change_a_type(rng: random.Random, data: Any, raw: bytes) -> bytes:
    container, key = rng.choice(places(data))
    container[key] = copy.deepcopy(rng.choice(REPLACEMENTS))
    return encode(rng, data)


def truncate(rng: random.Random, data: Any, raw: bytes) -> bytes:
    return raw[: rng.randrange(len(raw))]


def insert_a_code_point(rng: random.Random, data: Any, raw: bytes) -> bytes:
    text = raw.decode("utf-8")
    at = rng.randrange(len(text) + 1)
    char = chr(rng.randrange(0x110000))
    return (text[:at] + char + text[at:]).encode("utf-8", "surrogatepass")


def duplicate_a_key(rng: random.Random, data: Any, raw: bytes) -> bytes:
    target, key = rng.choice([place for place in places(data) if isinstance(place[0], dict)])

    def emit(node: Any) -> str:
        if isinstance(node, dict):
            parts = []
            for name, value in node.items():
                parts.append(f"{json.dumps(name)}: {emit(value)}")
                if node is target and name == key:
                    parts.append(parts[-1])
            return "{" + ", ".join(parts) + "}"
        if isinstance(node, list):
            return "[" + ", ".join(emit(item) for item in node) + "]"
        return json.dumps(node)

    return emit(data).encode("utf-8")


def change_a_byte(rng: random.Random, data: Any, raw: bytes) -> bytes:
    at = rng.randrange(len(raw))
    return raw[:at] + bytes([rng.randrange(256)]) + raw[at + 1 :]


Mutation = Callable[[random.Random, Any, bytes], bytes]
MUTATIONS: list[Mutation] = [
    delete_a_key,
    change_a_type,
    truncate,
    insert_a_code_point,
    duplicate_a_key,
    change_a_byte,
]


def test_the_starting_points_are_the_three_valid_examples() -> None:
    assert len(VALID) == 3
    for path in VALID:
        assert judge(path.read_bytes()).findings == []


@pytest.mark.parametrize("path", VALID, ids=[path.name for path in VALID])
def test_random_changes_never_break_the_checker(path: Path) -> None:
    raw = path.read_bytes()
    rng = random.Random(f"{SEED}:{path.name}")
    seen: Counter[str] = Counter()
    passed = 0
    for round_number in range(ROUNDS):
        mutate = rng.choice(MUTATIONS)
        data = mutate(rng, json.loads(raw), raw)
        try:
            report = judge(data)
        except Exception as exc:  # name the input, so a failure can be reproduced
            pytest.fail(f"round {round_number} ({mutate.__name__}): {exc!r}\n{data[:300]!r}")
        seen.update(found.rule for found in report.findings)
        passed += report.ok
    # 这些改动不是摆设：三个阶段都撞上过，也有改完仍然合规的。
    assert {RULES[rule].phase for rule in seen} == {"reading", "structure", "content"}
    assert len(seen) >= 20, sorted(seen)
    assert 0 < passed < ROUNDS


def test_the_changes_are_the_same_on_every_run() -> None:
    raw = VALID[0].read_bytes()
    runs = []
    for _ in range(2):
        rng = random.Random(SEED)
        runs.append([rng.choice(MUTATIONS)(rng, json.loads(raw), raw) for _ in range(50)])
    assert runs[0] == runs[1] and len(set(runs[0])) > 40


# ---- 手写的刁钻文件：读不进来的 ----

HOSTILE_BYTES: dict[str, tuple[bytes, str]] = {
    "empty": (b"", "P009"),
    "only whitespace": (b" \n\t\r" * 5000, "P009"),
    "only a BOM": (BOM, "P009"),
    "two BOMs": (BOM + BOM, "P003"),
    "200,000 open brackets": (b"[" * 200_000, "P006"),
    "100,000 brackets, closed": (b"[" * 100_000 + b"]" * 100_000, "P006"),
    "50,000 nested objects": (b'{"a":' * 50_000, "P006"),
    "one level too deep": (b'{"a":' + b"[" * 32 + b"]" * 32 + b"}", "P006"),
    "a number of 5,000 digits": (b'{"a": ' + b"9" * 5000 + b"}", "P007"),
    "a number of 250,000 digits": (b'{"a": ' + b"9" * 250_000 + b"}", "P007"),
    "a fraction of 250,000 digits": (b'{"a": 0.' + b"3" * 250_000 + b"}", "P007"),
    "an exponent of 40 digits": (b'{"a": 1e' + b"9" * 40 + b"}", "P007"),
    "a lone surrogate": (b'{"a": "\\ud800"}', "P008"),
    "a lone surrogate in a key": (b'{"\\udfff": 1}', "P008"),
    "surrogates the wrong way round": (b'{"a": "\\ude00\\ud83d"}', "P008"),
    "30,000 times the same key": (b'{"kind":"problem"' + b',"a":1' * 30_000 + b"}", "P005"),
    "a list at the top": (b'[{"kind": "problem"}]', "P004"),
    "a string at the top": (b'"problem"', "P004"),
    "a number at the top": (b"1.0", "P004"),
    "true at the top": (b"true", "P004"),
    "null at the top": (b"null", "P004"),
    "one byte over the limit": (b"{" + b" " * (limits.MAX_BYTES - 1) + b"}", "P002"),
    "ten megabytes": (b"[" * 10_000_000, "P002"),
    "utf-16 with a BOM": ('{"kind": "problem"}'.encode("utf-16"), "P001"),
    "utf-32": ('{"名称": "房租"}'.encode("utf-32"), "P001"),
    # 没有 BOM、内容全是 ASCII 的 UTF-16：每个字节都是合法的 UTF-8，只是夹着空字符。
    "utf-16 that is also utf-8": ('{"kind": "problem"}'.encode("utf-16-le"), "P003"),
    "gbk": ('{"名称": "房租"}'.encode("gbk"), "P001"),
    "a character cut in half": ('{"名称": "房'.encode()[:-1], "P001"),
    "every byte value": (bytes(range(256)), "P001"),
    "a PNG header": (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "P001"),
    "NUL bytes": (b"\x00" * 4096, "P003"),
    "a ZIP header": (b"PK\x03\x04" + b"\x00" * 64, "P003"),
    "a string that never ends": (b'{"a": "' + b"x" * 200_000, "P003"),
    "200,001 backslashes": (b'"' + b"\\" * 200_001, "P003"),
    "nothing but quotes": (b'"' * limits.MAX_BYTES, "P003"),
    "200,000 commas": (b"{" + b"," * 200_000 + b"}", "P003"),
    "200,000 colons": (b'{"a"' + b":" * 200_000 + b"1}", "P003"),
    "a control character in a string": (b'{"a": "x\x01y"}', "P003"),
    "YAML": (b"kind: problem\nspec_version: '1.0'\nmodel: choice\n", "P003"),
    "HTML": (b"<!doctype html><html><body>{}</body></html>", "P003"),
    "a Python dict": (b"{'kind': 'problem', 'ok': True, 'x': None}", "P003"),
    "JSON Lines": (b'{"kind": "problem"}\n{"kind": "problem"}\n', "P003"),
    "NaN": (b'{"a": NaN}', "P003"),
    "minus Infinity": (b'{"a": -Infinity}', "P003"),
}


@pytest.mark.parametrize("name", sorted(HOSTILE_BYTES))
def test_hostile_bytes(name: str) -> None:
    data, rule = HOSTILE_BYTES[name]
    started = time.perf_counter()
    check_bytes(data)
    assert time.perf_counter() - started < SECONDS
    report = judge(data)
    assert [found.rule for found in report.findings] == [rule]
    assert not report.ok


def test_a_file_with_a_bom_is_like_one_without() -> None:
    raw = VALID[0].read_bytes()
    assert judge(BOM + raw) == judge(raw)


def test_a_number_too_large_for_a_float_is_a_content_error(problem_dict: dict[str, Any]) -> None:
    text = json.dumps(problem_dict).replace('"value": 110000', '"value": 1e999')
    assert [(f.rule, f.loc) for f in judge(text.encode()).findings] == [
        ("P501", "criteria.0.input.bad.value")
    ]


# ---- 手写的刁钻文件：读得进来，但内容极端的 ----

CRITERION: dict[str, Any] = {
    "id": "c",
    "name": "n",
    "definition": "d",
    "why": "w",
    "how_to_get": "h",
    "input": {"type": "levels", "levels": []},
}


def many_unknown_keys(d: dict[str, Any]) -> Any:
    d.update({f"k{i:05d}": 0 for i in range(18_000)})


def many_null_unknown_keys(d: dict[str, Any]) -> Any:
    d.update({f"k{i:05d}": None for i in range(15_000)})


def many_sources_and_stray_quotes(d: dict[str, Any]) -> Any:
    d["sources"] = [{"id": f"s{i}", "title": "t", "accessed": "2026-01-01"} for i in range(2000)]
    quotes = [{"source": f"q{i}", "text": "x"} for i in range(3000)]
    d["criteria"][0]["input"]["bad"]["basis"]["quotes"] = quotes


def many_criteria_and_stray_references(d: dict[str, Any]) -> Any:
    d["criteria"] = [dict(CRITERION, id=f"c{i}", name=f"n{i}") for i in range(900)]
    d["constraints"] = [
        {"criterion": f"x{i}", "op": "<=", "prompt": "p", "reason": "r"} for i in range(1500)
    ]
    d["dependencies"] = [{"criteria": [f"y{i}", f"z{i}"], "note": "n"} for i in range(900)]


def identical_criteria(d: dict[str, Any]) -> Any:
    d.update(criteria=[dict(CRITERION) for _ in range(1700)], constraints=[], dependencies=[])


HOSTILE_CONTENT: dict[str, tuple[Callable[[dict[str, Any]], Any], str]] = {
    "18,000 unknown fields": (many_unknown_keys, "P105"),
    "15,000 unknown fields set to null": (many_null_unknown_keys, "P105"),
    "an unknown field holding 15,000 nulls": (
        lambda d: d.update(notes={f"k{i}": None for i in range(15_000)}),
        "P105",
    ),
    "40,000 nulls in a list": (lambda d: d["scope"].update(applies_to=[None] * 40_000), "P106"),
    "40,000 numbers in a list of texts": (
        lambda d: d["scope"].update(applies_to=[1] * 40_000),
        "P106",
    ),
    "40,000 blank items": (lambda d: d["scope"].update(applies_to=[""] * 40_000), "P301"),
    "2,000 sources and 3,000 stray quotes": (many_sources_and_stray_quotes, "P601"),
    "900 criteria, 2,400 stray references": (many_criteria_and_stray_references, "P701"),
    "1,700 identical criteria": (identical_criteria, "P204"),
    "5,000 times the same dependency": (
        lambda d: d.update(dependencies=[{"criteria": ["rent", "light"], "note": "n"}] * 5000),
        "P707",
    ),
    "1,500 times the same constraint": (
        lambda d: d.update(constraints=[d["constraints"][0]] * 1500),
        "P704",
    ),
    "a field name of 200,000 characters": (lambda d: d.update({"k" * 200_000: 1}), "P105"),
    "a title of 80,000 characters, half invisible": (
        lambda d: d.update(title=(chr(0x200B) + "字") * 40_000),
        "P303",
    ),
    "an id of 80,000 characters": (lambda d: d.update(id="é" * 80_000), "P201"),
    "a source id of 200,000 characters": (
        lambda d: d["sources"][0].update(id="s" * 200_000),
        "P203",
    ),
    "a date of 200,000 characters": (
        lambda d: d["authoring"].update(created="2" * 200_000),
        "P603",
    ),
    "a url of 200,000 characters": (
        lambda d: d["sources"][0].update(url="javascript:" + "a" * 200_000),
        "P602",
    ),
    "5,000 levels": (
        lambda d: d["criteria"][1]["input"].update(
            levels=[{"id": "x", "label": "x"} for _ in range(5000)]
        ),
        "P402",
    ),
}


@pytest.mark.parametrize("name", sorted(HOSTILE_CONTENT))
def test_hostile_content(name: str, problem_dict: dict[str, Any]) -> None:
    mutate, rule = HOSTILE_CONTENT[name]
    mutate(problem_dict)
    data = json.dumps(problem_dict, ensure_ascii=False).encode("utf-8")
    assert len(data) <= limits.MAX_BYTES  # it gets past the size limit
    started = time.perf_counter()
    text = render_text(check_bytes(data))
    assert time.perf_counter() - started < SECONDS
    report = judge(data)
    assert rule in {found.rule for found in report.findings}
    assert not report.ok
    # 输出的大小和文件成正比：每条发现只有几行。
    assert text == render_text(report) and len(text) < 200 * len(data)
