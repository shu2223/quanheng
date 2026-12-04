import copy
import json
from collections.abc import Sequence
from typing import Any

import pytest

from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.llm.chat import Message
from quanheng.llm.errors import BadAnswer, OutputRejected, Refused, Unreachable
from quanheng.llm.translate import Translated, messages, settle, translate
from quanheng.whatif import PatchOp, compare


class FakeClient:
    """In-memory ChatClient recording calls and returning scripted replies or errors."""

    def __init__(self, responses: Sequence[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[list[Message], float]] = []

    def complete(self, msgs: Sequence[Message], *, deadline: float) -> str:
        self.calls.append((list(msgs), deadline))
        outcome = self._responses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _reply(ops: list[dict[str, Any]]) -> str:
    return json.dumps({"ops": ops}, ensure_ascii=False)


# ---------- 发出去的内容：目标表与禁止泄露字段 ----------


def test_messages_include_targets_and_exclude_forbidden_fields(
    levels_dict: dict[str, Any],
) -> None:
    data = copy.deepcopy(levels_dict)
    data["title"] = "SENTINEL_DECISION_TITLE"
    data["description"] = "SENTINEL_DECISION_DESC"
    data["problem"]["title"] = "SENTINEL_PROBLEM_TITLE"
    data["options"][0]["note"] = "SENTINEL_OPTION_NOTE"
    data["criteria"][0]["bad"] = 123456
    data["criteria"][0]["good"] = 654321
    data["criteria"][0]["anchors"] = {
        "bad": {
            "origin": "problem",
            "suggested": 123456,
            "basis": {
                "reason": "SENTINEL_ANCHOR_REASON",
                "quotes": [
                    {
                        "text": "SENTINEL_ANCHOR_QUOTE",
                        "source": {
                            "title": "SENTINEL_ANCHOR_SOURCE",
                            "url": "https://example.invalid/sentinel",
                            "publisher": "SENTINEL_PUB",
                            "accessed": "2026-12-01",
                        },
                    }
                ],
            },
            "state": "confirmed",
        },
        "good": {"origin": "user"},
    }
    data["dependencies"] = [{"criteria": ["rent", "light"], "note": "SENTINEL_DEP_NOTE"}]
    data["constraints"] = [{"criterion": "rent", "op": "<=", "threshold": 95000}]
    data["scores"]["o1"]["rent"] = {
        "value": {"kind": "exact", "value": 90000},
        "source": {"type": "quoted", "quote": "SENTINEL_CELL_QUOTE"},
        "confirmed": True,
    }
    data["scores"]["o2"]["rent"] = {
        "value": {"kind": "range", "low": 75000, "high": 80000},
        "source": {"type": "llm_inferred", "reason": "SENTINEL_CELL_REASON"},
        "confirmed": True,
    }
    model = ChoiceModel.model_validate(data)
    result = solve_choice(model, samples=200, seed=0)

    question = "如果甲的房租涨 20%"
    msgs = messages(question, model)
    full_text = "\n".join(m.content for m in msgs)

    # Required targets & values
    assert question in full_text
    assert "scores.o1.rent" in full_text
    assert "甲" in full_text
    assert "房租" in full_text
    assert "90,000" in full_text
    assert "日元/月" in full_text
    assert "75,000–80,000" in full_text
    assert "scores.o1.light" in full_text
    assert "bright（全天明亮）" in full_text
    assert "dark（白天也要开灯）" in full_text
    assert "fair（阴天要开灯）" in full_text
    assert "weights.rent" in full_text
    assert "0.50" in full_text
    assert "constraints.0.threshold" in full_text
    assert "<= 95,000" in full_text

    # Forbidden fields must not appear anywhere
    for forbidden in (
        "SENTINEL_DECISION_TITLE",
        "SENTINEL_DECISION_DESC",
        "SENTINEL_PROBLEM_TITLE",
        "SENTINEL_OPTION_NOTE",
        "SENTINEL_ANCHOR_REASON",
        "SENTINEL_ANCHOR_QUOTE",
        "SENTINEL_ANCHOR_SOURCE",
        "SENTINEL_PUB",
        "https://example.invalid/sentinel",
        "SENTINEL_DEP_NOTE",
        "SENTINEL_CELL_QUOTE",
        "SENTINEL_CELL_REASON",
        "123,456",
        "123456",
        "654,321",
        "654321",
        "胜出",
        str(result.verdict.win_rate),
    ):
        assert forbidden not in full_text


def test_messages_omit_weights_for_single_criterion(hand_dict: dict[str, Any]) -> None:
    single = copy.deepcopy(hand_dict)
    single["criteria"] = single["criteria"][:1]
    single["scores"] = {oid: {"rent": row["rent"]} for oid, row in single["scores"].items()}
    single["weights"]["values"] = {"rent": 1}
    model = ChoiceModel.model_validate(single)

    full_text = "\n".join(m.content for m in messages("如果 A 的房租涨 20%", model))
    assert "scores.a.rent" in full_text
    assert "weights.rent" not in full_text


def test_messages_format_direct_scored_cell_on_levels_criterion_as_number(
    levels_dict: dict[str, Any],
) -> None:
    data = copy.deepcopy(levels_dict)
    data["scores"]["o2"]["light"] = [4, 6]
    model = ChoiceModel.model_validate(data)

    user_msg = messages("如果乙的采光设为 7", model)[1].content
    o2_light_line = next(line for line in user_msg.splitlines() if "scores.o2.light" in line)
    assert "4–6" in o2_light_line
    assert "可选档位" not in o2_light_line


def test_messages_include_rejected_note_on_retry(rent_model: ChoiceModel) -> None:
    err = OutputRejected("W6", "按比例改动的系数不能从引用的原句里读出来")
    full_text = "\n".join(
        m.content for m in messages("如果 A 的房租涨 20%", rent_model, rejected=err)
    )
    assert "W6" in full_text
    assert err.reason in full_text


# ---------- 有效翻译与手动表单对比一致 ----------


@pytest.mark.parametrize(
    ("question", "op_dict", "expected_op"),
    [
        (
            "如果 A 的房租涨 20%",
            {
                "target": "scores.a.rent",
                "op": "scale",
                "value": 1.2,
                "level": None,
                "quote": "A 的房租涨 20%",
            },
            PatchOp(target="scores.a.rent", op="scale", value=1.2),
        ),
        (
            "如果 A 的房租打八折会怎样",
            {
                "target": "scores.a.rent",
                "op": "scale",
                "value": 0.8,
                "level": None,
                "quote": "A 的房租打八折",
            },
            PatchOp(target="scores.a.rent", op="scale", value=0.8),
        ),
        (
            "假如 A 的房租涨两成",
            {
                "target": "scores.a.rent",
                "op": "scale",
                "value": 1.2,
                "level": None,
                "quote": "A 的房租涨两成",
            },
            PatchOp(target="scores.a.rent", op="scale", value=1.2),
        ),
        (
            "如果 A 的房租翻倍呢",
            {
                "target": "scores.a.rent",
                "op": "scale",
                "value": 2,
                "level": None,
                "quote": "A 的房租翻倍",
            },
            PatchOp(target="scores.a.rent", op="scale", value=2.0),
        ),
        (
            "如果 A 的房租减半",
            {
                "target": "scores.a.rent",
                "op": "scale",
                "value": 0.5,
                "level": None,
                "quote": "A 的房租减半",
            },
            PatchOp(target="scores.a.rent", op="scale", value=0.5),
        ),
        (
            "如果 A 的房租加 5000",
            {
                "target": "scores.a.rent",
                "op": "shift",
                "value": 5000,
                "level": None,
                "quote": "A 的房租加 5000",
            },
            PatchOp(target="scores.a.rent", op="shift", value=5000.0),
        ),
        (
            "如果 B 的房租设为 7.8 万会怎样",
            {
                "target": "scores.b.rent",
                "op": "set",
                "value": 78000,
                "level": None,
                "quote": "B 的房租设为 7.8 万",
            },
            PatchOp(target="scores.b.rent", op="set", value=78000.0),
        ),
    ],
)
def test_valid_numeric_translations_and_compare_parity(
    rent_model: ChoiceModel,
    question: str,
    op_dict: dict[str, Any],
    expected_op: PatchOp,
) -> None:
    translated = settle(_reply([op_dict]), question, rent_model)
    assert len(translated) == 1
    assert isinstance(translated[0], Translated)
    assert translated[0].op == expected_op
    assert translated[0].quote == op_dict["quote"]
    assert "→" in translated[0].text

    from_llm = compare(rent_model, [t.op for t in translated], samples=500, seed=42)
    from_manual = compare(rent_model, [expected_op], samples=500, seed=42)
    assert from_llm == from_manual


def test_set_7_8_wan_on_hand_model(hand_model: ChoiceModel) -> None:
    question = "如果 A 的房租设为 7.8 万"
    raw = _reply(
        [
            {
                "target": "scores.a.rent",
                "op": "set",
                "value": 78000,
                "level": None,
                "quote": "A 的房租设为 7.8 万",
            }
        ]
    )
    translated = settle(raw, question, hand_model)
    expected = PatchOp(target="scores.a.rent", op="set", value=78000.0)
    assert translated[0].op == expected
    assert compare(hand_model, [t.op for t in translated], samples=200, seed=0) == compare(
        hand_model, [expected], samples=200, seed=0
    )


def test_valid_weight_change_and_compare_parity(rent_model: ChoiceModel) -> None:
    question = "如果房租的权重设为 50%"
    raw = _reply(
        [
            {
                "target": "weights.rent",
                "op": "set",
                "value": 0.5,
                "level": None,
                "quote": "房租的权重设为 50%",
            }
        ]
    )
    translated = settle(raw, question, rent_model)
    expected = PatchOp(target="weights.rent", op="set", value=0.5)
    assert translated[0].op == expected
    assert compare(rent_model, [t.op for t in translated], samples=200, seed=1) == compare(
        rent_model, [expected], samples=200, seed=1
    )


@pytest.mark.parametrize(
    "keyword",
    ["门槛", "约束", "上限", "下限", "不超过", "不低于", "至少", "最多"],
)
def test_valid_constraint_threshold_change_with_each_keyword(
    rent_model: ChoiceModel, keyword: str
) -> None:
    question = f"如果房租{keyword}设为 9 万"
    raw = _reply(
        [
            {
                "target": "constraints.0.threshold",
                "op": "set",
                "value": 90000,
                "level": None,
                "quote": question,
            }
        ]
    )
    translated = settle(raw, question, rent_model)
    expected = PatchOp(target="constraints.0.threshold", op="set", value=90000.0)
    assert translated[0].op == expected
    assert compare(rent_model, [t.op for t in translated], samples=200, seed=2) == compare(
        rent_model, [expected], samples=200, seed=2
    )


def test_valid_level_change_and_compare_parity(levels_model: ChoiceModel) -> None:
    question = "如果甲的采光改成阴天要开灯"
    raw = _reply(
        [
            {
                "target": "scores.o1.light",
                "op": "set",
                "value": None,
                "level": "fair",
                "quote": "甲的采光改成阴天要开灯",
            }
        ]
    )
    translated = settle(raw, question, levels_model)
    expected = PatchOp(target="scores.o1.light", op="set", level="fair")
    assert translated[0].op == expected
    assert "全天明亮 → 阴天要开灯" in translated[0].text
    assert compare(levels_model, [t.op for t in translated], samples=200, seed=3) == compare(
        levels_model, [expected], samples=200, seed=3
    )


def test_empty_ops_returns_empty_list(rent_model: ChoiceModel) -> None:
    assert settle('{"ops": []}', "我更看重通勤一点", rent_model) == []


def test_outer_whitespace_is_stripped_from_quote_and_fences_stripped(
    rent_model: ChoiceModel,
) -> None:
    question = "如果 A 的房租涨 20%，并且 A 的通勤加 5 分钟"
    reply = (
        "<think>分析中</think>\n```json\n"
        + _reply(
            [
                {
                    "target": "scores.a.rent",
                    "op": "scale",
                    "value": 1.2,
                    "quote": "  A 的房租涨 20%  ",
                },
                {
                    "target": "scores.a.commute",
                    "op": "shift",
                    "value": 5,
                    "quote": "A 的通勤加 5 分钟",
                },
            ]
        )
        + "\n```"
    )
    translated = settle(reply, question, rent_model)
    assert [t.quote for t in translated] == ["A 的房租涨 20%", "A 的通勤加 5 分钟"]


# ---------- 防线拒绝（R1–R2, W1–W6） ----------


@pytest.mark.parametrize(
    ("bad_reply", "rule"),
    [
        ("这不是 JSON", "R1"),
        ('{"ops": [], "ops": []}', "R2"),
        (
            '{"ops": [{"target": "scores.a.rent", "op": "scale", "value": NaN, '
            '"quote": "A 的房租涨 20%"}]}',
            "R2",
        ),
        ("{" + '"ops": []' + "}" + " " * 4001, "R1"),
        ('{"ops": [], "extra": 1}', "W1"),
        ('{"changes": []}', "W1"),
        ('{"ops": "not-a-list"}', "W1"),
        ('{"ops": [123]}', "W1"),
        (
            _reply(
                [
                    {
                        "target": f"scores.{oid}.{cid}",
                        "op": "scale",
                        "value": 1.2,
                        "quote": "A 的房租涨 20%",
                    }
                    for oid, cid in (
                        ("a", "rent"),
                        ("a", "commute"),
                        ("a", "light"),
                        ("a", "size"),
                        ("b", "rent"),
                        ("b", "commute"),
                    )
                ]
            ),
            "W1",
        ),
        (
            _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "scale",
                        "value": 1.2,
                        "level": None,
                        "quote": "A 的房租涨 20%",
                        "extra": "nope",
                    }
                ]
            ),
            "W1",
        ),
        (
            _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "scale",
                        "value": True,
                        "level": None,
                        "quote": "A 的房租涨 20%",
                    }
                ]
            ),
            "W1",
        ),
        (
            _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "scale",
                        "value": "1.2",
                        "level": None,
                        "quote": "A 的房租涨 20%",
                    }
                ]
            ),
            "W1",
        ),
        (
            _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "set",
                        "value": None,
                        "level": None,
                        "quote": "A 的房租涨 20%",
                    }
                ]
            ),
            "W1",
        ),
        (
            _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "set",
                        "value": 1.2,
                        "level": "fair",
                        "quote": "A 的房租涨 20%",
                    }
                ]
            ),
            "W1",
        ),
        (
            _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "multiply",
                        "value": 1.2,
                        "quote": "A 的房租涨 20%",
                    }
                ]
            ),
            "W1",
        ),
    ],
)
def test_w1_and_reply_rejections(rent_model: ChoiceModel, bad_reply: str, rule: str) -> None:
    if len(bad_reply) > 4000:
        bad_reply = "{" + '"ops": [], "pad": "' + ("x" * 4000) + '"}'
        rule = "R1"
    with pytest.raises(OutputRejected) as exc:
        settle(bad_reply, "如果 A 的房租涨 20%", rent_model)
    assert exc.value.rule == rule


@pytest.mark.parametrize(
    ("target", "op_kind", "value", "level", "question"),
    [
        ("scores.z.rent", "scale", 1.2, None, "如果 Z 的房租涨 20%"),
        ("scores.a.unknown", "scale", 1.2, None, "如果 A 的未知涨 20%"),
        ("weights.unknown", "set", 0.5, None, "如果未知权重设为 0.5"),
        ("constraints.9.threshold", "set", 90000, None, "如果房租门槛设为 9 万"),
        ("constraints.².threshold", "set", 90000, None, "如果房租门槛设为 9 万"),
        ("criteria.rent.bad", "set", 90000, None, "如果房租设为 9 万"),
        ("nonsense", "set", 1.2, None, "如果 A 的房租涨 20%"),
        ("scores.a.rent", "set", 78000, None, "如果 A 的房租设为 7.8 万"),  # 什么都没改
        ("scores.a.rent", "scale", 1, None, "如果 A 的房租乘以 1"),  # 什么都没改
        ("scores.a.rent", "shift", 0, None, "如果 A 的房租加 0"),  # 什么都没改
        ("weights.rent", "set", 1.5, None, "如果房租权重设为 1.5"),  # 权重超界
        ("scores.a.rent", "scale", 1e20, None, "如果 A 的房租乘以 100000000000000000000"),  # 超上限
    ],
)
def test_w2_rejections_on_numeric_model(
    rent_model: ChoiceModel,
    target: str,
    op_kind: str,
    value: float | None,
    level: str | None,
    question: str,
) -> None:
    reply = _reply(
        [{"target": target, "op": op_kind, "value": value, "level": level, "quote": question}]
    )
    with pytest.raises(OutputRejected) as exc:
        settle(reply, question, rent_model)
    assert exc.value.rule == "W2"


def test_w2_rejections_on_levels_model(levels_model: ChoiceModel) -> None:
    # 把分档格子设成数字
    q1 = "如果甲的采光设为 5"
    r1 = _reply(
        [{"target": "scores.o1.light", "op": "set", "value": 5, "level": None, "quote": q1}]
    )
    with pytest.raises(OutputRejected) as exc1:
        settle(r1, q1, levels_model)
    assert exc1.value.rule == "W2"

    # 不存在的档位
    q2 = "如果甲的采光改成极亮"
    r2 = _reply(
        [{"target": "scores.o1.light", "op": "set", "value": None, "level": "sunny", "quote": q2}]
    )
    with pytest.raises(OutputRejected) as exc2:
        settle(r2, q2, levels_model)
    assert exc2.value.rule == "W2"

    # 设成当前已是那一档（什么都没改）
    q3 = "如果甲的采光改成全天明亮"
    r3 = _reply(
        [{"target": "scores.o1.light", "op": "set", "value": None, "level": "bright", "quote": q3}]
    )
    with pytest.raises(OutputRejected) as exc3:
        settle(r3, q3, levels_model)
    assert exc3.value.rule == "W2"

    # 对数值格子传 level
    q4 = "如果甲的房租改成阴天要开灯"
    r4 = _reply(
        [{"target": "scores.o1.rent", "op": "set", "value": None, "level": "fair", "quote": q4}]
    )
    with pytest.raises(OutputRejected) as exc4:
        settle(r4, q4, levels_model)
    assert exc4.value.rule == "W2"


def test_w3_rejects_duplicate_target(rent_model: ChoiceModel) -> None:
    question = "如果 A 的房租先涨 20%，又涨 10%"
    reply = _reply(
        [
            {"target": "scores.a.rent", "op": "scale", "value": 1.2, "quote": "A 的房租先涨 20%"},
            {"target": "scores.a.rent", "op": "scale", "value": 1.1, "quote": "又涨 10%"},
        ]
    )
    with pytest.raises(OutputRejected) as exc:
        settle(reply, question, rent_model)
    assert exc.value.rule == "W3"


@pytest.mark.parametrize(
    ("question", "quote"),
    [
        ("如果 A 的房租涨 20%", ""),
        ("如果 A 的房租涨 20%", "   "),
        ("如果 A 的房租涨 20%", "A 的房租上涨 20%"),  # 原句不在问题里
        ("如果 A 的房租涨 20%", "A 的房租涨２０％"),  # 全角半角不做归一
        ("A 的房租涨 20%" + "啊" * 210, "A 的房租涨 20%" + "啊" * 191),  # 超过 200 字
    ],
)
def test_w4_rejects_missing_empty_or_overlong_quote(
    rent_model: ChoiceModel, question: str, quote: str
) -> None:
    reply = _reply([{"target": "scores.a.rent", "op": "scale", "value": 1.2, "quote": quote}])
    with pytest.raises(OutputRejected) as exc:
        settle(reply, question, rent_model)
    assert exc.value.rule == "W4"


@pytest.mark.parametrize(
    ("target", "op_kind", "value", "level", "question"),
    [
        ("scores.a.rent", "scale", 1.2, None, "如果房租涨 20%"),  # 缺候选名 A
        ("scores.a.rent", "scale", 1.2, None, "如果 A 涨 20%"),  # 缺准则名 房租
        ("weights.rent", "set", 0.5, None, "如果房租设为 0.5"),  # 改权重却没有"权重"二字
        ("weights.rent", "set", 0.5, None, "如果权重设为 0.5"),  # 改权重却没有准则名
        ("constraints.0.threshold", "set", 90000, None, "如果房租设为 9 万"),  # 改门槛无约束关键词
        ("constraints.0.threshold", "set", 90000, None, "如果门槛设为 9 万"),  # 改门槛无准则名
    ],
)
def test_w5_rejections(
    rent_model: ChoiceModel,
    target: str,
    op_kind: str,
    value: float | None,
    level: str | None,
    question: str,
) -> None:
    reply = _reply(
        [{"target": target, "op": op_kind, "value": value, "level": level, "quote": question}]
    )
    with pytest.raises(OutputRejected) as exc:
        settle(reply, question, rent_model)
    assert exc.value.rule == "W5"


def test_w5_rejects_level_change_without_level_label(levels_model: ChoiceModel) -> None:
    question = "如果甲的采光变差一点"
    reply = _reply(
        [
            {
                "target": "scores.o1.light",
                "op": "set",
                "value": None,
                "level": "fair",
                "quote": question,
            }
        ]
    )
    with pytest.raises(OutputRejected) as exc:
        settle(reply, question, levels_model)
    assert exc.value.rule == "W5"


@pytest.mark.parametrize(
    ("target", "op_kind", "value", "question"),
    [
        ("scores.a.rent", "scale", 3.0, "如果 A 的房租涨 20%"),  # "涨 20%" 配乘以 3
        ("scores.a.rent", "set", 1.2, "如果 A 的房租涨 20%"),  # 20% 不是 set 1.2
        ("scores.a.rent", "set", 50000, "如果 A 的房租设为 7.8 万"),
        ("scores.a.rent", "shift", 6000, "如果 A 的房租加 5000"),
        ("weights.commute", "set", 0.6, "我更看重通勤的权重一点"),  # 过 W5 但无数字 -> W6
    ],
)
def test_w6_rejections(
    rent_model: ChoiceModel,
    target: str,
    op_kind: str,
    value: float,
    question: str,
) -> None:
    reply = _reply([{"target": target, "op": op_kind, "value": value, "quote": question}])
    with pytest.raises(OutputRejected) as exc:
        settle(reply, question, rent_model)
    assert exc.value.rule == "W6"


def test_vague_preference_sentence_is_rejected(rent_model: ChoiceModel) -> None:
    question = "我更看重通勤一点"
    for target, op_kind, value in (
        ("weights.commute", "set", 0.6),
        ("scores.a.commute", "scale", 0.8),
    ):
        reply = _reply([{"target": target, "op": op_kind, "value": value, "quote": question}])
        with pytest.raises(OutputRejected):
            settle(reply, question, rent_model)


# ---------- translate() 编排：重试与预算 ----------


def test_translate_succeeds_without_retry(rent_model: ChoiceModel) -> None:
    good = _reply(
        [{"target": "scores.a.rent", "op": "scale", "value": 1.2, "quote": "A 的房租涨 20%"}]
    )
    client = FakeClient([good])
    out = translate(client, rent_model, "如果 A 的房租涨 20%", budget=120.0)
    assert len(out) == 1
    assert out[0].op == PatchOp(target="scores.a.rent", op="scale", value=1.2)
    assert len(client.calls) == 1
    assert 0 < client.calls[0][1] <= 120.0


def test_translate_retries_once_on_output_rejected_and_succeeds(rent_model: ChoiceModel) -> None:
    bad = _reply(
        [{"target": "scores.a.rent", "op": "scale", "value": 3.0, "quote": "A 的房租涨 20%"}]
    )
    good = _reply(
        [{"target": "scores.a.rent", "op": "scale", "value": 1.2, "quote": "A 的房租涨 20%"}]
    )
    client = FakeClient([bad, good])
    out = translate(client, rent_model, "如果 A 的房租涨 20%", budget=120.0)
    assert len(out) == 1
    assert len(client.calls) == 2
    retry_user = client.calls[1][0][1].content
    assert "W6" in retry_user


def test_translate_stops_after_one_retry_and_raises_latest_rejection(
    rent_model: ChoiceModel,
) -> None:
    bad1 = _reply(
        [{"target": "scores.a.rent", "op": "scale", "value": 3.0, "quote": "A 的房租涨 20%"}]
    )
    bad2 = _reply(
        [{"target": "scores.a.rent", "op": "scale", "value": 1.2, "quote": "不存在的原句"}]
    )
    client = FakeClient([bad1, bad2])
    with pytest.raises(OutputRejected) as exc:
        translate(client, rent_model, "如果 A 的房租涨 20%", budget=120.0)
    assert exc.value.rule == "W4"
    assert len(client.calls) == 2


@pytest.mark.parametrize(
    "error",
    [
        Unreachable("timeout"),
        Refused(502, "upstream"),
        BadAnswer("回答不是 JSON"),
    ],
)
def test_translate_does_not_retry_transport_errors(
    rent_model: ChoiceModel, error: Exception
) -> None:
    client = FakeClient([error])
    with pytest.raises(type(error)):
        translate(client, rent_model, "如果 A 的房租涨 20%", budget=120.0)
    assert len(client.calls) == 1


def test_translate_respects_exhausted_budget(
    rent_model: ChoiceModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [100.0]

    def fake_monotonic() -> float:
        return now[0]

    monkeypatch.setattr("quanheng.llm.translate.time.monotonic", fake_monotonic)

    class SlowBadClient:
        def __init__(self) -> None:
            self.calls = 0

        def complete(self, msgs: Sequence[Message], *, deadline: float) -> str:
            self.calls += 1
            now[0] += 10.0  # consumes the entire budget
            return _reply(
                [
                    {
                        "target": "scores.a.rent",
                        "op": "scale",
                        "value": 3.0,
                        "quote": "A 的房租涨 20%",
                    }
                ]
            )

    client = SlowBadClient()
    with pytest.raises(OutputRejected) as exc:
        translate(client, rent_model, "如果 A 的房租涨 20%", budget=5.0)
    assert exc.value.rule == "W6"
    assert client.calls == 1

    with pytest.raises(Unreachable) as exc2:
        translate(client, rent_model, "如果 A 的房租涨 20%", budget=0.0)
    assert exc2.value.kind == "timeout"


def test_leading_zero_constraint_index_rejected(rent_model: ChoiceModel) -> None:
    data = rent_model.model_dump()
    data["constraints"] = [{"criterion": "rent", "op": "<=", "threshold": 85000}]
    constrained = ChoiceModel.model_validate(data)
    reply = _reply(
        [
            {
                "target": "constraints.0.threshold",
                "op": "set",
                "value": 80000,
                "quote": "房租上限 80000",
            },
            {
                "target": "constraints.00.threshold",
                "op": "set",
                "value": 70000,
                "quote": "房租上限 70000",
            },
        ]
    )
    with pytest.raises(OutputRejected) as exc:
        settle(reply, "房租上限 80000 改成房租上限 70000", constrained)
    assert exc.value.rule == "W2"
