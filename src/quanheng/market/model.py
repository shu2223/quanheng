"""Pydantic data models for Market Pack 1.0 (listings and price_series)."""

from typing import Annotated, Literal

from pydantic import Field

from quanheng._base import Model, Number


class MarketCriterion(Model):
    id: str
    name: str
    unit: str = ""
    direction: Literal["lower_better", "higher_better"]


class MarketListingRecord(Model):
    id: str
    name: str
    note: str = ""
    values: dict[str, Number | None]


class MarketPricePoint(Model):
    observed_at: str
    price: Number | None = None
    available: bool = True
    group: str = ""
    note: str = ""


class ListingsMarketPack(Model):
    kind: Literal["market"] = "market"
    spec: Literal["1.0"] = "1.0"
    mode: Literal["listings"] = "listings"
    id: str
    version: int
    title: str
    description: str = ""
    collected_at: str
    source_note: str = ""
    language: Literal["zh-CN"] = "zh-CN"
    criteria: list[MarketCriterion]
    records: list[MarketListingRecord]


class PriceSeriesMarketPack(Model):
    kind: Literal["market"] = "market"
    spec: Literal["1.0"] = "1.0"
    mode: Literal["price_series"] = "price_series"
    id: str
    version: int
    title: str
    description: str = ""
    collected_at: str
    source_note: str = ""
    language: Literal["zh-CN"] = "zh-CN"
    item: str
    unit: str = ""
    horizon_days: int | None = None
    series: list[MarketPricePoint]


MarketPack = Annotated[
    ListingsMarketPack | PriceSeriesMarketPack,
    Field(discriminator="mode"),
]


class MarketFinding(Model):
    rule: str
    severity: Literal["error", "warning"]
    loc: str
    message: str
    fix: str


class MarketReport(Model):
    findings: list[MarketFinding] = Field(default_factory=list)

    @property
    def errors(self) -> list[MarketFinding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[MarketFinding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors
