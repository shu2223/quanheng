"""The structured explanation the interface shows, and its agreement with the text one."""

from quanheng.choice.explain import (
    explain_choice,
    explain_sections,
    explain_whatif,
    explain_whatif_sections,
)
from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.whatif import PatchOp, compare


def test_sections_carry_every_sentence_of_the_text(rent_model):
    result = solve_choice(rent_model)
    e = explain_sections(rent_model, result)
    text = explain_choice(rent_model, result)
    sentences = [e.title, e.verdict, e.reminder, *e.feasibility, e.meta, *e.notes]
    assert e.why is not None and e.tipping is not None and e.info is not None
    sentences += [e.why.title, e.tipping.title, e.info.title, e.assumptions.title]
    sentences += [line.text for line in [*e.tipping.items, *e.info.items]]
    sentences += [*e.tipping.notes, *e.info.notes, *e.assumptions.notes]
    for sentence in sentences:
        assert sentence in text


def test_why_lines_are_the_leader_minus_runner_up_sorted_by_size(rent_model):
    result = solve_choice(rent_model)
    e = explain_sections(rent_model, result)
    assert e.why is not None
    lead, second = result.verdict.winner, result.verdict.runner_up
    assert lead == "a" and second == "b"
    for line in e.why.lines:
        expected = (
            result.contributions[lead][line.criterion]
            - result.contributions[second][line.criterion]
        )
        assert line.diff == expected
        assert line.text == f"{expected:+.2f}"
    sizes = [abs(line.diff) for line in e.why.lines]
    assert sizes == sorted(sizes, reverse=True)
    assert e.why.lines[0].name == "通勤"


def test_tipping_and_info_items_name_their_inputs(rent_model):
    result = solve_choice(rent_model)
    e = explain_sections(rent_model, result)
    assert e.tipping is not None and e.info is not None
    flips = [t.target for t in result.tipping_points if t.flips_at is not None]
    assert [line.target for line in e.tipping.items] == flips[: len(e.tipping.items)]
    assert [line.target for line in e.info.items] == [i.target for i in result.info_values][:3]
    assert e.tipping.items[0].text.startswith('"通勤"的权重')


def test_infeasible_has_gaps_and_no_why(hand_model):
    data = hand_model.model_dump()
    data["constraints"] = [{"criterion": "rent", "op": "<=", "threshold": 50000}]
    m = ChoiceModel.model_validate(data)
    e = explain_sections(m, solve_choice(m))
    assert e.why is None and e.tipping is None and e.info is None
    assert e.gaps is not None
    assert [line.target for line in e.gaps.items] == ["constraints.0.threshold"]
    assert e.gaps.items[0].text == '"房租" <= 50,000：最接近的是 B，还差 10,000 日元/月'


def test_whatif_sections_match_the_text(hand_model):
    w = compare(hand_model, [PatchOp(target="scores.a.rent", op="scale", value=1.2)])
    e = explain_whatif_sections(hand_model, w)
    text = explain_whatif(hand_model, w)
    assert e.changes == ['A 的"房租"：70,000 → 84,000']
    for sentence in [*e.changes, e.before, e.after, e.flipped]:
        assert sentence in text
