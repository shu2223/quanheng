import { useEffect, useId, useRef, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { fmtDayTime } from "../model/format";
import { OPTION_LIMITS, optionNames } from "../model/problem";
import { go } from "../router";
import { Loading, NavBar, PageTitle, Section, Switch } from "../ui";
import { zh } from "../zh";
import { Captioned, Prose } from "./problemParts";

type ReasonOf = (target: string) => string | null;

function reasonInProblem(problem: S["ProblemFile"]): ReasonOf {
  return (target) => {
    const match = /^criteria\.([^.]+)\.(bad|good)$/.exec(target);
    if (!match) return null;
    const criterion = problem.criteria.find((c) => c.id === match[1]);
    return criterion && criterion.input.type === "number" ? criterion.input[match[2] as "bad" | "good"].basis.reason : null;
  };
}

function CarriedLines(props: { items: S["Carried"][]; reasonOf: ReasonOf; empty?: string }) {
  return (
    <ul className="group lines">
      {props.items.length === 0 && props.empty && <li className="row row-secondary">{props.empty}</li>}
      {props.items.map((item) => {
        const reason = item.carried ? props.reasonOf(item.target) : null;
        return (
          <li className="row-block" key={item.target} data-target={item.target}>
            <div className="line-text carried-line">{item.text}</div>
            {reason && <div className="row-secondary row-gap">{zh.carriedReason(reason)}</div>}
          </li>
        );
      })}
    </ul>
  );
}

/** A saved decision as the form names it, and as the request to carry over from it does. */
type Named = { id: string; updated_at: string };

interface CandidateRow {
  uid: number;
  name: string;
}

/** Name the candidates of a new decision, as the rule pack says to choose and name them. */
export function NewFromProblem(props: { hash: string }) {
  const [detail, setDetail] = useState<S["ProblemDetail"] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const uidCounter = useRef(3);
  const [candidates, setCandidates] = useState<CandidateRow[]>([
    { uid: 1, name: "" },
    { uid: 2, name: "" },
  ]);

  // Carrying over is never on unless the person switches it on, here. What is kept is which
  // decision they switched it on for, as it was named to them: when the form comes to name
  // another one, or the same one saved again, the switch is off without anyone touching it.
  const [chosen, setChosen] = useState<Named | null>(null);
  const [reloads, setReloads] = useState(0); // raised to fetch the problem's page again
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const carryNote = useId();
  const duplicateNote = useId();
  const back = () => go({ page: "problem", hash: props.hash, view: "page" });
  const here = useRef(true); // false once the person has left this page
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    api.problem(props.hash).then(
      (d) => live && setDetail(d),
      (e: unknown) => live && setLoadError(failureText(e)),
    );
    return () => {
      live = false;
    };
  }, [props.hash, reloads]);

  const { names, duplicate, ready } = optionNames(candidates.map((c) => c.name));
  const source = detail?.carry_over ?? null;
  const carry =
    source !== null &&
    source.file_at_hand &&
    chosen !== null &&
    chosen.id === source.id &&
    chosen.updated_at === source.updated_at;

  function removeCandidate(uid: number) {
    setCandidates((list) => list.filter((c) => c.uid !== uid));
  }

  async function create() {
    setBusy(true);
    setError(null);
    const carryArg = carry && source !== null ? { id: source.id, updated_at: source.updated_at } : null;
    try {
      const decision = await api.newFromProblem(props.hash, names, carryArg);
      if (here.current) go({ page: "decision", id: decision.id, step: "model" });
    } catch (e) {
      if (!here.current) return;
      setError(failureText(e));
      setBusy(false);
      if (e instanceof ApiFailure && e.error.code === "carry_over_changed") {
        // The decision named on this form is no longer the one to carry over from. It is
        // taken off the form at once, so nothing can be switched on for it while the form
        // asks which one it would be now; and the choice is made again.
        setChosen(null);
        setDetail((d) => (d === null ? d : { ...d, carry_over: null }));
        setReloads((n) => n + 1);
      }
    }
  }

  const nav = <NavBar back={{ label: zh.backToProblem, onClick: back }} />;
  if (loadError) {
    return (
      <>
        {nav}
        <main className="page">
          <div className="center-state">{loadError}</div>
        </main>
      </>
    );
  }
  if (!detail) {
    return (
      <>
        {nav}
        <Loading />
      </>
    );
  }

  const { problem } = detail;

  return (
    <>
      {nav}
      <main className="page fade-in">
        <PageTitle>{zh.createDecision}</PageTitle>
        <p className="lead">{zh.newFromProblemLead(problem.title)}</p>

        <Section title={zh.options} footer={zh.candidatesFooter(OPTION_LIMITS.min, OPTION_LIMITS.max)}>
          <form
            className="group"
            onSubmit={(e) => {
              e.preventDefault();
              if (ready && !busy) void create();
            }}
          >
            <div className="subhead">{zh.authorSays}</div>
            <div className="row-block">
              <Captioned caption={zh.optionNoun}>
                <div>{problem.options.noun}</div>
              </Captioned>
              <Captioned caption={zh.optionGuidance}>
                <Prose>{problem.options.guidance}</Prose>
              </Captioned>
            </div>
            {candidates.map((cand, i) => (
              <div className="row" key={cand.uid}>
                <input
                  className="field row-grow"
                  aria-label={zh.optionPlaceholder(i + 1)}
                  placeholder={zh.optionPlaceholder(i + 1)}
                  value={cand.name}
                  autoFocus={i === 0}
                  aria-invalid={duplicate !== null && cand.name.trim() === duplicate}
                  aria-describedby={duplicate !== null && cand.name.trim() === duplicate ? duplicateNote : undefined}
                  onChange={(e) =>
                    setCandidates((list) =>
                      list.map((x) => (x.uid === cand.uid ? { ...x, name: e.target.value } : x)),
                    )
                  }
                />
                {candidates.length > OPTION_LIMITS.min && (
                  <button
                    type="button"
                    className="remove-btn"
                    aria-label={zh.removeOption(cand.name.trim() || zh.optionPlaceholder(i + 1))}
                    onClick={() => removeCandidate(cand.uid)}
                  >
                    {zh.remove}
                  </button>
                )}
              </div>
            ))}
            {candidates.length < OPTION_LIMITS.max && (
              <div className="row row-flush">
                <button
                  type="button"
                  className="add-row"
                  onClick={() =>
                    setCandidates((list) => [...list, { uid: uidCounter.current++, name: "" }])
                  }
                >
                  {zh.addOption}
                </button>
              </div>
            )}
            {/* Enter in a name field submits: the form needs a submit control of its own. */}
            <button type="submit" hidden />
          </form>
          {duplicate !== null && (
            <div className="field-error field-error-inset" id={duplicateNote}>
              {zh.duplicateName(duplicate)}
            </div>
          )}
        </Section>

        {source && (
          <Section title={zh.carryOverTitle} footer={zh.carryOverFooter}>
            <div className="group">
              <label className="row carry-over">
                <span className="row-grow">
                  <span className="row-title">{zh.carryOver}</span>
                  <span className="carry-over-note" id={carryNote}>
                    <span className="row-secondary">
                      {zh.carryOverFrom(source.title || zh.untitled, fmtDayTime(source.updated_at))}
                    </span>
                    <span className="row-secondary">{zh.carryOverOptions(source.options)}</span>
                    {!source.same_file && (
                      <span className="row-secondary">
                        {source.file_at_hand
                          ? zh.carryOverOtherFile(source.problem_version)
                          : zh.carryOverFileGone(source.problem_version)}
                      </span>
                    )}
                  </span>
                </span>
                <Switch
                  label={zh.carryOver}
                  describedBy={carryNote}
                  checked={carry}
                  onChange={(on) => setChosen(on ? { id: source.id, updated_at: source.updated_at } : null)}
                  disabled={busy || !source.file_at_hand}
                />
              </label>
              {/* What switching on would do, in one line; once it is on, the list says it. */}
              {source.file_at_hand && !carry && (
                <div className="row-block">
                  <div className="row-secondary">
                    {zh.carryPreview(
                      source.carried.filter((item) => item.carried).length,
                      source.carried.filter((item) => !item.carried).length,
                    )}
                  </div>
                </div>
              )}
            </div>
            {/* What switching it on would do, item by item, before anything is made: the same
                list the decision's page shows afterwards. */}
            {carry && (
              <div className="carry-preview fade-in">
                <div className="caption caption-inset">
                  {zh.willCarry(source.carried.filter((item) => item.carried).length)}
                </div>
                <CarriedLines
                  items={source.carried.filter((item) => item.carried)}
                  reasonOf={reasonInProblem(problem)}
                  empty={zh.carriedNone}
                />
                {source.carried.some((item) => !item.carried) && (
                  <>
                    <div className="caption caption-inset">
                      {zh.willNotCarry(source.carried.filter((item) => !item.carried).length)}
                    </div>
                    <CarriedLines items={source.carried.filter((item) => !item.carried)} reasonOf={reasonInProblem(problem)} />
                  </>
                )}
              </div>
            )}
          </Section>
        )}

        {error && (
          <div className="banner banner-red" role="alert">
            {error}
          </div>
        )}
        <div className="btn-row">
          <button type="button" className="btn btn-large" disabled={!ready || busy} onClick={() => void create()}>
            {busy && <span className="spinner spinner-small" aria-hidden />}
            {busy ? zh.creating : zh.createDecision}
          </button>
        </div>
      </main>
    </>
  );
}
