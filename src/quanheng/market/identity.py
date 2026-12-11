"""Content-based identity for market packs."""

import hashlib
import json

from quanheng.market.model import ListingsMarketPack, PriceSeriesMarketPack


def content_hash(pack: ListingsMarketPack | PriceSeriesMarketPack) -> str:
    """SHA-256 hex digest of a market pack's canonical JSON representation."""
    canonical = json.dumps(
        pack.model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
