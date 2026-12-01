import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiFailure, type ProblemFile } from "../api/client";
import { forget, reasonInDraft, recall } from "../model/carried";
import { damage, normalize, SCHEMA_VERSION, tooNew, type Draft, type Issue } from "../model/draft";
import { go, type Step } from "../router";
import { Loading, NavBar, PageTitle, saveBlob, Segmented, useTabTitle } from "../ui";
import { zh } from "../zh";
import { CarriedReport } from "./CarriedReport";
import { ModelStep } from "./ModelStep";
import { ResultStep } from "./ResultStep";
import { WeightsStep } from "./WeightsStep";

type SaveState = "saved" | "saving" | "error";

const SAVE_DELAY_MS = 500;
const RETRY_MS = 3000; // a save that failed is tried again after this, until one succeeds

export type Update = (change: (d: Draft) => Draft) => void;
/** Where the problem file of a decision stands: being fetched, at hand, no longer in the
 * library, or not to be had this time. */
export type ProblemState = "loading" | "loaded" | "missing" | "failed";

function download(draft: Draft) {
  const text = JSON.stringify(draft, null, 2) + "\n";
  const name = `${(draft.title || zh.untitled).replace(/[\\/:*?"<>|]/g, "_")}.json`;
  saveBlob(new Blob([text], { type: "application/json" }), name);
}

export function Editor(props: { id: string; step: Step }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // Places in the file this interface cannot read. Such a file is not opened: nothing of it
  // becomes a draft, so nothing of it is ever saved back.
  const [damaged, setDamaged] = useState<Issue[] | null>(null);
  const [saveState, setSaveState] = useState<SaveState>("saved");
  // What this decision brought from the last one when it was made, if the person has not
  // read that yet. It is shown before the decision itself, once.
  const [carried, setCarried] = useState(() => recall(props.id));
  // The problem file the decision was built from, for the notes its author wrote. Null while
  // it is loading, when the decision has none, and when it could not be had; `problemState`
  // says which, because "not in the library any more" is a claim and must be true.
  const [problem, setProblem] = useState<ProblemFile | null>(null);
  const [problemState, setProblemState] = useState<ProblemState>("loading");
  const latest = useRef<Draft | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const chain = useRef<Promise<void>>(Promise.resolve());
  // Whether the draft holds something the service has not saved yet. A failed save leaves it
  // set, and the next try (on a timer, on leaving the page) saves the draft as it is then.
  const dirty = useRef(false);
  const mounted = useRef(true);
  // The save to try again with: set from `flush` below, read only when a retry is due.
  const flushRef = useRef<() => Promise<void>>(() => Promise.resolve());
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    api.get(props.id).then(
      (d) => {
        if (!live) return;
        // A file from a newer version is not opened: saving it would drop what that version added.
        const newer = tooNew(d.model);
        if (newer !== null) {
          setLoadError(zh.tooNew(newer, SCHEMA_VERSION));
          return;
        }
        const unreadable = damage(d.model);
        if (unreadable.length > 0) {
          setDamaged(unreadable);
          return;
        }
        const loaded = normalize(d.model);
        latest.current = loaded;
        setDraft(loaded);
        if (loaded.problem) {
          // By hash only: another version of the file may define things differently.
          api.problem(loaded.problem.hash).then(
            (detail) => {
              if (!live) return;
              setProblem(detail.problem);
              setProblemState("loaded");
            },
            // Either way the decision has all it computes with.
            (e: unknown) => live && setProblemState(e instanceof ApiFailure && e.status === 404 ? "missing" : "failed"),
          );
        }
      },
      (e: unknown) => live && setLoadError(e instanceof ApiFailure ? e.message : zh.networkError),
    );
    return () => {
      live = false;
    };
  }, [props.id]);

  const flush = useCallback(() => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    const snapshot = latest.current;
    if (!snapshot) return chain.current;
    // Saves run one after another, so an older draft can never overwrite a newer one.
    chain.current = chain.current.then(() =>
      api.save(props.id, snapshot).then(
        () => {
          if (latest.current !== snapshot) return; // a newer draft is on its way
          dirty.current = false;
          setSaveState("saved");
        },
        () => {
          setSaveState("error");
          // Tried again later, as long as the page is open; leaving it tries once more.
          if (mounted.current && timer.current === undefined) {
            timer.current = window.setTimeout(() => void flushRef.current(), RETRY_MS);
          }
        },
      ),
    );
    return chain.current;
  }, [props.id]);
  useEffect(() => {
    flushRef.current = flush;
  }, [flush]);

  const update: Update = useCallback(
    (change) => {
      const current = latest.current;
      if (!current) return;
      const next = change(current);
      if (next === current) return;
      latest.current = next;
      dirty.current = true;
      setDraft(next);
      setSaveState("saving");
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), SAVE_DELAY_MS);
    },
    [flush],
  );

  useEffect(() => {
    // In braces: newer browsers return a promise from scrollTo, and whatever an effect
    // returns is called as its cleanup.
    window.scrollTo({ top: 0 });
  }, [props.step]);

  useEffect(() => {
    const beforeUnload = () => {
      if (dirty.current) void flush();
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
      if (dirty.current) void flush();
    };
  }, [flush]);

  useTabTitle(draft ? draft.title.trim() || zh.untitled : null);

  const back = {
    label: zh.home,
    onClick: () => {
      void flush();
      go({ page: "home" });
    },
  };

  if (loadError) {
    return (
      <>
        <NavBar back={back} />
        <main className="page">
          <div className="center-state">{loadError}</div>
        </main>
      </>
    );
  }
  if (damaged) {
    return (
      <>
        <NavBar back={back} />
        <main className="page fade-in">
          <PageTitle>{zh.damagedTitle}</PageTitle>
          <p className="lead">{zh.damagedLead}</p>
          <ul className="group lines" aria-label={zh.damagedWhere}>
            {damaged.map((place, i) => (
              <li className="row-block" key={i}>
                {place.path && <code className="finding-loc">{place.path}</code>}
                <div>{place.message}</div>
              </li>
            ))}
          </ul>
        </main>
      </>
    );
  }
  if (!draft) {
    return (
      <>
        <NavBar back={back} />
        <Loading />
      </>
    );
  }

  if (carried) {
    return (
      <>
        <NavBar back={back} />
        <CarriedReport
          report={carried}
          reasonOf={reasonInDraft(draft)}
          onContinue={() => {
            forget(props.id);
            setCarried(null);
          }}
        />
      </>
    );
  }

  const steps = (
    <Segmented<Step>
      label={zh.steps.model}
      value={props.step}
      onChange={(step) => go({ page: "decision", id: props.id, step })}
      options={[
        { value: "model", label: zh.steps.model },
        { value: "weights", label: zh.steps.weights },
        { value: "result", label: zh.steps.result },
      ]}
    />
  );
  const status = (
    <>
      <span className="save-status" data-state={saveState} aria-live="polite">
        {saveState === "saving" ? zh.saving : saveState === "error" ? zh.saveFailed : zh.saved}
      </span>
      <button type="button" className="btn btn-plain" onClick={() => download(draft)}>
        {zh.export}
      </button>
    </>
  );
  const goto = (step: Step) => go({ page: "decision", id: props.id, step });

  return (
    <>
      <NavBar back={back} center={steps} end={status} />
      <main className="page" key={props.step}>
        {props.step === "model" && (
          <ModelStep
            draft={draft}
            update={update}
            next={() => goto("weights")}
            problem={problem}
            problemState={problemState}
          />
        )}
        {props.step === "weights" && (
          <WeightsStep draft={draft} update={update} next={() => goto("result")} back={() => goto("model")} />
        )}
        {props.step === "result" && <ResultStep draft={draft} edit={(step) => goto(step)} />}
      </main>
    </>
  );
}
