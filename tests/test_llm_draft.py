import json
from collections.abc import Sequence
from datetime import date
from typing import Any

import pytest

from quanheng.llm.chat import Message
from quanheng.llm.draft import Drafted, draft, messages, settle
from quanheng.llm.errors import OutputRejected
from quanheng.problem import limits
from quanheng.problem.check import load_bytes
from quanheng.problem.instantiate import instantiate
from quanheng.problem.kit import kit_files
from quanheng.problem.rules import Finding, Report

_TODAY = date(2026, 12, 4)
_SUFFIX = "a1b2c3"


def _sample_problem_dict() -> dict[str, Any]:
    kit = kit_files()
    data: dict[str, Any] = json.loads(
        kit["examples/warnings/P905-no-sources.problem.json"].decode("utf-8")
    )
    return data


class _FakeClient:
    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self.calls: list[tuple[list[Message], float]] = []

    def complete(self, messages: Sequence[Message], *, deadline: float) -> str:
        self.calls.append((list(messages), deadline))
        return self._replies.pop(0)


# ---------- messages: what is sent ----------


def test_messages_include_kit_files_and_rules_only() -> None:
    kit = kit_files()
    msgs = messages("帮我在两套房之间选一套。")
    full = "\n".join(m.content for m in msgs)

    assert "帮我在两套房之间选一套。" in full
    assert kit["SPEC.md"].decode("utf-8") in full
    assert kit["AUTHORING.md"].decode("utf-8") in full
    assert kit["examples/warnings/P905-no-sources.problem.json"].decode("utf-8") in full
    assert '"cannot": true' in full
    assert "sources" in full
    assert "quotes" in full


def test_revision_messages_include_previous_text_and_errors_up_to_50_no_warnings() -> None:
    errors = [
        Finding(
            rule="P301",
            level="error",
            loc=f"criteria.{i}.definition",
            message=f"第 {i} 条缺失定义",
            fix=f"补上第 {i} 条",
        )
        for i in range(60)
    ]
    warnings = [
        Finding(
            rule="P905",
            level="warning",
            loc="sources",
            message="资料清单是空的，没有列出任何参考资料。",
            fix="补充资料",
        )
    ]
    prev = Drafted(
        cannot=False,
        text='{"id": "draft-prev"}',
        report=Report(findings=[*warnings, *errors]),
    )

    msgs = messages("选租房", previous=prev)
    user_text = msgs[1].content

    assert '{"id": "draft-prev"}' in user_text
    assert "第 0 条缺失定义" in user_text
    assert "第 49 条缺失定义" in user_text
    assert "第 50 条缺失定义" not in user_text
    assert "P905" not in user_text
    assert "资料清单是空的" not in user_text


# ---------- settle: D1-D4 ----------


def test_settle_overwrites_identity_author_and_strips_sources_and_quotes() -> None:
    data = _sample_problem_dict()
    data["id"] = "someone-elses-id"
    data["version"] = 99
    data["authoring"] = {"author": "某权威研究所", "created": "2020-01-01"}
    data["sources"] = [
        {
            "id": "s1",
            "title": "虚构统计报告",
            "url": "https://example.com/fake",
            "publisher": "虚构机构",
            "accessed": "2026-01-01",
        }
    ]
    data["criteria"][0]["input"]["bad"]["basis"]["quotes"] = [
        {"source": "s1", "text": "虚构引文 1"}
    ]
    data["criteria"][0]["input"]["good"]["basis"]["quotes"] = [
        {"source": "s1", "text": "虚构引文 2"}
    ]
    data["criteria"][0]["input"]["typical"]["basis"]["quotes"] = [
        {"source": "s1", "text": "虚构引文 3"}
    ]

    reply = f"```json\n{json.dumps(data, ensure_ascii=False)}\n```"
    result = settle(reply, model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)

    assert result.cannot is False
    assert result.text is not None
    assert result.report is not None
    assert result.report.ok is True
    assert [w.rule for w in result.report.warnings] == ["P905"]

    stamped = json.loads(result.text)
    assert stamped["id"] == "llm-2026-12-04-a1b2c3"
    assert stamped["version"] == 1
    assert stamped["authoring"]["author"] == "语言模型应用内起草（gpt-4o）"
    assert stamped["authoring"]["created"] == "2026-12-04"
    assert stamped["sources"] == []
    for key in ("bad", "good", "typical"):
        assert "quotes" not in stamped["criteria"][0]["input"][key]["basis"]


@pytest.mark.parametrize(
    ("model_name", "expected_author"),
    [
        ("  qwen-max  ", "语言模型应用内起草（qwen-max）"),
        ("", "语言模型应用内起草"),
        ("   ", "语言模型应用内起草"),
        ("bad\nmodel", "语言模型应用内起草"),
        ("bad\rmodel", "语言模型应用内起草"),
        ("bad\x00model", "语言模型应用内起草"),
        ("bad\u202emodel", "语言模型应用内起草"),
        ("bad\ud800model", "语言模型应用内起草"),
        ("m" * 90, "语言模型应用内起草"),
        ("m" * 89, f"语言模型应用内起草（{'m' * 89}）"),
    ],
)
def test_settle_sanitizes_model_name_for_author(model_name: str, expected_author: str) -> None:
    data = _sample_problem_dict()
    result = settle(
        json.dumps(data, ensure_ascii=False),
        model_name=model_name,
        today=_TODAY,
        suffix=_SUFFIX,
    )
    assert result.text is not None
    assert result.report is not None and result.report.ok
    stamped = json.loads(result.text)
    assert stamped["authoring"]["author"] == expected_author
    assert len(stamped["authoring"]["author"]) <= limits.TEXTS["Authoring.author"].max_len


def test_settle_cannot_returns_cannot_true() -> None:
    result = settle(
        '<think>不是选择</think>\n```json\n{"cannot": true}\n```',
        model_name="gpt-4o",
        today=_TODAY,
        suffix=_SUFFIX,
    )
    assert result == Drafted(cannot=True, text=None, report=None)


def test_settle_cannot_1_or_extra_key_is_not_treated_as_cannot() -> None:
    for payload in ('{"cannot": 1}', '{"cannot": true, "extra": 1}'):
        result = settle(payload, model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)
        assert result.cannot is False
        assert result.report is not None and not result.report.ok


def test_settle_preserves_reading_phase_duplicate_keys_and_nan_errors() -> None:
    dup_json = '{"id": "a", "id": "b"}'
    dup_result = settle(dup_json, model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)
    assert dup_result.cannot is False
    assert dup_result.text == dup_json
    assert dup_result.report is not None
    assert any(f.rule == "P005" for f in dup_result.report.errors)

    nan_json = '{"value": NaN}'
    nan_result = settle(nan_json, model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)
    assert nan_result.cannot is False
    assert nan_result.text == nan_json
    assert nan_result.report is not None
    assert any(f.rule == "P003" for f in nan_result.report.errors)


def test_settle_bad_shape_does_not_crash_d2_d3() -> None:
    result = settle(
        '{"authoring": "not-a-dict", "criteria": ["not-a-dict"]}',
        model_name="gpt-4o",
        today=_TODAY,
        suffix=_SUFFIX,
    )
    assert result.cannot is False
    assert result.report is not None
    assert not result.report.ok


def test_settle_rejects_reply_without_json_object() -> None:
    with pytest.raises(OutputRejected) as caught:
        settle("我没有写出 JSON", model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)
    assert caught.value.rule == "R1"


def test_drafted_problem_when_instantiated_keeps_all_anchors_unconfirmed() -> None:
    data = _sample_problem_dict()
    drafted = settle(
        json.dumps(data, ensure_ascii=False),
        model_name="gpt-4o",
        today=_TODAY,
        suffix=_SUFFIX,
    )
    assert drafted.text is not None
    problem, report = load_bytes(drafted.text.encode("utf-8"))
    assert problem is not None and report.ok

    decision_draft = instantiate(problem, "a" * 64, ["房子甲", "房子乙"])
    rent = decision_draft.criteria[0]
    light = decision_draft.criteria[1]
    assert rent.anchors is not None
    assert rent.anchors.bad.origin == "problem"
    assert rent.anchors.bad.state == "unconfirmed"
    assert rent.anchors.good.origin == "problem"
    assert rent.anchors.good.state == "unconfirmed"
    assert light.level_order is not None
    assert light.level_order.origin == "problem"
    assert light.level_order.state == "unconfirmed"


# ---------- draft: single-call orchestration & server-recomputed previous ----------


def test_draft_makes_single_call_even_when_checker_reports_errors() -> None:
    client = _FakeClient(['{"id": "bad"}', json.dumps(_sample_problem_dict(), ensure_ascii=False)])
    result = draft(
        client,
        "租房",
        previous=None,
        model_name="gpt-4o",
        today=_TODAY,
        suffix=_SUFFIX,
        deadline=240.0,
    )
    assert len(client.calls) == 1
    assert client.calls[0][1] == 240.0
    assert result.report is not None and not result.report.ok


def test_draft_recomputes_previous_findings_without_warnings() -> None:
    bad_prev = _sample_problem_dict()
    bad_prev["title"] = ""  # triggers P301 error, plus P905 warning after D3 strips sources
    client = _FakeClient([json.dumps(_sample_problem_dict(), ensure_ascii=False)])

    result = draft(
        client,
        "租房",
        previous=json.dumps(bad_prev, ensure_ascii=False),
        model_name="gpt-4o",
        today=_TODAY,
        suffix=_SUFFIX,
        deadline=240.0,
    )
    assert result.report is not None and result.report.ok
    user_text = client.calls[0][0][1].content
    assert "P301" in user_text
    assert "P905" not in user_text
    assert "资料清单是空的" not in user_text


def test_draft_wraps_non_json_previous_without_crashing() -> None:
    client = _FakeClient([json.dumps(_sample_problem_dict(), ensure_ascii=False)])
    result = draft(
        client,
        "租房",
        previous="不是 JSON 的上一稿",
        model_name="gpt-4o",
        today=_TODAY,
        suffix=_SUFFIX,
        deadline=240.0,
    )
    assert result.report is not None and result.report.ok
    sent_text = "\n".join(m.content for m in client.calls[0][0])
    assert "不是 JSON 的上一稿" in sent_text
    assert "P003" in sent_text


# ---------- a reply whose object will not read is a draft with errors, not a refusal ----------


@pytest.mark.parametrize(
    "reply",
    [
        '{"id": "a", "title": "x",}',  # trailing comma
        '{"id": "a", // a comment\n "title": "x"}',
        '{"id": "a", "title": "x"',  # cut off
        "```json\n{'id': 'a'}\n```",  # single quotes
    ],
)
def test_settle_turns_an_unreadable_object_into_a_draft_with_findings(reply: str) -> None:
    result = settle(reply, model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)
    assert result.cannot is False
    assert result.text is not None and result.text.startswith("{")
    assert result.report is not None and not result.report.ok
    assert any(f.rule == "P003" for f in result.report.errors)


def test_settle_still_refuses_a_reply_with_no_object_at_all() -> None:
    for reply in ("我没有写出 JSON", "<think>想一想 {</think>"):
        with pytest.raises(OutputRejected) as caught:
            settle(reply, model_name="gpt-4o", today=_TODAY, suffix=_SUFFIX)
        assert caught.value.rule == "R1"


def test_a_previous_draft_too_large_to_send_is_refused() -> None:
    client = _FakeClient([json.dumps(_sample_problem_dict(), ensure_ascii=False)])
    too_big = "{" + "字" * (limits.MAX_BYTES // 3 + 10)
    with pytest.raises(OutputRejected) as caught:
        draft(
            client,
            "租房",
            previous=too_big,
            model_name="gpt-4o",
            today=_TODAY,
            suffix=_SUFFIX,
            deadline=240.0,
        )
    assert caught.value.rule == "R1"
    assert client.calls == []


def test_lone_surrogate_in_previous_or_reply_is_rejected_without_unicode_error() -> None:
    client = _FakeClient([json.dumps(_sample_problem_dict(), ensure_ascii=False)])
    with pytest.raises(OutputRejected) as caught:
        draft(
            client,
            "租房",
            previous="\ud800",
            model_name="gpt-4o",
            today=_TODAY,
            suffix=_SUFFIX,
            deadline=240.0,
        )
    assert caught.value.rule == "R2"
    assert client.calls == []
