import { useState } from "react";

import type { ProblemFile } from "../api/client";
import {
  addCriterion,
  addOption,
  issues as findIssues,
  removeOption,
  setCell,
  unconfirmed,
  type Draft,
} from "../model/draft";
import { originalOf, sourceOf, suggestedConstraints, switchSuggested } from "../model/problem";
import { go } from "../router";
import { NumberField, PageTitle, Section, Segmented, Switch } from "../ui";
import { zh } from "../zh";
import { CriterionCard, IssueText, shown } from "./CriterionCard";
import type { ProblemState, Update } from "./Editor";
import { Captioned, Prose, sourcesOf } from "./problemParts";

/** The note under the page: what still waits, in the words that fit what it is. */
export function waitingText(pending: string[]): string {
  // Cells alone keep the sentence they always had. A reference value or an order of levels
  // is not a "value", so anything else is counted in items.
  const onlyCells = pending.every((path) => path.startsWith("scores."));
  return onlyCells ? zh.unconfirmedBlock(pending.length) : zh.unconfirmedItems(pending.length);
}

function scrollTo(path: string) {
  // The nearest thing on the page that is marked with this place or one around it.
  const parts = path.split(".");
  for (let n = parts.length; n > 0; n--) {
    const el = document.querySelector(`[data-path="${parts.slice(0, n).join(".")}"]`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
  }
}

function Constraints(props: {
  draft: Draft;
  update: Update;
  problem: ProblemFile | null;
  reveal: boolean;
  issueAt: ReturnType<typeof issueFinder>;
}) {
  const { draft, update, reveal, issueAt } = props;
  const suggested = suggestedConstraints(props.problem, draft);
  const taken = new Set(suggested.map((x) => x.index));
  // A constraint needs a number to compare with a threshold; levels have none.
  const numeric = draft.criteria.filter((c) => c.levels === null);
  const nameOf = (id: string) => {
    const i = draft.criteria.findIndex((c) => c.id === id);
    return draft.criteria[i]?.name || zh.criterionPlaceholder(i + 1);
  };
  const setThreshold = (index: number, n: number | null) =>
    update((d) => ({ ...d, constraints: d.constraints.map((x, j) => (j === index ? { ...x, threshold: n } : x)) }));
  const own = draft.constraints.map((k, i) => ({ k, i })).filter(({ i }) => !taken.has(i));

  return (
    <Section title={zh.constraints} footer={zh.constraintsFooter}>
      <div className="group">
        {suggested.length > 0 && <div className="subhead">{zh.suggestedConstraintsHead}</div>}
        {suggested.map((item) => {
          const on = item.index >= 0;
          const k = on ? draft.constraints[item.index]! : null;
          const criterion = nameOf(item.criterion.id);
          return (
            <div className="row-block" key={`${item.criterion.id}${item.suggestion.op}`} data-path={on ? `constraints.${item.index}` : undefined}>
              <div className="suggested-constraint">
                <span className="row-grow">
                  <span className="row-title">{item.suggestion.prompt}</span>
                  <span className="row-secondary">
                    {criterion} {zh.constraintOps[item.suggestion.op]}
                  </span>
                </span>
                <Switch
                  label={zh.enableSuggested(item.suggestion.prompt)}
                  checked={on}
                  onChange={(checked) => update((d) => switchSuggested(d, item, checked))}
                />
              </div>
              <Captioned caption={zh.authorSays}>
                <Prose className="row-secondary">{item.suggestion.reason}</Prose>
              </Captioned>
              {k !== null && (
                <div className="constraint-threshold">
                  <span>
                    {criterion} {k.op === "<=" ? "≤" : "≥"}
                  </span>
                  <NumberField
                    label={zh.thresholdOf(criterion)}
                    value={k.threshold}
                    invalid={shown(issueAt(`constraints.${item.index}`), reveal)}
                    onChange={(n) => setThreshold(item.index, n)}
                  />
                  {item.criterion.unit && <span className="unit">{item.criterion.unit}</span>}
                </div>
              )}
            </div>
          );
        })}
        {suggested.length > 0 && own.length > 0 && <div className="subhead">{zh.ownConstraintsHead}</div>}
        {own.map(({ k, i }) => {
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
                {numeric.map((c) => (
                  <option key={c.id} value={c.id}>
                    {nameOf(c.id)}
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
                  onChange={(n) => setThreshold(i, n)}
                />
                {crit?.unit && <span className="unit">{crit.unit}</span>}
                <button
                  type="button"
                  className="remove-btn"
                  aria-label={zh.removeConstraint(i + 1)}
                  onClick={() => update((d) => ({ ...d, constraints: d.constraints.filter((_, j) => j !== i) }))}
                >
                  {zh.remove}
                </button>
              </span>
            </div>
          );
        })}
        {numeric.length === 0 ? (
          <div className="row row-secondary">{draft.criteria.length === 0 ? zh.noCriteriaYet : zh.noNumberCriteria}</div>
        ) : (
          <div className="row row-flush">
            <button
              type="button"
              className="add-row"
              onClick={() =>
                update((d) => ({
                  ...d,
                  constraints: [...d.constraints, { criterion: numeric[0]!.id, op: "<=", threshold: null }],
                }))
              }
            >
              {zh.addConstraint}
            </button>
          </div>
        )}
      </div>
    </Section>
  );
}

function issueFinder(d: Draft) {
  const all = findIssues(d);
  return Object.assign((path: string) => all.find((p) => p.path === path), { all });
}

// ---------- the step ----------

export function ModelStep(props: {
  draft: Draft;
  update: Update;
  next: () => void;
  /** The problem file the decision was built from: null when it has none, or when the file
   * is not in the library (any more). The decision works without it. */
  problem?: ProblemFile | null;
  /** Why `problem` is null, when it is. Left out, a null problem means it is not in the library. */
  problemState?: ProblemState;
}) {
  const { draft, update } = props;
  const problem = props.problem ?? null;
  const problemState = props.problemState ?? (problem === null ? "missing" : "loaded");
  const [reveal, setReveal] = useState(false);
  const issueAt = issueFinder(draft);
  const problems = issueAt.all;
  const pending = unconfirmed(draft);
  // Cells whose value passed through an LLM. What a problem file suggested (reference values,
  // orders of levels) is confirmed on its criterion's card, never in bulk.
  const cells = pending.filter((path) => path.startsWith("scores."));
  const quoted = cells.filter((path) => {
    const [, o, c] = path.split(".");
    return draft.scores[o!]![c!]!.source.type === "quoted";
  });
  const inferred = cells.length - quoted.length;
  const sources = sourcesOf(problem);

  function showProblems() {
    setReveal(true);
    if (problems[0]) scrollTo(problems[0].path);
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
      <PageTitle tab={null}>{draft.title.trim() || zh.untitled}</PageTitle>

      {draft.problem && (
        <div className="banner banner-neutral">
          <div>
            <div>{zh.fromProblemNote(draft.problem.title, draft.problem.version)}</div>
            {problem === null && problemState === "missing" && (
              <div className="row-secondary row-gap">{zh.problemMissing}</div>
            )}
            {problem === null && problemState === "failed" && (
              <div className="row-secondary row-gap">{zh.problemLoadFailed}</div>
            )}
          </div>
          {problem !== null && (
            <button
              type="button"
              className="btn btn-plain btn-small"
              onClick={() => go({ page: "problem", hash: draft.problem!.hash, view: "page" })}
            >
              {zh.viewProblem}
            </button>
          )}
        </div>
      )}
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
              aria-label={zh.titleLabel}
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
              aria-label={zh.descriptionLabel}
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
          {problem !== null && (
            <>
              <div className="subhead">{zh.authorSays}</div>
              <div className="row-block">
                <Captioned caption={zh.optionNoun}>
                  <div>{problem.options.noun}</div>
                </Captioned>
                <Captioned caption={zh.optionGuidance}>
                  <Prose>{problem.options.guidance}</Prose>
                </Captioned>
              </div>
            </>
          )}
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
                <button
                  type="button"
                  className="remove-btn"
                  aria-label={zh.removeOption(o.name.trim() || zh.optionPlaceholder(i + 1))}
                  onClick={() => update((d) => removeOption(d, o.id))}
                >
                  {zh.remove}
                </button>
              )}
            </div>
          ))}
          <div className="row row-flush">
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
            source={sourceOf(problem, c)}
            original={originalOf(problem, c)}
            sources={sources}
          />
        ))}
        <div className="group" data-path="criteria">
          <button type="button" className="add-row" onClick={() => update(addCriterion)}>
            {zh.addCriterion}
          </button>
        </div>
        <IssueText issue={issueAt("criteria")} reveal={reveal} />
      </Section>

      <Constraints draft={draft} update={update} problem={problem} reveal={reveal} issueAt={issueAt} />

      <div className="action-bar">
        <span className="action-bar-note">
          {pending.length > 0 ? (
            <>
              {waitingText(pending)}{" "}
              <button type="button" className="btn btn-plain btn-inline" onClick={() => scrollTo(pending[0]!)}>
                {zh.show}
              </button>
            </>
          ) : problems.length > 0 ? (
            <>
              {zh.problemsBlock(problems.length)}{" "}
              <button type="button" className="btn btn-plain btn-inline" onClick={showProblems}>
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
