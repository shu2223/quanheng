import { useEffect, useRef, useState, type CSSProperties } from "react";

import { api, ApiFailure, type S } from "../api/client";
import {
  allocationIssues,
  allocationUnconfirmed,
  type AllocationDraft,
  type AllocationFlexibleCategory,
} from "../model/allocation";
import {
  issues,
  recordOf,
  setWeightsByUser,
  shares,
  unconfirmed,
  type Certainty,
  type Draft,
  type DraftCriterion,
  type Num,
} from "../model/draft";
import { fmtNumber, fmtPercent } from "../model/format";
import { PageTitle, Section, Segmented, useToast } from "../ui";
import { zh } from "../zh";
import type { Update as ChoiceUpdate } from "./Editor";
import { waitingText } from "./ModelStep";

const MAX_PAIRWISE = 10;
// Slider positions, left to right: the left criterion 9× as important … equal … the right one 9×.
export const RATIOS = [9, 7, 5, 3, 1, 1 / 3, 1 / 5, 1 / 7, 1 / 9];
const DEGREE: Record<number, string> = { 3: zh.intensity[0], 5: zh.intensity[1], 7: zh.intensity[2], 9: zh.intensity[3] };

export interface WeightedItem {
  id: string;
  name: string;
  swing: string;
}

export function positionOf(ratio: number): number {
  let best = 4;
  RATIOS.forEach((r, i) => {
    if (Math.abs(Math.log(r) - Math.log(ratio)) < Math.abs(Math.log(RATIOS[best]!) - Math.log(ratio))) best = i;
  });
  return best;
}

export function pairs(criteria: { id: string }[]): [{ id: string }, { id: string }][] {
  const out: [{ id: string }, { id: string }][] = [];
  for (let i = 0; i < criteria.length; i++) {
    for (let j = i + 1; j < criteria.length; j++) out.push([criteria[i]!, criteria[j]!]);
  }
  return out;
}

/** Judgments for exactly the current pairs, keeping any the person already made. */
export function reconcile(criteria: { id: string }[], existing: S["PairwiseJudgment"][] | null): S["PairwiseJudgment"][] {
  return pairs(criteria).map(([a, b]) => {
    const same = existing?.find((j) => j.a === a.id && j.b === b.id);
    if (same) return same;
    const flipped = existing?.find((j) => j.a === b.id && j.b === a.id);
    return { a: a.id, b: b.id, ratio: flipped ? 1 / flipped.ratio : 1 };
  });
}

/**
 * Pairwise judgments that say what the current weights say, each ratio the nearest one a
 * comparison can give. Null when a weight is missing or not positive.
 */
export function judgmentsFrom(d: Draft): S["PairwiseJudgment"][] | null {
  return judgmentsFromWeights(d.criteria, d.weights.values);
}

function judgmentsFromWeights(items: { id: string }[], values: Record<string, Num>): S["PairwiseJudgment"][] | null {
  const weight = (id: string) => values[id] ?? null;
  if (items.some((c) => !((weight(c.id) ?? 0) > 0))) return null;
  return pairs(items).map(([a, b]) => ({
    a: a.id,
    b: b.id,
    ratio: RATIOS[positionOf(weight(a.id)! / weight(b.id)!)]!,
  }));
}

function normalizedShares(items: { id: string }[], values: Record<string, Num>): Record<string, number> | null {
  const nums = items.map((c) => values[c.id] ?? 0);
  const sum = nums.reduce((a, b) => a + b, 0);
  if (sum <= 0) return null;
  return recordOf(items.map((c, i) => [c.id, nums[i]! / sum] as const));
}

/** What a criterion's weight is about: the whole way from its worst to its best. */
export function swing(c: DraftCriterion): string {
  if (c.levels !== null) {
    // A level is told by its name; its scores 0 and 10 would say nothing.
    const worst = c.levels[0];
    const best = c.levels[c.levels.length - 1];
    return worst && best ? zh.swingLevels(worst.label, best.label) : "";
  }
  if (c.bad === null || c.good === null) return "";
  return zh.swing(fmtNumber(c.bad), fmtNumber(c.good), c.unit);
}

function PairCard(props: {
  a: WeightedItem;
  b: WeightedItem;
  ratio: number;
  onChange: (ratio: number) => void;
}) {
  const pos = positionOf(props.ratio);
  const ratio = RATIOS[pos]!;
  const nameA = props.a.name;
  const nameB = props.b.name;
  const verdict =
    ratio === 1
      ? zh.equal
      : ratio > 1
        ? zh.moreImportant(nameA, DEGREE[ratio]!, ratio)
        : zh.moreImportant(nameB, DEGREE[Math.round(1 / ratio)]!, Math.round(1 / ratio));
  return (
    <div className="row-block pair">
      <div className="row-secondary">{zh.pairQuestion}</div>
      <div className="pair-sides">
        <div className="pair-side" data-favoured={ratio > 1}>
          <strong>{nameA}</strong>
          {props.a.swing}
        </div>
        <div className="pair-side" data-favoured={ratio < 1}>
          <strong>{nameB}</strong>
          {props.b.swing}
        </div>
      </div>
      <input
        className="slider"
        type="range"
        min={0}
        max={8}
        step={1}
        value={pos}
        aria-label={zh.pairLabel(nameA, nameB)}
        aria-valuetext={verdict}
        onChange={(e) => props.onChange(RATIOS[Number(e.target.value)]!)}
      />
      <div className="pair-ticks" aria-hidden>
        {zh.ticks.map((t, i) => (
          <span key={i} style={{ left: `calc(0.75rem + ${i} * (100% - 1.5rem) / 8)` }} data-on={i === pos}>
            {t}
          </span>
        ))}
      </div>
      <div className="pair-verdict">{verdict}</div>
    </div>
  );
}

interface WeightsViewValue {
  values: Record<string, Num>;
  certainty: Certainty;
  consistency_ratio?: number | null;
  pairwise?: S["PairwiseJudgment"][] | null;
  set_by_user?: boolean;
}

function WeightsPanel(props: {
  items: WeightedItem[];
  weights: WeightsViewValue;
  share: Record<string, number> | null;
  lead: string;
  singleNote?: string;
  emptyNote?: string;
  blocked: number;
  modelBlocked: number;
  weightError: string | null;
  blockedText: string | null;
  setWeights: (patch: Partial<WeightsViewValue>, rawUpdate?: boolean) => void;
  next: () => void;
  back: () => void;
}) {
  const { items, weights, share, setWeights } = props;
  const toast = useToast();
  const n = items.length;
  const pairwiseMode = weights.pairwise !== null && weights.pairwise !== undefined && n >= 2 && n <= MAX_PAIRWISE;
  const [worst, setWorst] = useState<[string, string] | null>(null);
  const request = useRef(0);

  const judgments = pairwiseMode ? reconcile(items, weights.pairwise ?? null) : null;
  const key = judgments ? JSON.stringify(judgments) : "";
  useEffect(() => {
    if (!judgments) return;
    const id = ++request.current;
    const timer = window.setTimeout(() => {
      api.pairwise(items.map((c) => c.id), judgments).then(
        (r) => {
          if (id !== request.current) return;
          setWorst(r.most_inconsistent);
          const points = recordOf(Object.entries(r.weights).map(([k, w]) => [k, w * 100] as const));
          const sameValues =
            Object.keys(points).length === Object.keys(weights.values).length &&
            Object.entries(points).every(([k, v]) => Math.abs((weights.values[k] ?? -1) - v) <= 1e-6);
          const sameCr =
            (weights.consistency_ratio ?? null) === null
              ? r.consistency_ratio === null
              : r.consistency_ratio !== null && Math.abs((weights.consistency_ratio ?? 0) - r.consistency_ratio) <= 1e-6;
          if (sameValues && sameCr) return;
          setWeights({ values: points, consistency_ratio: r.consistency_ratio, pairwise: judgments }, true);
        },
        (e: unknown) => toast(e instanceof ApiFailure ? e.message : zh.networkError),
      );
    }, 120);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const nameOf = (id: string) => items.find((c) => c.id === id)?.name ?? id;
  const ratio = weights.consistency_ratio;

  const certainties: { value: Certainty; label: string }[] = [
    { value: "high", label: zh.certainty.high },
    { value: "medium", label: zh.certainty.medium },
    { value: "low", label: zh.certainty.low },
  ];
  if (weights.certainty === "fixed") certainties.unshift({ value: "fixed", label: zh.certainty.fixed });

  return (
    <div className="fade-in">
      <PageTitle tab={null}>{zh.weightsTitle}</PageTitle>
      <p className="lead">{props.lead}</p>

      {n === 0 && props.emptyNote && <div className="banner banner-neutral">{props.emptyNote}</div>}
      {n === 1 && props.singleNote && <div className="banner banner-neutral">{props.singleNote}</div>}

      {n >= 2 && (
        <Section
          aside={
            <Segmented<"pairwise" | "direct">
              label={zh.weightsTitle}
              value={pairwiseMode ? "pairwise" : "direct"}
              onChange={(m) =>
                setWeights(
                  {
                    pairwise: m === "pairwise" ? reconcile(items, (weights.pairwise ?? null) ?? judgmentsFromWeights(items, weights.values)) : null,
                    consistency_ratio: m === "pairwise" ? (weights.consistency_ratio ?? null) : null,
                  },
                  true,
                )
              }
              options={[
                { value: "pairwise", label: zh.methodPairwise, disabled: n > MAX_PAIRWISE },
                { value: "direct", label: zh.methodDirect },
              ]}
            />
          }
          footer={
            pairwiseMode
              ? ratio !== null && ratio !== undefined && ratio > 0.1 && worst
                ? undefined
                : zh.consistencyOk
              : n > MAX_PAIRWISE
                ? zh.tooManyForPairwise
                : zh.directHint
          }
        >
          {
            pairwiseMode && judgments ? (
              <div className="group">
                {judgments.map((j) => {
                  const a = items.find((c) => c.id === j.a)!;
                  const b = items.find((c) => c.id === j.b)!;
                  return (
                    <PairCard
                      key={`${j.a}:${j.b}`}
                      a={a}
                      b={b}
                      ratio={j.ratio}
                      onChange={(r) =>
                        setWeights({
                          pairwise: reconcile(items, weights.pairwise ?? null).map((x) =>
                            x.a === j.a && x.b === j.b ? { ...x, ratio: r } : x,
                          ),
                        })
                      }
                    />
                  );
                })}
              </div>
            ) : (() => {
              const rawList = items.map((c) => weights.values[c.id] ?? 0);
              const rawSum = rawList.reduce((a, b) => a + b, 0);
              const unitScale = rawList.every((v) => v <= 1) && rawSum > 0 && rawSum <= 1.01;
              const scaleFactor = unitScale ? 100 : 1;
              const groupMax = unitScale ? 100 : Math.max(100, ...rawList.map((v) => Math.ceil(v)));
              return (
                <div className="group">
                  {items.map((c) => {
                    const w = (weights.values[c.id] ?? 0) * scaleFactor;
                    const rounded = Math.round(w);
                    return (
                      <div className="row-block" key={c.id}>
                        <div className="row" style={{ padding: 0, minHeight: 0 }}>
                          <span className="row-grow">
                            <span style={{ display: "block" }}>{c.name}</span>
                            <span className="row-secondary">{c.swing}</span>
                          </span>
                          <span className="share-value">{share ? fmtPercent(share[c.id]!) : "—"}</span>
                        </div>
                        <input
                          className="slider slider-filled"
                          style={{ "--pct": `${(rounded / groupMax) * 100}%` } as CSSProperties}
                          type="range"
                          min={0}
                          max={groupMax}
                          step={1}
                          value={rounded}
                          aria-label={c.name}
                          aria-valuetext={share ? fmtPercent(share[c.id]!) : undefined}
                          onChange={(e) => {
                            const nextVal = Number(e.target.value);
                            const base = unitScale
                              ? recordOf(items.map((x) => [x.id, Math.round((weights.values[x.id] ?? 0) * 100)] as const))
                              : { ...weights.values };
                            setWeights({
                              values: { ...base, [c.id]: nextVal },
                              consistency_ratio: null,
                            });
                          }}
                        />
                      </div>
                    );
                  })}
                </div>
              );
            })()}
          {pairwiseMode && ratio !== null && ratio !== undefined && ratio > 0.1 && worst && (
            <div className="banner" style={{ marginTop: "0.75rem" }}>
              {zh.consistencyPoor(nameOf(worst[0]), nameOf(worst[1]))}
            </div>
          )}
        </Section>
      )}

      {n >= 2 && pairwiseMode && share && (
        <Section title={zh.resultingWeights}>
          <div className="group">
            {items.map((c) => (
              <div className="row" key={c.id}>
                <span style={{ minWidth: "5rem" }}>{c.name}</span>
                <div className="share-bar row-grow" aria-hidden>
                  <span style={{ transform: `scaleX(${share[c.id]})` }} />
                </div>
                <span className="share-value">{fmtPercent(share[c.id]!)}</span>
              </div>
            ))}
          </div>
        </Section>
      )}

      <Section title={zh.certaintyTitle} footer={zh.certaintyFooter}>
        <Segmented<Certainty>
          label={zh.certaintyTitle}
          value={weights.certainty}
          onChange={(certainty) => setWeights({ certainty })}
          options={certainties}
        />
      </Section>

      {props.weightError && (
        <div className="banner banner-red" role="alert">
          {props.weightError}
        </div>
      )}

      <div className="action-bar">
        <span className="action-bar-note">{props.blockedText}</span>
        <div className="btn-row">
          {props.modelBlocked > 0 && (
            <button type="button" className="btn btn-tinted" onClick={props.back}>
              {zh.editModel}
            </button>
          )}
          <button type="button" className="btn" disabled={props.blocked > 0} onClick={props.next}>
            {zh.compute}
          </button>
        </div>
      </div>
    </div>
  );
}

export function WeightsStep(props: { draft: Draft; update: ChoiceUpdate; next: () => void; back: () => void }) {
  const { draft, update } = props;
  const items: WeightedItem[] = draft.criteria.map((c, i) => ({
    id: c.id,
    name: c.name || zh.criterionPlaceholder(i + 1),
    swing: swing(c),
  }));
  const unconf = unconfirmed(draft);
  const allIssues = issues(draft);
  const weightIssues = allIssues.filter((i) => i.path === "weights" || i.path.startsWith("weights."));
  const modelIssues = allIssues.filter((i) => i.path !== "weights" && !i.path.startsWith("weights."));
  const modelBlocked = unconf.length + modelIssues.length;
  const blocked = unconf.length + allIssues.length;
  const blockedText =
    unconf.length > 0 ? waitingText(unconf) : modelIssues.length > 0 ? zh.problemsBlock(modelIssues.length) : null;
  return (
    <WeightsPanel
      items={items}
      weights={draft.weights}
      share={shares(draft)}
      lead={zh.weightsLead}
      emptyNote={zh.noCriteriaYet}
      singleNote={zh.singleCriterion}
      blocked={blocked}
      modelBlocked={modelBlocked}
      weightError={weightIssues[0]?.message ?? null}
      blockedText={blockedText}
      setWeights={(patch, rawUpdate) =>
        update((d) =>
          rawUpdate
            ? { ...d, weights: { ...d.weights, ...patch } }
            : setWeightsByUser(d, patch as Partial<Draft["weights"]>),
        )
      }
      next={props.next}
      back={props.back}
    />
  );
}

function allocSwing(c: AllocationFlexibleCategory, unit: string): string {
  if (c.lower === null || c.upper === null) return "";
  return zh.allocation.swingRange(fmtNumber(c.lower), fmtNumber(c.upper), unit);
}

export function AllocationWeightsStep(props: {
  draft: AllocationDraft;
  update: (change: (d: AllocationDraft) => AllocationDraft) => void;
  next: () => void;
  back: () => void;
}) {
  const { draft, update } = props;
  const flexibles = draft.categories.filter((c): c is AllocationFlexibleCategory => c.kind === "flexible");
  const items: WeightedItem[] = flexibles.map((c, i) => ({
    id: c.id,
    name: c.name.trim() || zh.allocation.categoryNamePlaceholder(i + 1),
    swing: allocSwing(c, draft.unit),
  }));
  if (draft.choice !== null) {
    items.push({
      id: draft.choice.id,
      name: draft.choice.name.trim() || zh.allocation.defaultChoiceName,
      swing: zh.allocation.swingSelf,
    });
  }
  const unconf = allocationUnconfirmed(draft);
  const allIssues = allocationIssues(draft);
  const weightIssues = allIssues.filter((i) => i.path === "weights" || i.path.startsWith("weights."));
  const modelIssues = allIssues.filter((i) => i.path !== "weights" && !i.path.startsWith("weights."));
  const modelBlocked = unconf.length + modelIssues.length;
  const blocked = unconf.length + allIssues.length;
  const blockedText =
    unconf.length > 0
      ? zh.allocation.unconfirmedBlock(unconf.length)
      : modelIssues.length > 0
        ? zh.allocation.problemsSummary(modelIssues.length)
        : null;
  return (
    <WeightsPanel
      items={items}
      weights={draft.weights}
      share={normalizedShares(items, draft.weights.values)}
      lead={zh.allocation.weightsLead}
      blocked={blocked}
      modelBlocked={modelBlocked}
      weightError={weightIssues[0]?.message ?? null}
      blockedText={blockedText}
      setWeights={(patch, rawUpdate) =>
        update((d) => ({
          ...d,
          weights: { ...d.weights, ...(patch as Partial<S["WeightSpec"]>), ...(rawUpdate ? {} : { set_by_user: true }) },
        }))
      }
      next={props.next}
      back={props.back}
    />
  );
}
