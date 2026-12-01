import { useState } from "react";

import { api, ApiFailure } from "../api/client";
import {
  addCriterion,
  addOption,
  emptyValue,
  issues as findIssues,
  removeCriterion,
  removeOption,
  rescaleWeights,
  setAnchor,
  setCell,
  setCriterionText,
  unconfirmed,
  type Draft,
  type DraftCriterion,
  type DraftQuantity,
  type DraftValue,
  type Issue,
  type Kind,
  type Num,
} from "../model/draft";
import { NumberField, Section, Segmented, Switch, useToast } from "../ui";
import { zh } from "../zh";
import type { Update } from "./Editor";

function convert(v: DraftValue, kind: Kind): DraftValue {
  if (v.kind === kind) return v;
  const low = v.kind === "exact" ? v.value : v.low;
  const high = v.kind === "exact" ? null : v.high;
  if (kind === "exact") return { kind, value: low };
  if (kind === "range") return { kind, low, high };
  return { ...emptyValue("three_point"), low, high } as DraftValue;
}

function IssueText(props: { issue?: Issue; reveal: boolean }) {
  const p = props.issue;
  if (!p || (!props.reveal && p.message === zh.required)) return null;
  return <div className="field-error">{p.message}</div>;
}

function shown(p: Issue | undefined, reveal: boolean): boolean {
  return !!p && (reveal || p.message !== zh.required);
}

// ---------- one score cell ----------

function QuantityField(props: {
  q: DraftQuantity;
  unit: string;
  label: string;
  onChange: (q: DraftQuantity) => void;
  invalid: boolean;
}) {
  const { q } = props;
  const v = q.value;
  // Typing your own value replaces whatever an LLM or a file proposed, and a level chosen
  // before: the cell is a plain number from here on.
  const edit = (value: DraftValue) =>
    props.onChange({ ...q, value, source: { type: "user_input" }, confirmed: false, level: null });
  const field = (name: string, x: Num, set: (n: Num) => DraftValue) => (
    <NumberField label={`${props.label} ${name}`} value={x} onChange={(n) => edit(set(n))} invalid={props.invalid} />
  );
  return (
    <div className="quantity">
      <select
        className="select"
        aria-label={`${props.label}：写法`}
        value={v.kind}
        onChange={(e) => props.onChange({ ...q, value: convert(v, e.target.value as Kind), level: null })}
      >
        <option value="exact">{zh.kinds.exact}</option>
        <option value="range">{zh.kinds.range}</option>
        <option value="three_point">{zh.kinds.three_point}</option>
      </select>
      {v.kind === "exact" && field("", v.value, (n) => ({ ...v, value: n }))}
      {v.kind === "range" && (
        <>
          {field(zh.low, v.low, (n) => ({ ...v, low: n }))}
          <span className="quantity-dash">–</span>
          {field(zh.high, v.high, (n) => ({ ...v, high: n }))}
        </>
      )}
      {v.kind === "three_point" && (
        <>
          {field(zh.low, v.low, (n) => ({ ...v, low: n }))}
          {field(zh.mode, v.mode, (n) => ({ ...v, mode: n }))}
          {field(zh.high, v.high, (n) => ({ ...v, high: n }))}
        </>
      )}
      {props.unit && <span className="unit">{props.unit}</span>}
    </div>
  );
}

function Provenance(props: { q: DraftQuantity; onConfirm: () => void }) {
  const s = props.q.source;
  if (s.type === "user_input") return null;
  const needs = (s.type === "quoted" || s.type === "llm_inferred") && !props.q.confirmed;
  return (
    <div className="provenance">
      <div className="btn-row" style={{ justifyContent: "space-between" }}>
        <span className={`badge ${s.type === "llm_inferred" ? "badge-orange" : "badge-blue"}`}>
          {zh.sources[s.type]}
          {!needs && (s.type === "quoted" || s.type === "llm_inferred") && ` · ${zh.confirmed}`}
        </span>
        {needs && (
          <button type="button" className="btn btn-tinted" style={{ minHeight: "1.75rem" }} onClick={props.onConfirm}>
            {zh.confirm}
          </button>
        )}
      </div>
      <div style={{ marginTop: 6 }}>
        {s.type === "quoted" && (
          <>
            {zh.quoteLabel}：<q>{s.quote}</q>
          </>
        )}
        {s.type === "llm_inferred" && `${zh.reasonLabel}：${s.reason}`}
        {s.type === "imported" && `${s.file} · ${s.location}`}
      </div>
    </div>
  );
}

// ---------- one criterion card ----------

function CriterionCard(props: {
  draft: Draft;
  c: DraftCriterion;
  index: number;
  update: Update;
  issueAt: (path: string) => Issue | undefined;
  reveal: boolean;
}) {
  const { draft, c, update, issueAt, reveal } = props;
  const toast = useToast();
  const setCap = (cap_at_good: boolean) =>
    update((d) => ({ ...d, criteria: d.criteria.map((x) => (x.id === c.id ? { ...x, cap_at_good } : x)) }));

  // Moving an anchor changes what "from bad to good" means, so the weight is converted to keep
  // the same exchange rate (design 8.2).
  async function anchorsMoved(which: "bad" | "good", before: Num, after: Num) {
    if (before === null || after === null || before === after) return;
    const old = { bad: which === "bad" ? before : c.bad, good: which === "good" ? before : c.good };
    const now = { bad: which === "bad" ? after : c.bad, good: which === "good" ? after : c.good };
    if (old.bad === null || old.good === null || now.bad === null || now.good === null) return;
    if (old.bad === old.good || now.bad === now.good) return;
    const values: Record<string, number> = {};
    for (const x of draft.criteria) {
      const w = draft.weights.values[x.id];
      if (w === null || w === undefined) return;
      values[x.id] = w;
    }
    try {
      const r = await api.rescale({
        values,
        criterion: c.id,
        old: { bad: old.bad, good: old.good },
        new: { bad: now.bad, good: now.good },
      });
      const points: Record<string, number> = {};
      for (const [k, w] of Object.entries(r.values)) points[k] = w * 100;
      // A conversion, not the person setting weights: `set_by_user` stays as it was.
      update((d) => rescaleWeights(d, points));
      toast(zh.rescaled);
    } catch (e) {
      toast(e instanceof ApiFailure ? `${zh.rescaleFailed}：${e.message}` : zh.networkError);
    }
  }

  const name = c.name || zh.criterionPlaceholder(props.index + 1);
  return (
    <div className="group" style={{ marginBottom: "1rem" }} data-path={`criteria.${c.id}`}>
      <div className="row-block">
        <div className="criterion-head">
          <input
            className="field field-title"
            aria-label={zh.criteria}
            placeholder={zh.criterionPlaceholder(props.index + 1)}
            value={c.name}
            aria-invalid={shown(issueAt(`criteria.${c.id}.name`), reveal)}
            onChange={(e) => update((d) => setCriterionText(d, c.id, { name: e.target.value }))}
          />
          <button type="button" className="remove-btn" onClick={() => update((d) => removeCriterion(d, c.id))}>
            {zh.remove}
          </button>
        </div>
        <IssueText issue={issueAt(`criteria.${c.id}.name`)} reveal={reveal} />
      </div>
      <div className="row">
        <span className="row-label">{zh.unitLabel}</span>
        <input
          className="field row-grow"
          placeholder={zh.unitPlaceholder}
          value={c.unit}
          onChange={(e) => update((d) => setCriterionText(d, c.id, { unit: e.target.value }))}
        />
      </div>
      <div className="row-block">
        <div className="anchors">
          {(["bad", "good"] as const).map((which) => (
            <label key={which} className="anchor">
              <span className="anchor-label">{which === "bad" ? zh.badLabel : zh.goodLabel}</span>
              <NumberField
                label={`${name} ${which === "bad" ? zh.badLabel : zh.goodLabel}`}
                value={c[which]}
                invalid={shown(issueAt(`criteria.${c.id}.${which}`), reveal)}
                onChange={(n) => update((d) => setAnchor(d, c.id, which, n))}
                onCommit={(before, after) => void anchorsMoved(which, before, after)}
              />
              {c.unit && <span className="unit">{c.unit}</span>}
            </label>
          ))}
        </div>
        <IssueText issue={issueAt(`criteria.${c.id}.bad`) ?? issueAt(`criteria.${c.id}.good`)} reveal={reveal} />
      </div>
      <div className="row">
        <span className="row-grow">{zh.capLabel}</span>
        <Switch label={zh.capLabel} checked={c.cap_at_good} onChange={setCap} />
      </div>
      <div className="subhead">{zh.valuesHeader}</div>
      {draft.options.map((o, i) => {
        const q = draft.scores[o.id]![c.id]!;
        const path = `scores.${o.id}.${c.id}`;
        const problem = issueAt(path);
        const pending = (q.source.type === "quoted" || q.source.type === "llm_inferred") && !q.confirmed;
        const optionName = o.name || zh.optionPlaceholder(i + 1);
        return (
          <div
            key={o.id}
            className={`row-block${pending && q.source.type === "llm_inferred" ? " cell-inferred" : ""}`}
            data-path={path}
          >
            <div className="row" style={{ padding: 0, minHeight: 0, flexWrap: "wrap" }}>
              <span className="row-label">{optionName}</span>
              <div className="row-grow">
                <QuantityField
                  q={q}
                  unit={c.unit}
                  label={`${optionName} ${name}`}
                  invalid={shown(problem, reveal)}
                  onChange={(next) => update((d) => setCell(d, o.id, c.id, next))}
                />
              </div>
            </div>
            <div style={{ textAlign: "right" }}>
              <IssueText issue={problem} reveal={reveal} />
            </div>
            <Provenance q={q} onConfirm={() => update((d) => setCell(d, o.id, c.id, { ...q, confirmed: true }))} />
          </div>
        );
      })}
    </div>
  );
}

// ---------- the step ----------

export function ModelStep(props: { draft: Draft; update: Update; next: () => void }) {
  const { draft, update } = props;
  const [reveal, setReveal] = useState(false);
  const problems = findIssues(draft);
  const issueAt = (path: string) => problems.find((p) => p.path === path);
  const pending = unconfirmed(draft);
  // Cells whose value passed through an LLM. What a problem file suggested (reference values,
  // orders of levels) is confirmed on its criterion's card, never in bulk.
  const cells = pending.filter((path) => path.startsWith("scores."));
  const quoted = cells.filter((path) => {
    const [, o, c] = path.split(".");
    return draft.scores[o!]![c!]!.source.type === "quoted";
  });
  const inferred = cells.length - quoted.length;

  function showProblems() {
    setReveal(true);
    const first = problems[0] ?? null;
    const path = first?.path.split(".").slice(0, 3).join(".");
    const el =
      (path && document.querySelector(`[data-path="${path}"]`)) ||
      (first && document.querySelector(`[data-path="${first.path.split(".")[0]}"]`));
    el?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  function confirmAllQuoted() {
    update((d) => {
      let next = d;
      for (const path of quoted) {
        const [, o, c] = path.split(".");
        next = setCell(next, o!, c!, { ...next.scores[o!]![c!]!, confirmed: true });
      }
      return next;
    });
  }

  return (
    <div className="fade-in">
      <h1 className="large-title">{draft.title.trim() || zh.untitled}</h1>

      {quoted.length > 0 && (
        <div className="banner" role="status">
          <span>{zh.quotedBanner(quoted.length)}</span>
          <button type="button" className="btn btn-tinted" onClick={confirmAllQuoted}>
            {zh.confirmAllQuoted}
          </button>
        </div>
      )}
      {inferred > 0 && (
        <div className="banner" role="status">
          {zh.inferredBanner(inferred)}
        </div>
      )}

      <Section title={zh.basics}>
        <div className="group" data-path="title">
          <div className="row">
            <span className="row-label">{zh.titleLabel}</span>
            <input
              className="field row-grow"
              placeholder={zh.titlePlaceholder}
              value={draft.title}
              aria-invalid={shown(issueAt("title"), reveal)}
              onChange={(e) => update((d) => ({ ...d, title: e.target.value }))}
            />
          </div>
          <div className="row">
            <span className="row-label">{zh.descriptionLabel}</span>
            <textarea
              className="field row-grow"
              rows={1}
              placeholder={zh.descriptionPlaceholder}
              value={draft.description}
              onChange={(e) => update((d) => ({ ...d, description: e.target.value }))}
            />
          </div>
        </div>
        <IssueText issue={issueAt("title")} reveal={reveal} />
      </Section>

      <Section title={zh.options} footer={zh.optionsFooter}>
        <div className="group" data-path="options">
          {draft.options.map((o, i) => (
            <div className="row" key={o.id} data-path={`options.${o.id}`} style={{ flexWrap: "wrap" }}>
              <input
                className="field"
                style={{ flex: "1 1 8rem" }}
                aria-label={zh.optionPlaceholder(i + 1)}
                placeholder={zh.optionPlaceholder(i + 1)}
                value={o.name}
                aria-invalid={shown(issueAt(`options.${o.id}`), reveal)}
                onChange={(e) =>
                  update((d) => ({
                    ...d,
                    options: d.options.map((x) => (x.id === o.id ? { ...x, name: e.target.value } : x)),
                  }))
                }
              />
              <input
                className="field row-secondary"
                style={{ flex: "2 1 10rem" }}
                aria-label={`${zh.optionPlaceholder(i + 1)} ${zh.notePlaceholder}`}
                placeholder={zh.notePlaceholder}
                value={o.note}
                onChange={(e) =>
                  update((d) => ({
                    ...d,
                    options: d.options.map((x) => (x.id === o.id ? { ...x, note: e.target.value } : x)),
                  }))
                }
              />
              {draft.options.length > 2 && (
                <button type="button" className="remove-btn" onClick={() => update((d) => removeOption(d, o.id))}>
                  {zh.remove}
                </button>
              )}
            </div>
          ))}
          <div className="row" style={{ padding: 0 }}>
            <button type="button" className="add-row" onClick={() => update(addOption)}>
              {zh.addOption}
            </button>
          </div>
        </div>
        <IssueText issue={issueAt("options")} reveal={reveal} />
      </Section>

      <Section title={zh.criteria} footer={zh.criteriaFooter}>
        {draft.criteria.map((c, i) => (
          <CriterionCard
            key={c.id}
            draft={draft}
            c={c}
            index={i}
            update={update}
            issueAt={issueAt}
            reveal={reveal}
          />
        ))}
        <div className="group" data-path="criteria">
          <button type="button" className="add-row" onClick={() => update(addCriterion)}>
            {zh.addCriterion}
          </button>
        </div>
        <IssueText issue={issueAt("criteria")} reveal={reveal} />
      </Section>

      <Section title={zh.constraints} footer={zh.constraintsFooter}>
        <div className="group">
          {draft.constraints.map((k, i) => {
            const crit = draft.criteria.find((c) => c.id === k.criterion);
            return (
              <div className="row" key={i} data-path={`constraints.${i}`} style={{ flexWrap: "wrap" }}>
                <select
                  className="select"
                  aria-label={zh.criteria}
                  value={k.criterion}
                  onChange={(e) =>
                    update((d) => ({
                      ...d,
                      constraints: d.constraints.map((x, j) => (j === i ? { ...x, criterion: e.target.value } : x)),
                    }))
                  }
                >
                  {draft.criteria.map((c, j) => (
                    <option key={c.id} value={c.id}>
                      {c.name || zh.criterionPlaceholder(j + 1)}
                    </option>
                  ))}
                </select>
                <Segmented<"<=" | ">=">
                  small
                  label="≤ ≥"
                  value={k.op}
                  onChange={(op) =>
                    update((d) => ({
                      ...d,
                      constraints: d.constraints.map((x, j) => (j === i ? { ...x, op } : x)),
                    }))
                  }
                  options={[
                    { value: "<=", label: "≤" },
                    { value: ">=", label: "≥" },
                  ]}
                />
                <span className="constraint-value">
                <NumberField
                  label={zh.constraints}
                  value={k.threshold}
                  invalid={shown(issueAt(`constraints.${i}`), reveal)}
                  onChange={(n) =>
                    update((d) => ({
                      ...d,
                      constraints: d.constraints.map((x, j) => (j === i ? { ...x, threshold: n } : x)),
                    }))
                  }
                />
                {crit?.unit && <span className="unit">{crit.unit}</span>}
                <button
                  type="button"
                  className="remove-btn"
                  onClick={() => update((d) => ({ ...d, constraints: d.constraints.filter((_, j) => j !== i) }))}
                >
                  {zh.remove}
                </button>
                </span>
              </div>
            );
          })}
          {draft.criteria.length === 0 ? (
            <div className="row row-secondary">{zh.noCriteriaYet}</div>
          ) : (
            <div className="row" style={{ padding: 0 }}>
              <button
                type="button"
                className="add-row"
                onClick={() =>
                  update((d) => ({
                    ...d,
                    constraints: [...d.constraints, { criterion: d.criteria[0]!.id, op: "<=", threshold: null }],
                  }))
                }
              >
                {zh.addConstraint}
              </button>
            </div>
          )}
        </div>
      </Section>

      <div className="action-bar">
        <span className="action-bar-note">
          {pending.length > 0 ? (
            zh.unconfirmedBlock(pending.length)
          ) : problems.length > 0 ? (
            <>
              {zh.problemsBlock(problems.length)}{" "}
              <button type="button" className="btn btn-plain" style={{ minHeight: 0 }} onClick={showProblems}>
                {zh.show}
              </button>
            </>
          ) : null}
        </span>
        <button type="button" className="btn" onClick={props.next}>
          {zh.nextWeights}
        </button>
      </div>
    </div>
  );
}
