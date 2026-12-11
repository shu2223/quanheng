"""Market packs kept on this machine: content-addressed under `markets/<hash>.market.json`."""

import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from quanheng.market import limits
from quanheng.market.check import ParsedPack, load_bytes
from quanheng.market.identity import content_hash
from quanheng.market.model import MarketFinding, MarketReport
from quanheng.server.store import iso_time, move_to_trash, read_regular, write_atomic, write_new

SUFFIX = ".market.json"
_HASH = re.compile(r"[0-9a-f]{64}")


class MarketNotFound(Exception):
    pass


class MarketNotCompliant(Exception):
    """The bytes are not a compliant market pack; the report says why."""

    def __init__(self, report: MarketReport) -> None:
        self.report = report
        super().__init__("not a compliant market pack")


@dataclass(frozen=True)
class StoredMarket:
    hash: str
    imported_at: str
    pack: ParsedPack
    warnings: list[MarketFinding]


@dataclass(frozen=True)
class _Checked:
    digest: bytes
    pack: ParsedPack | None
    warnings: list[MarketFinding]


def _read_regular(path: Path) -> tuple[bytes, float] | None:
    return read_regular(path, limits.MAX_BYTES)


class MarketStore:
    def __init__(self, root: Path) -> None:
        self.dir = root / "markets"
        self.trash = root / "trash" / "markets"
        self._checked: dict[str, _Checked] = {}
        self._checked_lock = threading.Lock()
        self._lock = threading.Lock()

    def _path(self, market_hash: str) -> Path:
        if not _HASH.fullmatch(market_hash):
            raise MarketNotFound
        return self.dir / f"{market_hash}{SUFFIX}"

    def _remember(self, name: str, checked: _Checked | None) -> None:
        with self._checked_lock:
            if checked is None:
                self._checked.pop(name, None)
            else:
                self._checked[name] = checked

    def _check(self, path: Path, data: bytes, digest: bytes) -> _Checked:
        pack, report = load_bytes(data)
        if pack is not None and content_hash(pack) != path.name.removesuffix(SUFFIX):
            pack = None
        return _Checked(digest=digest, pack=pack, warnings=report.warnings)

    def _read(self, path: Path) -> StoredMarket | None:
        found = _read_regular(path)
        if found is None:
            self._remember(path.name, None)
            return None
        data, mtime = found
        digest = hashlib.sha256(data).digest()
        with self._checked_lock:
            checked = self._checked.get(path.name)
        if checked is None or checked.digest != digest:
            checked = self._check(path, data, digest)
            self._remember(path.name, checked)
        if checked.pack is None:
            return None
        return StoredMarket(
            hash=path.name.removesuffix(SUFFIX),
            imported_at=iso_time(mtime),
            pack=checked.pack,
            warnings=checked.warnings,
        )

    def add(self, data: bytes) -> tuple[StoredMarket, bool]:
        pack, report = load_bytes(data)
        if pack is None:
            raise MarketNotCompliant(report)
        path = self._path(content_hash(pack))
        with self._lock:
            existing = self._read(path)
            if existing is not None:
                return existing, False
            if not write_new(path, data):
                existing = self._read(path)
                if existing is not None:
                    return existing, False
                write_atomic(path, data)
            digest = hashlib.sha256(data).digest()
            self._remember(path.name, _Checked(digest, pack, report.warnings))
            stored = self._read(path)
        if stored is None:
            raise MarketNotFound
        return stored, True

    def list_all(self) -> list[StoredMarket]:
        if not self.dir.is_dir():
            return []
        items: list[StoredMarket] = []
        seen: set[str] = set()
        for path in self.dir.glob(f"*{SUFFIX}"):
            if not _HASH.fullmatch(path.name.removesuffix(SUFFIX)):
                continue
            seen.add(path.name)
            stored = self._read(path)
            if stored is not None:
                items.append(stored)
        with self._checked_lock:
            for name in self._checked.keys() - seen:
                del self._checked[name]
        items.sort(key=lambda s: (s.imported_at, s.hash), reverse=True)
        return items

    def get(self, market_hash: str) -> StoredMarket:
        stored = self._read(self._path(market_hash))
        if stored is None:
            raise MarketNotFound
        return stored

    def delete(self, market_hash: str) -> None:
        path = self._path(market_hash)
        with self._lock:
            self.get(market_hash)
            if not move_to_trash(path, self.trash, market_hash, SUFFIX):
                raise MarketNotFound
            self._remember(path.name, None)
