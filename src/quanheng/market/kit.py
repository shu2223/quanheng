"""Market Authoring Kit 1.0: specification, authoring guide, JSON schema, and sample packs."""

import json
from pathlib import Path
from typing import Any

from quanheng.errors import QuanhengError
from quanheng.market import limits
from quanheng.market.model import ListingsMarketPack, PriceSeriesMarketPack

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"


class MarketKitError(QuanhengError):
    """Raised when the market authoring kit cannot be written."""


def schema() -> dict[str, Any]:
    """Combined JSON Schema for both Market Pack 1.0 modes."""
    listings_schema = ListingsMarketPack.model_json_schema()
    series_schema = PriceSeriesMarketPack.model_json_schema()
    defs: dict[str, Any] = {
        **listings_schema.get("$defs", {}),
        **series_schema.get("$defs", {}),
    }
    listings_top = {k: v for k, v in listings_schema.items() if k != "$defs"}
    series_top = {k: v for k, v in series_schema.items() if k != "$defs"}
    return {
        "$schema": SCHEMA_DIALECT,
        "title": "权衡行情包规范 1.0（Market Pack 1.0）",
        "oneOf": [listings_top, series_top],
        "$defs": defs,
    }


_SPEC_MD = (
    "# 权衡行情包规范 1.0（Market Pack 1.0）\n\n"
    "行情包（`.market.json`）用于把外部采集到的房源、商品或历史价格走势，"
    "以纯离线、标准化的格式交由「权衡」做异常筛查与客观提炼。\n\n"
    "## 1. 两种模式\n"
    '- `"mode": "listings"`（房源/商品清单）：对接「选哪个」决策，用全量记录算出客观市场'
    "好/差标尺，并在初筛台勾选 2–20 个候选进入比选。\n"
    '- `"mode": "price_series"`（历史价格走势）：对接「买与等时机」决策，从历史观测序列中'
    "统计降价、涨价、售罄概率区间与常见变动幅度。\n\n"
    "## 2. 公共字段（必填）\n"
    '- `kind`：固定 `"market"`\n'
    '- `spec`：固定 `"1.0"`\n'
    '- `mode`：`"listings"` 或 `"price_series"`\n'
    "- `id`：小写字母/数字/下划线/短横线（1–64 字符）\n"
    "- `version`：大于等于 1 的整数\n"
    "- `title`：简明中文标题（1–120 字）\n"
    "- `collected_at`：采集日期，格式 `YYYY-MM-DD`\n"
    '- `language`：可选，若填写必须为 `"zh-CN"`\n'
    "- `description` / `source_note`：可选说明文字\n\n"
    "## 3. `listings` 模式字段\n"
    "- `criteria`（1–10 条）：每条含 `id`、`name`、`unit`（可空）、"
    '`direction`（`"lower_better"` 越小越好，或 `"higher_better"` 越大越好）。\n'
    "- `records`（2–5,000 条）：每条含 `id`（字母/数字/下划线/短横线）、`name`、"
    "`note`（可空）、`values`（以 `criteria.id` 为键的纯数字或 `null`）。\n"
    "- 要求：每条准则至少有 2 条有效数字记录。\n\n"
    "## 4. `price_series` 模式字段\n"
    "- `item`：商品或航线名称（非空）\n"
    '- `unit`：价格单位（如 `"元"`、`"日元"`）\n'
    "- `horizon_days`：可选，目标等待天数（1–365）；省略时按相邻日期观测配对\n"
    "- `series`（5–5,000 条）：每条含 `observed_at`（`YYYY-MM-DD`）、"
    "`price`（有货时大于 0，售罄时为 `null`）、`available`（默认 `true`）、"
    "`group`（可选分组，区分不同班次/出发日）、`note`（可空）。\n"
    "- 要求：同一 `group` 内同一 `observed_at` 不可重复；至少存在 2 条有货记录和 1 对有效转移。\n\n"
    "## 5. 文件与编码要求\n"
    "- UTF-8 编码纯 JSON，文件大小不超过 5 MB，嵌套深度不超过 16 层，"
    "不允许 `NaN`/`Infinity` 或重复键。\n"
)

_AUTHORING_MD = (
    "# 行情整理说明书（供外部助手或采集脚本使用）\n\n"
    "你的任务是把用户提供的杂乱房源清单或历史价格爬虫记录，"
    "整理成符合《权衡行情包规范 1.0》的 `.market.json` 文件。\n\n"
    "## 操作步骤\n"
    "1. **先选模式**：\n"
    '   - 多套房源/多款商品横向比较 → `"mode": "listings"`\n'
    '   - 同一商品/航线的多天价格走势 → `"mode": "price_series"`\n'
    "2. **统一单位与纯数字**：\n"
    "   - 把“7.5万”“¥1,200”“35㎡”等全部统一换算成纯数字"
    "（如 `75000`、`1200`、`35`），单位写进 `unit`。\n"
    "   - 缺失值一律写 `null`，严禁自己编造或估算补全。\n"
    "3. **保留异常，不要擅自删改**：\n"
    "   - 明显偏离的极低/极高报价请如实保留，"
    "软件会在导入后用统计方法自动标出让用户亲自决定是否剔除。\n"
    "4. **规范日期与分组**：\n"
    "   - 所有日期统一成 `YYYY-MM-DD`。\n"
    "   - 如果是同一航线不同出发日期的机票走势，请用 `group`"
    '（如 `"2026-12-20出发"`）分开标记，避免不同班次混算涨跌。\n'
    '   - 售罄/无票记录请设 `"available": false, "price": null`。\n'
    "5. **只输出纯 JSON**：\n"
    "   - 核对 `examples/` 里的两份示例，确保能直接通过 "
    "`quanheng market check` 或软件内「导入行情包」的严格体检。\n"
)


def _rec(
    rid: str, name: str, note: str, rent: float, commute: float, area: float
) -> dict[str, Any]:
    return {
        "id": rid,
        "name": name,
        "note": note,
        "values": {"rent": rent, "commute": commute, "area": area},
    }


def _pt(
    observed_at: str,
    group: str,
    price: float | None,
    *,
    available: bool = True,
    note: str = "",
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "observed_at": observed_at,
        "group": group,
        "price": price,
        "available": available,
    }
    if note:
        row["note"] = note
    return row


_SAMPLE_LISTINGS: dict[str, Any] = {
    "kind": "market",
    "spec": "1.0",
    "mode": "listings",
    "id": "tokyo-one-room-sample",
    "version": 1,
    "title": "东京山手线周边一居室行情示例",
    "description": "12 套采集房源示例，含 1 条明显异常低价假房源用于演示自动剔除。",
    "collected_at": "2026-12-10",
    "source_note": "公开租房平台采集样本整理",
    "language": "zh-CN",
    "criteria": [
        {"id": "rent", "name": "月租", "unit": "日元/月", "direction": "lower_better"},
        {"id": "commute", "name": "通勤时间", "unit": "分钟", "direction": "lower_better"},
        {"id": "area", "name": "套内面积", "unit": "平方米", "direction": "higher_better"},
    ],
    "records": [
        _rec("h01", "池袋北口 302", "带阳台", 78000, 26, 24),
        _rec("h02", "大塚站前 501", "近地铁", 84000, 22, 27),
        _rec("h03", "巢鸭静巷 203", "朝南", 75000, 29, 25),
        _rec("h04", "驹込公园旁 401", "", 81000, 27, 26),
        _rec("h05", "田端高台 105", "一楼", 69000, 34, 22),
        _rec("h06", "高田马场 602", "电梯房", 88000, 19, 28),
        _rec("h07", "目白林荫 301", "安静", 91000, 20, 30),
        _rec("h08", "新大久保 204", "生活便利", 79000, 24, 23),
        _rec("h09", "东十条 402", "性价比高", 66000, 38, 26),
        _rec("h10", "赤羽南 701", "高层采光", 74000, 35, 29),
        _rec("h11", "板桥本町 202", "新装修", 72000, 32, 25),
        _rec("h12", "异常低价引流房", "疑似错标", 100, 25, 25),
    ],
}

_SAMPLE_SERIES: dict[str, Any] = {
    "kind": "market",
    "spec": "1.0",
    "mode": "price_series",
    "id": "tokyo-osaka-flight-sample",
    "version": 1,
    "title": "东京-大阪单程机票历史走势示例",
    "description": "两组出发日期共 24 条历史观测，含 1 条售罄和 1 条异常极高价用于演示剔除。",
    "collected_at": "2026-12-10",
    "source_note": "每日同一时段票价记录整理",
    "language": "zh-CN",
    "item": "东京-大阪单程经济舱",
    "unit": "日元",
    "series": [
        _pt("2026-11-15", "12-20出发", 41000),
        _pt("2026-11-17", "12-20出发", 39500),
        _pt("2026-11-19", "12-20出发", 38000),
        _pt("2026-11-21", "12-20出发", 38000),
        _pt("2026-11-23", "12-20出发", 40500),
        _pt("2026-11-25", "12-20出发", 42000),
        _pt("2026-11-27", "12-20出发", 39000),
        _pt("2026-11-29", "12-20出发", 37500),
        _pt("2026-12-01", "12-20出发", 41500),
        _pt("2026-12-03", "12-20出发", 43000),
        _pt("2026-12-05", "12-20出发", 195000, note="异常高价"),
        _pt("2026-12-07", "12-20出发", None, available=False, note="售罄"),
        _pt("2026-11-16", "12-21出发", 40000),
        _pt("2026-11-18", "12-21出发", 38500),
        _pt("2026-11-20", "12-21出发", 37000),
        _pt("2026-11-22", "12-21出发", 39000),
        _pt("2026-11-24", "12-21出发", 41000),
        _pt("2026-11-26", "12-21出发", 42500),
        _pt("2026-11-28", "12-21出发", 40000),
        _pt("2026-11-30", "12-21出发", 38800),
        _pt("2026-12-02", "12-21出发", 40200),
        _pt("2026-12-04", "12-21出发", 41800),
        _pt("2026-12-06", "12-21出发", 39200),
        _pt("2026-12-08", "12-21出发", 38600),
    ],
}


def kit_files() -> dict[str, bytes]:
    """Return every file in the Market Authoring Kit as UTF-8 bytes."""
    schema_bytes = (json.dumps(schema(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    sample_listings = (
        json.dumps(_SAMPLE_LISTINGS, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    sample_series = (
        json.dumps(_SAMPLE_SERIES, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    return {
        "SPEC.md": _SPEC_MD.encode("utf-8"),
        "AUTHORING.md": _AUTHORING_MD.encode("utf-8"),
        "market.schema.json": schema_bytes,
        "examples/rent-listings-sample.market.json": sample_listings,
        "examples/flight-prices-sample.market.json": sample_series,
    }


def write_kit(dest: Path, *, force: bool = False) -> list[Path]:
    """Write the Market Authoring Kit into `dest`."""
    files = kit_files()
    if dest.exists() and not dest.is_dir():
        raise MarketKitError(f"目标路径不是文件夹：{dest}")
    targets = [dest / rel for rel in files]
    if not force:
        existing = [p for p in targets if p.exists()]
        if existing:
            raise MarketKitError(f"目标里已有同名文件：{existing[0]}")
    for rel, content in files.items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return targets


__all__ = ["MarketKitError", "kit_files", "limits", "schema", "write_kit"]
