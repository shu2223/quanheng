"""HTTP routes for market packs, screening previews, decision creation, and the market kit."""

import io
import stat
import zipfile
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from quanheng._base import Number
from quanheng.errors import InstantiateError
from quanheng.market import limits
from quanheng.market.check import check_bytes, render_text, shorten, summary
from quanheng.market.distill import (
    MarketFilter,
    MarketListingsPreview,
    MarketPriceSeriesPreview,
    instantiate_choice_from_market,
    instantiate_timing_from_market,
    preview_listings,
    preview_price_series,
)
from quanheng.market.kit import kit_files
from quanheng.market.model import (
    ListingsMarketPack,
    MarketFinding,
    MarketReport,
    PriceSeriesMarketPack,
)
from quanheng.problem.rules import Finding
from quanheng.server.common import ERRORS, Refused, decision_view, invalid, store_from
from quanheng.server.markets import MarketNotCompliant, MarketStore, StoredMarket
from quanheng.server.schemas import ApiError, Decision

MAX_FINDINGS = 200
KIT_FOLDER = "quanheng-market-kit"

router = APIRouter(prefix="/api", responses=ERRORS)


class MarketSummary(BaseModel):
    hash: str
    id: str
    version: int
    mode: Literal["listings", "price_series"]
    title: str
    description: str
    collected_at: str
    source_note: str
    record_count: int
    imported_at: str
    warnings: list[MarketFinding]


class MarketCheck(BaseModel):
    ok: bool
    findings: list[MarketFinding]
    total_findings: int
    summary: str
    text: str


class MarketImported(BaseModel):
    market: MarketSummary
    already: bool
    warnings: list[MarketFinding]


class MarketDetail(BaseModel):
    summary: MarketSummary
    pack: ListingsMarketPack | PriceSeriesMarketPack
    listings_preview: MarketListingsPreview | None = None
    price_series_preview: MarketPriceSeriesPreview | None = None


class MarketListingsPreviewRequest(BaseModel):
    excluded_ids: list[str] | None = None
    exclude_outliers: bool = True
    filters: list[MarketFilter] = Field(default_factory=list)


class MarketChoiceCreateRequest(BaseModel):
    selected_ids: list[str]
    excluded_ids: list[str] | None = None
    exclude_outliers: bool = True
    filters: list[MarketFilter] = Field(default_factory=list)
    title: str | None = None
    carry_constraints: bool = True


class MarketPriceSeriesPreviewRequest(BaseModel):
    excluded_indices: list[int] | None = None
    exclude_outliers: bool = True


class MarketTimingCreateRequest(BaseModel):
    excluded_indices: list[int] | None = None
    exclude_outliers: bool = True
    current_price: Number | None = None
    title: str | None = None
    wait_name: str | None = None


def _markets_from(request: Request) -> MarketStore:
    return cast("MarketStore", request.app.state.markets)


async def _market_bytes(request: Request) -> bytes:
    too_large = Refused(
        413,
        ApiError(
            code="too_large",
            message=f"行情包大小超过 {limits.MAX_BYTES:,} 字节（5 MB）限制。",
        ),
    )
    declared = request.headers.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) > limits.MAX_BYTES:
        raise too_large
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limits.MAX_BYTES:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)


MarketBytes = Annotated[bytes, Depends(_market_bytes)]
FILE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


def _check_view(report: MarketReport) -> MarketCheck:
    shown = shorten(report, MAX_FINDINGS)
    return MarketCheck(
        ok=report.ok,
        findings=shown.findings,
        total_findings=len(report.findings),
        summary=summary(report),
        text=render_text(report, limit=MAX_FINDINGS),
    )


def _summary(stored: StoredMarket) -> MarketSummary:
    pack = stored.pack
    count = len(pack.records) if isinstance(pack, ListingsMarketPack) else len(pack.series)
    return MarketSummary(
        hash=stored.hash,
        id=pack.id,
        version=pack.version,
        mode=pack.mode,
        title=pack.title,
        description=pack.description,
        collected_at=pack.collected_at,
        source_note=pack.source_note,
        record_count=count,
        imported_at=stored.imported_at,
        warnings=stored.warnings,
    )


@router.post("/markets/check", openapi_extra=FILE_BODY)
def check_market(data: MarketBytes) -> MarketCheck:
    return _check_view(check_bytes(data))


@router.post("/markets", status_code=201, openapi_extra=FILE_BODY)
def import_market(request: Request, data: MarketBytes) -> MarketImported:
    try:
        stored, created = _markets_from(request).add(data)
    except MarketNotCompliant as exc:
        report = exc.report
        check = _check_view(report)
        raise Refused(
            422,
            ApiError(
                code="invalid",
                message=check.summary,
                findings=[
                    Finding(
                        rule=f.rule,
                        level=f.severity,
                        loc=f.loc,
                        message=f.message,
                        fix=f.fix,
                    )
                    for f in check.findings
                ],
            ),
        ) from exc
    return MarketImported(
        market=_summary(stored),
        already=not created,
        warnings=stored.warnings,
    )


@router.get("/markets")
def list_markets(request: Request) -> list[MarketSummary]:
    return [_summary(s) for s in _markets_from(request).list_all()]


@router.get("/markets/{market_hash}")
def get_market(request: Request, market_hash: str) -> MarketDetail:
    stored = _markets_from(request).get(market_hash)
    pack = stored.pack
    if isinstance(pack, ListingsMarketPack):
        return MarketDetail(
            summary=_summary(stored),
            pack=pack,
            listings_preview=preview_listings(pack),
        )
    return MarketDetail(
        summary=_summary(stored),
        pack=pack,
        price_series_preview=preview_price_series(pack),
    )


@router.delete("/markets/{market_hash}", status_code=204)
def delete_market(request: Request, market_hash: str) -> Response:
    _markets_from(request).delete(market_hash)
    return Response(status_code=204)


@router.post("/markets/{market_hash}/preview/listings")
def preview_market_listings(
    request: Request, market_hash: str, body: MarketListingsPreviewRequest
) -> MarketListingsPreview:
    stored = _markets_from(request).get(market_hash)
    if not isinstance(stored.pack, ListingsMarketPack):
        raise invalid("该行情包不是房源/商品清单模式。")
    excluded = set(body.excluded_ids) if body.excluded_ids is not None else None
    return preview_listings(
        stored.pack,
        excluded_ids=excluded,
        exclude_outliers=body.exclude_outliers,
        filters=body.filters,
    )


@router.post("/markets/{market_hash}/decisions/choice", status_code=201)
def create_choice_from_market(
    request: Request, market_hash: str, body: MarketChoiceCreateRequest
) -> Decision:
    stored = _markets_from(request).get(market_hash)
    if not isinstance(stored.pack, ListingsMarketPack):
        raise invalid("该行情包不是房源/商品清单模式。")
    excluded = set(body.excluded_ids) if body.excluded_ids is not None else None
    try:
        draft = instantiate_choice_from_market(
            stored.pack,
            selected_ids=body.selected_ids,
            excluded_ids=excluded,
            exclude_outliers=body.exclude_outliers,
            filters=body.filters,
            title=body.title,
            carry_constraints=body.carry_constraints,
        )
    except InstantiateError as exc:
        raise invalid(str(exc)) from exc
    return decision_view(store_from(request).create(draft))


@router.post("/markets/{market_hash}/preview/price-series")
def preview_market_price_series(
    request: Request, market_hash: str, body: MarketPriceSeriesPreviewRequest
) -> MarketPriceSeriesPreview:
    stored = _markets_from(request).get(market_hash)
    if not isinstance(stored.pack, PriceSeriesMarketPack):
        raise invalid("该行情包不是历史价格走势模式。")
    excluded = set(body.excluded_indices) if body.excluded_indices is not None else None
    return preview_price_series(
        stored.pack,
        excluded_indices=excluded,
        exclude_outliers=body.exclude_outliers,
    )


@router.post("/markets/{market_hash}/decisions/timing", status_code=201)
def create_timing_from_market(
    request: Request, market_hash: str, body: MarketTimingCreateRequest
) -> Decision:
    stored = _markets_from(request).get(market_hash)
    if not isinstance(stored.pack, PriceSeriesMarketPack):
        raise invalid("该行情包不是历史价格走势模式。")
    excluded = set(body.excluded_indices) if body.excluded_indices is not None else None
    try:
        model = instantiate_timing_from_market(
            stored.pack,
            excluded_indices=excluded,
            exclude_outliers=body.exclude_outliers,
            current_price=float(body.current_price) if body.current_price is not None else None,
            title=body.title,
            wait_name=body.wait_name,
        )
    except InstantiateError as exc:
        raise invalid(str(exc)) from exc
    return decision_view(store_from(request).create(model))


@router.get(
    "/market-kit",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
def market_kit() -> Response:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(kit_files().items()):
            entry = zipfile.ZipInfo(f"{KIT_FOLDER}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, data)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{KIT_FOLDER}.zip"',
            "Cache-Control": "no-store",
        },
    )
