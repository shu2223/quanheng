import { useEffect, useRef, useState } from "react";

import { api, failureText, type S } from "../api/client";
import { OPTION_LIMITS, optionNames } from "../model/problem";
import { go } from "../router";
import { Loading, NavBar, Section } from "../ui";
import { zh } from "../zh";
import { Captioned, Prose } from "./problemParts";

/** Name the candidates of a new decision, as the problem file says to choose and name them. */
export function NewFromProblem(props: { hash: string }) {
  const [detail, setDetail] = useState<S["ProblemDetail"] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [typed, setTyped] = useState<string[]>(["", ""]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
  }, [props.hash]);

  const { names, duplicate, ready } = optionNames(typed);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const decision = await api.newFromProblem(props.hash, names);
      // Someone who has gone elsewhere meanwhile finds the decision in the list; they are not pulled back.
      if (here.current) go({ page: "decision", id: decision.id, step: "model" });
    } catch (e) {
      setError(failureText(e));
      setBusy(false);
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
