// The page where a timing decision is filled in (design 11.2): the question, the two ways, what
// may happen when the time comes, and whether the plan may change. Nothing is computed here.
import { useState, type ReactNode } from "react";

import { fmtRate } from "../model/format";
import {
  emptyDrop,
  emptyPlanChange,
  emptyRise,
  emptyTimingQuantity,
  emptyUnavailable,
  outcomeShares,
  setTimingUnit,
  timingIssues,
  timingQuantityAt,
  timingUnconfirmed,
  withTimingQuantity,
  type TimingDraft,
  type TimingPlanChange,
  type TimingPriceChange,
  type TimingQuantity,
  type TimingTarget,
} from "../model/timing";
import { PageTitle, Section, Segmented, Switch } from "../ui";
import { zh } from "../zh";
import type { Update } from "./DecisionShell";
import { IssueText, Provenance, QuantityField, scrollToPath, shown } from "./quantityParts";

const T = zh.timing;
type Event = "drop" | "rise" | "unavailable" | "plan_change";
type Mode = "amount" | "ratio";
const PROBABILITIES: readonly TimingTarget[] = ["drop.probability", "rise.probability", "unavailable.probability"];

/** What is set aside while a thing is switched off or written the other way, for as long as the
 * page is open. The file only ever holds what is switched on, as it is written now. */
type Stash = Record<string, unknown>;

function freshEvent(event: Event): TimingDraft[Event] {
  if (event === "drop") return emptyDrop();
  if (event === "rise") return emptyRise();
  if (event === "unavailable") return emptyUnavailable();
  return emptyPlanChange();
}

function withMode<P extends TimingPriceChange | TimingPlanChange>(part: P, relative: boolean, restored: TimingQuantity): P {
  return ("loss" in part ? { ...part, relative, loss: restored } : { ...part, relative, size: restored }) as P;
}

/** One number, with its label, its hint, what is wrong with it and where it came from. */
function NumberRow(props: {
  draft: TimingDraft;
  update: Update<TimingDraft>;
  target: TimingTarget;
  label: string;
  /** What the input is, to the person: a percent, the unit of the money. */
  unit: string;
  percent?: boolean;
  hint?: ReactNode;
  head?: ReactNode;
  reveal: boolean;
  issue: ReturnType<typeof timingIssues>[number] | undefined;
  invalid?: boolean;
  q: TimingQuantity;
}) {
  const { q, target, update } = props;
  const set = (next: TimingQuantity) => {
    if (target === "wait.cost") update((d) => ({ ...d, wait: { ...d.wait, cost: next } }));
    else update((d) => withTimingQuantity(d, target, () => next));
  };
  return (
    <div className="row-block timing-field" data-path={target}>
      <div className="timing-field-head">
        <span className="timing-field-label">{props.label}</span>
        {props.head ?? (props.hint && <span className="row-secondary">{props.hint}</span>)}
      </div>
      <QuantityField
        q={q}
        unit={props.unit}
        label={props.label}
        percent={props.percent}
        invalid={shown(props.issue, props.reveal) || props.invalid === true}
        onChange={set}
      />
      <IssueText issue={props.issue} reveal={props.reveal} />
      {props.hint && props.head && <div className="row-secondary">{props.hint}</div>}
      <Provenance q={q} onConfirm={() => update((d) => withTimingQuantity(d, target, (x) => ({ ...x, confirmed: true })))} />
    </div>
  );
}

export function TimingModelStep(props: { draft: TimingDraft; update: Update<TimingDraft>; next: () => void }) {
  const { draft, update } = props;
  const [reveal, setReveal] = useState(false);
  const [stash, setStash] = useState<Stash>({});
  const pending = timingUnconfirmed(draft);
  const problems = timingIssues(draft);
  const issueAt = (path: string) => problems.find((p) => p.path === path);
  const shares = outcomeShares(draft);
  const quoted = pending.filter((t) => {
    const q = timingQuantityAt(draft, t);
    return q?.source.type === "quoted";
  });
  const inferred = pending.length - quoted.length;

  function toggle(event: Event, on: boolean) {
    if (!on) {
      const part = draft[event];
      setStash((s) => ({ ...s, [event]: part }));
      update((d) => ({ ...d, [event]: null }));
    } else {
      update((d) => ({ ...d, [event]: stash[event] ?? freshEvent(event) }));
    }
  }

  /** Writing an amount as a share, or the other way round, replaces the number with the one
   * typed for that way earlier, or with nothing. It is never converted: that is the person's call. */
  function setMode(event: "drop" | "rise" | "plan_change", mode: Mode) {
    const part = draft[event];
    if (part === null || part.relative === (mode === "ratio")) return;
    const field = "loss" in part ? part.loss : part.size;
    const was: Mode = part.relative ? "ratio" : "amount";
    setStash((s) => ({ ...s, [`${event}:${was}`]: field }));
    const restored = (stash[`${event}:${mode}`] as TimingQuantity | undefined) ?? emptyTimingQuantity("exact");
    update((d) => {
      const p = d[event];
      return p === null ? d : { ...d, [event]: withMode(p, mode === "ratio", restored) };
    });
  }

  function confirmAllQuoted() {
    update((d) => quoted.reduce((next, target) => withTimingQuantity(next, target, (q) => ({ ...q, confirmed: true })), d));
  }

  function showProblems() {
    setReveal(true);
    const first = problems[0];
    scrollToPath(first && first.path ? first.path : "events");
  }

  const probabilityRow = (event: Event, label: string) => {
    const target = `${event}.probability` as TimingTarget;
    const q = timingQuantityAt(draft, target)!;
    const issue = issueAt(target);
    // The sum of the three is said once, under the bar; the inputs only show they are in it.
    const said = issue !== undefined && shares.overLimit && issue.code === "probability_sum";
    return (
      <NumberRow
        draft={draft}
        update={update}
        target={target}
        label={label}
        unit="%"
        percent
        hint={T.probabilityHint}
        reveal={reveal}
        issue={said ? undefined : issue}
        invalid={shares.overLimit && PROBABILITIES.includes(target)}
        q={q}
      />
    );
  };

  const modeHead = (event: "drop" | "rise" | "plan_change", label: string, relative: boolean) => (
    <Segmented<Mode>
      small
      label={T.modeLabel(label)}
      value={relative ? "ratio" : "amount"}
      onChange={(mode) => setMode(event, mode)}
      options={[
        { value: "amount", label: T.modeAmount },
        { value: "ratio", label: T.modeRatio },
      ]}
    />
  );

  const sizeRow = (event: "drop" | "rise", label: string) => {
    const part = draft[event]!;
    const target = `${event}.size` as TimingTarget;
    return (
      <NumberRow
        draft={draft}
        update={update}
        target={target}
        label={label}
        unit={part.relative ? "%" : draft.unit}
        percent={part.relative}
        head={modeHead(event, label, part.relative)}
        hint={event === "drop" && part.relative ? T.dropRatioHint : undefined}
        reveal={reveal}
        issue={issueAt(target)}
        q={part.size}
      />
    );
  };

  const eventSwitch = (event: Event, label: string, switchLabel: string) => (
    <div className="row">
      <span className="row-grow row-title">{label}</span>
      <Switch label={switchLabel} checked={draft[event] !== null} onChange={(on) => toggle(event, on)} />
    </div>
  );

  const segments = [
    { key: "drop", label: T.dropLabel, value: shares.drop, color: "var(--green-fill)" },
    { key: "rise", label: T.riseLabel, value: shares.rise, color: "var(--orange-fill)" },
    { key: "unavailable", label: T.unavailableLabel, value: shares.unavailable, color: "var(--red-fill)" },
    { key: "unchanged", label: T.unchangedLabel, value: shares.unchanged, color: "var(--rival)" },
  ];
  const noEvent = problems.some((p) => p.path === "");

  return (
    <div className="fade-in">
      <PageTitle tab={null}>{draft.title.trim() || zh.untitled}</PageTitle>

      {quoted.length > 0 && (
        <div className="banner" role="status">
          <span>{T.quotedBanner(quoted.length)}</span>
          <button type="button" className="btn btn-tinted" onClick={confirmAllQuoted}>
            {zh.confirmAllQuoted}
          </button>
        </div>
      )}
      {inferred > 0 && (
        <div className="banner" role="status">
          {T.inferredBanner(inferred)}
        </div>
      )}

      <Section title={zh.basics}>
        <div className="group" data-path="title">
          <div className="row">
            <span className="row-label">{zh.titleLabel}</span>
            <input
              className="field row-grow"
              aria-label={zh.titleLabel}
              placeholder={T.titlePlaceholder}
              value={draft.title}
              aria-invalid={shown(issueAt("title"), reveal)}
              onChange={(e) => update((d) => ({ ...d, title: e.target.value }))}
            />
          </div>
          <div className="row">
            <span className="row-label">{zh.descriptionLabel}</span>
            <textarea
              className="field row-grow"
              rows={2}
              aria-label={zh.descriptionLabel}
              placeholder={zh.descriptionPlaceholder}
              value={draft.description}
              onChange={(e) => update((d) => ({ ...d, description: e.target.value }))}
            />
          </div>
          <div className="row">
            <span className="row-label">{T.unitLabel}</span>
            <input
              className="field row-grow"
              aria-label={T.unitLabel}
              placeholder={T.unitPlaceholder}
              value={draft.unit}
              onChange={(e) => update((d) => setTimingUnit(d, e.target.value))}
            />
          </div>
        </div>
        <IssueText issue={issueAt("title")} reveal={reveal} />
      </Section>

      <Section title={T.nowTitle}>
        <div className="group">
          <div className="row" data-path="now.name">
            <span className="row-label">{T.nowNameLabel}</span>
            <input
              className="field row-grow"
              aria-label={T.nowNameLabel}
              value={draft.now.name}
              aria-invalid={shown(issueAt("now.name"), true)}
              onChange={(e) => update((d) => ({ ...d, now: { ...d.now, name: e.target.value } }))}
            />
          </div>
          <NumberRow
            draft={draft}
            update={update}
            target="now.price"
            label={T.nowPriceLabel}
            unit={draft.unit}
            reveal={reveal}
            issue={issueAt("now.price")}
            q={draft.now.price}
          />
        </div>
        <IssueText issue={issueAt("now.name")} reveal />
      </Section>

      <Section title={T.waitTitle}>
        <div className="group">
          <div className="row" data-path="wait.name">
            <span className="row-label">{T.waitNameLabel}</span>
            <input
              className="field row-grow"
              aria-label={T.waitNameLabel}
              placeholder={T.waitNamePlaceholder}
              value={draft.wait.name}
              aria-invalid={shown(issueAt("wait.name"), true)}
              onChange={(e) => update((d) => ({ ...d, wait: { ...d.wait, name: e.target.value } }))}
            />
          </div>
          <NumberRow
            draft={draft}
            update={update}
            target="wait.cost"
            label={T.waitCostLabel}
            unit={draft.unit}
            hint={T.waitCostNote}
            reveal={reveal}
            issue={issueAt("wait.cost")}
            q={draft.wait.cost ?? emptyTimingQuantity("exact")}
          />
        </div>
        <IssueText issue={issueAt("wait.name")} reveal />
      </Section>

      <Section title={T.eventsTitle} id="events">
        <div className="group card-gap" data-path="events">
          {eventSwitch("drop", T.dropLabel, T.dropSwitch)}
          {draft.drop !== null && (
            <div className="timing-event-body">
              {probabilityRow("drop", T.dropProbLabel)}
              {sizeRow("drop", T.dropSizeLabel)}
            </div>
          )}
        </div>
        <div className="group card-gap">
          {eventSwitch("rise", T.riseLabel, T.riseSwitch)}
          {draft.rise !== null && (
            <div className="timing-event-body">
              {probabilityRow("rise", T.riseProbLabel)}
              {sizeRow("rise", T.riseSizeLabel)}
            </div>
          )}
        </div>
        <div className="group card-gap">
          {eventSwitch("unavailable", T.unavailableLabel, T.unavailableSwitch)}
          {draft.unavailable !== null && (
            <div className="timing-event-body">
              {probabilityRow("unavailable", T.unavailableProbLabel)}
              <NumberRow
                draft={draft}
                update={update}
                target="unavailable.cost"
                label={T.unavailableCostLabel}
                unit={draft.unit}
                reveal={reveal}
                issue={issueAt("unavailable.cost")}
                q={draft.unavailable.cost}
              />
            </div>
          )}
        </div>
        <div className="group">
          <div className="row-block">
            <div className="row-title">{T.barTitle}</div>
            <div
              className="stack row-gap"
              role="img"
              aria-label={T.barAria(segments.map((s) => `${s.label} ${fmtRate(s.value)}`))}
            >
              {segments.map((s) => (s.value > 0 ? <span key={s.key} style={{ flexGrow: s.value, background: s.color }} /> : null))}
            </div>
            <ul className="legend">
              {segments.map((s) => (
                <li key={s.key}>
                  <span className="swatch" style={{ background: s.color }} />
                  {s.label} <span className="num">{fmtRate(s.value)}</span>
                </li>
              ))}
            </ul>
            {shares.overLimit && (
              <div className="field-error row-gap" role="status">
                {T.probabilitySum(fmtRate(shares.upperSum))}
              </div>
            )}
          </div>
        </div>
      </Section>

      <Section title={T.planTitle} footer={T.planNote}>
        <div className="group">
          {eventSwitch("plan_change", T.planTitle, T.planSwitch)}
          {draft.plan_change !== null && (
            <div className="timing-event-body">
              {probabilityRow("plan_change", T.planProbLabel)}
              <NumberRow
                draft={draft}
                update={update}
                target="plan_change.loss"
                label={T.planLossLabel}
                unit={draft.plan_change.relative ? "%" : draft.unit}
                percent={draft.plan_change.relative}
                head={modeHead("plan_change", T.planLossLabel, draft.plan_change.relative)}
                reveal={reveal}
                issue={issueAt("plan_change.loss")}
                q={draft.plan_change.loss}
              />
            </div>
          )}
        </div>
      </Section>

      <div className="action-bar">
        <span className="action-bar-note">
          {pending.length > 0 ? (
            <>
              {T.unconfirmedBlock(pending.length)}{" "}
              <button type="button" className="btn btn-plain btn-inline" onClick={() => scrollToPath(pending[0]!)}>
                {zh.show}
              </button>
            </>
          ) : problems.length > 0 ? (
            <>
              {noEvent ? T.noEvent : T.problemsBlock(problems.length)}{" "}
              <button type="button" className="btn btn-plain btn-inline" onClick={showProblems}>
                {zh.show}
              </button>
            </>
          ) : null}
        </span>
        <button type="button" className="btn" disabled={pending.length > 0 || problems.length > 0} onClick={props.next}>
          {T.compute}
        </button>
      </div>
    </div>
  );
}
