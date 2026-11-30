import copy
from pathlib import Path
from typing import Any

import pytest

from quanheng.choice.model import ChoiceModel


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
