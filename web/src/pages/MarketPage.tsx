import { useEffect, useState } from "react";

import { api, failureText, type S } from "../api/client";
import { fmtExact } from "../model/format";
import { go } from "../router";
import { ConfirmButton, Loading, NavBar, PageTitle, Section, Switch, useToast } from "../ui";
import { zh } from "../zh";

type FilterDraft = { key: number; criterion: string; op: "<=" | ">="; threshold: string };

function fmtPct(x: number): string {
  return `${Number((x * 100).toFixed(1))}%`;
}

function fmtProbQty(q: S["Quantity"]): string {
  const v = q.value;
  if (v.kind === "exact") return fmtPct(v.value);
  if (v.kind === "range") return `${fmtPct(v.low)}–${fmtPct(v.high)}`;
  return `${fmtPct(v.mode)}（${fmtPct(v.low)}–${fmtPct(v.high)}）`;
}

function fmtSizeQty(q: S["Quantity"] | null | undefined, unit: string): string {
  if (!q) return "—";
  const v = q.value;
  const u = unit ? ` ${unit}` : "";
  if (v.kind === "exact") return `${fmtExact(v.value)}${u}`;
  if (v.kind === "range") return `${fmtExact(v.low)}–${fmtExact(v.high)}${u}`;
  return `${fmtExact(v.mode)}（常见 ${fmtExact(v.low)}–${fmtExact(v.high)}）${u}`;
}

function ListingsBench(props: {
  hash: string;
  pack: S["ListingsMarketPack"];
  initialPreview: S["MarketListingsPreview"];
}) {
  const toast = useToast();
  const [preview, setPreview] = useState(props.initialPreview);
  const [excludeOutliers, setExcludeOutliers] = useState(true);
  const [excludedIds, setExcludedIds] = useState<string[] | null>(null);
  const [filters, setFilters] = useState<FilterDraft[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>(() =>
    props.initialPreview.rows
      .filter((r) => r.matches_filters)
      .slice(0, Math.min(5, props.initialPreview.rows.length))
      .map((r) => r.id),
  );
  const [title, setTitle] = useState("");
  const [carryConstraints, setCarryConstraints] = useState(true);
  const [creating, setCreating] = useState(false);

  async function refresh(
    nextExcludeOutliers: boolean,
    nextExcludedIds: string[] | null,
    nextFilters: FilterDraft[],
  ) {
    const validFilters: S["MarketFilter"][] = [];
    for (const f of nextFilters) {
      const n = Number(f.threshold);
      if (f.threshold.trim() !== "" && Number.isFinite(n)) {
        validFilters.push({ criterion: f.criterion, op: f.op, threshold: n });
      }
    }
    try {
      const next = await api.previewMarketListings(props.hash, {
        exclude_outliers: nextExcludeOutliers,
        excluded_ids: nextExcludedIds,
        filters: validFilters,
      });
      setPreview(next);
      const validSet = new Set(next.rows.filter((r) => !r.excluded).map((r) => r.id));
      setSelectedIds((prev) => prev.filter((id) => validSet.has(id)));
    } catch (e) {
      toast(failureText(e));
    }
  }

  function toggleOutliers(on: boolean) {
    setExcludeOutliers(on);
    setExcludedIds(null);
    void refresh(on, null, filters);
  }

  function toggleOneExcluded(id: string, exclude: boolean) {
    const current = new Set(preview.rows.filter((r) => r.excluded).map((r) => r.id));
    if (exclude) current.add(id);
    else current.delete(id);
    const list = [...current];
    setExcludedIds(list);
    void refresh(excludeOutliers, list, filters);
  }

  function updateFilters(next: FilterDraft[]) {
    setFilters(next);
    void refresh(excludeOutliers, excludedIds, next);
  }

  function toggleSelect(id: string) {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }

  async function createDecision() {
    const validFilters: S["MarketFilter"][] = [];
    for (const f of filters) {
      const n = Number(f.threshold);
      if (f.threshold.trim() !== "" && Number.isFinite(n)) {
        validFilters.push({ criterion: f.criterion, op: f.op, threshold: n });
      }
    }
    setCreating(true);
    try {
      const created = await api.newChoiceFromMarket(props.hash, {
        selected_ids: selectedIds,
        exclude_outliers: excludeOutliers,
        excluded_ids: excludedIds,
        filters: validFilters,
        title: title.trim() || null,
        carry_constraints: carryConstraints,
      });
      go({ page: "decision", id: created.id, step: "model" });
    } catch (e) {
      toast(failureText(e));
    } finally {
      setCreating(false);
    }
  }

  const matchedRows = preview.rows.filter((r) => r.matches_filters);
  const canCreate = selectedIds.length >= 2 && selectedIds.length <= 20 && !creating;

  return (
    <>
      <Section title={zh.market.benchTitle}>
        <div className="group">
          <div className="row-block">
            <strong>{zh.market.benchSummary(preview.total_count, preview.active_count, preview.matched_count)}</strong>
          </div>
          {preview.outlier_count > 0 && (
            <div className="row">
              <span className="row-grow">{zh.market.autoExcludeOutliers}</span>
              <Switch
                label={zh.market.autoExcludeOutliers}
                checked={excludeOutliers}
                onChange={toggleOutliers}
              />
            </div>
          )}
        </div>
        {preview.warnings.map((w, i) => (
          <div key={i} className="banner banner-orange row-gap">
            {w}
          </div>
        ))}
        {preview.outliers.length > 0 && (
          <details className="disclosure row-gap">
            <summary>{zh.market.outliersTitle(preview.outliers.length)}</summary>
            <ul className="group lines">
              {preview.outliers.map((o) => {
                const row = preview.rows.find((r) => r.id === o.target);
                const isExcluded = row?.excluded ?? false;
                return (
                  <li key={o.target} className="row">
                    <div className="row-grow">
                      <div className="row-title">{o.label}</div>
                      <div className="row-secondary">{o.reasons.join("；")}</div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-plain btn-small"
                      onClick={() => toggleOneExcluded(o.target, !isExcluded)}
                    >
                      {isExcluded ? zh.market.restoreBtn : zh.market.excludeBtn}
                    </button>
                  </li>
                );
              })}
            </ul>
          </details>
        )}
      </Section>

      <Section title={zh.market.anchorsTitle} lead={zh.market.anchorsLead}>
        <div className="group market-table-wrap">
          <table className="market-table">
            <thead>
              <tr>
                <th>{zh.market.anchorColName}</th>
                <th>{zh.market.anchorColMedian}</th>
                <th>{zh.market.anchorColRange}</th>
                <th>{zh.market.anchorColBad}</th>
                <th>{zh.market.anchorColGood}</th>
              </tr>
            </thead>
            <tbody>
              {preview.stats.map((s) => {
                const u = s.unit ? ` ${s.unit}` : "";
                return (
                  <tr key={s.id}>
                    <td>{s.name}</td>
                    <td>{fmtExact(s.p50)}{u}</td>
                    <td>{fmtExact(s.min)}–{fmtExact(s.max)}{u}</td>
                    <td>{fmtExact(s.bad)}{u}</td>
                    <td>{fmtExact(s.good)}{u}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title={zh.market.filtersTitle}>
        <div className="group">
          {filters.map((f) => (
            <div key={f.key} className="row market-filter-row">
              <select
                className="select"
                aria-label="筛选指标"
                value={f.criterion}
                onChange={(e) =>
                  updateFilters(filters.map((x) => (x.key === f.key ? { ...x, criterion: e.target.value } : x)))
                }
              >
                {props.pack.criteria.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
              <select
                className="select"
                aria-label="条件方向"
                value={f.op}
                onChange={(e) =>
                  updateFilters(
                    filters.map((x) => (x.key === f.key ? { ...x, op: e.target.value as "<=" | ">=" } : x)),
                  )
                }
              >
                <option value="<=">{zh.market.opLe}</option>
                <option value=">=">{zh.market.opGe}</option>
              </select>
              <input
                className="field field-number"
                type="number"
                step="any"
                aria-label="门槛数值"
                placeholder={zh.market.thresholdPlaceholder}
                value={f.threshold}
                onChange={(e) =>
                  updateFilters(filters.map((x) => (x.key === f.key ? { ...x, threshold: e.target.value } : x)))
                }
              />
              <button
                type="button"
                className="btn btn-plain btn-small"
                onClick={() => updateFilters(filters.filter((x) => x.key !== f.key))}
              >
                {zh.market.removeFilter}
              </button>
            </div>
          ))}
          <div className="row">
            <button
              type="button"
              className="btn btn-plain"
              onClick={() =>
                updateFilters([
                  ...filters,
                  { key: Date.now(), criterion: props.pack.criteria[0]!.id, op: "<=", threshold: "" },
                ])
              }
            >
              {zh.market.addFilter}
            </button>
          </div>
          {filters.length > 0 && (
            <div className="row">
              <span className="row-grow">{zh.market.carryConstraints}</span>
              <Switch
                label={zh.market.carryConstraints}
                checked={carryConstraints}
                onChange={setCarryConstraints}
              />
            </div>
          )}
        </div>
      </Section>

      <Section title={zh.market.candidatesTitle} lead={zh.market.candidatesLead(selectedIds.length)}>
        <div className="btn-row section-actions">
          <button
            type="button"
            className="btn btn-plain"
            onClick={() => setSelectedIds(matchedRows.slice(0, 5).map((r) => r.id))}
          >
            {zh.market.selectTop5}
          </button>
          <button
            type="button"
            className="btn btn-plain"
            onClick={() => setSelectedIds([])}
          >
            {zh.market.clearSelection}
          </button>
        </div>

        <div className="group market-table-wrap">
          <table className="market-table">
            <thead>
              <tr>
                <th>选</th>
                <th>名称</th>
                {props.pack.criteria.map((c) => (
                  <th key={c.id}>{c.name}{c.unit ? `（${c.unit}）` : ""}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {matchedRows.map((row) => {
                const checked = selectedIds.includes(row.id);
                return (
                  <tr key={row.id} className={checked ? "market-row-selected" : ""}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`选择 ${row.name}`}
                        checked={checked}
                        onChange={() => toggleSelect(row.id)}
                      />
                    </td>
                    <td>
                      <div>{row.name}</div>
                      {row.note && <div className="row-secondary">{row.note}</div>}
                    </td>
                    {props.pack.criteria.map((c) => {
                      const val = row.values[c.id];
                      return (
                        <td key={c.id}>
                          {val === null || val === undefined ? zh.market.missingVal : fmtExact(val)}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="group row-gap">
          <div className="row">
            <span className="row-label">{zh.market.decisionTitleLabel}</span>
            <input
              className="field row-grow"
              aria-label={zh.market.decisionTitleLabel}
              placeholder={zh.market.decisionTitlePlaceholder}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
        </div>

        <div className="action-bar">
          <span className="action-bar-note">{zh.market.candidatesLead(selectedIds.length)}</span>
          <button type="button" className="btn" disabled={!canCreate} onClick={() => void createDecision()}>
            {zh.market.createChoiceBtn(selectedIds.length)}
          </button>
        </div>
      </Section>
    </>
  );
}

function PriceSeriesBench(props: {
  hash: string;
  pack: S["PriceSeriesMarketPack"];
  initialPreview: S["MarketPriceSeriesPreview"];
}) {
  const toast = useToast();
  const [preview, setPreview] = useState(props.initialPreview);
  const [excludeOutliers, setExcludeOutliers] = useState(true);
  const [excludedIndices, setExcludedIndices] = useState<number[] | null>(null);
  const [livePrice, setLivePrice] = useState("");
  const [waitName, setWaitName] = useState(zh.market.waitNamePlaceholder.replace("例如：", ""));
  const [creating, setCreating] = useState(false);

  async function refresh(nextExcludeOutliers: boolean, nextExcludedIndices: number[] | null) {
    try {
      const next = await api.previewMarketPriceSeries(props.hash, {
        exclude_outliers: nextExcludeOutliers,
        excluded_indices: nextExcludedIndices,
      });
      setPreview(next);
    } catch (e) {
      toast(failureText(e));
    }
  }

  function toggleOutliers(on: boolean) {
    setExcludeOutliers(on);
    setExcludedIndices(null);
    void refresh(on, null);
  }

  function toggleIndex(index: number, exclude: boolean) {
    const current = new Set(preview.rows.filter((r) => r.excluded).map((r) => r.index));
    if (exclude) current.add(index);
    else current.delete(index);
    const list = [...current];
    setExcludedIndices(list);
    void refresh(excludeOutliers, list);
  }

  async function createTiming() {
    const trimmed = livePrice.trim();
    const parsedPrice = trimmed === "" ? null : Number(trimmed);
    if (parsedPrice !== null && (!Number.isFinite(parsedPrice) || parsedPrice <= 0)) {
      toast("当前价格必须是大于 0 的数字");
      return;
    }
    setCreating(true);
    try {
      const created = await api.newTimingFromMarket(props.hash, {
        exclude_outliers: excludeOutliers,
        excluded_indices: excludedIndices,
        current_price: parsedPrice,
        wait_name: waitName.trim() || null,
      });
      go({ page: "decision", id: created.id, step: "model" });
    } catch (e) {
      toast(failureText(e));
    } finally {
      setCreating(false);
    }
  }

  const u = props.pack.unit ? ` ${props.pack.unit}` : "";

  return (
    <>
      <Section title={zh.market.seriesSummaryTitle}>
        <div className="group">
          <div className="row-block">
            <strong>
              {zh.market.seriesStats(
                preview.total_count,
                preview.available_count,
                preview.transition_count,
                preview.date_start,
                preview.date_end,
              )}
            </strong>
          </div>
          <div className="row">
            <span className="row-grow">{zh.market.latestPrice}</span>
            <span>{fmtExact(preview.latest_price)}{u}</span>
          </div>
          <div className="row">
            <span className="row-grow">{zh.market.medianPrice}</span>
            <span>{fmtExact(preview.median_price)}{u}</span>
          </div>
          <div className="row">
            <span className="row-grow">{zh.market.priceRange}</span>
            <span>{fmtExact(preview.min_price)}–{fmtExact(preview.max_price)}{u}</span>
          </div>
          {preview.outlier_count > 0 && (
            <div className="row">
              <span className="row-grow">{zh.market.autoExcludeOutliers}</span>
              <Switch
                label={zh.market.autoExcludeOutliers}
                checked={excludeOutliers}
                onChange={toggleOutliers}
              />
            </div>
          )}
        </div>

        {preview.warnings.map((w, i) => (
          <div key={i} className="banner banner-orange row-gap" role="status">
            {w}
          </div>
        ))}

        {preview.outliers.length > 0 && (
          <details className="disclosure row-gap">
            <summary>{zh.market.outliersTitle(preview.outliers.length)}</summary>
            <ul className="group lines">
              {preview.outliers.map((o) => {
                const idx = Number(o.target);
                const row = preview.rows.find((r) => r.index === idx);
                const isExcluded = row?.excluded ?? false;
                return (
                  <li key={o.target} className="row">
                    <div className="row-grow">
                      <div className="row-title">{o.label}</div>
                      <div className="row-secondary">{o.reasons.join("；")}</div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-plain btn-small"
                      onClick={() => toggleIndex(idx, !isExcluded)}
                    >
                      {isExcluded ? zh.market.restoreBtn : zh.market.excludeBtn}
                    </button>
                  </li>
                );
              })}
            </ul>
          </details>
        )}
      </Section>

      <Section title={zh.market.distilledRulesTitle}>
        <div className="group">
          {preview.drop && (
            <div className="row-block">
              <div className="row-title">
                {zh.market.distilledDrop} · {zh.market.eventCount(preview.drop.count)}
              </div>
              <div className="row-secondary row-gap">
                可能性：{fmtProbQty(preview.drop.probability)} · 常见降幅：{fmtSizeQty(preview.drop.size, props.pack.unit)}
              </div>
            </div>
          )}
          {preview.rise && (
            <div className="row-block">
              <div className="row-title">
                {zh.market.distilledRise} · {zh.market.eventCount(preview.rise.count)}
              </div>
              <div className="row-secondary row-gap">
                可能性：{fmtProbQty(preview.rise.probability)} · 常见涨幅：{fmtSizeQty(preview.rise.size, props.pack.unit)}
              </div>
            </div>
          )}
          {preview.unavailable && (
            <div className="row-block">
              <div className="row-title">
                {zh.market.distilledUnavail} · {zh.market.eventCount(preview.unavailable.count)}
              </div>
              <div className="row-secondary row-gap">
                可能性：{fmtProbQty(preview.unavailable.probability)}
              </div>
            </div>
          )}
          <div className="row-block">
            <div className="row-secondary">{zh.market.distilledFlat(preview.flat_count)}</div>
          </div>
        </div>

        <div className="group row-gap">
          <div className="row">
            <span className="row-label">{zh.market.livePriceLabel}</span>
            <input
              className="field row-grow"
              type="number"
              step="any"
              aria-label={zh.market.livePriceLabel}
              placeholder={zh.market.livePricePlaceholder(`${fmtExact(preview.latest_price)}${u}`)}
              value={livePrice}
              onChange={(e) => setLivePrice(e.target.value)}
            />
          </div>
          <div className="row">
            <span className="row-label">{zh.market.waitNameLabel}</span>
            <input
              className="field row-grow"
              aria-label={zh.market.waitNameLabel}
              placeholder={zh.market.waitNamePlaceholder}
              value={waitName}
              onChange={(e) => setWaitName(e.target.value)}
            />
          </div>
        </div>

        <div className="action-bar">
          <span className="action-bar-note" />
          <button type="button" className="btn" disabled={creating} onClick={() => void createTiming()}>
            {zh.market.createTimingBtn}
          </button>
        </div>
      </Section>
    </>
  );
}

export function MarketPage(props: { hash: string }) {
  const toast = useToast();
  const [detail, setDetail] = useState<S["MarketDetail"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.market(props.hash).then(setDetail, (e) => setError(failureText(e)));
  }, [props.hash]);

  async function remove() {
    try {
      await api.removeMarket(props.hash);
      toast(zh.market.deleted);
      go({ page: "home" });
    } catch (e) {
      toast(failureText(e));
    }
  }

  return (
    <>
      <NavBar back={{ label: zh.home, onClick: () => go({ page: "home" }) }} />
      <main className="page fade-in">
        {error && <div className="banner banner-red">{error}</div>}
        {!detail && !error && <Loading />}
        {detail && (
          <>
            <PageTitle>{detail.summary.title}</PageTitle>
            {detail.summary.description && <p className="lead">{detail.summary.description}</p>}

            <div className="btn-row section-actions">
              <span className="badge">
                {detail.summary.mode === "listings" ? zh.market.modeListings : zh.market.modePriceSeries}
              </span>
              <span className="row-secondary">
                {zh.market.collectedAt(detail.summary.collected_at)}
                {detail.summary.source_note ? ` · ${detail.summary.source_note}` : ""}
              </span>
              <ConfirmButton label={zh.delete} confirmLabel={zh.confirmDelete} onConfirm={remove} />
            </div>

            {detail.pack.mode === "listings" && detail.listings_preview && (
              <ListingsBench
                hash={props.hash}
                pack={detail.pack}
                initialPreview={detail.listings_preview}
              />
            )}

            {detail.pack.mode === "price_series" && detail.price_series_preview && (
              <PriceSeriesBench
                hash={props.hash}
                pack={detail.pack}
                initialPreview={detail.price_series_preview}
              />
            )}
          </>
        )}
      </main>
    </>
  );
}
