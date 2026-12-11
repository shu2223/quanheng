"""Tests for Market Pack 1.0 three-phase checker (`quanheng.market.check`)."""

import json
from pathlib import Path
from typing import Any

from quanheng.market.check import check_bytes, check_path, load_bytes, render_text, summary
from quanheng.market.kit import kit_files
from quanheng.market.model import ListingsMarketPack, PriceSeriesMarketPack


def _listings(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "market",
        "spec": "1.0",
        "mode": "listings",
        "id": "rent-test",
        "version": 1,
        "title": "租房测试行情",
        "collected_at": "2026-12-10",
        "criteria": [
            {"id": "rent", "name": "月租", "unit": "元", "direction": "lower_better"},
            {"id": "area", "name": "面积", "unit": "平米", "direction": "higher_better"},
        ],
        "records": [
            {"id": "r1", "name": "一号房", "values": {"rent": 5000, "area": 30}},
            {"id": "r2", "name": "二号房", "values": {"rent": 6000, "area": 40}},
        ],
    }
    base.update(overrides)
    return base


def _series(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "kind": "market",
        "spec": "1.0",
        "mode": "price_series",
        "id": "flight-test",
        "version": 1,
        "title": "机票走势测试",
        "collected_at": "2026-12-10",
        "item": "北京-上海机票",
        "unit": "元",
        "series": [
            {"observed_at": "2026-12-01", "price": 1000, "available": True},
            {"observed_at": "2026-12-02", "price": 950, "available": True},
            {"observed_at": "2026-12-03", "price": 980, "available": True},
            {"observed_at": "2026-12-04", "price": 920, "available": True},
            {"observed_at": "2026-12-05", "price": 940, "available": True},
        ],
    }
    base.update(overrides)
    return base


def _encode(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def test_kit_sample_packs_pass_strict_check() -> None:
    files = kit_files()
    for name in (
        "examples/rent-listings-sample.market.json",
        "examples/flight-prices-sample.market.json",
    ):
        pack, report = load_bytes(files[name])
        assert pack is not None, render_text(report)
        assert report.ok
    p1 = load_bytes(files["examples/rent-listings-sample.market.json"])[0]
    p2 = load_bytes(files["examples/flight-prices-sample.market.json"])[0]
    assert isinstance(p1, ListingsMarketPack)
    assert isinstance(p2, PriceSeriesMarketPack)


def test_phase1_rejects_bad_encoding_json_nan_dups_and_non_object() -> None:
    assert check_bytes(b"\xff\xfe").errors[0].rule == "M002"
    assert check_bytes(b"{\"a\": 1\x00}").errors[0].rule == "M002"
    assert check_bytes(b"{bad json").errors[0].rule == "M003"
    assert check_bytes(b'{"a": NaN}').errors[0].rule == "M003"
    assert check_bytes(b'{"a": 1, "a": 2}').errors[0].rule == "M003"
    assert check_bytes(b"[]").errors[0].rule == "M004"


def test_phase2_rejects_envelope_and_structure() -> None:
    r_kind = check_bytes(_encode(_listings(kind="problem")))
    assert {f.rule for f in r_kind.errors} >= {"M101"}

    r_spec = check_bytes(_encode(_listings(spec="2.0")))
    assert {f.rule for f in r_spec.errors} >= {"M102"}

    r_mode = check_bytes(_encode(_listings(mode="allocation")))
    assert {f.rule for f in r_mode.errors} >= {"M103"}

    r_lang = check_bytes(_encode(_listings(language="en-US")))
    assert {f.rule for f in r_lang.errors} >= {"M104"}

    r_extra = check_bytes(_encode(_listings(extra_field=1)))
    assert {f.rule for f in r_extra.errors} >= {"M105"}


def test_listings_semantic_rules_and_warnings() -> None:
    bad_date = check_bytes(_encode(_listings(collected_at="2026-02-30")))
    assert any(f.rule == "M201" for f in bad_date.errors)

    dup_cid = check_bytes(
        _encode(
            _listings(
                criteria=[
                    {"id": "rent", "name": "月租", "direction": "lower_better"},
                    {"id": "rent", "name": "面积", "direction": "higher_better"},
                ]
            )
        )
    )
    assert any(f.rule == "M301" for f in dup_cid.errors)

    unknown_key = check_bytes(
        _encode(
            _listings(
                records=[
                    {"id": "r1", "name": "A", "values": {"rent": 1, "area": 2, "noise": 3}},
                    {"id": "r2", "name": "B", "values": {"rent": 2, "area": 3}},
                ]
            )
        )
    )
    assert any(f.rule == "M303" for f in unknown_key.errors)

    missing_warn = check_bytes(
        _encode(
            _listings(
                records=[
                    {"id": "r1", "name": "A", "values": {"rent": 5000, "area": 30}},
                    {"id": "r2", "name": "B", "values": {"rent": 6000, "area": 40}},
                    {"id": "r3", "name": "C", "values": {"rent": 5500, "area": None}},
                ]
            )
        )
    )
    assert missing_warn.ok
    assert any(f.rule == "M901" for f in missing_warn.warnings)

    flat_warn = check_bytes(
        _encode(
            _listings(
                records=[
                    {"id": "r1", "name": "A", "values": {"rent": 5000, "area": 30}},
                    {"id": "r2", "name": "B", "values": {"rent": 5000, "area": 40}},
                ]
            )
        )
    )
    assert flat_warn.ok
    assert any(f.rule == "M902" for f in flat_warn.warnings)


def test_price_series_rules_and_low_sample_warning() -> None:
    dup_date = check_bytes(
        _encode(
            _series(
                series=[
                    {"observed_at": "2026-12-01", "price": 1000},
                    {"observed_at": "2026-12-01", "price": 900},
                    {"observed_at": "2026-12-03", "price": 950},
                    {"observed_at": "2026-12-04", "price": 920},
                    {"observed_at": "2026-12-05", "price": 930},
                ]
            )
        )
    )
    assert any(f.rule == "M402" for f in dup_date.errors)

    sold_out_with_price = check_bytes(
        _encode(
            _series(
                series=[
                    {"observed_at": "2026-12-01", "price": 1000, "available": False},
                    {"observed_at": "2026-12-02", "price": 900},
                    {"observed_at": "2026-12-03", "price": 950},
                    {"observed_at": "2026-12-04", "price": 920},
                    {"observed_at": "2026-12-05", "price": 930},
                ]
            )
        )
    )
    assert any(f.rule == "M403" for f in sold_out_with_price.errors)

    low_warn = check_bytes(_encode(_series()))
    assert low_warn.ok
    assert any(f.rule == "M903" for f in low_warn.warnings)
    assert "提醒" in summary(low_warn)


def test_check_path_missing_file(tmp_path: Path) -> None:
    report = check_path(tmp_path / "missing.market.json")
    assert not report.ok
    assert report.errors[0].rule == "M000"
