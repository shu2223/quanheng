"""Tests for outlier detection, distillation invariants, instantiation, and CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from quanheng.choice.model import ChoiceModel
from quanheng.choice.solve import solve_choice
from quanheng.errors import InstantiateError, UnconfirmedInputError
from quanheng.market.check import load_bytes
from quanheng.market.distill import (
    MarketFilter,
    instantiate_choice_from_market,
    instantiate_timing_from_market,
    preview_listings,
    preview_price_series,
)
from quanheng.market.kit import kit_files
from quanheng.market.model import ListingsMarketPack, PriceSeriesMarketPack
from quanheng.timing.model import TimingModel
from quanheng.timing.solve import solve_timing


def _sample_listings() -> ListingsMarketPack:
    pack, report = load_bytes(kit_files()["examples/rent-listings-sample.market.json"])
    assert isinstance(pack, ListingsMarketPack) and report.ok
    return pack


def _sample_series() -> PriceSeriesMarketPack:
    pack, report = load_bytes(kit_files()["examples/flight-prices-sample.market.json"])
    assert isinstance(pack, PriceSeriesMarketPack) and report.ok
    return pack


def test_listings_outlier_detection_anchors_and_filters() -> None:
    pack = _sample_listings()
    preview = preview_listings(
        pack,
        exclude_outliers=True,
        filters=[MarketFilter(criterion="rent", op="<=", threshold=82000)],
    )
    assert preview.total_count == 12
    assert preview.outlier_count == 1
    assert preview.outliers[0].target == "h12"
    assert preview.active_count == 11
    rent_stat = next(s for s in preview.stats if s.id == "rent")
    assert rent_stat.bad > rent_stat.good
    assert rent_stat.min >= 66000
    area_stat = next(s for s in preview.stats if s.id == "area")
    assert area_stat.good > area_stat.bad
    matched_rents = [r.values["rent"] for r in preview.rows if r.matches_filters]
    assert all(r is not None and r <= 82000 for r in matched_rents)

    # Restoring outliers includes h12 back
    with_outliers = preview_listings(pack, exclude_outliers=False)
    assert with_outliers.active_count == 12
    assert next(s for s in with_outliers.stats if s.id == "rent").min == 100


def test_listings_instantiation_requires_confirmation_then_solves() -> None:
    pack = _sample_listings()
    draft = instantiate_choice_from_market(
        pack,
        selected_ids=["h01", "h03", "h05"],
        filters=[MarketFilter(criterion="rent", op="<=", threshold=85000)],
        carry_constraints=True,
    )
    model = ChoiceModel.model_validate(draft)
    assert len(model.unconfirmed_inputs()) == 9  # 3 options x 3 criteria
    with pytest.raises(UnconfirmedInputError):
        solve_choice(model, samples=200)

    for row in draft["scores"].values():
        for cell in row.values():
            cell["confirmed"] = True
    confirmed_model = ChoiceModel.model_validate(draft)
    assert confirmed_model.unconfirmed_inputs() == []
    result = solve_choice(confirmed_model, samples=200)
    assert result.verdict.winner in {"h01", "h03", "h05"}


def test_listings_instantiation_rejects_bad_selection() -> None:
    pack = _sample_listings()
    with pytest.raises(InstantiateError):
        instantiate_choice_from_market(pack, selected_ids=["h01"])
    with pytest.raises(InstantiateError):
        instantiate_choice_from_market(pack, selected_ids=["h01", "h01"])
    with pytest.raises(InstantiateError):
        instantiate_choice_from_market(pack, selected_ids=["h01", "missing"])


def test_price_series_distillation_and_timing_rule8_invariant() -> None:
    pack = _sample_series()
    preview = preview_price_series(pack, exclude_outliers=True)
    assert preview.outlier_count == 1
    assert preview.transition_count == 21
    assert preview.drop is not None and preview.rise is not None and preview.unavailable is not None

    # Check TimingModel Rule 8 invariant: sum of probability upper bounds <= 1.0
    total_high = (
        preview.drop.probability.bounds[1]
        + preview.rise.probability.bounds[1]
        + preview.unavailable.probability.bounds[1]
    )
    assert total_high <= 1.0 + 1e-9

    raw_timing = instantiate_timing_from_market(pack, current_price=39000)
    timing = TimingModel.model_validate(raw_timing)
    assert timing.now.price.source.type == "user_input"
    assert len(timing.unconfirmed_inputs()) > 0
    with pytest.raises(UnconfirmedInputError):
        solve_timing(timing, samples=200)

    # Confirm all imported fields and solve
    for target in timing.unconfirmed_inputs():
        q = timing.quantity(target)
        assert q is not None
        q.confirmed = True
    assert timing.unconfirmed_inputs() == []
    solved = solve_timing(timing, samples=200)
    assert solved.verdict.winner in {"now", "wait"}


def test_small_series_always_respects_rule8_when_events_sum_to_100_percent() -> None:
    # 5 points -> 4 transitions: 2 drops, 1 rise, 1 sold-out (sum of points == 1.0)
    pack = PriceSeriesMarketPack.model_validate(
        {
            "kind": "market",
            "spec": "1.0",
            "mode": "price_series",
            "id": "tight-series",
            "version": 1,
            "title": "极小样本测试",
            "collected_at": "2026-12-10",
            "item": "测试票",
            "unit": "元",
            "series": [
                {"observed_at": "2026-12-01", "price": 1000},
                {"observed_at": "2026-12-02", "price": 900},
                {"observed_at": "2026-12-03", "price": 800},
                {"observed_at": "2026-12-04", "price": 950},
                {"observed_at": "2026-12-05", "price": None, "available": False},
            ],
        }
    )
    preview = preview_price_series(pack)
    assert preview.warnings  # low sample warning
    raw_timing = instantiate_timing_from_market(pack)
    timing = TimingModel.model_validate(raw_timing)
    assert timing.drop is not None and timing.rise is not None and timing.unavailable is not None


def test_cli_market_kit_and_check(tmp_path: Path) -> None:
    kit_dir = tmp_path / "my-market-kit"
    p_kit = subprocess.run(
        [sys.executable, "-m", "quanheng", "market", "kit", str(kit_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert p_kit.returncode == 0, p_kit.stderr
    sample = kit_dir / "examples" / "rent-listings-sample.market.json"
    assert sample.is_file()

    p_check = subprocess.run(
        [sys.executable, "-m", "quanheng", "market", "check", str(sample), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert p_check.returncode == 0, p_check.stderr
    assert json.loads(p_check.stdout)["findings"] == []
