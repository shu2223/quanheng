import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";

import type { S } from "../api/client";
import { App } from "../App";
import { ToastProvider } from "../ui";
import { zh } from "../zh";
import { MarketPage } from "./MarketPage";
import { ImportMarket } from "./ImportMarket";

const HASH = "a".repeat(64);

const LISTINGS_PACK: S["ListingsMarketPack"] = {
  kind: "market",
  spec: "1.0",
  mode: "listings",
  id: "rent-demo",
  version: 1,
  title: "租房行情示例",
  description: "采集房源测试",
  collected_at: "2026-12-10",
  source_note: "公开平台",
  language: "zh-CN",
  criteria: [
    { id: "rent", name: "月租", unit: "元", direction: "lower_better" },
    { id: "area", name: "面积", unit: "平米", direction: "higher_better" },
  ],
  records: [
    { id: "r1", name: "房源 A", note: "", values: { rent: 5000, area: 30 } },
    { id: "r2", name: "房源 B", note: "", values: { rent: 6000, area: 35 } },
    { id: "r3", name: "房源 C", note: "", values: { rent: 9000, area: 40 } },
  ],
};

const LISTINGS_PREVIEW: S["MarketListingsPreview"] = {
  total_count: 3,
  active_count: 2,
  matched_count: 2,
  outlier_count: 1,
  outliers: [{ target: "r3", label: "房源 C", reasons: ["月租 为 9,000元，明显偏离常规区间"] }],
  stats: [
    {
      id: "rent",
      name: "月租",
      unit: "元",
      direction: "lower_better",
      valid_count: 2,
      missing_count: 0,
      min: 5000,
      p10: 5100,
      p50: 5500,
      p90: 5900,
      max: 6000,
      bad: 5900,
      good: 5100,
      flat: false,
    },
    {
      id: "area",
      name: "面积",
      unit: "平米",
      direction: "higher_better",
      valid_count: 2,
      missing_count: 0,
      min: 30,
      p10: 30.5,
      p50: 32.5,
      p90: 34.5,
      max: 35,
      bad: 30.5,
      good: 34.5,
      flat: false,
    },
  ],
  rows: [
    {
      id: "r1",
      name: "房源 A",
      note: "",
      values: { rent: 5000, area: 30 },
      is_outlier: false,
      outlier_reasons: [],
      excluded: false,
      matches_filters: true,
    },
    {
      id: "r2",
      name: "房源 B",
      note: "",
      values: { rent: 6000, area: 35 },
      is_outlier: false,
      outlier_reasons: [],
      excluded: false,
      matches_filters: true,
    },
    {
      id: "r3",
      name: "房源 C",
      note: "",
      values: { rent: 9000, area: 40 },
      is_outlier: true,
      outlier_reasons: ["月租 为 9,000元，明显偏离常规区间"],
      excluded: true,
      matches_filters: false,
    },
  ],
  warnings: [],
};

const SERIES_PACK: S["PriceSeriesMarketPack"] = {
  kind: "market",
  spec: "1.0",
  mode: "price_series",
  id: "flight-demo",
  version: 1,
  title: "机票历史走势",
  description: "",
  collected_at: "2026-12-10",
  source_note: "",
  language: "zh-CN",
  item: "东京-大阪机票",
  unit: "日元",
  horizon_days: null,
  series: [
    { observed_at: "2026-12-01", price: 40000, available: true, group: "", note: "" },
    { observed_at: "2026-12-02", price: 38000, available: true, group: "", note: "" },
  ],
};

const SERIES_PREVIEW: S["MarketPriceSeriesPreview"] = {
  total_count: 5,
  active_count: 5,
  available_count: 5,
  unavailable_count: 0,
  outlier_count: 0,
  transition_count: 4,
  date_start: "2026-12-01",
  date_end: "2026-12-05",
  latest_price: 38500,
  min_price: 37000,
  median_price: 39000,
  max_price: 41000,
  drop: {
    count: 2,
    probability: {
      value: { kind: "three_point", low: 0.16, mode: 0.5, high: 0.84 },
      unit: "",
      source: { type: "imported", file: "机票历史走势", location: "基于 4 对历史转移（2 次）" },
      confirmed: false,
      level: null,
    },
    size: {
      value: { kind: "three_point", low: 1000, mode: 2000, high: 3000 },
      unit: "日元",
      source: { type: "imported", file: "机票历史走势", location: "基于 2 次历史变动幅度" },
      confirmed: false,
      level: null,
    },
  },
  rise: null,
  unavailable: null,
  flat_count: 2,
  outliers: [],
  rows: [],
  warnings: ["有效历史转移样本仅 4 对（少于 15 对），提炼出的涨跌概率不确定性较大，请注意稳健度提示。"],
};

function mockFetch(routes: Record<string, (init?: RequestInit) => unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const key = `${method} ${url}`;
    const handler = routes[key];
    if (!handler) {
      return new Response(JSON.stringify({ code: "not_found", message: `unmocked: ${key}` }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    }
    const result = handler(init);
    return new Response(JSON.stringify(result), {
      status: method === "POST" ? 201 : 200,
      headers: { "Content-Type": "application/json" },
    });
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  window.location.hash = "";
});

describe("Market Pack UI", () => {
  test("Home displays Market Pack section and navigates to import", async () => {
    mockFetch({
      "GET /api/problems": () => [],
      "GET /api/markets": () => [
        {
          hash: HASH,
          id: "rent-demo",
          version: 1,
          mode: "listings",
          title: "租房行情示例",
          description: "",
          collected_at: "2026-12-10",
          source_note: "",
          record_count: 12,
          imported_at: "2026-12-11T00:00:00Z",
          warnings: [],
        },
      ],
      "GET /api/decisions": () => [],
    });

    render(<App />);
    expect(await screen.findByText(zh.market.sectionTitle)).toBeInTheDocument();
    expect(screen.getByText("租房行情示例")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: zh.market.importMarket }));
    expect(window.location.hash).toBe("#/market/import");
  });

  test("ImportMarket shows error findings and imports clean pack", async () => {
    mockFetch({
      "POST /api/markets/check": () => ({
        ok: false,
        findings: [{ rule: "M101", severity: "error", loc: "kind", message: "kind 不对", fix: "改成 market" }],
        total_findings: 1,
        summary: "发现 1 个错误，未通过检查。",
        text: "M101 错误 kind",
      }),
    });

    render(
      <ToastProvider>
        <ImportMarket />
      </ToastProvider>,
    );

    const box = screen.getByLabelText(zh.market.pastePlaceholder);
    await userEvent.type(box, "{{}}");
    await userEvent.click(screen.getByRole("button", { name: zh.market.checkButton }));
    expect(await screen.findByText("kind 不对")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: zh.market.copyFindings })).toBeInTheDocument();
  });

  test("MarketPage Listings Screening Bench filters and creates Choice decision", async () => {
    const fetchSpy = mockFetch({
      [`GET /api/markets/${HASH}`]: () => ({
        summary: {
          hash: HASH,
          id: "rent-demo",
          version: 1,
          mode: "listings",
          title: "租房行情示例",
          description: "采集房源测试",
          collected_at: "2026-12-10",
          source_note: "公开平台",
          record_count: 3,
          imported_at: "2026-12-11T00:00:00Z",
          warnings: [],
        },
        pack: LISTINGS_PACK,
        listings_preview: LISTINGS_PREVIEW,
      }),
      [`POST /api/markets/${HASH}/preview/listings`]: () => LISTINGS_PREVIEW,
      [`POST /api/markets/${HASH}/decisions/choice`]: () => ({
        id: "dec123456789",
        title: "租房行情示例",
        kind: "choice",
        updated_at: "2026-12-11T00:00:00Z",
        model: {},
      }),
    });

    render(
      <ToastProvider>
        <MarketPage hash={HASH} />
      </ToastProvider>,
    );

    expect(await screen.findByText(zh.market.benchTitle)).toBeInTheDocument();
    expect(screen.getByText("房源 A")).toBeInTheDocument();
    expect(screen.getByText(zh.market.outliersTitle(1))).toBeInTheDocument();

    const createBtn = screen.getByRole("button", { name: zh.market.createChoiceBtn(2) });
    expect(createBtn).toBeEnabled();
    await userEvent.click(createBtn);

    expect(fetchSpy).toHaveBeenCalledWith(
      `/api/markets/${HASH}/decisions/choice`,
      expect.objectContaining({ method: "POST" }),
    );
    expect(window.location.hash).toBe("#/d/dec123456789/model");
  });

  test("MarketPage Price Series renders low-sample warning and creates Timing decision", async () => {
    const fetchSpy = mockFetch({
      [`GET /api/markets/${HASH}`]: () => ({
        summary: {
          hash: HASH,
          id: "flight-demo",
          version: 1,
          mode: "price_series",
          title: "机票历史走势",
          description: "",
          collected_at: "2026-12-10",
          source_note: "",
          record_count: 5,
          imported_at: "2026-12-11T00:00:00Z",
          warnings: [],
        },
        pack: SERIES_PACK,
        price_series_preview: SERIES_PREVIEW,
      }),
      [`POST /api/markets/${HASH}/decisions/timing`]: () => ({
        id: "tim123456789",
        title: "东京-大阪机票",
        kind: "timing",
        updated_at: "2026-12-11T00:00:00Z",
        model: {},
      }),
    });

    render(
      <ToastProvider>
        <MarketPage hash={HASH} />
      </ToastProvider>,
    );

    expect(await screen.findByText(zh.market.seriesSummaryTitle)).toBeInTheDocument();
    expect(screen.getByText(/有效历史转移样本仅 4 对/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(zh.market.livePriceLabel), "39500");
    await userEvent.click(screen.getByRole("button", { name: zh.market.createTimingBtn }));

    expect(fetchSpy).toHaveBeenCalledWith(
      `/api/markets/${HASH}/decisions/timing`,
      expect.objectContaining({ method: "POST" }),
    );
    expect(window.location.hash).toBe("#/d/tim123456789/model");
  });
});
