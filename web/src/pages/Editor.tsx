import { useEffect, useState } from "react";

import { api, ApiFailure, type ProblemFile } from "../api/client";
import {
  ALLOCATION_SCHEMA_VERSION,
  allocationDamage,
  allocationTooNew,
  normalizeAllocation,
  writeAllocation,
  type AllocationDraft,
} from "../model/allocation";
import { forget, reasonInDraft, recall } from "../model/carried";
import { damage, normalize, SCHEMA_VERSION, tooNew, type Draft } from "../model/draft";
import { normalizeTiming, TIMING_SCHEMA_VERSION, timingDamage, timingTooNew, writeTiming, type TimingDraft } from "../model/timing";
import { go, replace, type Step } from "../router";
import { Loading, NavBar, Segmented } from "../ui";
import { zh } from "../zh";
import { AllocationModelStep } from "./AllocationModelStep";
import { AllocationResultStep } from "./AllocationResultStep";
import { CarriedReport } from "./CarriedReport";
import { DecisionShell, useShell, type EditorCodec } from "./DecisionShell";
import { ModelStep } from "./ModelStep";
import { ResultStep } from "./ResultStep";
import { TimingModelStep } from "./TimingModelStep";
import { TimingResultStep } from "./TimingResultStep";
import { AllocationWeightsStep, WeightsStep } from "./WeightsStep";

export type Update = (change: (d: Draft) => Draft) => void;
/** Where the problem file of a decision stands: being fetched, at hand, no longer in the
 * library, or not to be had this time. */
export type ProblemState = "loading" | "loaded" | "missing" | "failed";

/** What a choice decision says about its own file. A file from a newer version is not opened:
 * saving it would drop what that version added. */
const CHOICE: EditorCodec<Draft> = {
  tooNew: (raw) => {
    const newer = tooNew(raw);
    return newer === null ? null : zh.tooNew(newer, SCHEMA_VERSION);
  },
  damage,
  read: normalize,
  write: (draft) => draft,
  titleOf: (draft) => draft.title,
};

/** What a timing decision says about its own file: the same two refusals as a choice has. */
const TIMING: EditorCodec<TimingDraft> = {
  tooNew: (raw) => {
    const newer = timingTooNew(raw);
    return newer === null ? null : zh.tooNew(newer, TIMING_SCHEMA_VERSION);
  },
  damage: timingDamage,
  read: normalizeTiming,
  write: writeTiming,
  titleOf: (draft) => draft.title,
};

/** What an allocation decision says about its own file: the same version/damage checks. */
const ALLOCATION: EditorCodec<AllocationDraft> = {
  tooNew: (raw) => {
    const newer = allocationTooNew(raw);
    return newer === null ? null : zh.tooNew(newer, ALLOCATION_SCHEMA_VERSION);
  },
  damage: allocationDamage,
  read: normalizeAllocation,
  write: writeAllocation,
  titleOf: (draft) => draft.title,
};

/** The kind a saved file says it is. A file that says none is a choice, as always. */
function kindOf(raw: unknown): unknown {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Record<string, unknown>).kind : undefined;
}

/** A decision: fetched, then handed to the page of its kind. */
export function Editor(props: { id: string; step: Step }) {
  const [raw, setRaw] = useState<unknown>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api.get(props.id).then(
      (d) => live && setRaw(d.model),
      (e: unknown) => live && setLoadError(e instanceof ApiFailure ? e.message : zh.networkError),
    );
    return () => {
      live = false;
    };
  }, [props.id]);

  const back = { label: zh.home, onClick: () => go({ page: "home" }) };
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
  if (raw === null) {
    return (
      <>
        <NavBar back={back} />
        <Loading />
      </>
    );
  }
  const kind = kindOf(raw);
  if (kind === "timing") {
    return (
      <DecisionShell id={props.id} stepKey={props.step === "result" ? "result" : "model"} raw={raw} codec={TIMING}>
        <TimingEditor id={props.id} step={props.step} />
      </DecisionShell>
    );
  }
  if (kind === "allocation") {
    return (
      <DecisionShell id={props.id} stepKey={props.step} raw={raw} codec={ALLOCATION}>
        <AllocationEditor id={props.id} step={props.step} />
      </DecisionShell>
    );
  }
  if (kind !== undefined && kind !== "choice") {
    // A kind this interface does not know is not opened as a choice and saved back as one.
    return (
      <>
        <NavBar back={back} />
        <main className="page">
          <div className="center-state">{zh.unknownKind(String(kind))}</div>
        </main>
      </>
    );
  }
  return (
    <DecisionShell id={props.id} stepKey={props.step} raw={raw} codec={CHOICE}>
      <ChoiceEditor id={props.id} step={props.step} />
    </DecisionShell>
  );
}

/** A timing decision has two steps, filling in and the result; there is no page of weights. */
function TimingEditor(props: { id: string; step: Step }) {
  const { draft, update, back, status } = useShell<TimingDraft>();
  const step: "model" | "result" = props.step === "result" ? "result" : "model";
  useEffect(() => {
    // An address for a step this kind does not have is replaced, not kept in the list of places.
    if (props.step === "weights") replace({ page: "decision", id: props.id, step: "model" });
  }, [props.id, props.step]);
  const goto = (s: "model" | "result") => go({ page: "decision", id: props.id, step: s });
  const steps = (
    <Segmented<"model" | "result">
      label={zh.timing.steps.model}
      value={step}
      onChange={goto}
      options={[
        { value: "model", label: zh.timing.steps.model },
        { value: "result", label: zh.timing.steps.result },
      ]}
    />
  );
  return (
    <>
      <NavBar back={back} center={steps} end={status} />
      <main className="page" key={step}>
        {step === "model" && <TimingModelStep draft={draft} update={update} next={() => goto("result")} />}
        {step === "result" && <TimingResultStep draft={draft} edit={() => goto("model")} />}
      </main>
    </>
  );
}

/** An allocation decision has three steps: filling in, setting weights, and reading the result. */
function AllocationEditor(props: { id: string; step: Step }) {
  const { draft, update, back, status } = useShell<AllocationDraft>();
  const goto = (s: Step) => go({ page: "decision", id: props.id, step: s });
  const steps = (
    <Segmented<Step>
      label={zh.allocation.steps.model}
      value={props.step}
      onChange={goto}
      options={[
        { value: "model", label: zh.allocation.steps.model },
        { value: "weights", label: zh.allocation.steps.weights },
        { value: "result", label: zh.allocation.steps.result },
      ]}
    />
  );
  return (
    <>
      <NavBar back={back} center={steps} end={status} />
      <main className="page" key={props.step}>
        {props.step === "model" && <AllocationModelStep draft={draft} update={update} next={() => goto("weights")} />}
        {props.step === "weights" && (
          <AllocationWeightsStep
            draft={draft}
            update={update}
            back={() => goto("model")}
            next={() => goto("result")}
          />
        )}
        {props.step === "result" && <AllocationResultStep draft={draft} edit={() => goto("model")} />}
      </main>
    </>
  );
}

function ChoiceEditor(props: { id: string; step: Step }) {
  const { draft, update, back, status } = useShell<Draft>();
  // What this decision brought from the last one when it was made, if the person has not
  // read that yet. It is shown before the decision itself, once.
  const [carried, setCarried] = useState(() => recall(props.id));
  // The problem file the decision was built from, for the notes its author wrote. Null while
  // it is loading, when the decision has none, and when it could not be had; `problemState`
  // says which, because "not in the library any more" is a claim and must be true.
  const [problem, setProblem] = useState<ProblemFile | null>(null);
  const [problemState, setProblemState] = useState<ProblemState>("loading");
  // By hash only: another version of the file may define things differently. Asked for once,
  // for the file the decision was opened with.
  const [hash] = useState(() => draft.problem?.hash ?? null);

  useEffect(() => {
    if (hash === null) return;
    let live = true;
    api.problem(hash).then(
      (detail) => {
        if (!live) return;
        setProblem(detail.problem);
        setProblemState("loaded");
      },
      // Either way the decision has all it computes with.
      (e: unknown) => live && setProblemState(e instanceof ApiFailure && e.status === 404 ? "missing" : "failed"),
    );
    return () => {
      live = false;
    };
  }, [hash]);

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

  const goto = (step: Step) => go({ page: "decision", id: props.id, step });
  const steps = (
    <Segmented<Step>
      label={zh.steps.model}
      value={props.step}
      onChange={goto}
      options={[
        { value: "model", label: zh.steps.model },
        { value: "weights", label: zh.steps.weights },
        { value: "result", label: zh.steps.result },
      ]}
    />
  );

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
