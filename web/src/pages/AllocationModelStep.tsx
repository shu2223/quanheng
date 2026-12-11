// The page where an allocation decision is filled in (design 11.2):
// total, categories (flexible / fixed / by_option), curve preview with quick-fill buttons,
// optional candidates section, and bottom gating.
import { useState } from "react";

import {
  allocationIssues,
  allocationUnconfirmed,
  curvePoints,
  emptyAllocationQuantity,
  MAX_CATEGORIES,
  MAX_OPTIONS,
  MIN_OPTIONS,
  quantityNumbers,
  syncAllocationStructure,
  type AllocationCategoryDraft,
  type AllocationCategoryKind,
  type AllocationDraft,
  type AllocationFlexibleCategory,
  type AllocationOptionDraft,
  type AllocationQuantity,
} from "../model/allocation";
import type { DraftValue, Issue, Num } from "../model/draft";
import { fmtNumber } from "../model/format";
import { NumberField, PageTitle, Section, Segmented } from "../ui";
import { zh } from "../zh";
import type { Update } from "./DecisionShell";
import { IssueText, Provenance, QuantityField, scrollToPath, shown } from "./quantityParts";

const A = zh.allocation;
const QUICK_RATIOS = [
  { key: "slow", label: A.halfQuickSlow, ratio: 0.4 },
  { key: "mid", label: A.halfQuickMid, ratio: 0.3 },
  { key: "fast", label: A.halfQuickFast, ratio: 0.2 },
] as const;

function nextId(prefix: string, used: Set<string>): string {
  for (let i = 1; i < 100; i++) {
    const id = `${prefix}_${i}`;
    if (!used.has(id)) return id;
  }
  return `${prefix}_${Date.now()}`;
}

function issueAt(issues: Issue[], path: string): Issue | undefined {
  return issues.find((i) => i.path === path);
}

/** SVG log curve from lower to upper, marking the half-point(s) filled in by the person. */
function CurveChart(props: {
  lower: number | null;
  upper: number | null;
  half: DraftValue;
  unit: string;
}) {
  const { lower, upper } = props;
  if (lower === null || upper === null || !(lower >= 0 && upper > lower)) return null;
  const pts = quantityNumbers(props.half);
  const validHalfs = pts
    .map((h) => ({ h, series: curvePoints(lower, upper, h) }))
    .filter((x): x is { h: number; series: NonNullable<ReturnType<typeof curvePoints>> } => x.series !== null);
  if (validHalfs.length === 0) return null;

  // The curve is drawn through the central half point: the middle of a range, the likeliest
  // value of a three-point estimate.
  let rep = validHalfs.length === 3 ? validHalfs[1]! : validHalfs[0]!;
  if (validHalfs.length === 2) {
    const mid = 0.5 * (validHalfs[0]!.h + validHalfs[1]!.h);
    const series = curvePoints(lower, upper, mid);
    if (series !== null) rep = { h: mid, series };
  }
  const W = 280;
  const H = 96;
  const padL = 8;
  const padR = 8;
  const padT = 10;
  const padB = 18;
  const span = upper - lower;
  const xOf = (amt: number) => padL + ((amt - lower) / span) * (W - padL - padR);
  const yOf = (u: number) => H - padB - u * (H - padT - padB);
  const pathD = rep.series
    .map((p, idx) => `${idx === 0 ? "M" : "L"}${xOf(p.amount).toFixed(1)},${yOf(p.utility).toFixed(1)}`)
    .join(" ");
  const hx = xOf(rep.h);
  const hy = yOf(0.5);

  return (
    <div className="alloc-curve-box">
      <svg
        className="alloc-curve-svg"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`${A.curveCaption}：${fmtNumber(lower)} 到 ${fmtNumber(upper)}`}
      >
        <line x1={padL} y1={yOf(0)} x2={W - padR} y2={yOf(0)} className="alloc-curve-axis" />
        <line x1={padL} y1={yOf(0.5)} x2={hx} y2={hy} className="alloc-curve-guide" />
        <line x1={hx} y1={yOf(0)} x2={hx} y2={hy} className="alloc-curve-guide" />
        <path d={pathD} className="alloc-curve-line" />
        <circle cx={hx} cy={hy} r={4} className="alloc-curve-dot" />
        <text x={padL} y={H - 4} className="alloc-curve-tick">
          {fmtNumber(lower)}
        </text>
        <text x={hx} y={H - 4} textAnchor="middle" className="alloc-curve-tick alloc-curve-tick-mid">
          {fmtNumber(rep.h)}
        </text>
        <text x={W - padR} y={H - 4} textAnchor="end" className="alloc-curve-tick">
          {fmtNumber(upper)}
        </text>
      </svg>
      <div className="alloc-curve-caption">
        {A.curveCaption} · {A.curveAxesHint}
      </div>
    </div>
  );
}

export function AllocationModelStep(props: {
  draft: AllocationDraft;
  update: Update<AllocationDraft>;
  next: () => void;
}) {
  const { draft, update } = props;
  const [reveal, setReveal] = useState(false);
  const [boundsEdited, setBoundsEdited] = useState<Record<string, boolean>>({});
  const problems = allocationIssues(draft);
  const pending = allocationUnconfirmed(draft);

  const editCategory = (idx: number, change: (c: AllocationCategoryDraft) => AllocationCategoryDraft) =>
    update((d) => syncAllocationStructure({ ...d, categories: d.categories.map((c, i) => (i === idx ? change(c) : c)) }));

  const switchCategoryKind = (idx: number, nextKind: AllocationCategoryKind) => {
    const curCat = draft.categories[idx];
    if (curCat && curCat.kind !== nextKind) {
      setBoundsEdited((b) => ({ ...b, [curCat.id]: false }));
    }
    update((d) => {
      const cur = d.categories[idx]!;
      if (cur.kind === nextKind) return d;
      let replacement: AllocationCategoryDraft;
      if (nextKind === "flexible") {
        replacement = {
          kind: "flexible",
          id: cur.id,
          name: cur.name,
          lower: null,
          upper: null,
          half: emptyAllocationQuantity("exact"),
        };
      } else if (nextKind === "fixed") {
        replacement = {
          kind: "fixed",
          id: cur.id,
          name: cur.name,
          amount: cur.kind === "fixed" ? cur.amount : emptyAllocationQuantity("exact"),
        };
      } else {
        replacement = { kind: "by_option", id: cur.id, name: cur.name };
      }
      return syncAllocationStructure({
        ...d,
        categories: d.categories.map((c, i) => (i === idx ? replacement : c)),
      });
    });
  };

  const addCategory = () =>
    update((d) => {
      if (d.categories.length >= MAX_CATEGORIES) return d;
      const used = new Set(d.categories.map((c) => c.id));
      if (d.choice) used.add(d.choice.id);
      const id = nextId("cat", used);
      const added: AllocationFlexibleCategory = {
        kind: "flexible",
        id,
        name: "",
        lower: null,
        upper: null,
        half: emptyAllocationQuantity("exact"),
      };
      return syncAllocationStructure({ ...d, categories: [...d.categories, added] });
    });

  const enableChoiceComparison = () =>
    update((d) => {
      if (d.choice !== null || d.categories.length >= MAX_CATEGORIES) return d;
      const used = new Set(d.categories.map((c) => c.id));
      const id = nextId("cat", used);
      return syncAllocationStructure({
        ...d,
        categories: [...d.categories, { kind: "by_option", id, name: "" }],
      });
    });

  const removeCategory = (idx: number) => {
    const curCat = draft.categories[idx];
    if (draft.categories.length > 2 && curCat) {
      setBoundsEdited((b) => {
        const next = { ...b };
        delete next[curCat.id];
        return next;
      });
    }
    update((d) => {
      if (d.categories.length <= 2) return d;
      return syncAllocationStructure({
        ...d,
        categories: d.categories.filter((_, i) => i !== idx),
      });
    });
  };

  const setFlexibleBound = (idx: number, cat: AllocationFlexibleCategory, side: "lower" | "upper", val: Num) => {
    const hadHalf = quantityNumbers(cat.half.value).length > 0;
    editCategory(idx, () => ({ ...cat, [side]: val }));
    if (hadHalf) setBoundsEdited((b) => ({ ...b, [cat.id]: true }));
  };

  const applyQuickHalf = (idx: number, cat: AllocationFlexibleCategory, ratio: number) => {
    if (cat.lower === null || cat.upper === null || !(cat.upper > cat.lower)) return;
    const mid = Number((cat.lower + ratio * (cat.upper - cat.lower)).toPrecision(6));
    editCategory(idx, () => ({
      ...cat,
      half: {
        ...cat.half,
        value: { kind: "exact", value: mid },
        source: { type: "user_input" },
        confirmed: false,
      },
    }));
    setBoundsEdited((b) => ({ ...b, [cat.id]: false }));
  };

  const updateOption = (optIdx: number, change: (o: AllocationOptionDraft) => AllocationOptionDraft) =>
    update((d) =>
      d.choice === null
        ? d
        : { ...d, choice: { ...d.choice, options: d.choice.options.map((o, i) => (i === optIdx ? change(o) : o)) } },
    );

  const addOption = () =>
    update((d) => {
      if (d.choice === null || d.choice.options.length >= MAX_OPTIONS) return d;
      const used = new Set(d.choice.options.map((o) => o.id));
      const id = nextId("opt", used);
      const byOpts = d.categories.filter((c) => c.kind === "by_option");
      const newOpt: AllocationOptionDraft = {
        id,
        name: "",
        note: "",
        amounts: Object.fromEntries(byOpts.map((c) => [c.id, emptyAllocationQuantity("exact")])),
        value: emptyAllocationQuantity("exact"),
      };
      return { ...d, choice: { ...d.choice, options: [...d.choice.options, newOpt] } };
    });

  const removeOption = (optIdx: number) =>
    update((d) => {
      if (d.choice === null || d.choice.options.length <= MIN_OPTIONS) return d;
      return { ...d, choice: { ...d.choice, options: d.choice.options.filter((_, i) => i !== optIdx) } };
    });

  const byOpts = draft.categories.filter((c) => c.kind === "by_option");
  const totalIssue = issueAt(problems, "total");
  const catsIssue = issueAt(problems, "categories");

  return (
    <div className="fade-in">
      <PageTitle>{draft.title.trim() || A.defaultTitle}</PageTitle>

      <Section>
        <div className="group">
          <div className="row" data-path="title">
            <label htmlFor="alloc-title" className="row-label">
              {A.titleLabel}
            </label>
            <input
              id="alloc-title"
              className="field row-grow"
              value={draft.title}
              placeholder={A.titlePlaceholder}
              onChange={(e) => update((d) => ({ ...d, title: e.target.value }))}
            />
          </div>
          <div className="row">
            <label htmlFor="alloc-desc" className="row-label">
              {A.descLabel}
            </label>
            <textarea
              id="alloc-desc"
              className="field row-grow"
              rows={2}
              value={draft.description}
              placeholder={A.descPlaceholder}
              onChange={(e) => update((d) => ({ ...d, description: e.target.value }))}
            />
          </div>
          <div className="row">
            <label htmlFor="alloc-unit" className="row-label">
              {A.unitLabel}
            </label>
            <input
              id="alloc-unit"
              className="field row-grow"
              value={draft.unit}
              placeholder={A.unitPlaceholder}
              onChange={(e) => update((d) => ({ ...d, unit: e.target.value }))}
            />
          </div>
        </div>
      </Section>

      <Section title={A.totalSection}>
        <div className="group">
          <div className="row-block" data-path="total" data-target="total">
            <div className="timing-field-head">
              <span className="timing-field-label">{A.totalLabel}</span>
            </div>
            <QuantityField
              q={draft.total}
              unit={draft.unit}
              label={A.totalLabel}
              invalid={shown(totalIssue, reveal)}
              onChange={(nextTotal) => update((d) => ({ ...d, total: nextTotal }))}
            />
            <IssueText issue={totalIssue} reveal={reveal} />
            <Provenance
              q={draft.total}
              onConfirm={() => update((d) => ({ ...d, total: { ...d.total, confirmed: true } }))}
            />
          </div>
        </div>
      </Section>

      <Section title={A.categoriesSection} lead={A.categoriesLead}>
        {catsIssue && (
          <div className="banner banner-red" style={{ marginBottom: "0.75rem" }} data-path="categories">
            {catsIssue.message}
          </div>
        )}
        <div className="cards-stack">
          {draft.categories.map((cat, idx) => {
            const lowerIssue = issueAt(problems, `categories.${idx}.lower`);
            const upperIssue = issueAt(problems, `categories.${idx}.upper`);
            const halfIssue = issueAt(problems, `categories.${idx}.half`);
            const amountIssue = issueAt(problems, `categories.${idx}.amount`);
            const catTitle = cat.name.trim() || A.categoryNamePlaceholder(idx + 1);
            return (
              <div className="group" key={cat.id} data-path={`categories.${idx}`}>
                <div className="row">
                  <input
                    className="field field-title row-grow"
                    aria-label={`${A.categoryNameLabel} ${idx + 1}`}
                    value={cat.name}
                    placeholder={A.categoryNamePlaceholder(idx + 1)}
                    onChange={(e) => editCategory(idx, (c) => ({ ...c, name: e.target.value }))}
                  />
                  {draft.categories.length > 2 && (
                    <button
                      type="button"
                      className="btn btn-quiet btn-small"
                      aria-label={`${A.removeCategory} ${catTitle}`}
                      onClick={() => removeCategory(idx)}
                    >
                      {zh.remove}
                    </button>
                  )}
                </div>
                <div className="row">
                  <span className="row-label">{A.categoryKindLabel}</span>
                  <Segmented<AllocationCategoryKind>
                    small
                    label={`${catTitle} ${A.categoryKindLabel}`}
                    value={cat.kind}
                    onChange={(k) => switchCategoryKind(idx, k)}
                    options={[
                      { value: "flexible", label: A.kinds.flexible },
                      { value: "fixed", label: A.kinds.fixed },
                      { value: "by_option", label: A.kinds.by_option },
                    ]}
                  />
                </div>

                {cat.kind === "flexible" && (
                  <div className="row-block">
                    <div className="alloc-bounds-row">
                      <div className="alloc-bound-cell" data-path={`categories.${idx}.lower`}>
                        <label>{A.lowerLabel}</label>
                        <div className="alloc-bound-input">
                          <NumberField
                            label={`${catTitle} ${A.lowerLabel}`}
                            value={cat.lower}
                            invalid={shown(lowerIssue, reveal)}
                            onChange={(v) => setFlexibleBound(idx, cat, "lower", v)}
                          />
                          {draft.unit && <span className="unit">{draft.unit}</span>}
                        </div>
                        <IssueText issue={lowerIssue} reveal={reveal} />
                      </div>
                      <div className="alloc-bound-cell" data-path={`categories.${idx}.upper`}>
                        <label>{A.upperLabel}</label>
                        <div className="alloc-bound-input">
                          <NumberField
                            label={`${catTitle} ${A.upperLabel}`}
                            value={cat.upper}
                            invalid={shown(upperIssue, reveal)}
                            onChange={(v) => setFlexibleBound(idx, cat, "upper", v)}
                          />
                          {draft.unit && <span className="unit">{draft.unit}</span>}
                        </div>
                        <IssueText issue={upperIssue} reveal={reveal} />
                      </div>
                    </div>

                    {boundsEdited[cat.id] && (
                      <div className="banner alloc-bounds-banner">
                        <span>{A.boundsChangedNotice}</span>
                        <button
                          type="button"
                          className="btn btn-quiet btn-small"
                          onClick={() => setBoundsEdited((b) => ({ ...b, [cat.id]: false }))}
                        >
                          {A.boundsChangedDismiss}
                        </button>
                      </div>
                    )}

                    <div className="alloc-half-block" data-path={`categories.${idx}.half`} data-target={`categories.${cat.id}.half`}>
                      <div className="timing-field-head">
                        <span className="timing-field-label">{A.halfLabel}</span>
                        <span className="row-secondary">{A.halfQuestion(cat.lower, cat.upper, draft.unit)}</span>
                      </div>
                      <QuantityField
                        q={cat.half}
                        unit={draft.unit}
                        label={`${catTitle} ${A.halfLabel}`}
                        invalid={shown(halfIssue, reveal)}
                        onChange={(nextHalf: AllocationQuantity) => {
                          editCategory(idx, () => ({
                            ...cat,
                            half: { ...nextHalf, source: { type: "user_input" }, confirmed: false },
                          }));
                          setBoundsEdited((b) => ({ ...b, [cat.id]: false }));
                        }}
                      />
                      <IssueText issue={halfIssue} reveal={reveal} />
                      <div className="alloc-quick-row">
                        {QUICK_RATIOS.map((btn) => (
                          <button
                            key={btn.key}
                            type="button"
                            className="btn btn-tinted btn-small"
                            aria-label={A.halfQuickAria(btn.label)}
                            disabled={cat.lower === null || cat.upper === null || !(cat.upper > cat.lower)}
                            onClick={() => applyQuickHalf(idx, cat, btn.ratio)}
                          >
                            {btn.label}
                          </button>
                        ))}
                      </div>
                      <CurveChart lower={cat.lower} upper={cat.upper} half={cat.half.value} unit={draft.unit} />
                    </div>
                  </div>
                )}

                {cat.kind === "fixed" && (
                  <div className="row-block" data-path={`categories.${idx}.amount`} data-target={`categories.${cat.id}.amount`}>
                    <div className="timing-field-head">
                      <span className="timing-field-label">{A.fixedAmountLabel}</span>
                    </div>
                    <QuantityField
                      q={cat.amount}
                      unit={draft.unit}
                      label={`${catTitle} ${A.fixedAmountLabel}`}
                      invalid={shown(amountIssue, reveal)}
                      onChange={(nextAmt) => editCategory(idx, () => ({ ...cat, amount: nextAmt }))}
                    />
                    <IssueText issue={amountIssue} reveal={reveal} />
                    <Provenance
                      q={cat.amount}
                      onConfirm={() => editCategory(idx, () => ({ ...cat, amount: { ...cat.amount, confirmed: true } }))}
                    />
                  </div>
                )}

                {cat.kind === "by_option" && (
                  <div className="row-block">
                    <span className="row-secondary">{A.byOptionHint}</span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {draft.categories.length < MAX_CATEGORIES && (
          <div className="section-actions">
            <button type="button" className="btn btn-tinted" onClick={addCategory}>
              {A.addCategory}
            </button>
          </div>
        )}
      </Section>

      {draft.choice === null ? (
        <Section title={A.enableChoiceSection}>
          <div className="group">
            <div className="row-block">
              <div className="row-secondary">{A.enableChoiceLead}</div>
              <div className="btn-row row-gap">
                <button
                  type="button"
                  className="btn btn-tinted"
                  disabled={draft.categories.length >= MAX_CATEGORIES}
                  onClick={enableChoiceComparison}
                >
                  {A.enableChoiceBtn}
                </button>
              </div>
            </div>
          </div>
        </Section>
      ) : (
        <Section title={A.choiceSection} data-path="choice">
          <div className="group" style={{ marginBottom: "0.75rem" }}>
            <div className="row">
              <label htmlFor="alloc-choice-name" className="row-label">
                {A.choiceNameLabel}
              </label>
              <input
                id="alloc-choice-name"
                className="field row-grow"
                value={draft.choice.name}
                placeholder={A.choiceNamePlaceholder}
                onChange={(e) =>
                  update((d) => (d.choice === null ? d : { ...d, choice: { ...d.choice, name: e.target.value } }))
                }
              />
            </div>
          </div>
          <div className="cards-stack">
            {draft.choice.options.map((opt, optIdx) => {
              const optTitle = opt.name.trim() || A.optionNamePlaceholder(optIdx + 1);
              const valIssue = issueAt(problems, `choice.options.${optIdx}.value`);
              return (
                <div className="group" key={opt.id} data-path={`choice.options.${optIdx}`}>
                  <div className="row">
                    <input
                      className="field field-title row-grow"
                      aria-label={`${A.optionNameLabel} ${optIdx + 1}`}
                      value={opt.name}
                      placeholder={A.optionNamePlaceholder(optIdx + 1)}
                      onChange={(e) => updateOption(optIdx, (o) => ({ ...o, name: e.target.value }))}
                    />
                    {draft.choice!.options.length > MIN_OPTIONS && (
                      <button type="button" className="btn btn-quiet btn-small" onClick={() => removeOption(optIdx)}>
                        {A.removeOption}
                      </button>
                    )}
                  </div>
                  <div className="row">
                    <span className="row-label">{A.optionNoteLabel}</span>
                    <input
                      className="field row-grow"
                      aria-label={`${optTitle} ${A.optionNoteLabel}`}
                      value={opt.note}
                      placeholder={A.optionNotePlaceholder}
                      onChange={(e) => updateOption(optIdx, (o) => ({ ...o, note: e.target.value }))}
                    />
                  </div>
                  {byOpts.map((bc) => {
                    const q = opt.amounts[bc.id] ?? emptyAllocationQuantity("exact");
                    const p = `choice.options.${optIdx}.amounts.${bc.id}`;
                    const iss = issueAt(problems, p);
                    const cname = bc.name.trim() || bc.id;
                    return (
                      <div className="row-block" key={bc.id} data-path={p} data-target={`options.${opt.id}.amounts.${bc.id}`}>
                        <div className="timing-field-head">
                          <span className="timing-field-label">{A.optionAmountLabel(cname)}</span>
                        </div>
                        <QuantityField
                          q={q}
                          unit={draft.unit}
                          label={`${optTitle} ${cname}`}
                          invalid={shown(iss, reveal)}
                          onChange={(nextQ) =>
                            updateOption(optIdx, (o) => ({ ...o, amounts: { ...o.amounts, [bc.id]: nextQ } }))
                          }
                        />
                        <IssueText issue={iss} reveal={reveal} />
                        <Provenance
                          q={q}
                          onConfirm={() =>
                            updateOption(optIdx, (o) => ({
                              ...o,
                              amounts: { ...o.amounts, [bc.id]: { ...q, confirmed: true } },
                            }))
                          }
                        />
                      </div>
                    );
                  })}
                  <div className="row-block" data-path={`choice.options.${optIdx}.value`} data-target={`options.${opt.id}.value`}>
                    <div className="timing-field-head">
                      <span className="timing-field-label">{A.optionValueLabel}</span>
                      <span className="row-secondary">{A.optionValueQuestion}</span>
                    </div>
                    <QuantityField
                      q={opt.value}
                      unit=""
                      label={`${optTitle} ${A.optionValueLabel}`}
                      invalid={shown(valIssue, reveal)}
                      onChange={(nextV) => updateOption(optIdx, (o) => ({ ...o, value: nextV }))}
                    />
                    <IssueText issue={valIssue} reveal={reveal} />
                    <Provenance
                      q={opt.value}
                      onConfirm={() => updateOption(optIdx, (o) => ({ ...o, value: { ...o.value, confirmed: true } }))}
                    />
                  </div>
                </div>
              );
            })}
          </div>
          {draft.choice.options.length < MAX_OPTIONS && (
            <div className="section-actions">
              <button type="button" className="btn btn-tinted" onClick={addOption}>
                {A.addOption}
              </button>
            </div>
          )}
        </Section>
      )}

      <div className="action-bar">
        {problems.length > 0 ? (
          <button
            type="button"
            className="btn-inline action-bar-note"
            onClick={() => {
              setReveal(true);
              scrollToPath(problems[0]!.path);
            }}
          >
            {A.problemsBlock(problems.length)}
          </button>
        ) : pending.length > 0 ? (
          <button
            type="button"
            className="btn-inline action-bar-note"
            onClick={() => {
              const t = pending[0]!;
              const el = document.querySelector(`[data-target="${t}"]`);
              if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
              else scrollToPath(t);
            }}
          >
            {A.unconfirmedBlock(pending.length)}
          </button>
        ) : (
          <span />
        )}
        <button
          type="button"
          className="btn"
          disabled={problems.length > 0 || pending.length > 0}
          onClick={() => {
            setReveal(true);
            if (problems.length === 0 && pending.length === 0) props.next();
          }}
        >
          {A.toWeights}
        </button>
      </div>
    </div>
  );
}
