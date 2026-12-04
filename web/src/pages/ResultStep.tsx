import { useEffect, useMemo, useState } from "react";

import { api, ApiFailure, type ChoiceModel, type S } from "../api/client";
import { issues, toModel, unconfirmed, type Draft } from "../model/draft";
import { fmtNumber, fmtPercent } from "../model/format";
import { getAutoExplain, useLlmSettings } from "../model/llm";
import type { Step } from "../router";
import { Loading, NumberField, Section, Segmented } from "../ui";
import { zh } from "../zh";
import { AskWhatIf } from "./AskWhatIf";
import { forgetExplanations, LlmExplain } from "./LlmExplain";
import { waitingText } from "./ModelStep";
import {
  DistributionHistogram,
  DivergingBars,
  IssueList,
  pastTippingPoint,
  SentenceLines,
  splitVerdict,
  VerdictCardView,
  type VerdictSegment,
} from "./resultParts";

export { pastTippingPoint, splitVerdict };

type Op = S["PatchOp"]["op"];
/** One change of a what-if: a number, or for a cell that holds a level, the level to set. */
export interface OpDraft {
  target: string;
  op: Op;
  value: number | null;
  level: string | null;
  fromLlm?: { quote: string; text: string };
}

/** The levels a what-if target can be set to, when it is a cell that holds a level. */
export function levelsOfTarget(model: ChoiceModel, target: string): S["Level"][] | null {
  const [head, option, criterion] = target.split(".");
  if (head !== "scores" || !option || !criterion) return null;
  if (!model.scores[option]?.[criterion]?.level) return null;
  return model.criteria.find((c) => c.id === criterion)?.levels ?? null;
}

/** The change as the service takes it. A level can only be set; nothing is multiplied or added. */
export function patchOf(model: ChoiceModel, o: OpDraft): S["PatchOp"] {
  return levelsOfTarget(model, o.target) !== null
    ? { target: o.target, op: "set", level: o.level }
    : { target: o.target, op: o.op, value: o.value };
}

export function opReady(model: ChoiceModel, o: OpDraft): boolean {
  if (!o.target) return false;
  return levelsOfTarget(model, o.target) !== null ? o.level !== null : o.value !== null;
}

const OPTION_COLORS = ["var(--accent-fill)", "var(--rival)", "#5e5ce6", "#ac8e68", "#64d2ff", "#ff9f0a"];

function optionName(model: ChoiceModel, id: string | null | undefined): string {
  return model.options.find((o) => o.id === id)?.name ?? "";
}

// ---------- verdict ----------

function VerdictCard(props: { model: ChoiceModel; result: S["ChoiceResult"]; e: S["ChoiceExplanation"] }) {
  const { model, result, e } = props;
  const order = [...model.options].sort((a, b) => (result.win_rates[b.id] ?? 0) - (result.win_rates[a.id] ?? 0));
  const colour = (id: string) => OPTION_COLORS[Math.min(order.findIndex((o) => o.id === id), OPTION_COLORS.length - 1)];
  const none = result.none_feasible_share;
  const segments: VerdictSegment[] = order.map((o) => ({
    key: o.id,
    label: o.name,
    value: result.win_rates[o.id] ?? 0,
    color: colour(o.id),
  }));
  if (none > 0) segments.push({ key: "none", label: zh.noneFeasible, value: none, hatch: true });
  return (
    <VerdictCardView
      title={e.title}
      verdict={e.verdict}
      level={result.verdict.level}
      reminder={e.reminder}
      segments={segments}
      barAriaLabel={`${zh.winRates}：${order
        .map((o) => `${o.name} ${fmtPercent(result.win_rates[o.id] ?? 0)}`)
        .concat(none > 0 ? [`${zh.noneFeasible} ${fmtPercent(none)}`] : [])
        .join("，")}`}
      notes={e.feasibility}
    />
  );
}

// ---------- why ----------

function Contributions(props: { model: ChoiceModel; result: S["ChoiceResult"]; why: S["WhySection"] }) {
  const { model, result, why } = props;
  const lead = optionName(model, result.verdict.winner);
  const second = optionName(model, result.verdict.runner_up);
  // "为什么是 B（按中心值计算，…）": the parenthesis reads better as a line under the heading.
  const at = why.title.indexOf("（");
  const heading = at > 0 ? why.title.slice(0, at) : why.title;
  const aside = at > 0 ? why.title.slice(at + 1).replace(/）$/, "") : undefined;
  return (
    <DivergingBars
      title={heading}
      lead={aside}
      footer={why.note ?? undefined}
      leftLabel={zh.favours(second)}
      rightLabel={zh.favours(lead)}
      items={why.lines.map((l) => ({ key: l.criterion, name: l.name, value: l.diff, text: l.text }))}
    />
  );
}

// ---------- margin ----------

function MarginChart(props: { model: ChoiceModel; result: S["ChoiceResult"]; margin: S["Margin"] }) {
  const { margin } = props;
  const marks: [string, number][] = [
    ["5%", margin.p5],
    ["50%", margin.p50],
    ["95%", margin.p95],
  ];
  const lead = optionName(props.model, props.result.verdict.winner);
  const second = optionName(props.model, props.result.verdict.runner_up);
  return (
    <DistributionHistogram
      title={zh.marginTitle}
      footer={zh.marginCaption(lead, second, fmtPercent(margin.used_share))}
      ariaLabel={`${zh.marginTitle}：${marks.map(([l, v]) => `${l} ${zh.percentiles} ${v.toFixed(2)}`).join("，")}`}
      binEdges={margin.bin_edges}
      counts={margin.counts}
      marks={marks.map(([label, value]) => ({ label, value, text: `${value >= 0 ? "+" : ""}${value.toFixed(2)}` }))}
    />
  );
}

// ---------- what if ----------

function targets(model: ChoiceModel): { group: string; items: { value: string; label: string }[] }[] {
  return [
    {
      group: zh.targetGroups.scores,
      items: model.options.flatMap((o) =>
        model.criteria.map((c) => ({ value: `scores.${o.id}.${c.id}`, label: zh.scoreTarget(o.name, c.name) })),
      ),
    },
    {
      group: zh.targetGroups.weights,
      items: model.criteria.length > 1 ? model.criteria.map((c) => ({ value: `weights.${c.id}`, label: zh.weightTarget(c.name) })) : [],
    },
    {
      group: zh.targetGroups.constraints,
      items: (model.constraints ?? []).map((k, i) => ({
        value: `constraints.${i}.threshold`,
        label: zh.constraintTarget(model.criteria.find((c) => c.id === k.criterion)?.name ?? k.criterion, k.op === "<=" ? "≤" : "≥"),
      })),
    },
  ].filter((g) => g.items.length > 0);
}

function WhatIf(props: {
  model: ChoiceModel;
  samples: number;
  seed: number;
  ops: OpDraft[];
  setOps: (ops: OpDraft[]) => void;
  llm: S["LlmSettings"];
}) {
  const { model, ops, setOps, llm } = props;
  // What came back, and the changes it came back for. Once the form says something else, the
  // answer on screen would be the answer to another question, so it is no longer shown.
  const [answer, setAnswer] = useState<{
    ops: OpDraft[];
    outcome?: S["WhatIfResponse"];
    error?: string;
    issues?: S["Issue"][];
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const current = answer !== null && answer.ops === ops ? answer : null;
  const outcome = current?.outcome ?? null;
  const error = current?.error ?? null;
  const errorIssues = current?.issues ?? [];
  const groups = targets(model);
  const first = groups[0]?.items[0]?.value ?? "";
  const ready = ops.length > 0 && ops.every((o) => opReady(model, o));
  const hasLevels = model.criteria.some((c) => c.levels);
  const hasLlmOps = ops.some((o) => o.fromLlm !== undefined);
  const change = (i: number, patch: Partial<OpDraft>) =>
    setOps(ops.map((x, j) => (j === i ? { ...x, ...patch, fromLlm: undefined } : x)));

  async function run() {
    setBusy(true);
    setAnswer(null);
    try {
      const r = await api.whatif(
        model,
        ops.map((o) => patchOf(model, o)),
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
    <Section
      title={zh.whatifTitle}
      lead={zh.whatifLead}
      footer={hasLevels ? zh.levelScoresNotAnalysed : undefined}
      id="whatif"
    >
      <div className="group">
        {llm.configured && <AskWhatIf model={model} baseUrl={llm.base_url} onApply={setOps} />}
        {hasLlmOps && (
          <div className="row-block">
            <div className="banner banner-neutral" role="status">
              {zh.askWhatIfBanner}
            </div>
          </div>
        )}
        {ops.map((o, i) => {
          const levels = levelsOfTarget(model, o.target);
          return (
          <div className="row-block" key={i}>
            <div className="op-row">
              <select
                className="select"
                aria-label={zh.whatifTarget}
                value={o.target}
                // Another target is another kind of thing: what was typed for the old one is dropped.
                onChange={(e) => change(i, { target: e.target.value, value: null, level: null })}
              >
                {groups.map((g) => (
                  <optgroup key={g.group} label={g.group}>
                    {g.items.map((t) => (
                      <option key={t.value} value={t.value}>
                        {t.label}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
              <Segmented<Op>
                small
                label={zh.whatifHow}
                value={levels ? "set" : o.op}
                onChange={(op) => change(i, { op })}
                // "Multiply by" and "add" mean nothing for a level.
                options={(["set", "scale", "shift"] as const).map((v) => ({
                  value: v,
                  label: zh.whatifOps[v],
                  disabled: levels !== null && v !== "set",
                }))}
              />
              {levels ? (
                <select
                  className="select"
                  aria-label={zh.whatifLevel}
                  value={o.level ?? ""}
                  onChange={(e) => change(i, { level: e.target.value })}
                >
                  <option value="" disabled>
                    {zh.chooseLevel}
                  </option>
                  {levels.map((level) => (
                    <option key={level.id} value={level.id}>
                      {level.label}
                    </option>
                  ))}
                </select>
              ) : (
                <NumberField label={zh.whatifValue} value={o.value} onChange={(n) => change(i, { value: n })} />
              )}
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
            {levels && <div className="op-note">{zh.whatifLevelOnly}</div>}
            {o.fromLlm && (
              <div className="op-note">{zh.askWhatIfRowQuote(o.fromLlm.quote, o.fromLlm.text)}</div>
            )}
          </div>
          );
        })}
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-plain"
            onClick={() => setOps([...ops, { target: first, op: "set", value: null, level: null }])}
          >
            {zh.whatifAdd}
          </button>
          <button type="button" className="btn" disabled={!ready || busy} onClick={() => void run()} aria-busy={busy}>
            {busy && <span className="spinner spinner-small" aria-hidden />}
            {busy ? zh.whatifRunning : zh.whatifCompare}
          </button>
        </div>
      </div>
      {error && (
        <div className="banner banner-red" style={{ marginTop: "0.75rem" }}>
          <div>
            <div>{error}</div>
            <IssueList issues={errorIssues} />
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
            <span className={`badge ${outcome.result.winner_changed ? "badge-orange" : ""}`}>
              {outcome.explanation.flipped}
            </span>
            <span className="row-secondary num">
              {model.options
                .map(
                  (opt) =>
                    `${opt.name} ${fmtPercent(outcome.result.before.win_rates[opt.id] ?? 0)} → ${fmtPercent(
                      outcome.result.after.win_rates[opt.id] ?? 0,
                    )}`,
                )
                .join("　")}
            </span>
          </div>
        </div>
      )}
    </Section>
  );
}

// ---------- the step ----------

type Solved = {
  key: string;
  response?: S["SolveResponse"];
  error?: string;
  /** The places the refusal names, each with what is wrong there. */
  issues?: S["Issue"][];
  unconfirmed?: string[];
};

// Results are a pure function of (model, samples, seed), so switching tabs need not recompute.
const cache = new Map<string, Solved>();

/** Forget every result. For tests: one test's answers must not stand in for another's. */
export function forgetResults(): void {
  cache.clear();
  forgetExplanations();
}
const CACHE_SIZE = 8;

function remember(solved: Solved): Solved {
  cache.delete(solved.key);
  cache.set(solved.key, solved);
  while (cache.size > CACHE_SIZE) cache.delete(cache.keys().next().value!);
  return solved;
}

export function ResultStep(props: { draft: Draft; edit: (step: Step) => void }) {
  const { draft } = props;
  const { settings: llm } = useLlmSettings();
  const model = useMemo(() => toModel(draft), [draft]);
  const [samples, setSamples] = useState(10_000);
  const [seed, setSeed] = useState(0);
  const [solved, setSolved] = useState<Solved | null>(null);
  const [freshKey, setFreshKey] = useState<string | null>(null);
  const [ops, setOps] = useState<OpDraft[]>([]);
  const pending = unconfirmed(draft);
  const key = model && pending.length === 0 ? JSON.stringify([model, samples, seed]) : "";

  useEffect(() => {
    if (!key || !model || cache.has(key)) return;
    let live = true;
    api.solve(model, samples, seed).then(
      (response) => {
        if (!live) return;
        setSolved(remember({ key, response }));
        setFreshKey(key);
      },
      (e: unknown) => {
        if (!live) return;
        if (e instanceof ApiFailure && e.error.code === "unconfirmed") {
          setSolved({ key, unconfirmed: e.error.targets ?? [], error: e.message });
        } else if (e instanceof ApiFailure) setSolved({ key, error: e.message, issues: e.error.issues ?? [] });
        else setSolved({ key, error: zh.networkError });
      },
    );
    return () => {
      live = false;
    };
    // `key` encodes model, samples and seed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  if (!model || pending.length > 0) {
    const n = pending.length || issues(draft).length;
    return (
      <div className="center-state fade-in">
        <div>{pending.length > 0 ? waitingText(pending) : zh.problemsBlock(n)}</div>
        <button type="button" className="btn" onClick={() => props.edit("model")}>
          {zh.editModel}
        </button>
      </div>
    );
  }
  const current = solved?.key === key ? solved : cache.get(key);
  if (!current) return <Loading label={zh.computing} />;
  if (current.error || !current.response) {
    return (
      <div className="center-state">
        <div>{current.error}</div>
        <IssueList issues={current.issues ?? []} />
        <button type="button" className="btn" onClick={() => props.edit("model")}>
          {zh.editModel}
        </button>
      </div>
    );
  }

  const { result, explanation: e } = current.response;
  const opsOrDefault: OpDraft[] =
    ops.length > 0
      ? ops
      : [{ target: targets(model)[0]?.items[0]?.value ?? "", op: "scale", value: null, level: null }];

  const tryLine = (line: S["Line"]) => {
    const t = (result.tipping_points ?? []).find((p) => p.target === line.target);
    if (t && t.flips_at !== null) {
      // A cell that holds a level is tried at the level the engine named; a number, just past
      // the value where the verdict turns.
      if (t.level) setOps([{ target: t.target, op: "set", value: null, level: t.level }]);
      else setOps([{ target: t.target, op: "set", value: pastTippingPoint(t.flips_at, t.current), level: null }]);
    } else if (line.target?.startsWith("constraints.")) {
      const index = Number(line.target.split(".")[1]);
      const gap = result.constraint_gaps.find((g) => g.index === index);
      const k = model.constraints?.[index];
      if (k && gap) {
        const value = k.op === "<=" ? k.threshold + gap.gap : k.threshold - gap.gap;
        setOps([{ target: line.target, op: "set", value: Number(value.toPrecision(4)), level: null }]);
      }
    }
    document.getElementById("whatif")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <>
      <VerdictCard model={model} result={result} e={e} />
      {e.gaps && <SentenceLines section={e.gaps} onTry={tryLine} canTry={(l) => !!l.target} />}
      {e.why && <Contributions model={model} result={result} why={e.why} />}
      {e.tipping && (
        <SentenceLines
          section={e.tipping}
          onTry={tryLine}
          canTry={(l) => (result.tipping_points ?? []).some((t) => t.target === l.target && t.flips_at !== null)}
        />
      )}
      {e.info && <SentenceLines section={e.info} numbered />}
      {result.margin && <MarginChart model={model} result={result} margin={result.margin} />}
      {e.notes.length > 0 && (
        <Section>
          {e.notes.map((note) => (
            <div className="banner" key={note}>
              {note}
            </div>
          ))}
        </Section>
      )}
      {llm.configured && (
        <LlmExplain
          key={key}
          solveKey={key}
          model={model}
          samples={samples}
          seed={seed}
          baseUrl={llm.base_url}
          autoRun={freshKey === key && getAutoExplain()}
        />
      )}
      <WhatIf model={model} samples={samples} seed={seed} ops={opsOrDefault} setOps={setOps} llm={llm} />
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
          {e.origins && (
            <details className="disclosure">
              <summary>{e.origins.title}</summary>
              <ul className="lines">
                {e.origins.items.map((item) => (
                  <li className="row-block origin" key={item.target}>
                    <div>{item.text}</div>
                    {item.reason && <div className="row-secondary">{`${zh.reason}：${item.reason}`}</div>}
                    {(item.quotes ?? []).map((quote, i) => (
                      <div className="row-secondary" key={i}>
                        {quote}
                      </div>
                    ))}
                  </li>
                ))}
              </ul>
            </details>
          )}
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
          </details>
        </div>
      </Section>
      <p className="meta">{e.meta}</p>
    </>
  );
}

