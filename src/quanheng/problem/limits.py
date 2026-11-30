"""Every length, count and size limit of problem files, version 1.0.

Fields are named ``Owner.field`` after the class in `quanheng.problem.model` that holds them.
The rule statements, the generated specification and the JSON Schema all read these tables.
"""

from dataclasses import dataclass

SPEC_MAJOR, SPEC_MINOR = 1, 0
SPEC_VERSION = f"{SPEC_MAJOR}.{SPEC_MINOR}"

# ---- 读取 ----
MAX_BYTES = 262_144
MAX_DEPTH = 32  # the outermost object is level 1
MAX_NUMBER_CHARS = 32

# ---- 数字 ----
MAX_ABS_NUMBER = 1e15
MIN_VERSION = 1

# ---- 标识 ----
PROBLEM_ID_MIN, PROBLEM_ID_MAX = 3, 64
PROBLEM_ID_PATTERN = rf"[a-z0-9][a-z0-9-]{{{PROBLEM_ID_MIN - 2},{PROBLEM_ID_MAX - 2}}}[a-z0-9]"
IDENTIFIER_MAX = 32
IDENTIFIER_PATTERN = rf"[A-Za-z0-9_-]{{1,{IDENTIFIER_MAX}}}"
IDENTIFIER_FIELDS = frozenset({"Source.id", "Criterion.id", "Level.id"})
# Strings that point at an identifier defined elsewhere in the file.
REFERENCE_FIELDS = frozenset({"Quote.source", "Constraint.criterion", "Dependency.criteria"})

# ---- 日期和网址 ----
DATE_FIELDS = frozenset({"Authoring.created", "Source.accessed"})
URL_PREFIXES = ("http://", "https://")


@dataclass(frozen=True)
class Text:
    """A text field: lengths count Unicode code points; a list of texts limits each item."""

    max_len: int
    multiline: bool = False
    required: bool = True  # may not be blank; an optional text may be left out or empty


TEXTS: dict[str, Text] = {
    "ProblemFile.title": Text(80),
    "ProblemFile.summary": Text(400, multiline=True),
    "Scope.applies_to": Text(120),
    "Scope.not_for": Text(120),
    "Scope.assumptions": Text(120),
    "Authoring.author": Text(100),
    "Options.noun": Text(10),
    "Options.guidance": Text(400, multiline=True),
    "Source.title": Text(200),
    "Source.url": Text(500, required=False),
    "Source.publisher": Text(100, required=False),
    "Criterion.name": Text(20),
    "Criterion.definition": Text(400, multiline=True),
    "Criterion.why": Text(400, multiline=True),
    "Criterion.how_to_get": Text(400, multiline=True),
    "NumberInput.unit": Text(20, required=False),
    "Level.label": Text(20),
    "Level.description": Text(200, multiline=True, required=False),
    "Basis.reason": Text(400, multiline=True),
    "Quote.text": Text(500, multiline=True),
    "Constraint.prompt": Text(100),
    "Constraint.reason": Text(300, multiline=True),
    "Dependency.note": Text(300, multiline=True),
    "Excluded.name": Text(40),
    "Excluded.reason": Text(300, multiline=True),
}

# ---- 数量：每个列表最少和最多几项 ----
COUNTS: dict[str, tuple[int, int]] = {
    "ProblemFile.criteria": (1, 10),
    "LevelsInput.levels": (2, 7),
    "Scope.applies_to": (1, 10),
    "Scope.not_for": (0, 10),
    "Scope.assumptions": (0, 10),
    "ProblemFile.sources": (0, 50),
    "ProblemFile.constraints": (0, 10),
    "ProblemFile.dependencies": (0, 45),
    "ProblemFile.excluded": (0, 20),
    "Basis.quotes": (0, 3),
}
DEPENDENCY_SIZE = 2  # a dependency names exactly two criteria; part of the structure

# ---- 提醒 ----
WARN_CRITERIA_ABOVE = 7
# 说明文字里出现排序或推荐的字眼时提醒（P904）。词表在 zh.RANKING_WORDS。
KEYWORD_FIELDS = frozenset(
    {
        "ProblemFile.summary",
        "Options.guidance",
        "Criterion.definition",
        "Criterion.why",
        "Criterion.how_to_get",
        "Level.description",
        "Basis.reason",
        "Constraint.reason",
        "Dependency.note",
    }
)
