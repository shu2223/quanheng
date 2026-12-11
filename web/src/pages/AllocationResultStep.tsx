// The result of an allocation decision (design 7, 8, 11.2):
// choice verdict + plan verdict, candidate switcher, horizontal lower..upper interval tracks,
// why-plan & why-choice bars, tipping points with try-it, info & sensitivities, warnings,
// and counterfactual what-if (including flexible bounds). Every conclusion sentence comes from the engine.
import { useEffect, useMemo, useState } from "react";

import { api, ApiFailure, type AllocationModel, type S } from "../api/client";
import {
  allocationIssues,
  allocationUnconfirmed,
  toAllocationModel,
  type AllocationDraft,
  type AllocationFlexibleCategory,
} from "../model/allocation";
import { fmtMoney, fmtNumber, fmtPercent } from "../model/format";
import { Loading, NumberField, Section, Segmented } from "../ui";
import { zh } from "../zh";
import {
  DivergingBars,
  IssueList,
  SentenceLines,
  VerdictCardView,
  type VerdictSegment,
} from "./resultParts";

const A = zh.allocation;
const PALETTE = ["var(--accent-fill)", "#bf5af2", "#ff9f0a", "#30d158", "#64d2ff", "#ff375f", "#ac8e68", "#5e5ce6"];
type Op = S["PatchOp"]["op"];

interface AllocOp {
  target: string;
  op: Op;
  value: number | null;
}

/** A value just past the tipping point inside [search_low, search_high] so trying it crosses. */
export function pastAllocationTipping(point: S["AllocationTippingPoint"]): number | null {
  const { flips_at: flips, current, search_low, search_high } = point;
  if (flips === null) return null;
  const lowBound = point.target === "total" ? Math.max(search_low, 1e-6) : search_low;
  const clamp = (x: number) => Math.min(search_high, Math.max(lowBound, x));
  if (Math.abs(flips - current) <= 1e-12) return clamp(flips);
  const step = Math.abs(flips - current) * 0.02 || Math.abs(flips) * 0.01 || 0.01;
  const raw = clamp(flips < current ? flips - step : flips + step);
  const rounded =
    raw === lowBound || raw === search_high ? raw : clamp(Number(raw.toPrecision(4)));
  const crossed = flips < current ? rounded < flips : rounded > flips;
  return crossed ? rounded : raw;
}

type WhatIfTarget = { target: string; label: string; isWeight?: boolean; isScore?: boolean };

function allWhatIfTargets(
  draft: AllocationDraft,
  inputs: S["AllocationInputInfo"][],
): WhatIfTarget[] {
  const out: WhatIfTarget[] = inputs.map((inp) => ({
    target: inp.target,
    label: inp.stated ? `${inp.name}（${inp.stated}）` : inp.name,
    isScore: inp.target.startsWith("options.") && inp.target.endsWith(".value"),
  }));
  const unit = draft.unit ? ` ${draft.unit}` : "";
  for (const c of draft.categories) {
    if (c.kind === "flexible") {
      const name = c.name.trim() || c.id;
      if (c.lower !== null) {
        out.push({
          target: `categories.${c.id}.lower`,
          label: `“${name}”的下限（${fmtNumber(c.lower)}${unit}）`,
        });
      }
      if (c.upper !== null) {
        out.push({
          target: `categories.${c.id}.upper`,
          label: `“${name}”的上限（${fmtNumber(c.upper)}${unit}）`,
        });
      }
    }
  }
  const wVals = draft.weights.values;
  const wSum = Object.values(wVals).reduce((a, b) => a + b, 0);
  if (wSum > 0) {
    for (const [wid, w] of Object.entries(wVals)) {
      const cat = draft.categories.find((c) => c.id === wid);
      const wName = cat ? cat.name.trim() || wid : (draft.choice?.name.trim() || wid);
      out.push({
        target: `weights.${wid}`,
        label: `“${wName}”的权重（${fmtPercent(w / wSum)}）`,
        isWeight: true,
      });
    }
  }
  return out;
}

function AllocationWhatIf(props: {
  model: AllocationModel;
  targets: WhatIfTarget[];
  unit: string;
  samples: number;
  seed: number;
  ops: AllocOp[];
  setOps: (ops: AllocOp[]) => void;
}) {
  const { ops, setOps, targets } = props;
  const [answer, setAnswer] = useState<{
    ops: AllocOp[];
    outcome?: S["AllocationWhatIfResponse"];
    error?: string;
    issues?: S["Issue"][];
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const current = answer !== null && answer.ops === ops ? answer : null;
  const outcome = current?.outcome ?? null;
  const ready = ops.length > 0 && ops.every((o) => o.target !== "" && o.value !== null);
  const change = (i: number, patch: Partial<AllocOp>) =>
    setOps(ops.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const first = targets[0]?.target ?? "total";
  const hasBoundOp = ops.some((o) => o.target.endsWith(".lower") || o.target.endsWith(".upper"));
  const metaOf = (target: string) => targets.find((t) => t.target === target);
  // A weight is a share: typed as a percent to set or add to, as a plain factor to multiply by.
  const isWeightShare = (o: AllocOp) => Boolean(metaOf(o.target)?.isWeight) && o.op !== "scale";

  async function run() {
    setBusy(true);
    setAnswer(null);
    try {
      const r = await api.allocationWhatIf(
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
    <Section title={zh.whatifTitle} lead={A.whatifLead} footer={hasBoundOp ? A.boundTargetHint : undefined} id="allocation-whatif">
      <div className="group">
        {ops.map((o, i) => {
          const meta = metaOf(o.target);
          const unitLabel =
            o.op === "scale"
              ? zh.timing.whatifUnitTimes
              : isWeightShare(o)
                ? zh.timing.whatifUnitPercent
                : meta?.isScore
                  ? "分"
                  : props.unit;
          return (
            <div className="row-block" key={i}>
              <div className="op-row">
                <select
                  className="select"
                  aria-label={zh.whatifTarget}
                  value={o.target}
                  onChange={(e) => change(i, { target: e.target.value, value: null })}
                >
                  {targets.map((t) => (
                    <option key={t.target} value={t.target}>
                      {t.label}
                    </option>
                  ))}
                </select>
                <Segmented<Op>
                  small
                  label={zh.whatifHow}
                  value={o.op}
                  onChange={(op) => {
                    const was = isWeightShare(o);
                    const next = { ...o, op };
                    change(i, { op, ...(was !== isWeightShare(next) ? { value: null } : {}) });
                  }}
                  options={(["set", "scale", "shift"] as const).map((v) => ({ value: v, label: zh.whatifOps[v] }))}
                />
                <span className="op-value">
                  <NumberField
                    label={zh.whatifValue}
                    value={o.value}
                    percent={isWeightShare(o)}
                    onChange={(n) => change(i, { value: n })}
                  />
                  {unitLabel && <span className="unit">{unitLabel}</span>}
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
          );
        })}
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
              {outcome.explanation.before_choice && outcome.explanation.after_choice && (
                <>
                  <dt>{zh.whatifBefore}</dt>
                  <dd>{outcome.explanation.before_choice}</dd>
                  <dt>{zh.whatifAfter}</dt>
                  <dd>{outcome.explanation.after_choice}</dd>
                </>
              )}
              <dt>{zh.whatifBefore}</dt>
              <dd>{outcome.explanation.before_plan}</dd>
              <dt>{zh.whatifAfter}</dt>
              <dd>{outcome.explanation.after_plan}</dd>
            </dl>
          </div>
          <div className="row" style={{ gap: "0.5rem", flexWrap: "wrap" }}>
            {outcome.explanation.choice_flipped && (
              <span className={`badge ${outcome.result.winner_changed ? "badge-orange" : ""}`}>
                {outcome.explanation.choice_flipped}
              </span>
            )}
            <span className="row-secondary">{outcome.explanation.plan_level_note}</span>
          </div>
          {outcome.explanation.plan_handoff && (
            <div className="row row-secondary">{outcome.explanation.plan_handoff}</div>
          )}
          {outcome.explanation.plan_title && (
            <div className="row" style={{ fontWeight: 500 }}>
              {outcome.explanation.plan_title}
            </div>
          )}
          {outcome.explanation.plan_lines.map((line) => (
            <div className="row num" key={line}>
              {line}
            </div>
          ))}
          {outcome.explanation.warnings.map((w) => (
            <div className="row row-secondary" key={w}>
              {w}
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}

// ---------- horizontal lower..upper interval track ----------

function PlanTrackRow(props: {
  row: S["AllocationPlanRow"];
  lower: number;
  upper: number;
  unit: string;
}) {
  const { row, lower, upper } = props;
  const span = Math.max(upper - lower, 1e-12);
  const pct = (v: number) => `${Math.max(0, Math.min(100, ((v - lower) / span) * 100)).toFixed(2)}%`;
  const hasBand = row.p5 !== null && row.p95 !== null && row.p95 > row.p5;
  const unit = props.unit ? ` ${props.unit}` : "";
  const aria = A.planTrackAria(
    row.name,
    fmtMoney(lower),
    fmtMoney(upper),
    row.p5 !== null ? fmtMoney(row.p5) : null,
    row.p95 !== null ? fmtMoney(row.p95) : null,
    row.central !== null ? fmtMoney(row.central) : null,
  );
  return (
    <div className="row-block alloc-plan-row">
      <div className="alloc-plan-head">
        <div className="row-title-line">
          <strong className="alloc-plan-name">{row.name}</strong>
          {row.level_label && (
            <span className={`badge ${row.level === "wide" ? "badge-orange" : ""}`}>{row.level_label}</span>
          )}
        </div>
        <span className="alloc-plan-numbers num">
          {row.central !== null ? `${fmtMoney(row.central)}${unit}` : "—"}
          {hasBand && (
            <span className="alloc-plan-band-text">
              （{fmtMoney(row.p5!)}–{fmtMoney(row.p95!)}）
            </span>
          )}
        </span>
      </div>
      <div className="alloc-track" role="img" aria-label={aria}>
        <div className="alloc-track-rail" />
        {hasBand && (
          <div
            className="alloc-track-band"
            style={{
              left: pct(row.p5!),
              width: `${Math.max(1.5, ((row.p95! - row.p5!) / span) * 100).toFixed(2)}%`,
            }}
          />
        )}
        {row.central !== null && (
          <div className="alloc-track-tick" style={{ left: pct(row.central) }} title={fmtMoney(row.central)} />
        )}
      </div>
      <div className="alloc-track-bounds num">
        <span>{fmtMoney(lower)}</span>
        <span>{fmtMoney(upper)}</span>
      </div>
    </div>
  );
}

// ---------- result cache ----------

type Solved = {
  key: string;
  response?: S["AllocationSolveResponse"];
  error?: string;
  issues?: S["Issue"][];
  unconfirmed?: string[];
};

const cache = new Map<string, Solved>();
const CACHE_SIZE = 8;

export function forgetAllocationResults(): void {
  cache.clear();
}

function remember(solved: Solved): Solved {
  cache.delete(solved.key);
  cache.set(solved.key, solved);
  while (cache.size > CACHE_SIZE) cache.delete(cache.keys().next().value!);
  return solved;
}

export function AllocationResultStep(props: { draft: AllocationDraft; edit: () => void }) {
  const { draft } = props;
  const model = useMemo(() => toAllocationModel(draft), [draft]);
  const [samples, setSamples] = useState(10_000);
  const [seed, setSeed] = useState(0);
  const [solved, setSolved] = useState<Solved | null>(null);
  const [ops, setOps] = useState<AllocOp[]>([]);
  const [selectedOpt, setSelectedOpt] = useState<string | null>(null);
  const pending = allocationUnconfirmed(draft);
  const key = model && pending.length === 0 ? JSON.stringify([model, samples, seed]) : "";

  useEffect(() => {
    if (!key || !model || cache.has(key)) return;
    const controller = new AbortController();
    let live = true;
    api.allocationSolve(model, samples, seed, controller.signal).then(
      (response) => {
        if (live) setSolved(remember({ key, response }));
      },
      (e: unknown) => {
        if (!live || (e instanceof DOMException && e.name === "AbortError")) return;
        if (e instanceof ApiFailure && e.error.code === "unconfirmed") {
          setSolved({ key, unconfirmed: e.error.targets ?? [], error: zh.timing.unconfirmed409 });
        } else if (e instanceof ApiFailure) {
          setSolved({ key, error: e.message, issues: e.error.issues ?? [] });
        } else {
          setSolved({ key, error: zh.networkError });
        }
      },
    );
    return () => {
      live = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const back = (
    <button type="button" className="btn" onClick={props.edit}>
      {zh.editModel}
    </button>
  );
  if (!model || pending.length > 0) {
    return (
      <div className="center-state fade-in">
        <div>
          {pending.length > 0 ? A.unconfirmedBlock(pending.length) : A.problemsSummary(allocationIssues(draft).length)}
        </div>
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
  const unit = draft.unit ? ` ${draft.unit}` : "";
  const flexMap = Object.fromEntries(
    draft.categories
      .filter((c): c is AllocationFlexibleCategory => c.kind === "flexible")
      .map((c) => [c.id, c]),
  );

  // Verdict bar segments when choice exists
  const choiceOptions = draft.choice?.options ?? [];
  const optionName = (id: string) => choiceOptions.find((o) => o.id === id)?.name.trim() || id;
  const segments: VerdictSegment[] = [];
  if (result.verdict.choice !== null) {
    const sorted = Object.entries(result.win_rates).sort((a, b) => b[1] - a[1]);
    sorted.forEach(([oid, rate], i) => {
      segments.push({
        key: oid,
        label: optionName(oid),
        value: rate,
        color: PALETTE[i % PALETTE.length],
      });
    });
    if (result.none_feasible_share > 0) {
      segments.push({
        key: "_none",
        label: zh.noneFeasible,
        value: result.none_feasible_share,
        hatch: true,
      });
    }
  }
  const verdictNotes: string[] = [e.plan_verdict];
  if (e.win_meaning) verdictNotes.push(e.win_meaning);

  // Plans available to inspect via switcher
  const allPlans: S["AllocationPlanSection"][] = [
    ...(e.headline_plan ? [e.headline_plan] : []),
    ...(e.other_plans ?? []),
  ];
  const activeOptionId =
    selectedOpt && allPlans.some((p) => p.option === selectedOpt)
      ? selectedOpt
      : (e.headline_plan?.option ?? allPlans[0]?.option ?? null);
  const activePlan = allPlans.find((p) => p.option === activeOptionId) ?? null;

  const points = result.tipping_points ?? [];
  const pointOf = (line: S["Line"]) => points.find((p) => p.target === line.target);
  const try_ = (line: S["Line"]) => {
    const p = pointOf(line);
    const val = p ? pastAllocationTipping(p) : null;
    if (p && val !== null) {
      setOps([{ target: p.target, op: "set", value: val }]);
      document.getElementById("allocation-whatif")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const whyChoice = e.why_choice;
  const winId = result.verdict.choice?.winner ?? "";
  const runId = result.verdict.choice?.runner_up ?? "";
  const whatifTargets = allWhatIfTargets(draft, e.inputs ?? []);
  const opsOrDefault: AllocOp[] =
    ops.length > 0 ? ops : [{ target: whatifTargets[0]?.target ?? "total", op: "set", value: null }];

  return (
    <>
      <VerdictCardView
        title={e.title}
        headline={e.choice_verdict_headline ?? e.plan_verdict_headline ?? ""}
        detail={(e.choice_verdict_headline != null ? e.choice_verdict_detail : e.plan_verdict_detail) || undefined}
        level={result.verdict.choice ? result.verdict.choice.level : result.verdict.plan_level}
        reminder={e.reminder}
        showBar={result.verdict.choice !== null && segments.length > 0}
        segments={segments}
        notes={e.choice_verdict ? verdictNotes : undefined}
      />

      {activePlan && (
        <Section
          title={activePlan.title}
          aside={
            allPlans.length > 1 ? (
              <Segmented<string>
                small
                label={A.planSwitchLabel}
                value={activePlan.option ?? ""}
                onChange={(opt) => setSelectedOpt(opt)}
                options={allPlans.map((p) => ({
                  value: p.option ?? "",
                  label: A.planSwitchFor(p.option_name ?? p.option ?? ""),
                }))}
              />
            ) : undefined
          }
          footer={
            activePlan.notes.length > 0 ? (
              <ul className="plain-list alloc-plan-notes">
                {activePlan.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            ) : undefined
          }
        >
          {activePlan.rows.length > 0 ? (
            <div className="group">
              {activePlan.rows.map((row) => {
                const flex = flexMap[row.category];
                return (
                  <PlanTrackRow
                    key={row.category}
                    row={row}
                    lower={flex?.lower ?? row.p5 ?? row.central ?? 0}
                    upper={flex?.upper ?? row.p95 ?? row.central ?? 1}
                    unit={unit.trim()}
                  />
                );
              })}
            </div>
          ) : (
            <div className="banner banner-neutral">{activePlan.title}</div>
          )}
        </Section>
      )}

      {e.shortfalls && <SentenceLines section={e.shortfalls} />}

      {(() => {
        const activeWhyPlan =
          activePlan?.why_plan ?? (activePlan?.option === e.headline_plan?.option ? e.why_plan : null);
        return (
          activeWhyPlan && (
            <Section title={activeWhyPlan.title} footer={activeWhyPlan.principle}>
              <div className="group">
                {activeWhyPlan.lines.map((line) => (
                  <div className="row" key={line.category}>
                    {line.text}
                  </div>
                ))}
              </div>
            </Section>
          )
        );
      })()}

      {whyChoice && whyChoice.lines.length > 0 && (
        <DivergingBars
          title={whyChoice.title}
          lead={whyChoice.disagrees_note ?? whyChoice.allocatable_note}
          footer={whyChoice.disagrees_note ? whyChoice.allocatable_note : undefined}
          leftLabel={zh.favours(optionName(runId))}
          rightLabel={zh.favours(optionName(winId))}
          items={whyChoice.lines.map((l) => ({ key: l.term, name: l.name, value: l.diff, text: l.text }))}
        />
      )}
      {whyChoice && whyChoice.lines.length === 0 && (
        <Section title={whyChoice.title}>
          <div className="group">
            {whyChoice.disagrees_note && <div className="row">{whyChoice.disagrees_note}</div>}
            <div className="row">{whyChoice.allocatable_note}</div>
          </div>
        </Section>
      )}

      {e.tipping && (
        <SentenceLines
          section={e.tipping}
          onTry={try_}
          canTry={(line) => {
            const p = pointOf(line);
            return p !== undefined && pastAllocationTipping(p) !== null;
          }}
        />
      )}

      {e.choice_info && <SentenceLines section={e.choice_info} />}
      {e.plan_sensitivities && <SentenceLines section={e.plan_sensitivities} />}

      {e.warnings && e.warnings.length > 0 && (
        <Section title={A.warningsTitle}>
          <div className="cards-stack">
            {e.warnings.map((w) => (
              <div className="banner banner-orange" key={w}>
                {w}
              </div>
            ))}
          </div>
        </Section>
      )}

      <AllocationWhatIf
        model={model}
        targets={whatifTargets}
        unit={unit.trim()}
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
              {e.assumptions.notes.map((n) => (
                <li className="row row-secondary" key={n}>
                  {n}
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
