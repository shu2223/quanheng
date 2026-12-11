// The result of a timing decision (design 11.2): the verdict, what each way costs, what may
// happen, why, what would turn the verdict, and what changing a number does. Every sentence is
// the engine's; this page only lays them out.
import { useEffect, useMemo, useState } from "react";

import { api, ApiFailure, type S } from "../api/client";
import { fmtMoney, fmtNumber, fmtPercent } from "../model/format";
import { timingIssues, timingUnconfirmed, toTimingModel, type TimingDraft } from "../model/timing";
import { Loading, NumberField, Section, Segmented } from "../ui";
import { zh } from "../zh";
import {
  DistributionHistogram,
  DivergingBars,
  IssueList,
  SentenceLines,
  VerdictCardView,
  type VerdictSegment,
} from "./resultParts";

const T = zh.timing;
type Op = S["PatchOp"]["op"];
/** One change of a what-if: a number to set, multiply by or add to an input. */
interface TimingOp {
  target: string;
  op: Op;
  value: number | null;
}

/**
 * A value of an input just past the point where the verdict turns, so that trying it really
 * turns it, and still inside the range the engine searched. When the range ends before the
 * point can be crossed there is nothing to try, and null says so.
 */
export function pastTimingTipping(point: S["TimingTippingPoint"]): number | null {
  const { flips_at: flips, until, current } = point;
  if (flips === null) return null;
  const inside = (x: number) => Math.min(point.search_high, Math.max(point.search_low, x));
  if (until !== null) {
    const middle = inside((flips + until) / 2);
    return middle > Math.min(flips, until) && middle < Math.max(flips, until) ? middle : null;
  }
  if (flips === current) return flips >= point.search_low && flips <= point.search_high ? flips : null;
  const step = Math.abs(flips - current) * 0.02 || Math.abs(flips) * 0.01 || 0.01;
  const clamped = inside(flips < current ? flips - step : flips + step);
  const rounded =
    clamped === point.search_low || clamped === point.search_high ? clamped : inside(Number(clamped.toPrecision(4)));
  const crossed = flips < current ? rounded < flips : rounded > flips;
  return crossed ? rounded : null;
}

// ---------- what if ----------

function TimingWhatIf(props: {
  model: S["TimingSolveRequest"]["model"];
  inputs: S["TimingInputInfo"][];
  unit: string;
  names: { now: string; wait: string };
  samples: number;
  seed: number;
  ops: TimingOp[];
  setOps: (ops: TimingOp[]) => void;
}) {
  const { ops, setOps, inputs } = props;
  // What came back, and the changes it came back for: once the form says something else, the
  // answer on screen would answer another question, so it is no longer shown.
  const [answer, setAnswer] = useState<{
    ops: TimingOp[];
    outcome?: S["TimingWhatIfResponse"];
    error?: string;
    issues?: S["Issue"][];
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const current = answer !== null && answer.ops === ops ? answer : null;
  const outcome = current?.outcome ?? null;
  const kindOf = (target: string) => inputs.find((i) => i.target === target)?.kind ?? "money";
  const isShare = (o: TimingOp) => kindOf(o.target) !== "money" && o.op !== "scale";
  const ready = ops.length > 0 && ops.every((o) => o.target !== "" && o.value !== null);
  const change = (i: number, patch: Partial<TimingOp>) =>
    setOps(ops.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const first = inputs[0]?.target ?? "";

  async function run() {
    setBusy(true);
    setAnswer(null);
    try {
      const r = await api.timingWhatIf(
        props.model,
        ops.map((o) => ({ target: o.target, op: o.op, value: o.value })),
        props.samples,
        props.seed,
      );
      setAnswer({ ops, outcome: r });
    } catch (e) {
      setAnswer(
        e instanceof ApiFailure
          ? { ops, error: e.message, issues: e.error.issues ?? [] }
          : { ops, error: zh.networkError },
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title={zh.whatifTitle} lead={T.whatifLead} id="timing-whatif">
      <div className="group">
        {ops.map((o, i) => (
          <div className="row-block" key={i}>
            <div className="op-row">
              <select
                className="select"
                aria-label={zh.whatifTarget}
                value={o.target}
                // Another input is another kind of thing: what was typed for the old one is dropped.
                onChange={(e) => change(i, { target: e.target.value, value: null })}
              >
                {inputs.map((input) => (
                  <option key={input.target} value={input.target}>
                    {input.stated ? `${input.name}（${input.stated}）` : input.name}
                  </option>
                ))}
              </select>
              <Segmented<Op>
                small
                label={zh.whatifHow}
                value={o.op}
                onChange={(op) => {
                  // A share is typed as a percent to set or add to, and as a plain factor to multiply by.
                  const was = isShare(o);
                  const next = { ...o, op };
                  change(i, { op, ...(was !== isShare(next) ? { value: null } : {}) });
                }}
                options={(["set", "scale", "shift"] as const).map((v) => ({ value: v, label: zh.whatifOps[v] }))}
              />
              <span className="op-value">
                <NumberField
                  label={zh.whatifValue}
                  value={o.value}
                  percent={isShare(o)}
                  onChange={(n) => change(i, { value: n })}
                />
                <span className="unit">
                  {o.op === "scale" ? T.whatifUnitTimes : isShare(o) ? T.whatifUnitPercent : props.unit}
                </span>
              </span>
              {ops.length > 1 ? (
                <button
                  type="button"
                  className="remove-btn"
                  aria-label={zh.removeChange(i + 1)}
                  onClick={() => setOps(ops.filter((_, j) => j !== i))}
                >
                  {zh.remove}
                </button>
              ) : (
                <span />
              )}
            </div>
          </div>
        ))}
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-plain"
            onClick={() => setOps([...ops, { target: first, op: "set", value: null }])}
          >
            {zh.whatifAdd}
          </button>
          <button type="button" className="btn" disabled={!ready || busy} onClick={() => void run()} aria-busy={busy}>
            {busy && <span className="spinner spinner-small" aria-hidden />}
            {busy ? zh.whatifRunning : zh.whatifCompare}
          </button>
        </div>
      </div>
      {current?.error && (
        <div className="banner banner-red" style={{ marginTop: "0.75rem" }}>
          <div>
            <div>{current.error}</div>
            <IssueList issues={current.issues ?? []} />
          </div>
        </div>
      )}
      {outcome && (
        <div className="group fade-in" style={{ marginTop: "0.75rem" }}>
          {outcome.explanation.changes.map((line) => (
            <div className="row" key={line}>
              {line}
            </div>
          ))}
          <div className="row-block">
            <dl className="compare">
              <dt>{zh.whatifBefore}</dt>
              <dd>{outcome.explanation.before}</dd>
              <dt>{zh.whatifAfter}</dt>
              <dd>{outcome.explanation.after}</dd>
            </dl>
          </div>
          <div className="row">
            <span className={`badge ${outcome.result.winner_changed ? "badge-orange" : ""}`}>{outcome.explanation.flipped}</span>
            <span className="row-secondary num">
              {(["now", "wait"] as const)
                .map(
                  (way) =>
                    `${props.names[way]} ${fmtPercent(outcome.result.before.win_rates[way] ?? 0)} → ${fmtPercent(
                      outcome.result.after.win_rates[way] ?? 0,
                    )}`,
                )
                .join("　")}
            </span>
          </div>
          {outcome.explanation.notes.map((note) => (
            <div className="row row-secondary" key={note}>
              {note}
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

// ---------- the step ----------

type Solved = {
  key: string;
  response?: S["TimingSolveResponse"];
  error?: string;
  issues?: S["Issue"][];
  unconfirmed?: string[];
};

// A result is a pure function of (model, samples, seed), so switching pages need not recompute.
const cache = new Map<string, Solved>();
const CACHE_SIZE = 8;

/** Forget every result. For tests: one test's answers must not stand in for another's. */
export function forgetTimingResults(): void {
  cache.clear();
}

function remember(solved: Solved): Solved {
  cache.delete(solved.key);
  cache.set(solved.key, solved);
  while (cache.size > CACHE_SIZE) cache.delete(cache.keys().next().value!);
  return solved;
}

export function TimingResultStep(props: { draft: TimingDraft; edit: () => void }) {
  const { draft } = props;
  const model = useMemo(() => toTimingModel(draft), [draft]);
  const [samples, setSamples] = useState(10_000);
  const [seed, setSeed] = useState(0);
  const [solved, setSolved] = useState<Solved | null>(null);
  const [ops, setOps] = useState<TimingOp[]>([]);
  const pending = timingUnconfirmed(draft);
  const key = model && pending.length === 0 ? JSON.stringify([model, samples, seed]) : "";

  useEffect(() => {
    if (!key || !model || cache.has(key)) return;
    const controller = new AbortController();
    let live = true;
    api.timingSolve(model, samples, seed, controller.signal).then(
      (response) => {
        if (live) setSolved(remember({ key, response }));
      },
      (e: unknown) => {
        if (!live || (e instanceof DOMException && e.name === "AbortError")) return;
        if (e instanceof ApiFailure && e.error.code === "unconfirmed") {
          setSolved({ key, unconfirmed: e.error.targets ?? [], error: T.unconfirmed409 });
        } else if (e instanceof ApiFailure) setSolved({ key, error: e.message, issues: e.error.issues ?? [] });
        else setSolved({ key, error: zh.networkError });
      },
    );
    return () => {
      live = false;
      controller.abort();
    };
    // `key` encodes model, samples and seed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const back = (
    <button type="button" className="btn" onClick={props.edit}>
      {T.editTiming}
    </button>
  );
  if (!model || pending.length > 0) {
    return (
      <div className="center-state fade-in">
        <div>{pending.length > 0 ? T.unconfirmedBlock(pending.length) : T.problemsBlock(timingIssues(draft).length)}</div>
        {back}
      </div>
    );
  }
  const now = solved?.key === key ? solved : cache.get(key);
  if (!now) return <Loading label={zh.computing} />;
  if (now.error || !now.response) {
    return (
      <div className="center-state">
        <div>{now.error}</div>
        <IssueList issues={now.issues ?? []} />
        {now.unconfirmed && now.unconfirmed.length > 0 && (
          <ul className="plain-list issue-list">
            {now.unconfirmed.map((target) => (
              <li key={target}>
                <code className="finding-loc">{target}</code>
              </li>
            ))}
          </ul>
        )}
        {back}
      </div>
    );
  }

  const { result, explanation: e } = now.response;
  const names = {
    now: draft.now.name.trim() || T.defaultNowName,
    wait: draft.wait.name.trim() || T.defaultWaitName,
  };
  const leader = result.verdict.winner;
  const colour = { now: leader === "wait" ? "var(--rival)" : "var(--accent-fill)", wait: leader === "wait" ? "var(--accent-fill)" : "var(--rival)" };
  const order = (["now", "wait"] as const).slice().sort((a, b) => (result.win_rates[b] ?? 0) - (result.win_rates[a] ?? 0));
  const segments: VerdictSegment[] = order.map((way) => ({
    key: way,
    label: names[way],
    value: result.win_rates[way] ?? 0,
    color: colour[way],
    suffix: T.groupsSuffix,
  }));
  const unit = draft.unit ? ` ${draft.unit}` : "";
  const savings = (v: number) => `${v > 0 ? "+" : ""}${fmtMoney(v)}${unit}`;
  const marks = [
    { label: "5%", value: result.savings.p5 },
    { label: "50%", value: result.savings.p50 },
    { label: "95%", value: result.savings.p95 },
  ];
  const points = result.tipping_points ?? [];
  const pointOf = (line: S["Line"]) => points.find((p) => p.target === line.target);
  const try_ = (line: S["Line"]) => {
    const p = pointOf(line);
    const value = p ? pastTimingTipping(p) : null;
    if (p && value !== null) {
      setOps([{ target: p.target, op: "set", value }]);
      document.getElementById("timing-whatif")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };
  const lead = leader === "wait" ? names.wait : names.now;
  const other = leader === "wait" ? names.now : names.wait;
  const opsOrDefault: TimingOp[] = ops.length > 0 ? ops : [{ target: e.inputs[0]?.target ?? "", op: "set", value: null }];

  return (
    <>
      <VerdictCardView
        title={e.title}
        headline={e.verdict_headline ?? ""}
        detail={e.verdict_detail || undefined}
        level={result.verdict.level}
        reminder={e.reminder}
        showBar={result.verdict.level !== "fixed"}
        segments={segments}
        barAriaLabel={T.winRatesAria(segments.map((s) => `${s.label} ${fmtPercent(s.value)}${T.groupsSuffix}`))}
        notes={e.caveats}
      />
      <SentenceLines section={e.costs} />
      <Section
        title={e.outcomes.title}
        footer={
          draft.plan_change !== null
            ? [e.outcomes.note, T.outcomePlanNote].filter(Boolean).join(" ")
            : e.outcomes.note
        }
      >
        <div className="group">
          <div className="table-scroll">
            <table className="outcome-table">
              <thead>
                <tr>
                  <th scope="col">{T.outcomeCols.outcome}</th>
                  <th scope="col">{T.outcomeCols.probability}</th>
                  <th scope="col">{names.now}</th>
                  <th scope="col">{names.wait}</th>
                </tr>
              </thead>
              <tbody>
                {e.outcomes.rows.map((row) => (
                  <tr key={row.outcome}>
                    <th scope="row">{row.label}</th>
                    <td>{row.probability}</td>
                    <td>{row.now}</td>
                    <td>{row.wait}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </Section>
      {e.why && (
        <DivergingBars
          title={e.why.heading ?? e.why.title}
          lead={e.why.subtitle || undefined}
          leftLabel={zh.favours(other)}
          rightLabel={zh.favours(lead)}
          items={e.why.lines.map((l) => ({ key: l.term, name: l.name, value: l.value, text: l.text }))}
        />
      )}
      {e.tipping && (
        <SentenceLines
          section={e.tipping}
          onTry={try_}
          canTry={(line) => {
            const p = pointOf(line);
            return p !== undefined && pastTimingTipping(p) !== null;
          }}
        />
      )}
      {e.info && <SentenceLines section={e.info} numbered />}
      <DistributionHistogram
        title={T.savingsTitle}
        footer={T.savingsCaption(names.wait, names.now)}
        ariaLabel={`${T.savingsTitle}：${marks.map((m) => `${m.label} ${zh.percentiles} ${savings(m.value)}`).join("，")}`}
        binEdges={result.savings.bin_edges}
        counts={result.savings.counts}
        marks={marks.map((m) => ({ label: m.label, value: m.value, text: savings(m.value) }))}
        positiveColor={colour.wait}
        negativeColor={colour.now}
      />
      {e.notes.length > 0 && (
        <Section>
          {e.notes.map((note) => (
            <div className="banner" key={note}>
              {note}
            </div>
          ))}
        </Section>
      )}
      <TimingWhatIf
        model={model}
        inputs={e.inputs}
        unit={draft.unit}
        names={names}
        samples={samples}
        seed={seed}
        ops={opsOrDefault}
        setOps={setOps}
      />
      <Section>
        <div className="group">
          <details className="disclosure">
            <summary>{e.assumptions.title}</summary>
            <ul className="lines">
              {e.assumptions.notes.map((a) => (
                <li className="row row-secondary" key={a}>
                  {a}
                </li>
              ))}
            </ul>
          </details>
          <details className="disclosure">
            <summary>{zh.settings}</summary>
            <div className="row">
              <span className="row-grow">{zh.samples}</span>
              <Segmented<string>
                small
                label={zh.samples}
                value={String(samples)}
                onChange={(v) => setSamples(Number(v))}
                options={[1_000, 10_000, 100_000].map((v) => ({ value: String(v), label: fmtNumber(v) }))}
              />
            </div>
            <div className="row">
              <span className="row-grow">{zh.seed}</span>
              <NumberField
                label={zh.seed}
                value={seed}
                onChange={(n) => {
                  if (n !== null && Number.isInteger(n) && n >= 0) setSeed(n);
                }}
              />
            </div>
            <p className="meta" style={{ padding: "0.5rem 1rem" }}>
              {e.meta}
            </p>
          </details>
        </div>
      </Section>
    </>
  );
}
