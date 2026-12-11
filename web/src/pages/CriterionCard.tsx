// One criterion on the model page: its name, its reference values or levels, and one value
// per candidate. A criterion that came from a problem file also shows what its author wrote
// and what still waits for the person's confirmation.
import { useRef, useState, type CSSProperties } from "react";

import { api, failureText, type S } from "../api/client";
import {
  anchorWaiting,
  chooseLevel,
  confirmAnchors,
  confirmOrder,
  emptyQuantity,
  LEVEL_BAD,
  LEVEL_GOOD,
  moveLevel,
  orderWaiting,
  recordOf,
  removeCriterion,
  rescaleWeights,
  scoreDirectly,
  setAnchor,
  setCell,
  setCriterionText,
  setLevelScore,
  type AnchorOrigin,
  type Draft,
  type DraftCriterion,
  type DraftLevel,
  type Issue,
  type Num,
  type Side,
} from "../model/draft";
import { fmtExact } from "../model/format";
import { originalText, valueFarOutside } from "../model/problem";
import { NumberField, Switch, useToast } from "../ui";
import { zh } from "../zh";
import type { Update } from "./Editor";
import { IssueText, Provenance, QuantityField, shown } from "./quantityParts";
import { BasisView, Captioned, Prose, resolveBasis, type Sources } from "./problemParts";

export { IssueText, shown };

const DIRECT = "\u0000direct"; // a select value no level id can be

function withUnit(text: string, unit: string): string {
  return unit ? `${text} ${unit}` : text;
}

// ---------- what the file's author wrote about the criterion ----------

function AuthorNotes(props: { source: S["ProblemCriterion"] }) {
  const { source } = props;
  return (
    <>
      <div className="subhead">{zh.authorSays}</div>
      <div className="row-block">
        <Captioned caption={zh.definition}>
          <Prose>{source.definition}</Prose>
        </Captioned>
        <Captioned caption={zh.why}>
          <Prose>{source.why}</Prose>
        </Captioned>
        <Captioned caption={zh.howToGet}>
          <Prose>{source.how_to_get}</Prose>
        </Captioned>
        <div className="row-secondary row-gap">{zh.ownAfterRename}</div>
      </div>
    </>
  );
}

// ---------- reference values a problem file suggested ----------

function StateBadge(props: { waiting: boolean; changed: boolean }) {
  if (props.waiting) return <span className="badge badge-orange">{zh.suggestionStates.waiting}</span>;
  if (props.changed) return <span className="badge">{zh.suggestionStates.changed}</span>;
  return <span className="badge badge-green">{zh.suggestionStates.confirmed}</span>;
}

function SuggestedSide(props: { c: DraftCriterion; side: Side; origin: Exclude<AnchorOrigin, { origin: "user" }> }) {
  const { c, side, origin } = props;
  const waiting = anchorWaiting(c, side);
  return (
    <div className="suggested-side">
      <div className="suggested-head">
        <span className="anchor-label">{side === "bad" ? zh.badLabel : zh.goodLabel}</span>
        <StateBadge waiting={waiting} changed={origin !== null && c[side] !== origin.suggested} />
      </div>
      {origin === null ? (
        <div className="row-secondary">{zh.noMark}</div>
      ) : (
        <>
          {/* The file suggested the number for its own name and unit. Once the person has
              changed either, the number is shown bare: it was never meant in the new unit. */}
          <div className="num">
            {zh.suggestedIs(c.from_problem === null ? fmtExact(origin.suggested) : withUnit(fmtExact(origin.suggested), c.unit))}
          </div>
          {c.from_problem === null && <div className="row-secondary">{zh.suggestedForOriginal}</div>}
          <BasisView basis={origin.basis} />
        </>
      )}
    </div>
  );
}

/** The suggestions behind a criterion's two reference values, and the button that confirms
 * them: this criterion's and no other's. */
function SuggestedAnchors(props: { c: DraftCriterion; update: Update }) {
  const { c } = props;
  const sides = (["bad", "good"] as const).flatMap((side) => {
    const origin = c.anchors?.[side] ?? null;
    return origin !== null && origin.origin === "user" ? [] : [{ side, origin }];
  });
  if (sides.length === 0) return null;
  const waiting = sides.filter(({ side }) => anchorWaiting(c, side));
  const body = (
    <div className="suggested">
      {sides.map(({ side, origin }) => (
        <SuggestedSide key={side} c={c} side={side} origin={origin} />
      ))}
    </div>
  );
  if (waiting.length === 0) {
    return (
      <details className="disclosure">
        <summary>{zh.basisDisclosure}</summary>
        <div className="row-block">{body}</div>
      </details>
    );
  }
  const label =
    waiting.length === 2
      ? zh.confirmBoth
      : zh.confirmOne(waiting[0]!.side === "bad" ? zh.badLabel : zh.goodLabel);
  return (
    <div className="row-block waiting" data-path={`criteria.${c.id}.anchors`}>
      <div className="row-secondary">{zh.anchorsWaiting}</div>
      {body}
      <div className="btn-row row-gap">
        <button
          type="button"
          className="btn btn-tinted"
          disabled={waiting.every(({ side }) => c[side] === null)}
          onClick={() => props.update((d) => confirmAnchors(d, c.id))}
        >
          {label}
        </button>
      </div>
    </div>
  );
}

// ---------- levels ----------

function LevelOrder(props: { c: DraftCriterion; levels: DraftLevel[]; source: S["ProblemCriterion"] | null; update: Update }) {
  const { c, levels, update } = props;
  const [adjusting, setAdjusting] = useState(false);
  const waiting = orderWaiting(c);
  const origin = c.level_order;
  const suggested = origin !== null && origin.origin === "problem" ? origin.suggested : null;
  const changed = suggested !== null && levels.map((l) => l.id).join("\u0000") !== suggested.join("\u0000");
  const labelOf = (id: string) => levels.find((l) => l.id === id)?.label ?? id;
  const described = props.source?.input.type === "levels" ? props.source.input.levels : [];
  const descriptionOf = (id: string) => described.find((l) => l.id === id)?.description ?? "";
  return (
    <div className={`row-block${waiting ? " waiting" : ""}`} data-path={`criteria.${c.id}.level_order`}>
      <div className="suggested-head">
        <span className="caption">{zh.levelOrder}</span>
        {origin === null || origin.origin === "problem" ? <StateBadge waiting={waiting} changed={changed} /> : null}
      </div>
      <div className="order-line">{zh.worstToBest(levels.map((l) => l.label))}</div>
      {waiting && <div className="row-secondary row-gap">{origin === null ? zh.noOrderMark : zh.orderWaiting}</div>}
      {changed && suggested !== null && (
        <div className="row-secondary row-gap">{zh.orderSuggestedIs(suggested.map(labelOf))}</div>
      )}
      {adjusting && (
        <ol className="order-list">
          {levels.map((level, i) => (
            <li key={level.id}>
              <span className="row-grow">
                <span className="row-title">{level.label}</span>
                {descriptionOf(level.id) && <Prose className="row-secondary">{descriptionOf(level.id)}</Prose>}
              </span>
              <button
                type="button"
                className="btn btn-quiet btn-small"
                disabled={i === 0}
                aria-label={zh.moveWorseLabel(level.label)}
                onClick={() => update((d) => moveLevel(d, c.id, level.id, -1))}
              >
                {zh.moveWorse}
              </button>
              <button
                type="button"
                className="btn btn-quiet btn-small"
                disabled={i === levels.length - 1}
                aria-label={zh.moveBetterLabel(level.label)}
                onClick={() => update((d) => moveLevel(d, c.id, level.id, 1))}
              >
                {zh.moveBetter}
              </button>
            </li>
          ))}
        </ol>
      )}
      <div className="btn-row row-gap">
        {waiting && (
          <button type="button" className="btn btn-tinted" onClick={() => update((d) => confirmOrder(d, c.id))}>
            {zh.confirmOrder}
          </button>
        )}
        <button type="button" className="btn btn-plain" onClick={() => setAdjusting(!adjusting)}>
          {adjusting ? zh.doneAdjusting : zh.adjustOrder}
        </button>
      </div>
    </div>
  );
}

/** The scores of the levels in between: the person's preference, like a weight. */
function LevelScores(props: { c: DraftCriterion; levels: DraftLevel[]; name: string; update: Update }) {
  const { c, levels } = props;
  if (levels.length <= 2) return null; // nothing lies between the worst and the best
  return (
    <>
      <div className="subhead">{zh.levelScores}</div>
      <div className="row-block">
        <div className="row-secondary">{zh.levelScoresNote}</div>
        <div className="level-scores">
          {levels.map((level, i) => {
            const fixed = i === 0 || i === levels.length - 1;
            // One decimal is plenty for a preference: equal steps read "3.3", not "3.333".
            const score = zh.points(String(Number(level.score.toFixed(1))));
            return (
              <div className="level-score" key={level.id}>
                <span className="level-score-label">{level.label}</span>
                {fixed ? (
                  <span className="level-score-fixed" aria-hidden />
                ) : (
                  <input
                    className="slider slider-filled"
                    style={{ "--pct": `${(level.score / LEVEL_GOOD) * 100}%` } as CSSProperties}
                    type="range"
                    min={LEVEL_BAD}
                    max={LEVEL_GOOD}
                    step={0.5}
                    value={level.score}
                    aria-label={zh.levelScoreLabel(props.name, level.label)}
                    aria-valuetext={score}
                    onChange={(e) => props.update((d) => setLevelScore(d, c.id, level.id, Number(e.target.value)))}
                  />
                )}
                <span className="level-score-value">{score}</span>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}

function LevelCell(props: {
  draft: Draft;
  c: DraftCriterion;
  levels: DraftLevel[];
  option: S["Option"];
  optionName: string;
  name: string;
  update: Update;
  issue: Issue | undefined;
  reveal: boolean;
}) {
  const { c, option, update } = props;
  const q = props.draft.scores[option.id]![c.id]!;
  const scored = q.level === null && (q.value.kind !== "exact" || q.value.value !== null);
  const [direct, setDirect] = useState(scored);
  const path = `scores.${option.id}.${c.id}`;
  // A cell that names a level but no longer holds its score (an edited file, say) shows no
  // level chosen: picking that same level again is then a change, and puts the cell right.
  const chosen = props.levels.find((l) => l.id === q.level);
  const holds =
    chosen !== undefined && q.value.kind === "exact" && q.value.value === chosen.score && q.source.type === "user_input";
  return (
    <div className="row-block" data-path={path}>
      <div className="cell-row">
        <span className="row-label">{props.optionName}</span>
        <div className="row-grow cell-value">
          {direct || scored ? (
            <QuantityField
              q={q}
              unit=""
              label={`${props.optionName} ${props.name}`}
              invalid={shown(props.issue, props.reveal)}
              onChange={(next) => update((d) => setCell(d, option.id, c.id, next))}
            />
          ) : (
            <select
              className="select select-level"
              aria-label={zh.levelOf(props.optionName, props.name)}
              aria-invalid={shown(props.issue, props.reveal)}
              value={holds ? q.level! : ""}
              onChange={(e) => {
                if (e.target.value === DIRECT) {
                  setDirect(true);
                  update((d) => scoreDirectly(d, option.id, c.id));
                } else update((d) => chooseLevel(d, option.id, c.id, e.target.value));
              }}
            >
              <option value="" disabled>
                {zh.chooseLevel}
              </option>
              {props.levels.map((level) => (
                <option key={level.id} value={level.id}>
                  {level.label}
                </option>
              ))}
              <option value={DIRECT}>{zh.scoreDirectly}</option>
            </select>
          )}
        </div>
      </div>
      {(direct || scored) && (
        <div className="cell-note">
          <span className="row-secondary">{zh.directNote}</span>
          <button
            type="button"
            className="btn btn-plain btn-small"
            onClick={() => {
              setDirect(false);
              update((d) => setCell(d, option.id, c.id, emptyQuantity(q.unit)));
            }}
          >
            {zh.backToLevels}
          </button>
        </div>
      )}
      <div className="cell-issue">
        <IssueText issue={props.issue} reveal={props.reveal} />
      </div>
      {/* A score that did not come from the person shows where it came from and is confirmed
          here, exactly as in a number criterion. A chosen level is always the person's own. */}
      <Provenance q={q} onConfirm={() => update((d) => setCell(d, option.id, c.id, { ...q, confirmed: true }))} />
    </div>
  );
}

// ---------- the card ----------

export function CriterionCard(props: {
  draft: Draft;
  c: DraftCriterion;
  index: number;
  update: Update;
  issueAt: (path: string) => Issue | undefined;
  reveal: boolean;
  /** The criterion of the problem file this one stands for, when the file is at hand. */
  source: S["ProblemCriterion"] | null;
  /** The criterion of the file it was made from, also after a rename; null without the file. */
  original?: S["ProblemCriterion"] | null;
  sources: Sources;
}) {
  const { draft, c, update, issueAt, reveal, source } = props;
  const original = props.original ? originalText(props.original, c) : null;
  const rename = (patch: { name?: string; unit?: string }) => update((d) => setCriterionText(d, c.id, patch, original));
  const toast = useToast();
  const rescaleReq = useRef(0);
  const setCap = (cap_at_good: boolean) =>
    update((d) => ({ ...d, criteria: d.criteria.map((x) => (x.id === c.id ? { ...x, cap_at_good } : x)) }));

  // Moving an anchor changes what "from bad to good" means, so the weight is converted to keep
  // the same exchange rate (design 8.2).
  async function anchorsMoved(which: Side, before: Num, after: Num) {
    if (before === null || after === null || before === after) return;
    const old = { bad: which === "bad" ? before : c.bad, good: which === "good" ? before : c.good };
    const now = { bad: which === "bad" ? after : c.bad, good: which === "good" ? after : c.good };
    if (old.bad === null || old.good === null || now.bad === null || now.good === null) return;
    if (old.bad === old.good || now.bad === now.good) return;
    const weights = draft.criteria.map((x) => [x.id, draft.weights.values[x.id] ?? null] as const);
    if (weights.some(([, w]) => w === null)) return;
    const values = recordOf(weights as (readonly [string, number])[]);
    const reqId = ++rescaleReq.current;
    try {
      const r = await api.rescale({
        values,
        criterion: c.id,
        old: { bad: old.bad, good: old.good },
        new: { bad: now.bad, good: now.good },
      });
      if (reqId !== rescaleReq.current) return;
      const points = recordOf(Object.entries(r.values).map(([k, w]) => [k, w * 100] as const));
      // A conversion, not the person setting weights: `set_by_user` stays as it was.
      update((d) => rescaleWeights(d, points));
      toast(zh.rescaled);
    } catch (e) {
      if (reqId !== rescaleReq.current) return;
      toast(`${zh.rescaleFailed}：${failureText(e)}`);
    }
  }

  const name = c.name || zh.criterionPlaceholder(props.index + 1);
  const typical = source?.input.type === "number" ? (source.input.typical ?? null) : null;
  return (
    <div className="group card-gap" data-path={`criteria.${c.id}`}>
      <div className="row-block">
        <div className="criterion-head">
          <input
            className="field field-title"
            aria-label={zh.criteria}
            placeholder={zh.criterionPlaceholder(props.index + 1)}
            value={c.name}
            aria-invalid={shown(issueAt(`criteria.${c.id}.name`), reveal)}
            onChange={(e) => rename({ name: e.target.value })}
          />
          <button
            type="button"
            className="remove-btn"
            aria-label={zh.removeCriterion(c.name.trim() || zh.criterionPlaceholder(props.index + 1))}
            onClick={() => update((d) => removeCriterion(d, c.id))}
          >
            {zh.remove}
          </button>
        </div>
        <IssueText issue={issueAt(`criteria.${c.id}.name`)} reveal={reveal} />
      </div>
      {source && <AuthorNotes source={source} />}
      {!source && original && (
        <div className="row-block">
          <div className="row-secondary">{zh.renamedAway(original.name)}</div>
          <div className="btn-row row-gap">
            <button
              type="button"
              className="btn btn-plain btn-small"
              onClick={() => rename({ name: original.name, unit: original.unit })}
            >
              {zh.restoreOriginal}
            </button>
          </div>
        </div>
      )}

      {c.levels === null ? (
        <>
          <div className="row">
            <span className="row-label">{zh.unitLabel}</span>
            <input
              className="field row-grow"
              aria-label={`${name} ${zh.unitLabel}`}
              placeholder={zh.unitPlaceholder}
              value={c.unit}
              onChange={(e) => rename({ unit: e.target.value })}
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
            <div className="row-secondary">{zh.anchorDirectionHint}</div>
            <IssueText issue={issueAt(`criteria.${c.id}.bad`) ?? issueAt(`criteria.${c.id}.good`)} reveal={reveal} />
          </div>
          <SuggestedAnchors c={c} update={update} />
          <div className="row">
            <span className="row-grow">{zh.capLabel}</span>
            <Switch label={`${name}：${zh.capLabel}`} checked={c.cap_at_good} onChange={setCap} />
          </div>
          <div className="subhead" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span>{zh.valuesHeader}</span>
            {draft.options.filter((o) => {
              const cell = draft.scores[o.id]![c.id]!;
              return cell.source.type === "imported" && !cell.confirmed;
            }).length >= 2 && (
              <button
                type="button"
                className="btn btn-plain btn-small"
                onClick={() =>
                  update((d) => {
                    let next = d;
                    for (const o of d.options) {
                      const cell = next.scores[o.id]![c.id]!;
                      if (cell.source.type === "imported" && !cell.confirmed) {
                        next = setCell(next, o.id, c.id, { ...cell, confirmed: true });
                      }
                    }
                    return next;
                  })
                }
              >
                {zh.confirmCriterionImported}
              </button>
            )}
          </div>
          {draft.options.map((o, i) => {
            const q = draft.scores[o.id]![c.id]!;
            const path = `scores.${o.id}.${c.id}`;
            const issue = issueAt(path);
            const optionName = o.name || zh.optionPlaceholder(i + 1);
            const far = typical !== null && valueFarOutside(q.value, typical);
            return (
              <div
                key={o.id}
                className="row-block"
                data-path={path}
              >
                <div className="cell-row">
                  <span className="row-label">{optionName}</span>
                  <div className="row-grow">
                    <QuantityField
                      q={q}
                      unit={c.unit}
                      label={`${optionName} ${name}`}
                      invalid={shown(issue, reveal)}
                      onChange={(next) => update((d) => setCell(d, o.id, c.id, next))}
                    />
                  </div>
                </div>
                <div className="cell-issue">
                  <IssueText issue={issue} reveal={reveal} />
                </div>
                {far && typical !== null && (
                  <div className="provenance" role="note">
                    <div>{zh.typicalHint(withUnit(`${fmtExact(typical.low)}–${fmtExact(typical.high)}`, c.unit))}</div>
                    <details className="inline-details">
                      <summary>{zh.typicalBasis}</summary>
                      <BasisView basis={resolveBasis(typical.basis, props.sources)} />
                    </details>
                  </div>
                )}
                <Provenance q={q} onConfirm={() => update((d) => setCell(d, o.id, c.id, { ...q, confirmed: true }))} />
              </div>
            );
          })}
        </>
      ) : (
        <>
          <LevelOrder c={c} levels={c.levels} source={source} update={update} />
          <IssueText issue={issueAt(`criteria.${c.id}.levels`)} reveal />
          <LevelScores c={c} levels={c.levels} name={name} update={update} />
          <div className="subhead">{zh.levelValuesHeader}</div>
          {draft.options.map((o, i) => (
            <LevelCell
              key={o.id}
              draft={draft}
              c={c}
              levels={c.levels!}
              option={o}
              optionName={o.name || zh.optionPlaceholder(i + 1)}
              name={name}
              update={update}
              issue={issueAt(`scores.${o.id}.${c.id}`)}
              reveal={reveal}
            />
          ))}
        </>
      )}
    </div>
  );
}
