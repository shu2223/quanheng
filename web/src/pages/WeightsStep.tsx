import { useEffect, useRef, useState, type CSSProperties } from "react";

import { api, ApiFailure, type S } from "../api/client";
import {
  issues,
  recordOf,
  setWeightsByUser,
  shares,
  unconfirmed,
  type Certainty,
  type Draft,
  type DraftCriterion,
} from "../model/draft";
import { fmtNumber, fmtPercent } from "../model/format";
import { PageTitle, Section, Segmented, useToast } from "../ui";
import { zh } from "../zh";
import type { Update } from "./Editor";
import { waitingText } from "./ModelStep";

const MAX_PAIRWISE = 10;
// Slider positions, left to right: the left criterion 9× as important … equal … the right one 9×.
export const RATIOS = [9, 7, 5, 3, 1, 1 / 3, 1 / 5, 1 / 7, 1 / 9];
const DEGREE: Record<number, string> = { 3: zh.intensity[0], 5: zh.intensity[1], 7: zh.intensity[2], 9: zh.intensity[3] };

export function positionOf(ratio: number): number {
  let best = 4;
  RATIOS.forEach((r, i) => {
    if (Math.abs(Math.log(r) - Math.log(ratio)) < Math.abs(Math.log(RATIOS[best]!) - Math.log(ratio))) best = i;
  });
  return best;
}

export function pairs(criteria: DraftCriterion[]): [DraftCriterion, DraftCriterion][] {
  const out: [DraftCriterion, DraftCriterion][] = [];
  for (let i = 0; i < criteria.length; i++) {
    for (let j = i + 1; j < criteria.length; j++) out.push([criteria[i]!, criteria[j]!]);
  }
  return out;
}

/** Judgments for exactly the current pairs, keeping any the person already made. */
export function reconcile(criteria: DraftCriterion[], existing: S["PairwiseJudgment"][] | null): S["PairwiseJudgment"][] {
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
  const weight = (c: DraftCriterion) => d.weights.values[c.id] ?? null;
  if (d.criteria.some((c) => !((weight(c) ?? 0) > 0))) return null;
  return pairs(d.criteria).map(([a, b]) => ({ a: a.id, b: b.id, ratio: RATIOS[positionOf(weight(a)! / weight(b)!)]! }));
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
  a: DraftCriterion;
  b: DraftCriterion;
  ia: number;
  ib: number;
  ratio: number;
  onChange: (ratio: number) => void;
}) {
  const pos = positionOf(props.ratio);
  const ratio = RATIOS[pos]!;
  const nameA = props.a.name || zh.criterionPlaceholder(props.ia + 1);
  const nameB = props.b.name || zh.criterionPlaceholder(props.ib + 1);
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
          {swing(props.a)}
        </div>
        <div className="pair-side" data-favoured={ratio < 1}>
          <strong>{nameB}</strong>
          {swing(props.b)}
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

export function WeightsStep(props: { draft: Draft; update: Update; next: () => void; back: () => void }) {
  const { draft, update } = props;
  const toast = useToast();
  const n = draft.criteria.length;
  const pairwiseMode = draft.weights.pairwise !== null && n >= 2 && n <= MAX_PAIRWISE;
  const [worst, setWorst] = useState<[string, string] | null>(null);
  const request = useRef(0);

  // Pairwise judgments → weights, by the engine's AHP (geometric mean) and consistency ratio.
  const judgments = pairwiseMode ? reconcile(draft.criteria, draft.weights.pairwise) : null;
  const key = judgments ? JSON.stringify(judgments) : "";
  useEffect(() => {
    if (!judgments) return;
    const id = ++request.current;
    const timer = window.setTimeout(() => {
      api.pairwise(draft.criteria.map((c) => c.id), judgments).then(
        (r) => {
          if (id !== request.current) return;
          setWorst(r.most_inconsistent);
          const points = recordOf(Object.entries(r.weights).map(([k, w]) => [k, w * 100] as const));
          update((d) => ({
            ...d,
            weights: { ...d.weights, values: points, consistency_ratio: r.consistency_ratio, pairwise: judgments },
          }));
        },
        (e: unknown) => toast(e instanceof ApiFailure ? e.message : zh.networkError),
      );
    }, 120);
    return () => window.clearTimeout(timer);
    // `key` captures the judgments; the other values are stable for a given key.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const share = shares(draft);
  const nameOf = (id: string) => {
    const i = draft.criteria.findIndex((c) => c.id === id);
    return draft.criteria[i]?.name || zh.criterionPlaceholder(i + 1);
  };
  const ratio = draft.weights.consistency_ratio;
  const blocked = unconfirmed(draft).length + issues(draft).length;

  const certainties: { value: Certainty; label: string }[] = [
    { value: "high", label: zh.certainty.high },
    { value: "medium", label: zh.certainty.medium },
    { value: "low", label: zh.certainty.low },
  ];
  if (draft.weights.certainty === "fixed") certainties.unshift({ value: "fixed", label: zh.certainty.fixed });

  return (
    <div className="fade-in">
      <PageTitle tab={null}>{zh.weightsTitle}</PageTitle>
      <p className="lead">{zh.weightsLead}</p>

      {n === 0 && <div className="banner banner-neutral">{zh.noCriteriaYet}</div>}
      {n === 1 && <div className="banner banner-neutral">{zh.singleCriterion}</div>}

      {n >= 2 && (
        <Section
          aside={
            <Segmented<"pairwise" | "direct">
              label={zh.weightsTitle}
              value={pairwiseMode ? "pairwise" : "direct"}
              onChange={(m) =>
                update((d) => ({
                  ...d,
                  weights: {
                    ...d.weights,
                    // Comparing in pairs starts from the weights as they stand, not from "all
                    // equal": weights the person set are not thrown away by switching.
                    pairwise:
                      m === "pairwise" ? reconcile(d.criteria, d.weights.pairwise ?? judgmentsFrom(d)) : null,
                    consistency_ratio: m === "pairwise" ? d.weights.consistency_ratio : null,
                  },
                }))
              }
              options={[
                { value: "pairwise", label: zh.methodPairwise, disabled: n > MAX_PAIRWISE },
                { value: "direct", label: zh.methodDirect },
              ]}
            />
          }
          footer={
            pairwiseMode
              ? ratio !== null && ratio > 0.1 && worst
                ? undefined
                : zh.consistencyOk
              : n > MAX_PAIRWISE
                ? zh.tooManyForPairwise
                : zh.directHint
          }
        >
          {pairwiseMode && judgments ? (
            <div className="group">
              {judgments.map((j) => {
                const ia = draft.criteria.findIndex((c) => c.id === j.a);
                const ib = draft.criteria.findIndex((c) => c.id === j.b);
                return (
                  <PairCard
                    key={`${j.a}:${j.b}`}
                    a={draft.criteria[ia]!}
                    b={draft.criteria[ib]!}
                    ia={ia}
                    ib={ib}
                    ratio={j.ratio}
                    onChange={(r) =>
                      update((d) =>
                        setWeightsByUser(d, {
                          pairwise: reconcile(d.criteria, d.weights.pairwise).map((x) =>
                            x.a === j.a && x.b === j.b ? { ...x, ratio: r } : x,
                          ),
                        }),
                      )
                    }
                  />
                );
              })}
            </div>
          ) : (
            <div className="group">
              {draft.criteria.map((c, i) => {
                const w = draft.weights.values[c.id] ?? 0;
                return (
                  <div className="row-block" key={c.id}>
                    <div className="row" style={{ padding: 0, minHeight: 0 }}>
                      <span className="row-grow">
                        <span style={{ display: "block" }}>{c.name || zh.criterionPlaceholder(i + 1)}</span>
                        <span className="row-secondary">{swing(c)}</span>
                      </span>
                      <span className="share-value">{share ? fmtPercent(share[c.id]!) : "—"}</span>
                    </div>
                    <input
                      className="slider slider-filled"
                      style={{ "--pct": `${(Math.round(w) / Math.max(100, Math.ceil(w))) * 100}%` } as CSSProperties}
                      type="range"
                      min={0}
                      max={Math.max(100, Math.ceil(w ?? 0))}
                      step={1}
                      value={Math.round(w ?? 0)}
                      aria-label={c.name || zh.criterionPlaceholder(i + 1)}
                      aria-valuetext={share ? fmtPercent(share[c.id]!) : undefined}
                      onChange={(e) =>
                        update((d) =>
                          setWeightsByUser(d, {
                            values: { ...d.weights.values, [c.id]: Number(e.target.value) },
                            consistency_ratio: null,
                          }),
                        )
                      }
                    />
                  </div>
                );
              })}
            </div>
          )}
          {pairwiseMode && ratio !== null && ratio > 0.1 && worst && (
            <div className="banner" style={{ marginTop: "0.75rem" }}>
              {zh.consistencyPoor(nameOf(worst[0]), nameOf(worst[1]))}
            </div>
          )}
        </Section>
      )}

      {n >= 2 && pairwiseMode && share && (
        <Section title={zh.resultingWeights}>
          <div className="group">
            {draft.criteria.map((c, i) => (
              <div className="row" key={c.id}>
                <span style={{ minWidth: "5rem" }}>{c.name || zh.criterionPlaceholder(i + 1)}</span>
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
          value={draft.weights.certainty}
          onChange={(certainty) => update((d) => setWeightsByUser(d, { certainty }))}
          options={certainties}
        />
      </Section>

      <div className="action-bar">
        <span className="action-bar-note">
          {unconfirmed(draft).length > 0
            ? waitingText(unconfirmed(draft))
            : issues(draft).length > 0
              ? zh.problemsBlock(issues(draft).length)
              : null}
        </span>
        <div className="btn-row">
          {blocked > 0 && (
            <button type="button" className="btn btn-tinted" onClick={props.back}>
              {zh.editModel}
            </button>
          )}
          <button type="button" className="btn" disabled={blocked > 0} onClick={props.next}>
            {zh.compute}
          </button>
        </div>
      </div>
    </div>
  );
}
