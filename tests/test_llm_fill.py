import json
from collections.abc import Sequence

import pytest

from quanheng.choice.draft import DraftExact, DraftQuantity, to_model
from quanheng.choice.model import ByUser, Criterion
from quanheng.choice.solve import solve_choice
from quanheng.errors import InstantiateError, UnconfirmedInputError
from quanheng.llm.chat import Message
from quanheng.llm.errors import OutputRejected, Unreachable
from quanheng.llm.fill import Found, FoundCell, SubmittedCell, fill, messages, recheck, settle
from quanheng.llm.zh import fill as zh_fill
from quanheng.problem.instantiate import instantiate
from quanheng.problem.model import (
    Anchor,
    Authoring,
    Basis,
    Dependency,
    Excluded,
    Level,
    LevelsInput,
    NumberInput,
    Options,
    ProblemFile,
    Quote,
    Scope,
    Source,
    Typical,
)
from quanheng.problem.model import (
    Constraint as ProblemConstraint,
)
from quanheng.problem.model import (
    Criterion as ProblemCriterion,
)
from quanheng.quantity import Exact, LlmInferred, Quoted, Range


def _problem() -> ProblemFile:
    return ProblemFile(
        kind="problem",
        spec_version="1.0",
        model="choice",
        id="rent-test",
        version=1,
        language="zh-CN",
        title="SECRET_TITLE_DO_NOT_SEND",
        summary="SECRET_SUMMARY_DO_NOT_SEND",
        scope=Scope(
            applies_to=["SECRET_APPLIES_TO"],
            not_for=["SECRET_NOT_FOR"],
            assumptions=["SECRET_ASSUMPTION"],
        ),
        authoring=Authoring(author="SECRET_AUTHOR", created="2026-12-01"),
        sources=[
            Source(
                id="s1",
                title="SECRET_SOURCE_TITLE",
                url="https://example.com/secret",
                publisher="SECRET_PUBLISHER",
                accessed="2026-12-01",
            )
        ],
        options=Options(noun="租房候选", guidance="按小区或代号填写"),
        criteria=[
            ProblemCriterion(
                id="rent",
                name="月租",
                definition="每月付给房东的钱",
                why="SECRET_WHY_RENT",
                how_to_get="看合同价格",
                input=NumberInput(
                    type="number",
                    unit="元/月",
                    bad=Anchor(
                        value=12000,
                        basis=Basis(
                            reason="SECRET_BAD_REASON",
                            quotes=[Quote(source="s1", text="SECRET_QUOTE_BAD")],
                        ),
                    ),
                    good=Anchor(
                        value=5000,
                        basis=Basis(
                            reason="SECRET_GOOD_REASON",
                            quotes=[Quote(source="s1", text="SECRET_QUOTE_GOOD")],
                        ),
                    ),
                    typical=Typical(
                        low=4000,
                        high=15000,
                        basis=Basis(
                            reason="SECRET_TYPICAL_REASON",
                            quotes=[Quote(source="s1", text="SECRET_QUOTE_TYPICAL")],
                        ),
                    ),
                ),
            ),
            ProblemCriterion(
                id="commute",
                name="通勤",
                definition="单程到公司的分钟数",
                why="SECRET_WHY_COMMUTE",
                how_to_get="查地图耗时",
                input=NumberInput(
                    type="number",
                    unit="分钟",
                    bad=Anchor(value=90, basis=Basis(reason="SECRET_COMMUTE_BAD")),
                    good=Anchor(value=20, basis=Basis(reason="SECRET_COMMUTE_GOOD")),
                ),
            ),
            ProblemCriterion(
                id="light",
                name="SECRET_LEVEL_CRITERION_NAME",
                definition="SECRET_LEVEL_DEF",
                why="SECRET_LEVEL_WHY",
                how_to_get="SECRET_LEVEL_HOW",
                input=LevelsInput(
                    type="levels",
                    levels=[
                        Level(
                            id="dark",
                            label="SECRET_LEVEL_DARK",
                            description="SECRET_LEVEL_DESC",
                        ),
                        Level(id="bright", label="SECRET_LEVEL_BRIGHT"),
                    ],
                ),
            ),
        ],
        constraints=[
            ProblemConstraint(
                criterion="rent",
                op="<=",
                prompt="SECRET_CONSTRAINT_PROMPT",
                reason="SECRET_CONSTRAINT_REASON",
            )
        ],
        dependencies=[Dependency(criteria=["rent", "commute"], note="SECRET_DEPENDENCY_NOTE")],
        excluded=[Excluded(name="SECRET_EXCLUDED", reason="SECRET_EXCLUDED_REASON")],
    )


class _FakeClient:
    def __init__(self, outcomes: list[str | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[tuple[list[Message], float]] = []

    def complete(self, messages: Sequence[Message], *, deadline: float) -> str:
        self.calls.append((list(messages), deadline))
        item = self._outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


# ---------- messages: what is sent and what is withheld ----------


def test_messages_send_only_text_options_guidance_and_numeric_criteria() -> None:
    problem = _problem()
    text = "甲公寓月租 7.8 万，乙公寓通勤 30 分钟。"
    msgs = messages(text, problem)
    full = "\n".join(m.content for m in msgs)

    # Required pieces
    assert text in full
    assert "租房候选" in full
    assert "按小区或代号填写" in full
    assert "rent" in full and "月租" in full and "元/月" in full
    assert "每月付给房东的钱" in full and "看合同价格" in full
    assert "commute" in full and "通勤" in full and "分钟" in full
    assert "单程到公司的分钟数" in full and "查地图耗时" in full

    # Must NOT send anything else
    for forbidden in (
        "SECRET_",
        "light",
        "dark",
        "bright",
        "12000",
        "5000",
        "4000",
        "15000",
    ):
        assert forbidden not in full


def test_messages_include_rejection_note_on_retry() -> None:
    msgs = messages("描述", _problem(), rejected=OutputRejected("F1", zh_fill.REJECTED_CRITERION))
    full = "\n".join(m.content for m in msgs)
    assert "F1" in full
    assert zh_fill.REJECTED_CRITERION in full


# ---------- settle: F1 schema and structural checks ----------


@pytest.mark.parametrize(
    "payload",
    [
        {"options": [{"name": "甲"}, {"name": "乙"}], "cells": [], "extra": 1},
        {"options": [{"name": "甲", "extra": 1}, {"name": "乙"}], "cells": []},
        {"options": [{"name": "甲"}]},
        {"cells": []},
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": 7000},
                    "extra": 1,
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": True,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": 7000},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 2,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": 7000},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": -1,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": 7000},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "light",  # level criterion rejected
                    "value": {"kind": "exact", "value": 1},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "unknown",
                    "value": {"kind": "exact", "value": 1},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {"option": 0, "criterion": "rent", "value": {"kind": "exact", "value": 7000}},
                {"option": 0, "criterion": "rent", "value": {"kind": "exact", "value": 8000}},
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "rent",
                    "value": {"kind": "range", "low": 9000, "high": 7000},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "rent",
                    "value": {"kind": "three_point", "low": 7000, "mode": 9500, "high": 9000},
                }
            ],
        },
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": 1e16},
                }
            ],
        },
    ],
)
def test_settle_rejects_f1_violations(payload: dict[str, object]) -> None:
    text = "甲和乙两个候选。"
    with pytest.raises(OutputRejected) as caught:
        settle(json.dumps(payload, ensure_ascii=False), text, _problem())
    assert caught.value.rule == "F1"


# ---------- settle: F2 option filtering and index remapping ----------


def test_settle_drops_missing_invalid_duplicate_options_without_shifting_cells() -> None:
    text = "候选乙月租 6000 元，通勤 20 到 30 分钟；候选丙月租 8000 元。"
    payload = {
        "options": [
            {"name": "不存在的甲"},  # not in text -> dropped
            {"name": " "},  # fails option_name_problem -> dropped
            {"name": "候选乙"},  # kept -> index 0
            {"name": "候选乙"},  # duplicate -> dropped
            {"name": "候选丙"},  # kept -> index 1
        ],
        "cells": [
            {
                "option": 0,
                "criterion": "rent",
                "value": {"kind": "exact", "value": 5000},
                "quote": None,
            },
            {
                "option": 2,
                "criterion": "rent",
                "value": {"kind": "exact", "value": 6000},
                "quote": "候选乙月租 6000 元",
            },
            {
                "option": 2,
                "criterion": "commute",
                "value": {"kind": "range", "low": 20, "high": 30},
                "quote": "候选乙月租 6000 元，通勤 20 到 30 分钟",
            },
            {
                "option": 3,
                "criterion": "rent",
                "value": {"kind": "exact", "value": 9999},
                "quote": None,
            },
            {
                "option": 4,
                "criterion": "rent",
                "value": {"kind": "exact", "value": 8000},
                "quote": "候选丙月租 8000 元",
            },
        ],
    }

    found = settle(json.dumps(payload, ensure_ascii=False), text, _problem())
    assert found.options == ["候选乙", "候选丙"]
    assert len(found.cells) == 3
    assert found.cells[0] == FoundCell(
        option=0,
        found="候选乙",
        criterion="rent",
        value=Exact(value=6000),
        quote="候选乙月租 6000 元",
        source="quoted",
        reason=None,
    )
    assert found.cells[1] == FoundCell(
        option=0,
        found="候选乙",
        criterion="commute",
        value=Range(low=20, high=30),
        quote="候选乙月租 6000 元，通勤 20 到 30 分钟",
        source="quoted",
        reason=None,
    )
    assert found.cells[2] == FoundCell(
        option=1,
        found="候选丙",
        criterion="rent",
        value=Exact(value=8000),
        quote="候选丙月租 8000 元",
        source="quoted",
        reason=None,
    )


def test_settle_returns_empty_when_fewer_than_two_valid_options() -> None:
    text = "只有甲月租 6000 元。"
    payload = {
        "options": [{"name": "甲"}, {"name": "编造的乙"}],
        "cells": [
            {
                "option": 0,
                "criterion": "rent",
                "value": {"kind": "exact", "value": 6000},
                "quote": "只有甲月租 6000 元",
            }
        ],
    }
    found = settle(json.dumps(payload, ensure_ascii=False), text, _problem())
    assert found == Found(options=[], cells=[])


# ---------- settle: F3-F6 quote classification and downgrade reasons ----------


def test_settle_quoted_supports_ten_powers_and_three_point() -> None:
    text = "甲月租 7.8 万，通勤 20 到 40 分钟、通常 30 分钟；乙月租 6000 元。"
    payload = {
        "options": [{"name": "甲"}, {"name": "乙"}],
        "cells": [
            {
                "option": 0,
                "criterion": "rent",
                "value": {"kind": "exact", "value": 78000},
                "quote": "甲月租 7.8 万",
            },
            {
                "option": 0,
                "criterion": "commute",
                "value": {"kind": "three_point", "low": 20, "mode": 30, "high": 40},
                "quote": "甲月租 7.8 万，通勤 20 到 40 分钟、通常 30 分钟",
            },
        ],
    }
    found = settle(json.dumps(payload, ensure_ascii=False), text, _problem())
    assert all(c.source == "quoted" and c.reason is None for c in found.cells)
    assert found.cells[0].quote == "甲月租 7.8 万"


@pytest.mark.parametrize(
    ("quote", "value", "expected_reason"),
    [
        (None, {"kind": "exact", "value": 78000}, zh_fill.REASON_NO_QUOTE),
        ("   ", {"kind": "exact", "value": 78000}, zh_fill.REASON_NO_QUOTE),
        ("甲" + "很" * 200, {"kind": "exact", "value": 78000}, zh_fill.REASON_QUOTE_TOO_LONG),
        (
            "甲不在原文里的原句 78000",
            {"kind": "exact", "value": 78000},
            zh_fill.REASON_QUOTE_NOT_FOUND,
        ),
        ("月租 7.8 万", {"kind": "exact", "value": 78000}, zh_fill.REASON_OPTION_NOT_IN_QUOTE),
        ("甲通勤一个半小时", {"kind": "exact", "value": 90}, zh_fill.REASON_NUMBER_MISMATCH),
        ("甲月租 7.8 万", {"kind": "exact", "value": 50000}, zh_fill.REASON_NUMBER_MISMATCH),
        (
            "甲通勤一个半小时，20 到 30",
            {"kind": "range", "low": 20, "high": 90},
            zh_fill.REASON_NUMBER_MISMATCH,
        ),
    ],
)
def test_settle_downgrades_to_llm_inferred_with_fixed_reason(
    quote: str | None, value: dict[str, object], expected_reason: str
) -> None:
    long_chunk = "甲" + "很" * 200
    text = f"甲月租 7.8 万，乙也参与比较；甲通勤一个半小时，20 到 30；{long_chunk}"
    payload = {
        "options": [{"name": "甲"}, {"name": "乙"}],
        "cells": [
            {
                "option": 0,
                "criterion": "rent",
                "value": value,
                "quote": quote,
            }
        ],
    }
    found = settle(json.dumps(payload, ensure_ascii=False), text, _problem())
    assert len(found.cells) == 1
    cell = found.cells[0]
    assert cell.source == "llm_inferred"
    assert cell.quote is None
    assert cell.reason == expected_reason


# ---------- recheck: F7 ----------


def test_recheck_accepts_renamed_option_using_original_found_name() -> None:
    text = "旧名字月租 7.8 万，另一个月租 6000 元。"
    submitted = [
        SubmittedCell(
            option=0,
            found="旧名字",
            criterion="rent",
            value=Exact(value=78000),
            quote="旧名字月租 7.8 万",
        )
    ]
    checked = recheck(text, 2, submitted, _problem())
    assert len(checked) == 1
    assert checked[0].source == "quoted"
    assert checked[0].quote == "旧名字月租 7.8 万"
    assert checked[0].reason is None


def test_recheck_downgrades_tampered_found_not_in_text_or_empty() -> None:
    text = "甲月租 7.8 万，乙月租 6000 元。"
    submitted = [
        SubmittedCell(
            option=0,
            found="",
            criterion="rent",
            value=Exact(value=78000),
            quote="甲月租 7.8 万",
        ),
        SubmittedCell(
            option=1,
            found="未出现过",
            criterion="rent",
            value=Exact(value=6000),
            quote="乙月租 6000 元",
        ),
    ]
    checked = recheck(text, 2, submitted, _problem())
    assert all(c.source == "llm_inferred" and c.quote is None for c in checked)
    assert checked[0].reason == zh_fill.REASON_OPTION_NOT_IN_TEXT
    assert checked[1].reason == zh_fill.REASON_OPTION_NOT_IN_TEXT


@pytest.mark.parametrize(
    ("option_count", "bad_cells"),
    [
        (2, [SubmittedCell(option=2, found="甲", criterion="rent", value=Exact(value=1))]),
        (2, [SubmittedCell(option=-1, found="甲", criterion="rent", value=Exact(value=1))]),
        (2, [SubmittedCell(option=0, found="甲", criterion="light", value=Exact(value=1))]),
        (
            2,
            [
                SubmittedCell(option=0, found="甲", criterion="rent", value=Exact(value=1)),
                SubmittedCell(option=0, found="甲", criterion="rent", value=Exact(value=2)),
            ],
        ),
    ],
)
def test_recheck_raises_instantiate_error_on_f1_violations(
    option_count: int, bad_cells: list[SubmittedCell]
) -> None:
    with pytest.raises(InstantiateError):
        recheck("甲和乙", option_count, bad_cells, _problem())


def test_checked_cells_require_confirmation_before_engine_solves() -> None:
    problem = _problem()
    text = "甲月租 7.8 万，通勤 30 分钟；乙月租 6000 元，通勤大约一个小时。"
    checked = recheck(
        text,
        2,
        [
            SubmittedCell(
                option=0,
                found="甲",
                criterion="rent",
                value=Exact(value=78000),
                quote="甲月租 7.8 万",
            ),
            SubmittedCell(
                option=0,
                found="甲",
                criterion="commute",
                value=Exact(value=30),
                quote="甲月租 7.8 万，通勤 30 分钟",
            ),
            SubmittedCell(
                option=1,
                found="乙",
                criterion="rent",
                value=Exact(value=6000),
                quote="乙月租 6000 元",
            ),
            SubmittedCell(
                option=1,
                found="乙",
                criterion="commute",
                value=Exact(value=60),
                quote="乙月租 6000 元，通勤大约一个小时",
            ),
        ],
        problem,
    )

    draft_decision = instantiate(problem, "a" * 64, ["新名称甲", "新名称乙"])
    for cell in checked:
        opt_id = draft_decision.options[cell.option].id
        source = (
            Quoted(quote=cell.quote or "")
            if cell.source == "quoted"
            else LlmInferred(reason=cell.reason or "")
        )
        draft_decision.scores[opt_id][cell.criterion] = DraftQuantity(
            value=cell.value.model_dump(),
            unit=draft_decision.scores[opt_id][cell.criterion].unit,
            source=source,
            confirmed=False,
        )
    # Fill the level criterion as user_input so nothing is missing
    for opt in draft_decision.options:
        draft_decision.scores[opt.id]["light"] = DraftQuantity(
            value=DraftExact(value=0.0), level="dark", confirmed=True
        )
    # Confirm anchors to confirm both cells and anchors are checked; or leave anchors unconfirmed:
    model = to_model(draft_decision)
    with pytest.raises(UnconfirmedInputError) as caught:
        solve_choice(model, samples=100, seed=1)
    assert "scores.o1.rent" in caught.value.targets
    assert "scores.o2.commute" in caught.value.targets
    assert "criteria.rent.bad" in caught.value.targets

    # Even if anchors are user-confirmed, unconfirmed filled cells still block solve:
    confirmed_anchors: list[Criterion] = []
    for c in model.criteria:
        if c.anchors is not None:
            confirmed_anchors.append(
                c.model_copy(
                    update={
                        "anchors": c.anchors.model_copy(
                            update={"bad": ByUser(origin="user"), "good": ByUser(origin="user")}
                        )
                    }
                )
            )
        elif c.level_order is not None:
            confirmed_anchors.append(c.model_copy(update={"level_order": ByUser(origin="user")}))
    model_anchors_ok = model.model_copy(update={"criteria": confirmed_anchors})
    with pytest.raises(UnconfirmedInputError) as caught2:
        solve_choice(model_anchors_ok, samples=100, seed=1)
    assert set(caught2.value.targets) == {
        "scores.o1.rent",
        "scores.o1.commute",
        "scores.o2.rent",
        "scores.o2.commute",
    }


# ---------- fill: retry orchestration ----------


def test_fill_retries_once_on_output_rejected() -> None:
    text = "甲月租 7000 元，乙月租 8000 元。"
    good_reply = json.dumps(
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": 7000},
                    "quote": "甲月租 7000 元",
                }
            ],
        },
        ensure_ascii=False,
    )
    client = _FakeClient(["没有 JSON", good_reply])

    found = fill(client, text, _problem(), budget=120.0)
    assert len(client.calls) == 2
    assert client.calls[0][1] == 120.0
    assert 0 < client.calls[1][1] <= 120.0
    assert "R1" in "\n".join(m.content for m in client.calls[1][0])
    assert found.options == ["甲", "乙"]


def test_fill_stops_after_one_retry_and_never_retries_transport_error() -> None:
    client_reject = _FakeClient(["坏1", "坏2", "不该再调"])
    with pytest.raises(OutputRejected):
        fill(client_reject, "甲和乙", _problem(), budget=120.0)
    assert len(client_reject.calls) == 2

    client_err = _FakeClient([Unreachable("timeout")])
    with pytest.raises(Unreachable):
        fill(client_err, "甲和乙", _problem(), budget=120.0)
    assert len(client_err.calls) == 1


def test_negative_value_with_unsigned_quote_downgrades_to_inferred() -> None:
    text = "甲月租 7.8 万，乙也参与。"
    reply = json.dumps(
        {
            "options": [{"name": "甲"}, {"name": "乙"}],
            "cells": [
                {
                    "option": 0,
                    "criterion": "rent",
                    "value": {"kind": "exact", "value": -78000},
                    "quote": "甲月租 7.8 万",
                }
            ],
        },
        ensure_ascii=False,
    )
    found = settle(reply, text, _problem())
    assert len(found.cells) == 1
    assert found.cells[0].source == "llm_inferred"
    assert found.cells[0].reason == zh_fill.REASON_NUMBER_MISMATCH


def test_recheck_rejects_conflicting_found_names_and_downgrades_invalid_found() -> None:
    text = "甲月租 7000，乙通勤 30；" + ("长" * 45) + " 100"
    with pytest.raises(InstantiateError):
        recheck(
            text,
            2,
            [
                SubmittedCell(
                    option=0,
                    found="甲",
                    criterion="rent",
                    value=Exact(value=7000),
                    quote="甲月租 7000",
                ),
                SubmittedCell(
                    option=0,
                    found="乙",
                    criterion="commute",
                    value=Exact(value=30),
                    quote="乙通勤 30",
                ),
            ],
            _problem(),
        )

    long_found = "长" * 45
    checked = recheck(
        text,
        2,
        [
            SubmittedCell(
                option=0,
                found=long_found,
                criterion="rent",
                value=Exact(value=100),
                quote=f"{long_found} 100",
            )
        ],
        _problem(),
    )
    assert checked[0].source == "llm_inferred"
    assert checked[0].reason == zh_fill.REASON_OPTION_NOT_IN_TEXT


# ---------- F3: a number is "quoted" only when it reads from the quote ----------


def _one_cell(text: str, found: str, quote: str, value: dict[str, object]) -> FoundCell:
    payload = {
        "options": [{"name": found}, {"name": "乙"}],
        "cells": [{"option": 0, "criterion": "rent", "value": value, "quote": quote}],
    }
    found_cells = settle(json.dumps(payload, ensure_ascii=False), text, _problem()).cells
    assert len(found_cells) == 1
    return found_cells[0]


@pytest.mark.parametrize("wrong", [50_000, 500_000_000_000])
def test_a_wrong_power_of_ten_is_not_quoted(wrong: int) -> None:
    text = "公寓A 月租 5000 元，乙月租 6000 元"
    cell = _one_cell(text, "公寓A", "公寓A 月租 5000 元", {"kind": "exact", "value": wrong})
    assert cell.source == "llm_inferred" and cell.reason == zh_fill.REASON_NUMBER_MISMATCH


def test_a_dropped_minus_is_not_quoted_and_a_written_one_is() -> None:
    text = "基金A 亏损 -15%，乙持平"
    quote = "基金A 亏损 -15%"
    dropped = _one_cell(text, "基金A", quote, {"kind": "exact", "value": 15})
    assert dropped.source == "llm_inferred" and dropped.reason == zh_fill.REASON_NUMBER_MISMATCH
    kept = _one_cell(text, "基金A", quote, {"kind": "exact", "value": -15})
    assert kept.source == "quoted" and kept.reason is None


def test_a_number_in_the_option_name_is_not_the_cell_value() -> None:
    text = "2号线公寓月租 6000 元，乙月租 5000 元"
    quote = "2号线公寓月租 6000 元"
    wrong = _one_cell(text, "2号线公寓", quote, {"kind": "exact", "value": 2})
    assert wrong.source == "llm_inferred" and wrong.reason == zh_fill.REASON_NUMBER_MISMATCH
    right = _one_cell(text, "2号线公寓", quote, {"kind": "exact", "value": 6000})
    assert right.source == "quoted"
