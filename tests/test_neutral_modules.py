"""The shared modules the choice model draws on, and that the other models will."""

import numpy as np
import pytest

import quanheng
from quanheng import patch, robustness, text
from quanheng import whatif as whatif_module
from quanheng.choice import evaluate as choice_evaluate
from quanheng.choice import explain as choice_explain
from quanheng.choice import info_value as choice_info_value
from quanheng.choice import result as choice_result
from quanheng.choice import solve as choice_solve


def test_old_import_paths_are_the_same_objects() -> None:
    assert choice_result.Thresholds is robustness.Thresholds
    assert choice_result.Meta is robustness.Meta
    assert choice_result.InfoValue is robustness.InfoValue
    assert choice_info_value.InfoValue is robustness.InfoValue
    assert choice_info_value.BINS == robustness.BINS
    assert choice_evaluate.MIN_SAMPLES == robustness.MIN_SAMPLES == 100
    assert choice_evaluate.MAX_SAMPLES == robustness.MAX_SAMPLES == 1_000_000
    assert choice_solve.MARGIN_BINS == robustness.MARGIN_BINS == 20
    assert choice_solve._margin_histogram is robustness.margin_histogram
    assert choice_explain.Line is text.Line
    assert choice_explain.Section is text.Section
    assert choice_explain.fmt_number is text.fmt_number
    assert choice_explain.fmt_percent is text.fmt_percent
    assert choice_explain.verdict_percent is text.verdict_percent
    assert whatif_module.PatchOp is patch.PatchOp
    assert whatif_module.Change is patch.Change


def test_make_meta_says_what_the_result_was_computed_with() -> None:
    meta = robustness.make_meta(7, 1_000, robustness.Thresholds())
    assert (meta.seed, meta.samples, meta.engine_version) == (7, 1_000, quanheng.__version__)
    assert meta.thresholds == robustness.Thresholds()


@pytest.mark.parametrize(
    ("rate", "level"),
    [(0.95, "clear"), (0.9, "clear"), (0.8, "leaning"), (0.7, "leaning"), (0.6, "toss_up")],
)
def test_verdict_level_follows_the_thresholds(rate: float, level: str) -> None:
    assert robustness.verdict_level(rate, robustness.Thresholds()) == level


def test_std_error_is_the_error_of_a_share() -> None:
    assert robustness.std_error(0.5, 10_000) == pytest.approx(0.005)
    assert robustness.std_error(1.0, 100) == 0.0


@pytest.mark.parametrize("value", [0.0, 3.0, 1e15, -1e15, 2.0**48, -(2.0**49)])
def test_a_margin_that_is_the_same_everywhere_is_still_counted(value: float) -> None:
    diff = np.full(500, value)
    counts, edges = robustness.margin_histogram(diff)
    assert len(counts) == robustness.MARGIN_BINS
    assert int(counts.sum()) == 500
    assert np.all(np.isfinite(edges))
    assert np.all(np.diff(edges) > 0)


@pytest.mark.parametrize("value", [1e15, -1e15, 2.0**48 + 1])
def test_a_margin_that_differs_by_rounding_noise_only_is_still_counted(value: float) -> None:
    diff = value + np.arange(300) * np.spacing(abs(value))
    counts, edges = robustness.margin_histogram(diff)
    assert int(counts.sum()) == 300
    assert np.all(np.diff(edges) > 0)


def test_an_ordinary_margin_keeps_the_plain_histogram() -> None:
    diff = np.linspace(-1.0, 2.0, 200)
    counts, edges = robustness.margin_histogram(diff)
    expected_counts, expected_edges = np.histogram(diff, bins=robustness.MARGIN_BINS)
    assert counts.tolist() == expected_counts.tolist()
    assert edges.tolist() == expected_edges.tolist()


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (39375.4, "39,375"),
        (1000.0, "1,000"),
        (-2400.6, "-2,401"),
        (922.46, "922.5"),
        (0.0, "0"),
        (-0.0, "0"),
        (12.0, "12"),
    ],
)
def test_money_is_written_in_whole_units_from_a_thousand_up(value: float, shown: str) -> None:
    assert text.fmt_money(value) == shown


@pytest.mark.parametrize(
    ("p", "shown"),
    [(0.3989, "39.89%"), (0.225, "22.5%"), (0.15, "15%"), (1.0, "100%"), (0.0, "0%")],
)
def test_rates_are_written_as_percentages(p: float, shown: str) -> None:
    assert text.fmt_rate(p) == shown


def test_format_numbers_writes_values_ranges_and_three_point_estimates() -> None:
    assert text.format_numbers([5.0], text.fmt_money) == "5"
    assert text.format_numbers([3000.0, 8000.0], text.fmt_money) == "3,000–8,000"
    assert (
        text.format_numbers([1000.0, 2000.0, 6000.0], text.fmt_money) == "1,000–6,000，最可能 2,000"
    )
