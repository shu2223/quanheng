import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quanheng.choice.model import ChoiceModel
from quanheng.problem import limits


@pytest.fixture(autouse=True)
def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep developer LLM environment variables out of every test."""
    for name in ("QUANHENG_LLM_BASE_URL", "QUANHENG_LLM_MODEL", "QUANHENG_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="rewrite the files in examples/golden/ from the current engine output",
    )
    parser.addoption(
        "--update-corpus",
        action="store_true",
        default=False,
        help="rewrite the generated example files of the problem-file authoring kit",
    )


HAND: dict[str, Any] = {
    "title": "hand",
    "options": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
    "criteria": [
        {"id": "rent", "name": "房租", "unit": "日元/月", "bad": 90000, "good": 50000},
        {"id": "commute", "name": "通勤", "unit": "分钟", "bad": 60, "good": 20},
    ],
    "scores": {"a": {"rent": 70000, "commute": 30}, "b": {"rent": 60000, "commute": 50}},
    "weights": {"values": {"rent": 1, "commute": 1}, "certainty": "fixed"},
}

EXAMPLE_PATH = Path(__file__).parent.parent / "examples" / "rent-a-or-b.json"

# 问题文件设计文档 6.6 的示例，一字不差。
RENT_PROBLEM: dict[str, Any] = {
    "kind": "problem",
    "spec_version": "1.0",
    "model": "choice",
    "id": "rent-one-room-tokyo",
    "version": 1,
    "language": "zh-CN",
    "title": "在东京租一居室，这几套房子选哪套？",
    "summary": "比较几套已经看过的出租房。只比较房子本身，不讨论要不要搬家。",
    "scope": {
        "applies_to": ["已经有两套以上具体的候选房源", "一个人住"],
        "not_for": ["合租", "买房"],
        "assumptions": ["租期按两年考虑"],
    },
    "authoring": {"author": "示例作者", "created": "2026-11-30"},
    "sources": [
        {
            "id": "s1",
            "title": "（虚构）东京 23 区一居室租金统计",
            "url": "https://example.org/rent-2026",
            "accessed": "2026-11-29",
        }
    ],
    "options": {
        "noun": "房子",
        "guidance": "每个候选是一套你能实际签约的房子，用小区名或你自己的代号命名。",
    },
    "criteria": [
        {
            "id": "rent",
            "name": "房租",
            "definition": "每月固定付给房东的钱：租金加管理费，不含水电和网费。",
            "why": "租期内每个月都要付。",
            "how_to_get": "把房源页面上的租金和管理费两项相加。",
            "input": {
                "type": "number",
                "unit": "日元/月",
                "bad": {
                    "value": 110000,
                    "basis": {
                        "reason": "接近常见范围的上端。",
                        "quotes": [
                            {"source": "s1", "text": "一居室的月租金多在 7 万至 12 万日元之间。"}
                        ],
                    },
                },
                "good": {"value": 70000, "basis": {"reason": "常见范围的下端。"}},
                "typical": {
                    "low": 70000,
                    "high": 120000,
                    "basis": {
                        "reason": "直接采用统计里的说法。",
                        "quotes": [
                            {"source": "s1", "text": "一居室的月租金多在 7 万至 12 万日元之间。"}
                        ],
                    },
                },
            },
        },
        {
            "id": "light",
            "name": "采光",
            "definition": "白天不开灯时，主要房间的明亮程度。",
            "why": "在家的时间里一直受它影响。",
            "how_to_get": "白天去看房，关掉灯判断。",
            "input": {
                "type": "levels",
                "levels": [
                    {"id": "dark", "label": "白天也要开灯"},
                    {"id": "fair", "label": "阴天要开灯"},
                    {"id": "bright", "label": "全天明亮"},
                ],
            },
        },
    ],
    "constraints": [
        {
            "criterion": "rent",
            "op": "<=",
            "prompt": "你每月最多能付多少？",
            "reason": "超出预算的房子再好也租不了。",
        }
    ],
    "dependencies": [
        {"criteria": ["rent", "light"], "note": "采光好的房子往往更贵，两项并不完全独立。"}
    ],
    "excluded": [{"name": "房东是否好沟通", "reason": "签约前很难判断，写不出可靠的取数方法。"}],
}

_RENT_QUOTE = {
    "text": "一居室的月租金多在 7 万至 12 万日元之间。",
    "source": {
        "title": "（虚构）东京 23 区一居室租金统计",
        "url": "https://example.org/rent-2026",
        "publisher": "",
        "accessed": "2026-11-29",
    },
}

# 由 RENT_PROBLEM 建出、填好并确认过的第 2 版决策：一条数值准则，一条分档准则。
LEVELS: dict[str, Any] = {
    "kind": "choice",
    "schema_version": 2,
    "title": "在东京租一居室，这几套房子选哪套？",
    "problem": {
        "id": "rent-one-room-tokyo",
        "version": 1,
        "hash": "0" * 64,
        "title": "在东京租一居室，这几套房子选哪套？",
    },
    "options": [{"id": "o1", "name": "甲"}, {"id": "o2", "name": "乙"}],
    "criteria": [
        {
            "id": "rent",
            "name": "房租",
            "unit": "日元/月",
            "bad": 110000,
            "good": 70000,
            "from_problem": "rent",
            "anchors": {
                "bad": {
                    "origin": "problem",
                    "suggested": 110000,
                    "basis": {"reason": "接近常见范围的上端。", "quotes": [_RENT_QUOTE]},
                    "state": "confirmed",
                },
                "good": {
                    "origin": "problem",
                    "suggested": 70000,
                    "basis": {"reason": "常见范围的下端。"},
                    "state": "confirmed",
                },
            },
        },
        {
            "id": "light",
            "name": "采光",
            "bad": 0,
            "good": 10,
            "from_problem": "light",
            "levels": [
                {"id": "dark", "label": "白天也要开灯", "score": 0},
                {"id": "fair", "label": "阴天要开灯", "score": 5},
                {"id": "bright", "label": "全天明亮", "score": 10},
            ],
            "level_order": {
                "origin": "problem",
                "suggested": ["dark", "fair", "bright"],
                "state": "confirmed",
            },
        },
    ],
    "dependencies": [
        {"criteria": ["rent", "light"], "note": "采光好的房子往往更贵，两项并不完全独立。"}
    ],
    "scores": {
        "o1": {
            "rent": 90000,
            "light": {"value": {"kind": "exact", "value": 10}, "level": "bright"},
        },
        "o2": {
            "rent": [75000, 80000],
            "light": {"value": {"kind": "exact", "value": 5}, "level": "fair"},
        },
    },
    "weights": {"values": {"rent": 50, "light": 50}, "certainty": "fixed", "set_by_user": True},
}


@pytest.fixture
def levels_dict() -> dict[str, Any]:
    """A fresh copy of a version-2 decision built from the example problem file."""
    return copy.deepcopy(LEVELS)


@pytest.fixture
def levels_model() -> ChoiceModel:
    return ChoiceModel.model_validate(copy.deepcopy(LEVELS))


@pytest.fixture
def hand_dict() -> dict[str, Any]:
    return copy.deepcopy(HAND)


@pytest.fixture
def hand_model() -> ChoiceModel:
    return ChoiceModel.model_validate(copy.deepcopy(HAND))


@pytest.fixture
def rent_model() -> ChoiceModel:
    return ChoiceModel.model_validate_json(EXAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def problem_dict() -> dict[str, Any]:
    """A fresh copy of the example problem file of the design document."""
    return copy.deepcopy(RENT_PROBLEM)


def problem_at_the_limits(kind: str, char: str = "x") -> dict[str, Any]:
    """A file with every list as long and every text as long as the rules allow."""

    def text(key: str, tag: str = "") -> str:
        limit = limits.TEXTS[key].max_len
        return (tag + char * limit)[:limit]

    counts = {key: high for key, (_, high) in limits.COUNTS.items()}
    sources = [
        {
            "id": f"s{i}",
            "title": text("Source.title"),
            "url": ("https://" + "a" * 500)[:500],
            "publisher": text("Source.publisher"),
            "accessed": "2026-11-30",
        }
        for i in range(counts["ProblemFile.sources"])
    ]

    def basis(start: int) -> dict[str, Any]:
        quotes = [
            {"source": f"s{(start + j) % len(sources)}", "text": text("Quote.text")}
            for j in range(counts["Basis.quotes"])
        ]
        return {"reason": text("Basis.reason"), "quotes": quotes}

    def number(i: int) -> dict[str, Any]:
        return {
            "type": "number",
            "unit": text("NumberInput.unit"),
            "bad": {"value": -limits.MAX_ABS_NUMBER, "basis": basis(9 * i)},
            "good": {"value": limits.MAX_ABS_NUMBER, "basis": basis(9 * i + 3)},
            "typical": {
                "low": -limits.MAX_ABS_NUMBER,
                "high": limits.MAX_ABS_NUMBER,
                "basis": basis(9 * i + 6),
            },
            "usually_uncertain": True,
        }

    def levels() -> dict[str, Any]:
        return {
            "type": "levels",
            "levels": [
                {
                    "id": f"{j}".rjust(limits.IDENTIFIER_MAX, "l"),
                    "label": text("Level.label", f"{j}"),
                    "description": text("Level.description"),
                }
                for j in range(counts["LevelsInput.levels"])
            ],
        }

    count = counts["ProblemFile.criteria"]
    ids = [f"{i}".rjust(limits.IDENTIFIER_MAX, "c") for i in range(count)]
    criteria = [
        {
            "id": ids[i],
            "name": text("Criterion.name", f"{i}"),
            "definition": text("Criterion.definition"),
            "why": text("Criterion.why"),
            "how_to_get": text("Criterion.how_to_get"),
            "input": number(i) if kind == "number" else levels(),
        }
        for i in range(count)
    ]
    both = [(a, b) for a in range(count) for b in range(a + 1, count)]
    return {
        "kind": "problem",
        "spec_version": limits.SPEC_VERSION,
        "model": "choice",
        "id": "a" * limits.PROBLEM_ID_MAX,
        "version": 10**15,
        "language": "zh-CN",
        "title": text("ProblemFile.title"),
        "summary": text("ProblemFile.summary"),
        "scope": {
            key: [text(f"Scope.{key}")] * counts[f"Scope.{key}"]
            for key in ("applies_to", "not_for", "assumptions")
        },
        "authoring": {"author": text("Authoring.author"), "created": "2026-11-30"},
        "sources": sources,
        "options": {"noun": text("Options.noun"), "guidance": text("Options.guidance")},
        "criteria": criteria,
        "constraints": [
            {
                "criterion": ids[i],
                "op": ">=",
                "prompt": text("Constraint.prompt"),
                "reason": text("Constraint.reason"),
            }
            for i in range(counts["ProblemFile.constraints"] if kind == "number" else 0)
        ],
        "dependencies": [
            {"criteria": [ids[a], ids[b]], "note": text("Dependency.note")} for a, b in both
        ],
        "excluded": [
            {"name": text("Excluded.name"), "reason": text("Excluded.reason")}
            for _ in range(counts["ProblemFile.excluded"])
        ],
    }


@pytest.fixture
def at_the_limits() -> Callable[..., dict[str, Any]]:
    """Builds a problem file filled to every limit: ``at_the_limits("number")`` or "levels"."""
    return problem_at_the_limits
