import { useEffect, useId, useRef, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { fmtDayTime } from "../model/format";
import {
  clearDescription,
  failureWithReason,
  fmtExtractedValue,
  hostOf,
  loadDescription,
  providerMessage,
  useLlmSettings,
} from "../model/llm";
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
  found: string | null;
}

type ExtractedCell = S["FoundCell"] & {
  uid: number;
  optionUid: number;
};

const MAX_FILL_CHARS = 8000;

/** Name the candidates of a new decision, as the problem file says to choose and name them. */
export function NewFromProblem(props: { hash: string }) {
  const { settings: llm } = useLlmSettings();
  const [detail, setDetail] = useState<S["ProblemDetail"] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const uidCounter = useRef(3);
  const [candidates, setCandidates] = useState<CandidateRow[]>([
    { uid: 1, name: "", found: null },
    { uid: 2, name: "", found: null },
  ]);
  const [story, setStory] = useState(() => loadDescription(props.hash) ?? "");
  const [filling, setFilling] = useState(false);
  const [fillError, setFillError] = useState<{ message: string; provider?: string | null } | null>(null);
  const [fillNotice, setFillNotice] = useState<string | null>(null);
  const [extracted, setExtracted] = useState<ExtractedCell[]>([]);

  // Carrying over is never on unless the person switches it on, here. What is kept is which
  // decision they switched it on for, as it was named to them: when the form comes to name
  // another one, or the same one saved again, the switch is off without anyone touching it.
  const [chosen, setChosen] = useState<Named | null>(null);
  const [reloads, setReloads] = useState(0); // raised to fetch the problem's page again
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const carryNote = useId();
  const duplicateNote = useId();
  const storyId = useId();
  const back = () => go({ page: "problem", hash: props.hash, view: "page" });
  const here = useRef(true); // false once the person has left this page
  const fillRun = useRef(0);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
      fillRun.current += 1;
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

  async function extractFromStory() {
    if (!story.trim()) return;
    const run = ++fillRun.current;
    setFilling(true);
    setFillError(null);
    setFillNotice(null);
    try {
      const res = await api.llmFill(props.hash, story);
      if (!here.current || run !== fillRun.current) return;
      if (res.options.length < OPTION_LIMITS.min) {
        setExtracted([]);
        setFillNotice(zh.fillNoneFound);
        return;
      }
      const nextCandidates: CandidateRow[] = res.options.map((name) => ({
        uid: uidCounter.current++,
        name,
        found: name,
      }));
      setCandidates(nextCandidates);
      setExtracted(
        res.cells
          .filter((cell) => cell.option >= 0 && cell.option < nextCandidates.length)
          .map((cell) => ({
            ...cell,
            uid: uidCounter.current++,
            optionUid: nextCandidates[cell.option]!.uid,
          })),
      );
    } catch (e) {
      if (!here.current || run !== fillRun.current) return;
      const said = e instanceof ApiFailure ? providerMessage(e.error.issues) : null;
      setFillError({ message: failureWithReason(e), provider: said });
    } finally {
      if (here.current && run === fillRun.current) setFilling(false);
    }
  }

  function removeCandidate(uid: number) {
    setCandidates((list) => list.filter((c) => c.uid !== uid));
    setExtracted((cells) => cells.filter((cell) => cell.optionUid !== uid));
  }

  async function create() {
    setBusy(true);
    setError(null);
    const nonEmpty = candidates.filter((c) => c.name.trim() !== "");
    const indexByUid = new Map(nonEmpty.map((c, idx) => [c.uid, idx]));
    const candByUid = new Map(nonEmpty.map((c) => [c.uid, c]));
    const survivingCells: S["SubmittedCell"][] = extracted
      .filter((cell) => indexByUid.has(cell.optionUid))
      .map((cell) => {
        const cand = candByUid.get(cell.optionUid)!;
        return {
          option: indexByUid.get(cell.optionUid)!,
          found: cand.found ?? cand.name.trim(),
          criterion: cell.criterion,
          value: cell.value,
          quote: cell.quote ?? null,
        };
      });
    const carryArg = carry && source !== null ? { id: source.id, updated_at: source.updated_at } : null;
    try {
      const decision =
        survivingCells.length > 0
          ? await api.newFromProblem(props.hash, names, carryArg, {
              text: story,
              cells: survivingCells,
            })
          : await api.newFromProblem(props.hash, names, carryArg);
      clearDescription(props.hash);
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
  const critById = new Map(problem.criteria.map((c) => [c.id, c]));
  const candByUidAll = new Map(candidates.map((c) => [c.uid, c]));
  const visibleCells = extracted.filter((cell) => candByUidAll.has(cell.optionUid));

  return (
    <>
      {nav}
      <main className="page fade-in">
        <PageTitle>{zh.createDecision}</PageTitle>
        <p className="lead">{zh.newFromProblemLead(problem.title)}</p>

        {llm.configured && (
          <Section title={zh.fillTitle} lead={zh.fillLead}>
            <div className="group">
              <div className="row-block">
                <label className="caption" htmlFor={storyId}>
                  {zh.fillTitle}
                </label>
                <textarea
                  id={storyId}
                  className="field field-boxed paste-area row-gap"
                  maxLength={MAX_FILL_CHARS}
                  placeholder={zh.fillPlaceholder}
                  value={story}
                  onChange={(e) => {
                    setStory(e.target.value);
                    fillRun.current += 1;
                    setFilling(false);
                    setFillNotice(null);
                    setFillError(null);
                    if (extracted.length > 0) {
                      setExtracted([]);
                      setCandidates((list) => list.map((c) => ({ ...c, found: null })));
                    }
                  }}
                />
                <div className="llm-inline-note">{zh.fillSending(hostOf(llm.base_url))}</div>
                <div className="btn-row row-gap">
                  <button
                    type="button"
                    className="btn btn-tinted"
                    disabled={!story.trim() || filling || busy}
                    onClick={() => void extractFromStory()}
                  >
                    {filling && <span className="spinner spinner-small" aria-hidden />}
                    {filling ? zh.fillRunning : zh.fillBtn}
                  </button>
                </div>
              </div>
            </div>
            {fillNotice && (
              <div className="banner banner-neutral" role="status">
                {fillNotice}
              </div>
            )}
            {fillError && (
              <div className="banner banner-red" role="alert">
                <div>
                  <div>{fillError.message}</div>
                  {fillError.provider && (
                    <details className="inline-details">
                      <summary>{zh.providerSaidTitle}</summary>
                      <pre className="provider-said">{fillError.provider}</pre>
                    </details>
                  )}
                </div>
              </div>
            )}
            {visibleCells.length > 0 && (
              <div className="carry-preview fade-in">
                <div className="caption caption-inset">{zh.fillCellsTitle(visibleCells.length)}</div>
                <ul className="group lines">
                  {visibleCells.map((cell) => {
                    const cand = candByUidAll.get(cell.optionUid)!;
                    const crit = critById.get(cell.criterion);
                    const unit = crit?.input.type === "number" ? crit.input.unit : "";
                    const critName = crit?.name ?? cell.criterion;
                    const optLabel = cand.name.trim() || cell.found;
                    return (
                      <li className="row" key={cell.uid}>
                        <span className="row-grow">
                          <span className="row-title">
                            {optLabel} · {critName}：{fmtExtractedValue(cell.value, unit)}
                          </span>
                          <span className="badge-line">
                            <span className={`badge ${cell.source === "llm_inferred" ? "badge-orange" : ""}`}>
                              {zh.sources[cell.source]}
                            </span>
                          </span>
                          <span className="carry-over-note">
                            {cell.quote ? (
                              <span className="row-secondary">{`${zh.quoteLabel}：${cell.quote}`}</span>
                            ) : (
                              <span className="row-secondary">
                                {`${zh.reasonLabel}：${cell.reason ?? zh.fillInferredFallback}`}
                              </span>
                            )}
                          </span>
                        </span>
                        <button
                          type="button"
                          className="remove-btn"
                          aria-label={zh.fillRemoveCell(optLabel, critName)}
                          onClick={() => setExtracted((list) => list.filter((x) => x.uid !== cell.uid))}
                        >
                          {zh.remove}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </Section>
        )}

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
                    setCandidates((list) => [...list, { uid: uidCounter.current++, name: "", found: null }])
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
