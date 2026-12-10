"""Tests for the explanation fact table, prompts, guardrails (E1-E7), and retry logic."""

import copy
import json
from collections.abc import Sequence

import pytest

from quanheng.choice.explain import explain_sections, verdict_percent
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.llm.chat import Message
from quanheng.llm.errors import OutputRejected, Refused, Unreachable
from quanheng.llm.explain import Segment, explain, messages, settle
from quanheng.llm.facts import Fact, fact_table


class FakeClient:
    """In-memory ChatClient recording every call and returning scripted replies or errors."""

    def __init__(self, responses: Sequence[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[list[Message], float]] = []

    def complete(self, messages: Sequence[Message], *, deadline: float) -> str:
        self.calls.append((list(messages), deadline))
        if not self._responses:
            raise AssertionError("FakeClient received more calls than expected")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _by_key(facts: Sequence[Fact]) -> dict[str, Fact]:
    return {f.key: f for f in facts}


def _names(model: ChoiceModel) -> list[str]:
    out = [o.name for o in model.options]
    out.extend(c.name for c in model.criteria)
    for c in model.criteria:
        if c.levels is not None:
            out.extend(level.label for level in c.levels)
    return out


# ---------- Fact table ----------


def test_fact_table_contains_expected_entries_and_matches_engine(rent_model: ChoiceModel) -> None:
    result = solve_choice(rent_model)
    explanation = explain_sections(rent_model, result)
    facts = fact_table(rent_model, result, explanation)
    by_key = _by_key(facts)

    assert by_key["verdict"].text == explanation.verdict
    assert by_key["option.a"].text == "A"
    assert by_key["option.b"].text == "B"
    assert by_key["criterion.rent"].text == "“房租”"
    assert by_key["criterion.commute"].text == "“通勤”"
    assert by_key["count.options"].text == "2 个候选"
    assert by_key["count.criteria"].text == f"{len(rent_model.criteria)} 条准则"

    expected_a = verdict_percent(result.win_rates["a"], result.meta.thresholds)
    expected_b = verdict_percent(result.win_rates["b"], result.meta.thresholds)
    assert by_key["win_rate.a"].text == f"A 的胜出率 {expected_a}"
    assert by_key["win_rate.b"].text == f"B 的胜出率 {expected_b}"

    assert by_key["weight.rent"].text == "“房租”的权重 0.30"
    assert by_key["weight.commute"].text == "“通勤”的权重 0.35"

    assert explanation.why is not None
    for line in explanation.why.lines:
        assert (
            by_key[f"contribution.{line.criterion}"].text
            == f"A 相对 B 在“{line.name}”上的贡献 {line.text}"
        )

    assert explanation.tipping is not None
    for n, item in enumerate(explanation.tipping.items, start=1):
        assert by_key[f"tipping.{n}"].text == item.text

    assert explanation.info is not None
    for n, item in enumerate(explanation.info.items, start=1):
        assert by_key[f"info.{n}"].text == item.text

    for n, note in enumerate(explanation.notes, start=1):
        assert by_key[f"note.{n}"].text == note

    assert by_key["samples"].text == "抽样 10,000 次"
    assert not any(k.startswith("feasibility.") for k in by_key)


def test_fact_table_normalizes_weights_and_uses_verdict_percent_rounding(
    hand_dict: dict[str, object],
) -> None:
    data = copy.deepcopy(hand_dict)
    # Use a model whose win_rate is 0.8994 (< 0.90 clear threshold) so verdict_percent returns 89.9%
    data["weights"] = {"values": {"rent": 3, "commute": 1}, "certainty": "fixed"}
    model = ChoiceModel.model_validate(data)
    result = solve_choice(model)
    # Override win_rates to check verdict_percent consistency at threshold boundary 0.8994
    patched = result.model_copy(
        update={
            "verdict": result.verdict.model_copy(update={"level": "leaning", "win_rate": 0.8994}),
            "win_rates": {"a": 0.8994, "b": 0.1006},
        }
    )
    explanation = explain_sections(model, patched)
    by_key = _by_key(fact_table(model, patched, explanation))

    assert "89.9%" in by_key["verdict"].text
    assert by_key["win_rate.a"].text == "A 的胜出率 89.9%"
    assert by_key["weight.rent"].text == "“房租”的权重 0.75"
    assert by_key["weight.commute"].text == "“通勤”的权重 0.25"


def test_fact_table_with_infeasible_result_omits_why_tipping_info_and_keeps_feasibility(
    hand_dict: dict[str, object],
) -> None:
    data = copy.deepcopy(hand_dict)
    data["constraints"] = [{"criterion": "rent", "op": "<=", "threshold": 50000}]
    model = ChoiceModel.model_validate(data)
    result = solve_choice(model)
    explanation = explain_sections(model, result)
    by_key = _by_key(fact_table(model, result, explanation))

    assert explanation.feasibility
    for n, line in enumerate(explanation.feasibility, start=1):
        assert by_key[f"feasibility.{n}"].text == line
    assert not any(k.startswith("contribution.") for k in by_key)
    assert not any(k.startswith("tipping.") for k in by_key)
    assert not any(k.startswith("info.") for k in by_key)


def test_fact_table_includes_notes_when_present(hand_dict: dict[str, object]) -> None:
    data = copy.deepcopy(hand_dict)
    # Put option A's rent outside anchors so outside_anchors warning & note are generated
    data["scores"]["a"]["rent"] = 40000
    model = ChoiceModel.model_validate(data)
    result = solve_choice(model)
    explanation = explain_sections(model, result)
    by_key = _by_key(fact_table(model, result, explanation))

    assert explanation.notes
    assert by_key["note.1"].text == explanation.notes[0]


# ---------- Messages & privacy boundary ("发出去的内容") ----------


def test_messages_contain_all_facts_and_rules_and_no_leaked_fields(
    levels_dict: dict[str, object],
) -> None:
    data = copy.deepcopy(levels_dict)
    data["title"] = "绝密决策标题不应发出"
    data["description"] = "绝密决策描述不应发出"
    data["options"][0]["note"] = "绝密候选备注不应发出"
    data["problem"]["title"] = "绝密问题标题不应发出"
    data["criteria"][0]["anchors"]["bad"]["basis"]["reason"] = "绝密参照依据不应发出"
    data["criteria"][0]["anchors"]["bad"]["basis"]["quotes"][0]["text"] = "绝密引文内容不应发出"
    data["criteria"][0]["anchors"]["bad"]["basis"]["quotes"][0]["source"]["title"] = (
        "绝密来源标题不应发出"
    )
    data["dependencies"][0]["note"] = "绝密关联备注不应发出"
    # Choose scores that will not appear in tipping (fixed weights + rent good/bad wide apart)
    data["scores"]["o1"]["rent"] = 77777
    data["scores"]["o2"]["rent"] = 99999

    model = ChoiceModel.model_validate(data)
    result = solve_choice(model)
    explanation = explain_sections(model, result)
    facts = fact_table(model, result, explanation)
    msgs = messages(facts)

    assert len(msgs) == 2
    assert msgs[0].role == "system"
    assert msgs[1].role == "user"
    full = "\n".join(m.content for m in msgs)

    for f in facts:
        assert f"{{{{{f.key}}}}}" in full
        assert f.meaning in full
        assert f.text in full

    # Explicit rules E1-E7 appear in system prompt
    for rule in ("E1", "E2", "E3", "E4", "E5", "E6", "E7"):
        assert rule in msgs[0].content

    # Forbidden leaks must NOT appear in outgoing messages
    for secret in (
        "绝密决策标题",
        "绝密决策描述",
        "绝密候选备注",
        "绝密问题标题",
        "绝密参照依据",
        "绝密引文内容",
        "绝密来源标题",
        "绝密关联备注",
        "https://example.org",
        "77777",
        "99999",
        "77,777",
        "99,999",
        "110000",
        "70000",
        "110,000",
        "70,000",
    ):
        assert secret not in full


def test_messages_retry_appends_rule_and_reason(hand_model: ChoiceModel) -> None:
    result = solve_choice(hand_model)
    explanation = explain_sections(hand_model, result)
    facts = fact_table(hand_model, result, explanation)

    exc = OutputRejected("E4", "占位符之外直接写了中文数字")
    msgs = messages(facts, rejected=exc)
    assert "E4" in msgs[1].content
    assert "占位符之外直接写了中文数字" in msgs[1].content


# ---------- Guardrails E1-E7 in settle() ----------


@pytest.mark.parametrize(
    ("reply", "expected_rule"),
    [
        # R1 / R2 shape & JSON
        ("不是JSON", "R1"),
        ('{"paragraphs": ["好"], "paragraphs": ["坏"]}', "R2"),
        ('{"paragraphs": [NaN]}', "R2"),
        # E1: keys, count, empty, length > 300
        ('{"paragraphs": ["好"], "extra": 1}', "E1"),
        ('{"text": ["好"]}', "E1"),
        ('{"paragraphs": []}', "E1"),
        ('{"paragraphs": ["甲乙", "丙丁", "戊己", "庚辛"]}', "E1"),
        ('{"paragraphs": "一段话"}', "E1"),
        ('{"paragraphs": [""]}', "E1"),
        ('{"paragraphs": ["   "]}', "E1"),
        ('{"paragraphs": [123]}', "E1"),
        (json.dumps({"paragraphs": ["的" * 301]}, ensure_ascii=False), "E1"),
        # E2: unknown or malformed placeholder keys
        ('{"paragraphs": ["{{unknown}}"]}', "E2"),
        ('{"paragraphs": ["{{}}"]}', "E2"),
        ('{"paragraphs": ["{{ verdict }}"]}', "E2"),
        # E3: disallowed chars outside placeholders (digits, fullwidth, latin, symbols, braces, \n)
        ('{"paragraphs": ["胜率84"]}', "E3"),
        ('{"paragraphs": ["胜率８４"]}', "E3"),
        ('{"paragraphs": ["大约 ninety percent"]}', "E3"),
        ('{"paragraphs": ["第Ⅳ项"]}', "E3"),
        ('{"paragraphs": ["第④项"]}', "E3"),
        ('{"paragraphs": ["大约%"]}', "E3"),
        ('{"paragraphs": ["大约﹪"]}', "E3"),
        ('{"paragraphs": ["大约‱"]}', "E3"),
        ('{"paragraphs": ["<b>重点</b>"]}', "E3"),
        ('{"paragraphs": ["第一行\\n第二行"]}', "E3"),
        ('{"paragraphs": ["{verdict}"]}', "E3"),
        ('{"paragraphs": ["{{{verdict}}}"]}', "E3"),
        ('{"paragraphs": ["{{verdict}"]}', "E3"),
        ('{"paragraphs": ["{{verdict}} }"]}', "E3"),
        # E4: Chinese numerals outside placeholders
        ('{"paragraphs": ["八成的情况"]}', "E4"),
        ('{"paragraphs": ["两倍的差距"]}', "E4"),
        ('{"paragraphs": ["十次里有九次"]}', "E4"),
        ('{"paragraphs": ["九割的情况"]}', "E4"),
        ('{"paragraphs": ["玖成"]}', "E4"),
        ('{"paragraphs": ["廿个"]}', "E4"),
        ('{"paragraphs": ["一{{verdict}}定"]}', "E4"),  # numeral split across placeholder
        # E5: non-numeric quantity words
        ('{"paragraphs": ["差距减半"]}', "E5"),
        ('{"paragraphs": ["差距翻倍"]}', "E5"),
        ('{"paragraphs": ["多次翻番"]}', "E5"),
        ('{"paragraphs": ["几成机会"]}', "E5"),
        ('{"paragraphs": ["成倍上升"]}', "E5"),
        ('{"paragraphs": ["多数时候"]}', "E5"),
        ('{"paragraphs": ["少数时候"]}', "E5"),
        ('{"paragraphs": ["每次都会"]}', "E5"),
        ('{"paragraphs": ["总是这样"]}', "E5"),
        ('{"paragraphs": ["从不改变"]}', "E5"),
        ('{"paragraphs": ["几乎都如此"]}', "E5"),
        # E6: verdict / outcome / advice words
        ('{"paragraphs": ["结果明确"]}', "E6"),
        ('{"paragraphs": ["有些倾向"]}', "E6"),
        ('{"paragraphs": ["双方难分高下"]}', "E6"),
        ('{"paragraphs": ["最终胜出"]}', "E6"),
        ('{"paragraphs": ["这个更好"]}', "E6"),
        ('{"paragraphs": ["应该选这个"]}', "E6"),
        ('{"paragraphs": ["肯定没错"]}', "E6"),
        # a space is allowed, so it must not split a word apart
        ('{"paragraphs": ["多 数时候"]}', "E5"),
        ('{"paragraphs": ["最终胜 出"]}', "E6"),
        ('{"paragraphs": ["建 议 选这个"]}', "E6"),
        # words for who is ahead that were missing
        ('{"paragraphs": ["明显更强"]}', "E6"),
        ('{"paragraphs": ["更具优势"]}', "E6"),
        ('{"paragraphs": ["完全压倒对方"]}', "E6"),
        ('{"paragraphs": ["直接选择它"]}', "E6"),
        ('{"paragraphs": ["果断淘汰对方"]}', "E6"),
        # E7: option name, criterion name, or level label written directly outside placeholders
        ('{"paragraphs": ["看看甲的表现"]}', "E7"),
        ('{"paragraphs": ["主要看房租变化"]}', "E7"),
        ('{"paragraphs": ["主要看房 租变化"]}', "E7"),
        ('{"paragraphs": ["如果达到全天明亮"]}', "E7"),
    ],
)
def test_settle_rejects_violations(
    levels_model: ChoiceModel, reply: str, expected_rule: str
) -> None:
    result = solve_choice(levels_model)
    explanation = explain_sections(levels_model, result)
    facts = fact_table(levels_model, result, explanation)
    names = _names(levels_model)

    with pytest.raises(OutputRejected) as caught:
        settle(reply, facts, names)
    assert caught.value.rule == expected_rule
    # Nothing from the rejected reply may leak into the error reason or string
    assert "绝密" not in caught.value.reason
    assert "ninety" not in caught.value.reason


def test_settle_accepts_placeholders_only_and_idioms_and_max_length(
    levels_model: ChoiceModel,
) -> None:
    result = solve_choice(levels_model)
    explanation = explain_sections(levels_model, result)
    facts = fact_table(levels_model, result, explanation)
    names = _names(levels_model)

    # Placeholders only (no prose) passes
    segs_only = settle('{"paragraphs": ["{{verdict}}"]}', facts, names)
    assert segs_only == [[Segment(kind="fact", text=explanation.verdict, key="verdict")]]

    # Connecting prose with allowed idioms ("一些", "一定", "万一") passes
    reply = json.dumps(
        {
            "paragraphs": [
                "{{verdict}}整体来看包含{{count.options}}和{{count.criteria}}，这里有一些波动，"
                "结果不一定稳定，万一条件变化还需再看。",
                "其中{{weight.rent}}，而{{samples}}。",
                "可以参考{{win_rate.o1}}。",
            ]
        },
        ensure_ascii=False,
    )
    segs = settle(reply, facts, names)
    assert len(segs) == 3
    assert segs[0][0] == Segment(kind="fact", text=explanation.verdict, key="verdict")
    assert segs[0][1].kind == "text"
    assert segs[1][1] == Segment(kind="fact", text="“房租”的权重 0.50", key="weight.rent")

    # Length 300 measured as written with placeholders passes even if expanded text exceeds 300
    pad = "的" * (300 - len("{{verdict}}"))
    segs_300 = settle(
        json.dumps({"paragraphs": ["{{verdict}}" + pad]}, ensure_ascii=False), facts, names
    )
    assert len("{{verdict}}" + pad) == 300
    assert segs_300[0][0].kind == "fact"
    assert sum(len(s.text) for s in segs_300[0]) > 300


def test_settle_keeps_subject_when_a_win_rate_is_placed_beside_b(
    hand_model: ChoiceModel,
) -> None:
    result = solve_choice(hand_model)
    explanation = explain_sections(hand_model, result)
    facts = fact_table(hand_model, result, explanation)
    names = _names(hand_model)

    # Even if the model tries to attach A's win_rate while talking about B, the filled text keeps A.
    reply = json.dumps(
        {"paragraphs": ["先看{{option.b}}，与此同时{{win_rate.a}}。"]},
        ensure_ascii=False,
    )
    segs = settle(reply, facts, names)
    assert segs[0] == [
        Segment(kind="text", text="先看"),
        Segment(kind="fact", text="B", key="option.b"),
        Segment(kind="text", text="，与此同时"),
        Segment(kind="fact", text="A 的胜出率 100%", key="win_rate.a"),
        Segment(kind="text", text="。"),
    ]


def test_settle_treats_placeholder_syntax_inside_option_name_as_literal_data(
    hand_dict: dict[str, object],
) -> None:
    data = copy.deepcopy(hand_dict)
    data["options"][0]["name"] = "{{win_rate.b}}"
    model = ChoiceModel.model_validate(data)
    result = solve_choice(model)
    explanation = explain_sections(model, result)
    facts = fact_table(model, result, explanation)
    names = _names(model)

    reply = json.dumps(
        {"paragraphs": ["请留意{{option.a}}，以及{{win_rate.a}}。"]},
        ensure_ascii=False,
    )
    segs = settle(reply, facts, names)
    assert segs[0] == [
        Segment(kind="text", text="请留意"),
        Segment(kind="fact", text="{{win_rate.b}}", key="option.a"),
        Segment(kind="text", text="，以及"),
        Segment(kind="fact", text="{{win_rate.b}} 的胜出率 100%", key="win_rate.a"),
        Segment(kind="text", text="。"),
    ]


# ---------- End-to-end explain() orchestration ----------


def test_explain_retries_once_on_rejection_and_succeeds(levels_model: ChoiceModel) -> None:
    result = solve_choice(levels_model)
    explanation = explain_sections(levels_model, result)
    bad = '{"paragraphs": ["如果达到全天明亮会怎样"]}'  # E7: level.label outside placeholder
    good = '{"paragraphs": ["{{verdict}}主要看{{contribution.rent}}。"]}'
    client = FakeClient([bad, good])

    segs = explain(client, levels_model, result, explanation, budget=120.0)
    assert len(client.calls) == 2
    assert "E7" in client.calls[1][0][1].content
    assert 0 < client.calls[1][1] <= client.calls[0][1] <= 120.0
    assert segs[0][0] == Segment(kind="fact", text=explanation.verdict, key="verdict")


def test_explain_gives_up_after_second_rejection(hand_model: ChoiceModel) -> None:
    result = solve_choice(hand_model)
    explanation = explain_sections(hand_model, result)
    client = FakeClient(['{"paragraphs": ["胜出"]}', '{"paragraphs": ["有 2 个"]}'])

    with pytest.raises(OutputRejected) as caught:
        explain(client, hand_model, result, explanation, budget=120.0)
    assert caught.value.rule == "E3"
    assert len(client.calls) == 2


def test_explain_does_not_retry_transport_or_provider_errors(hand_model: ChoiceModel) -> None:
    result = solve_choice(hand_model)
    explanation = explain_sections(hand_model, result)
    client = FakeClient([Refused(502, "bad gateway"), '{"paragraphs": ["{{verdict}}"]}'])

    with pytest.raises(Refused):
        explain(client, hand_model, result, explanation, budget=120.0)
    assert len(client.calls) == 1


def test_explain_does_not_retry_when_budget_is_exhausted(
    hand_model: ChoiceModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = solve_choice(hand_model)
    explanation = explain_sections(hand_model, result)
    client = FakeClient(['{"paragraphs": ["胜出"]}', '{"paragraphs": ["{{verdict}}"]}'])

    ticks = iter([100.0, 100.0, 220.0])  # initial end=220, first call has 120s, after call 0s left
    monkeypatch.setattr("quanheng.llm.explain.time.monotonic", lambda: next(ticks))

    with pytest.raises(OutputRejected) as caught:
        explain(client, hand_model, result, explanation, budget=120.0)
    assert caught.value.rule == "E6"
    assert len(client.calls) == 1


def test_explain_with_non_positive_budget_raises_timeout_without_calling_client(
    hand_model: ChoiceModel,
) -> None:
    result = solve_choice(hand_model)
    explanation = explain_sections(hand_model, result)
    client = FakeClient(['{"paragraphs": ["{{verdict}}"]}'])

    with pytest.raises(Unreachable) as caught:
        explain(client, hand_model, result, explanation, budget=0.0)
    assert caught.value.kind == "timeout"
    assert len(client.calls) == 0
