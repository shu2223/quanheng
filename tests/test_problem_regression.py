"""Files that complied when specification 1.0 was finalised comply for as long as there is a 1.x.

`tests/data/compliant-1.0/` holds them as they were. Within a major version no change to the
checker may turn one of them into a file with errors (design, section 7.5), and none may
change the hash a file is known by: problem libraries and decision files refer to it.
"""

import json
from pathlib import Path

import pytest

from quanheng.problem import limits
from quanheng.problem.check import load_bytes
from quanheng.problem.identity import content_hash
from quanheng.problem.instantiate import instantiate

CORPUS = Path(__file__).parent / "data" / "compliant-1.0"
HASHES = CORPUS / "hashes.json"
FILES = sorted(CORPUS.glob("*.problem.json"))


def test_the_corpus_is_there() -> None:
    assert len(FILES) >= 10
    assert limits.SPEC_MAJOR == 1  # a new major version starts a corpus of its own


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_a_file_that_complied_still_complies(path: Path) -> None:
    problem, report = load_bytes(path.read_bytes())
    assert report.errors == [], [f"{f.rule} {f.loc}" for f in report.errors]
    assert problem is not None
    assert problem.spec_version == "1.0"
    # And it can still be used for what it is for.
    draft = instantiate(problem, content_hash(problem), ["甲", "乙"])
    assert [c.from_problem for c in draft.criteria] == [c.id for c in problem.criteria]


def test_every_file_is_still_known_by_the_same_hash(request: pytest.FixtureRequest) -> None:
    hashes: dict[str, str] = {}
    for path in FILES:
        problem, _ = load_bytes(path.read_bytes())
        assert problem is not None, path.name
        hashes[path.name] = content_hash(problem)
    if request.config.getoption("--update-golden"):
        known = json.loads(HASHES.read_text(encoding="utf-8")) if HASHES.exists() else {}
        # New files are added. A hash that is already written down is never rewritten.
        merged = {**hashes, **known}
        HASHES.write_bytes((json.dumps(merged, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    assert json.loads(HASHES.read_text(encoding="utf-8")) == hashes
