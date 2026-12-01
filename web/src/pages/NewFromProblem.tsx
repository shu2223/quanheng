import { useEffect, useId, useRef, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { fmtDayTime } from "../model/format";
import { OPTION_LIMITS, optionNames } from "../model/problem";
import { go } from "../router";
import { Loading, NavBar, Section, Switch } from "../ui";
import { zh } from "../zh";
import { Captioned, Prose } from "./problemParts";

type Made = S["DecisionFromProblem"];

/**
 * What a new decision brought from the last one, item by item, before it is filled in. Every
 * sentence is the service's: what was carried, and what was not and why. Nothing is carried
 * unless the person asked for it on the form, so this page is only reached then.
 */
function CarriedReport(props: { made: Made; source: S["CarrySource"]; onContinue: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // The form is gone and this stands in its place: start reading from the top.
    window.scrollTo(0, 0);
    heading.current?.focus();
  }, []);
  const carried = props.made.carried.filter((item) => item.carried);
  const waiting = props.made.carried.filter((item) => !item.carried);
  return (
    <main className="page fade-in">
      <h1 className="large-title" tabIndex={-1} ref={heading}>
        {zh.madeTitle}
      </h1>
      <p className="lead">{zh.madeLead(props.source.title || zh.untitled, fmtDayTime(props.source.updated_at))}</p>

      <Section title={zh.carriedTitle(carried.length)}>
        <ul className="group lines">
          {carried.length === 0 && <li className="row row-secondary">{zh.carriedNone}</li>}
          {carried.map((item) => (
            <li className="row" key={item.target} data-target={item.target}>
              <span className="line-text carried-line">{item.text}</span>
            </li>
          ))}
        </ul>
      </Section>

      {waiting.length > 0 && (
        <Section title={zh.notCarriedTitle(waiting.length)} footer={zh.notCarriedFooter}>
          <ul className="group lines">
            {waiting.map((item) => (
              <li className="row" key={item.target} data-target={item.target}>
                <span className="line-text carried-line">{item.text}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <div className="btn-row">
        <button type="button" className="btn btn-large" onClick={props.onContinue}>
          {zh.startFilling}
        </button>
      </div>
    </main>
  );
}

/** Name the candidates of a new decision, as the problem file says to choose and name them. */
export function NewFromProblem(props: { hash: string }) {
  const [detail, setDetail] = useState<S["ProblemDetail"] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [typed, setTyped] = useState<string[]>(["", ""]);
  // Carrying over is never on unless the person switches it on, here, for this decision.
  const [carry, setCarry] = useState(false);
  const [made, setMade] = useState<Made | null>(null);
  const [reloads, setReloads] = useState(0); // raised to fetch the problem's page again
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const carryNote = useId();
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

  const { names, duplicate, ready } = optionNames(typed);
  const source = detail?.carry_over ?? null;

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const decision = await api.newFromProblem(props.hash, names, carry && source !== null ? source.id : null);
      // Someone who has gone elsewhere meanwhile finds the decision in the list; they are not pulled back.
      if (!here.current) return;
      if (decision.carried_from) setMade(decision);
      else go({ page: "decision", id: decision.id, step: "model" });
    } catch (e) {
      if (!here.current) return;
      setError(failureText(e));
      setBusy(false);
      if (e instanceof ApiFailure && e.error.code === "carry_over_changed") {
        // The decision named on this form is no longer the one to carry over from. The switch
        // goes off and the form shows which one it would be now: the choice is made again.
        setCarry(false);
        setReloads((n) => n + 1);
      }
    }
  }

  const nav = <NavBar back={{ label: zh.backToProblem, onClick: back }} />;
  if (made?.carried_from) {
    return (
      <>
        {nav}
        <CarriedReport
          made={made}
          source={made.carried_from}
          onContinue={() => go({ page: "decision", id: made.id, step: "model" })}
        />
      </>
    );
  }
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
        <Loading label="" />
      </>
    );
  }

  const { problem } = detail;
  return (
    <>
      {nav}
      <main className="page fade-in">
        <h1 className="large-title">{zh.createDecision}</h1>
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
            {typed.map((name, i) => (
              <div className="row" key={i}>
                <input
                  className="field row-grow"
                  aria-label={zh.optionPlaceholder(i + 1)}
                  placeholder={zh.optionPlaceholder(i + 1)}
                  value={name}
                  autoFocus={i === 0}
                  aria-invalid={duplicate !== null && name.trim() === duplicate}
                  onChange={(e) => setTyped(typed.map((x, j) => (j === i ? e.target.value : x)))}
                />
                {typed.length > OPTION_LIMITS.min && (
                  <button type="button" className="remove-btn" onClick={() => setTyped(typed.filter((_, j) => j !== i))}>
                    {zh.remove}
                  </button>
                )}
              </div>
            ))}
            {typed.length < OPTION_LIMITS.max && (
              <div className="row row-flush">
                <button type="button" className="add-row" onClick={() => setTyped([...typed, ""])}>
                  {zh.addOption}
                </button>
              </div>
            )}
            {/* Enter in a name field submits: the form needs a submit control of its own. */}
            <button type="submit" hidden />
          </form>
          {duplicate !== null && <div className="field-error field-error-inset">{zh.duplicateName(duplicate)}</div>}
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
                      <span className="row-secondary">{zh.carryOverOtherFile(source.problem_version)}</span>
                    )}
                  </span>
                </span>
                <Switch label={zh.carryOver} describedBy={carryNote} checked={carry} onChange={setCarry} disabled={busy} />
              </label>
            </div>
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
