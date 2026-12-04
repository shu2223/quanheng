"""The sentences of a timing explanation (design 6.5, 7, 9.1): verdicts, sections, wording."""

import re
from typing import Any

import pytest
from timing_support import EXAMPLE, FLIGHT, make

from quanheng.patch import PatchOp
from quanheng.timing import zh
from quanheng.timing.explain import (
    explain_timing,
    explain_timing_sections,
    explain_timing_whatif,
    explain_timing_whatif_sections,
    verdict_line,
)
from quanheng.timing.model import TimingModel
from quanheng.timing.result import (
    TimingResult,
    TimingTerm,
    TimingTippingPoint,
    TimingVerdict,
    TimingWarning,
)
from quanheng.timing.solve import solve_timing
from quanheng.timing.whatif import compare_timing

SAMPLES = 2_000
FLIGHT_BODY = {k: v for k, v in FLIGHT.items() if k not in ("kind", "schema_version")}


def flight() -> TimingModel:
    return make(**FLIGHT_BODY)


def with_verdict(result: TimingResult, **fields: Any) -> TimingResult:
    verdict = result.verdict.model_copy(update=fields)
    return result.model_copy(update={"verdict": TimingVerdict.model_validate(verdict.model_dump())})


@pytest.fixture(scope="module")
def solved() -> tuple[TimingModel, TimingResult]:
    model = flight()
    return model, solve_timing(model, samples=SAMPLES, seed=0)


def test_the_verdict_has_five_shapes(solved: tuple[TimingModel, TimingResult]):
    model, result = solved
    names = {"now": model.now.name, "wait": model.wait_name}
    for level, label in (("clear", "明确"), ("leaning", "倾向"), ("toss_up", "难分高下")):
        for winner in ("now", "wait"):
            line = verdict_line(model, with_verdict(result, level=level, winner=winner))
            assert line.startswith(label), line
            assert names[winner] in line and "组" in line and "±" in line

    toss_equal = verdict_line(model, with_verdict(result, level="toss_up", winner=None))
    assert "难分高下" in toss_equal and names["now"] in toss_equal and names["wait"] in toss_equal

    for winner in ("now", "wait"):
        fixed = verdict_line(model, with_verdict(result, level="fixed", winner=winner))
        assert fixed.startswith("按你填的数 ") and names[winner] in fixed
        assert "每一组算出来都一样" in fixed and "±" not in fixed

    same = verdict_line(model, with_verdict(result, level="fixed", winner=None))
    assert same == "按你填的数 一样划算　按这些数算，现在买 和 等到 12 月 20 日 的期望成本相同"


def test_the_two_ways_of_saying_how_many_are_kept_apart():
    """A 组 is one draw of the ranges; a 可能 is what may happen later."""
    for number, text in vars(zh).items():
        if isinstance(text, str) and not number.startswith("_"):
            assert "情况" not in text, number
    verdicts = [v for n, v in vars(zh).items() if n.startswith("VERDICT") and isinstance(v, str)]
    assert verdicts
    assert all("可能" not in v for v in verdicts)


def test_neither_word_is_in_any_sentence_of_a_verdict_or_the_text(
    solved: tuple[TimingModel, TimingResult],
):
    model, result = solved
    lines = []
    for level in ("clear", "leaning", "toss_up", "fixed"):
        for winner in ("now", "wait", None):
            lines.append(verdict_line(model, with_verdict(result, level=level, winner=winner)))
    assert all("可能" not in line and "情况" not in line for line in lines)
    text = explain_timing(model, result)
    assert "情况" not in text
    assert "可能" not in text.splitlines()[1]


def test_the_text_is_built_from_the_sections(solved: tuple[TimingModel, TimingResult]):
    model, result = solved
    sections = explain_timing_sections(model, result)
    text = explain_timing(model, result)
    assert text.splitlines()[0] == model.title
    assert text.splitlines()[1] == sections.verdict
    assert sections.reminder in text and sections.meta in text
    assert text == explain_timing(model, result)


def test_the_outcomes_leave_out_what_cannot_happen():
    model = make(rise=None, unavailable=None, drop={"probability": 0.0, "size": 5000})
    result = solve_timing(model, samples=SAMPLES, seed=0)
    sections = explain_timing_sections(model, result)
    shown = {row.outcome for row in sections.outcomes.rows}
    assert "drop" not in shown and {"plan_change", "unchanged"} <= shown
    assert any(o.outcome == "drop" and o.probability == 0 for o in result.outcomes)
    assert "价格降了" not in explain_timing(model, result)


def test_with_no_uncertainty_the_point_estimate_reminder_is_left_out():
    model = make()
    result = solve_timing(model, samples=SAMPLES, seed=0)
    codes = [w.code for w in result.warnings]
    assert "no_uncertainty" in codes and "point_estimate" in codes
    sections = explain_timing_sections(model, result)
    assert sections.caveats == [zh.NO_UNCERTAINTY]
    assert "确定值" not in explain_timing(model, result)


def test_point_estimates_are_named_when_there_is_other_uncertainty(
    solved: tuple[TimingModel, TimingResult],
):
    model, result = solved
    sections = explain_timing_sections(model, result)
    assert sections.caveats == []
    mixed = make(**{**FLIGHT_BODY, "plan_change": {"probability": 0.1, "loss": 8000}})
    result = solve_timing(mixed, samples=SAMPLES, seed=0)
    caveats = explain_timing_sections(mixed, result).caveats
    assert len(caveats) == 1 and "计划有变的概率" in caveats[0] and "确定值" in caveats[0]


def test_when_the_mean_disagrees_the_verdict_says_so(solved: tuple[TimingModel, TimingResult]):
    model, result = solved
    odd = result.model_copy(update={"warnings": [TimingWarning(code="mean_disagrees")]})
    caveats = explain_timing_sections(model, odd).caveats
    assert len(caveats) == 1
    other = model.wait_name if odd.verdict.winner == "now" else model.now.name
    assert other in caveats[0] and "整体平均" in caveats[0]


def test_the_why_lines_are_signed_for_the_leader_and_ordered_by_size(
    solved: tuple[TimingModel, TimingResult],
):
    model, result = solved
    assert result.verdict.winner == "now"
    why = explain_timing_sections(model, result).why
    assert why is not None
    assert "为什么是 现在买" in why.title
    values = [line.value for line in why.lines]
    assert values == sorted(values, key=abs, reverse=True)
    for line in why.lines:
        assert line.text[0] == ("+" if line.value > 0 else "-")
    by_term = {t.term: t.value for t in result.terms}
    for line in why.lines:  # waiting's terms read the other way for a verdict for buying now
        assert line.value == pytest.approx(-by_term[line.term])

    waiter = with_verdict(result, winner="wait")
    flipped = explain_timing_sections(model, waiter).why
    assert flipped is not None
    for line in flipped.lines:
        assert line.value == pytest.approx(by_term[line.term])

    no_winner = with_verdict(result, level="toss_up", winner=None)
    assert explain_timing_sections(model, no_winner).why is None
    assert explain_timing_sections(model, no_winner).tipping is None
    assert explain_timing_sections(model, no_winner).info is None


def test_terms_below_the_tie_tolerance_are_left_out(solved: tuple[TimingModel, TimingResult]):
    model, result = solved
    tiny = result.model_copy(
        update={"terms": [TimingTerm(term="drop", value=1e-12), *result.terms[1:]]}
    )
    why = explain_timing_sections(model, tiny).why
    assert why is not None and "drop" not in [line.term for line in why.lines]


def point(**fields: Any) -> TimingTippingPoint:
    base: dict[str, Any] = {
        "target": "rise.size",
        "current": 0.125,
        "flips_at": 0.07405,
        "until": None,
        "new_leader": "wait",
        "within_stated_range": False,
        "search_low": 0.0,
        "search_high": 1.0,
    }
    return TimingTippingPoint.model_validate(base | fields)


def tipping_lines(model: TimingModel, result: TimingResult, *points: TimingTippingPoint):
    section = explain_timing_sections(
        model, result.model_copy(update={"tipping_points": list(points)})
    ).tipping
    assert section is not None
    return section


def test_tipping_points_are_said_beyond_between_and_at_the_current_value(
    solved: tuple[TimingModel, TimingResult],
):
    model, result = solved
    beyond = tipping_lines(model, result, point())
    assert beyond.items[0].text == "涨价的幅度低于现价的 7.405%（你填的是现价的 5%–20%）"
    above = tipping_lines(model, result, point(flips_at=0.4)).items[0].text
    assert above.startswith("涨价的幅度高于现价的 40%")
    between = tipping_lines(model, result, point(until=0.3)).items[0].text
    assert between.startswith("涨价的幅度在 现价的 7.405% 到 现价的 30% 之间")
    at_current = tipping_lines(model, result, point(flips_at=0.125)).items[0].text
    assert at_current.startswith("如果涨价的幅度确定就是现价的 12.5%")
    assert "你填数的平均" not in at_current and "你填的数的平均" in at_current


def test_a_waiting_cost_left_out_is_said_not_filled_in():
    model = make(wait=None)
    result = solve_timing(model, samples=SAMPLES, seed=0)
    flips = point(target="wait.cost", current=0.0, flips_at=1200.0)
    section = explain_timing_sections(
        model, result.model_copy(update={"tipping_points": [flips]})
    ).tipping
    assert section is not None
    assert "你没有填，按 0 算" in section.items[0].text
    info = {i.target: i for i in explain_timing_sections(model, result).inputs}
    assert info["wait.cost"].stated == "没有填，按 0 算"
    assert info["wait.cost"].kind == "money"


def test_the_inputs_are_told_by_kind_and_as_stated(solved: tuple[TimingModel, TimingResult]):
    model, result = solved
    info = {i.target: i for i in explain_timing_sections(model, result).inputs}
    assert list(info) == model.inputs()
    assert info["now.price"].kind == "money" and info["now.price"].stated == "42,000 日元"
    assert info["drop.probability"].kind == "probability"
    assert info["drop.probability"].stated == "15%–35%"
    assert info["rise.size"].kind == "ratio" and info["rise.size"].stated == "现价的 5%–20%"
    assert info["plan_change.loss"].stated == "8,000 日元"
    assert info["unavailable.cost"].stated == "55,000 日元–70,000 日元"
    assert all(i.name for i in info.values())


def test_the_whatif_says_flipped_changed_or_not_flipped():
    model = flight()
    flipped = compare_timing(
        model, [PatchOp(target="rise.size", op="scale", value=0.1)], samples=SAMPLES
    )
    sections = explain_timing_whatif_sections(model, flipped)
    assert sections.flipped == "结论翻转了。"
    assert sections.changes == ["涨价的幅度：现价的 5%–20% → 现价的 0.5%–2%"]
    assert sections.before.startswith("倾向 现在买")

    steady = compare_timing(
        model, [PatchOp(target="now.price", op="shift", value=1.0)], samples=SAMPLES
    )
    assert explain_timing_whatif_sections(model, steady).flipped == "结论没有翻转。"

    result = steady.after
    gone = with_verdict(result, level="toss_up", winner=None)
    lost = steady.model_copy(update={"after": gone})
    assert explain_timing_whatif_sections(model, lost).flipped == "结论变了。"
    text = explain_timing_whatif(model, flipped)
    assert "结论翻转了。" in text.splitlines()
    assert "情况" not in text


def test_the_whatif_notes_what_is_new_and_a_range_made_exact():
    model = flight()
    exact = compare_timing(
        model, [PatchOp(target="rise.size", op="set", value=0.1)], samples=SAMPLES
    )
    sections = explain_timing_whatif_sections(model, exact)
    assert zh.WHATIF_NOW_FIXED.format(name="涨价的幅度") in sections.notes

    loud = compare_timing(
        make(unavailable={"probability": 0.05, "cost": [60000, 70000]}),
        [PatchOp(target="unavailable.cost", op="set", value=30000.0)],
        samples=SAMPLES,
    )
    notes = explain_timing_whatif_sections(make(), loud).notes
    assert any(n.startswith("改完之后新出现的提醒：") and "买不到时的花费" in n for n in notes)


def test_input_wording_of_the_example_stays_free_of_the_banned_word():
    model = TimingModel.model_validate(EXAMPLE)
    text = explain_timing(model, solve_timing(model, samples=SAMPLES, seed=0))
    assert not re.search("情况", text)
