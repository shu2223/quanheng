import copy
import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quanheng.problem.check import load_bytes
from quanheng.problem.identity import canonical_bytes, content_hash
from quanheng.problem.model import ProblemFile

VALID = Path(__file__).parent.parent / "src" / "quanheng" / "problem" / "kit" / "examples" / "valid"
BOM = b"\xef\xbb\xbf"
Mutation = Callable[[dict[str, Any]], Any]

# The hash of the example of the design document. It may change only together with the
# specification: the same bytes must get the same identity on every platform and Python.
EXAMPLE_HASH = "f7bc7cdddd30b0848bb7060c8ddff7ef26c389f05e957ceb2ab55d04d4cc665a"


def load(data: bytes) -> ProblemFile:
    problem, report = load_bytes(data)
    assert problem is not None, report.findings
    return problem


def hash_of(data: dict[str, Any]) -> str:
    return content_hash(load(json.dumps(data, ensure_ascii=False).encode("utf-8")))


def rent(d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = d["criteria"][0]["input"]
    return result


def light(d: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = d["criteria"][1]["input"]
    return result


def reversed_keys(node: Any) -> Any:
    if isinstance(node, dict):
        return {key: reversed_keys(value) for key, value in reversed(list(node.items()))}
    if isinstance(node, list):
        return [reversed_keys(item) for item in node]
    return node


# ---- 形式 ----


def test_hash_is_sha256_of_the_canonical_bytes(problem_dict: dict[str, Any]) -> None:
    problem = load(json.dumps(problem_dict).encode())
    digest = content_hash(problem)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == hashlib.sha256(canonical_bytes(problem)).hexdigest()


def test_the_hash_of_the_design_example_is_pinned(problem_dict: dict[str, Any]) -> None:
    assert hash_of(problem_dict) == EXAMPLE_HASH


def test_canonical_form_is_compact_sorted_utf8(problem_dict: dict[str, Any]) -> None:
    text = canonical_bytes(load(json.dumps(problem_dict).encode())).decode("utf-8")
    assert "\n" not in text and '": ' not in text and '", ' not in text
    assert "在东京租一居室" in text  # written as UTF-8, not as escapes
    data = json.loads(text)

    def sorted_everywhere(node: Any) -> bool:
        if isinstance(node, dict):
            return list(node) == sorted(node) and all(sorted_everywhere(v) for v in node.values())
        if isinstance(node, list):
            return all(sorted_everywhere(item) for item in node)
        return True

    assert sorted_everywhere(data)
    # 默认值都填上，数字都是浮点。
    assert data["sources"][0]["publisher"] == ""
    assert data["criteria"][0]["input"]["usually_uncertain"] is False
    assert data["criteria"][0]["input"]["good"]["basis"]["quotes"] == []
    assert '"value":110000.0' in text and text.endswith('"version":1}')


def test_canonical_form_is_itself_a_compliant_file_with_the_same_hash(
    problem_dict: dict[str, Any],
) -> None:
    del rent(problem_dict)["typical"], problem_dict["sources"][0]["url"]
    problem = load(json.dumps(problem_dict).encode())
    again = load(canonical_bytes(problem))
    assert again == problem
    assert canonical_bytes(again) == canonical_bytes(problem)


@pytest.mark.parametrize("path", sorted(VALID.glob("*.problem.json")), ids=lambda p: p.name)
def test_examples_round_trip_through_the_canonical_form(path: Path) -> None:
    problem = load(path.read_bytes())
    assert content_hash(load(canonical_bytes(problem))) == content_hash(problem)


def test_different_examples_have_different_hashes() -> None:
    hashes = {content_hash(load(p.read_bytes())) for p in VALID.glob("*.problem.json")}
    assert len(hashes) == 3


# ---- 不改变身份的写法 ----


def text_variants(d: dict[str, Any]) -> dict[str, bytes]:
    plain = json.dumps(d, ensure_ascii=False)
    return {
        "indented": json.dumps(d, ensure_ascii=False, indent=4).encode(),
        "compact": json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode(),
        "tabs": json.dumps(d, ensure_ascii=False, indent="\t").encode(),
        "escaped": json.dumps(d, ensure_ascii=True).encode(),
        "keys reversed": json.dumps(reversed_keys(d), ensure_ascii=False).encode(),
        "keys sorted": json.dumps(d, ensure_ascii=False, sort_keys=True).encode(),
        "bom": BOM + plain.encode(),
        "blank lines around": ("\n\n  " + plain + "\n\n\n").encode(),
        "crlf": json.dumps(d, ensure_ascii=False, indent=2).replace("\n", "\r\n").encode(),
        "integer as float": plain.replace('"value": 70000', '"value": 70000.0').encode(),
        "exponent": plain.replace('"value": 70000', '"value": 7e4').encode(),
        "more zeros": plain.replace('"value": 110000', '"value": 110000.000').encode(),
    }


def test_the_variants_really_differ(problem_dict: dict[str, Any]) -> None:
    variants = text_variants(problem_dict)
    assert len(set(variants.values())) == len(variants)


@pytest.mark.parametrize("name", sorted(text_variants({"value": 1})))
def test_rewriting_the_text_keeps_the_hash(problem_dict: dict[str, Any], name: str) -> None:
    assert content_hash(load(text_variants(problem_dict)[name])) == EXAMPLE_HASH


SAME: dict[str, Mutation] = {
    "explicit empty list": lambda d: rent(d)["good"]["basis"].update(quotes=[]),
    "explicit default flag": lambda d: rent(d).update(usually_uncertain=False),
    "explicit empty text": lambda d: d["sources"][0].update(publisher=""),
    "explicit empty description": lambda d: light(d)["levels"][0].update(description=""),
}


@pytest.mark.parametrize("name", sorted(SAME))
def test_writing_out_a_default_keeps_the_hash(problem_dict: dict[str, Any], name: str) -> None:
    SAME[name](problem_dict)
    assert hash_of(problem_dict) == EXAMPLE_HASH


def test_leaving_out_an_empty_list_keeps_the_hash(problem_dict: dict[str, Any]) -> None:
    problem_dict["constraints"] = []
    problem_dict["scope"]["not_for"] = []
    with_lists = hash_of(problem_dict)
    del problem_dict["constraints"], problem_dict["scope"]["not_for"]
    assert hash_of(problem_dict) == with_lists != EXAMPLE_HASH


def test_negative_zero_is_zero(problem_dict: dict[str, Any]) -> None:
    del problem_dict["constraints"], rent(problem_dict)["typical"]
    rent(problem_dict)["good"]["value"] = 0
    zero = hash_of(problem_dict)
    rent(problem_dict)["good"]["value"] = -0.0
    assert hash_of(problem_dict) == zero


# ---- 改变身份的改动 ----

DIFFERENT: dict[str, Mutation] = {
    "one character": lambda d: d.update(summary=d["summary"].replace("几套", "几间")),
    "one trailing space": lambda d: d.update(title=d["title"] + " "),
    "version": lambda d: d.update(version=2),
    "id": lambda d: d.update(id="rent-one-room-osaka"),
    "a number": lambda d: rent(d)["good"].update(value=70001),
    "a number by a hair": lambda d: rent(d)["good"].update(value=70000.00000000001),
    "two levels swapped": lambda d: light(d)["levels"].reverse(),
    "two criteria swapped": lambda d: d["criteria"].reverse(),
    "the pair of a dependency swapped": lambda d: d["dependencies"][0]["criteria"].reverse(),
    "two list items swapped": lambda d: d["scope"]["applies_to"].reverse(),
    "a flag": lambda d: rent(d).update(usually_uncertain=True),
    "a unit": lambda d: rent(d).update(unit="日元"),
    "a quote dropped": lambda d: rent(d)["bad"]["basis"].update(quotes=[]),
    "a url dropped": lambda d: d["sources"][0].pop("url"),
    "the typical range dropped": lambda d: rent(d).pop("typical"),
    "a date": lambda d: d["authoring"].update(created="2026-12-01"),
    "letter case": lambda d: d["sources"][0].update(url="https://example.org/Rent-2026"),
}


@pytest.mark.parametrize("name", sorted(DIFFERENT))
def test_changing_the_content_changes_the_hash(problem_dict: dict[str, Any], name: str) -> None:
    DIFFERENT[name](problem_dict)
    assert hash_of(problem_dict) != EXAMPLE_HASH


def test_all_the_changes_give_distinct_hashes(problem_dict: dict[str, Any]) -> None:
    hashes = set()
    for mutate in DIFFERENT.values():
        data = copy.deepcopy(problem_dict)
        mutate(data)
        hashes.add(hash_of(data))
    assert len(hashes) == len(DIFFERENT)


# ---- 只给通过校验的文件算身份 ----


def test_a_number_that_is_not_finite_has_no_identity(problem_dict: dict[str, Any]) -> None:
    # 没通过校验的文件没有身份；万一有人绕过校验，这里宁可报错也不给出一个哈希。
    problem = load(json.dumps(problem_dict).encode())
    number = problem.criteria[0].input
    assert number.type == "number"
    number.bad.value = float("inf")
    with pytest.raises(ValueError):
        canonical_bytes(problem)
