import { useEffect, useRef, useState } from "react";

import { api, failureText, type S } from "../api/client";
import {
  ALLOCATION_SCHEMA_VERSION,
  allocationDamage,
  allocationTooNew,
  blankAllocationDraft,
  writeAllocation,
} from "../model/allocation";
import { blankDraft, damage, SCHEMA_VERSION, tooNew, type Issue } from "../model/draft";
import { fmtWhen } from "../model/format";
import { useLlmSettings } from "../model/llm";
import { sourcesAreOld } from "../model/problem";
import {
  blankTimingDraft,
  TIMING_SCHEMA_VERSION,
  timingDamage,
  timingTooNew,
  writeTiming,
} from "../model/timing";
import { go } from "../router";
import { ConfirmButton, Loading, NavBar, PageTitle, Section, useToast } from "../ui";
import { zh } from "../zh";
import { downloadKit } from "./problemParts";

interface Loaded {
  problems: S["ProblemSummary"][];
  decisions: S["DecisionSummary"][];
}

function ProblemRow(props: { problem: S["ProblemSummary"]; today: Date; showId: boolean }) {
  const p = props.problem;
  const old = sourcesAreOld(p.earliest_accessed, props.today);
  return (
    <li className="row row-flush">
      <button
        type="button"
        className="row row-link row-grow"
        onClick={() => go({ page: "problem", hash: p.hash, view: "page" })}
      >
        <span className="row-grow">
          <span className="row-title">{p.title}</span>
          <span className="row-secondary">
            {zh.problemMeta(p.author, p.version)}
            {p.decisions > 0 && ` · ${zh.decisionsCount(p.decisions)}`}
          </span>
          {/* Another file in the list has this title: the identifier tells them apart. */}
          {props.showId && <span className="row-secondary id-inline">{p.id}</span>}
          {(old || p.same_version_other) && (
            <span className="badge-line">
              {p.same_version_other && <span className="badge badge-orange">{zh.badgeSameVersion}</span>}
              {old && <span className="badge">{zh.badgeOldSources}</span>}
            </span>
          )}
        </span>
        <span className="chevron" aria-hidden />
      </button>
    </li>
  );
}

/** Which problem file a decision was made from, without repeating the title it shares with it. */
function fromProblem(d: S["DecisionSummary"]): string {
  const title = d.problem_title ?? "";
  if (d.problem_version === null) return zh.fromProblemTitle(title);
  return title === d.title ? zh.fromSameProblem(d.problem_version) : zh.fromProblemShort(title, d.problem_version);
}

export function Home() {
  const toast = useToast();
  const { settings: llm } = useLlmSettings();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Why the decision file chosen last was not imported: the places that could not be read.
  const [refused, setRefused] = useState<Issue[] | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const now = new Date();

  useEffect(() => {
    Promise.all([api.problems(), api.list()]).then(
      ([problems, decisions]) => setLoaded({ problems, decisions }),
      (e: unknown) => setError(failureText(e)),
    );
  }, []);

  async function open(model: unknown) {
    try {
      const created = await api.create(model);
      go({ page: "decision", id: created.id, step: "model" });
    } catch (e) {
      toast(failureText(e));
    }
  }

  async function importFile(file: File) {
    let data: unknown;
    let kind: unknown;
    try {
      data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      const ok = typeof data === "object" && data !== null && !Array.isArray(data);
      if (!ok) throw new Error("not a decision");
      kind = (data as Record<string, unknown>).kind;
    } catch {
      toast(zh.importFailed);
      return;
    }
    // What the file says it is decides which checks it must pass: each kind of decision has its
    // own version and its own places that cannot be read faithfully.
    if (kind !== undefined && kind !== "choice" && kind !== "timing" && kind !== "allocation") {
      toast(zh.unknownKind(String(kind)));
      return;
    }
    const newer =
      kind === "timing" ? timingTooNew(data) : kind === "allocation" ? allocationTooNew(data) : tooNew(data);
    if (newer !== null) {
      const known =
        kind === "timing" ? TIMING_SCHEMA_VERSION : kind === "allocation" ? ALLOCATION_SCHEMA_VERSION : SCHEMA_VERSION;
      toast(zh.tooNew(newer, known));
      return;
    }
    // A file this interface cannot read faithfully is not taken in: it could not be opened.
    const unreadable =
      kind === "timing" ? timingDamage(data) : kind === "allocation" ? allocationDamage(data) : damage(data);
    setRefused(unreadable.length > 0 ? unreadable : null);
    if (unreadable.length === 0) await open(data);
  }

  async function remove(id: string) {
    try {
      await api.remove(id);
      setLoaded((all) => all && { ...all, decisions: all.decisions.filter((d) => d.id !== id) });
      toast(zh.deleted);
      // The problem rows say how many decisions were made from each; that may have changed.
      api.problems().then(
        (problems) => setLoaded((all) => all && { ...all, problems }),
        () => {}, // the count stays as it was until the page is opened again
      );
    } catch (e) {
      toast(failureText(e));
    }
  }

  return (
    <>
      <NavBar />
      <main className="page">
        <PageTitle>{zh.appName}</PageTitle>
        <p className="lead">{zh.tagline}</p>
        {error && <div className="banner banner-red">{error}</div>}
        {!loaded && !error && <Loading />}
        {loaded && (
          <div className="fade-in">
            <Section title={zh.problemsTitle} lead={zh.problemsLead}>
              <div className="btn-row section-actions">
                <button type="button" className="btn btn-tinted" onClick={() => go({ page: "import" })}>
                  {zh.importProblem}
                </button>
                {llm.configured && (
                  <button type="button" className="btn btn-tinted" onClick={() => go({ page: "describe" })}>
                    {zh.describeDecision}
                  </button>
                )}
                <button type="button" className="btn btn-plain" onClick={() => void downloadKit(toast)}>
                  {zh.downloadKit}
                </button>
              </div>
              {loaded.problems.length === 0 ? (
                <div className="group">
                  <div className="row-block">
                    <strong>{zh.noProblemsTitle}</strong>
                    <div className="row-secondary row-gap">{zh.noProblemsBody}</div>
                  </div>
                </div>
              ) : (
                <ul className="group lines">
                  {loaded.problems.map((p) => (
                    <ProblemRow
                      key={p.hash}
                      problem={p}
                      today={now}
                      showId={loaded.problems.some((q) => q.hash !== p.hash && q.title === p.title)}
                    />
                  ))}
                </ul>
              )}
            </Section>

            <Section title={zh.decisionsTitle}>
              <div className="home-cards">
                <section className="home-card" aria-labelledby="card-choice">
                  <div>
                    <h3 className="home-card-title" id="card-choice">
                      {zh.timing.choiceCardTitle}
                    </h3>
                    <p className="home-card-lead">{zh.timing.choiceCardLead}</p>
                  </div>
                  <div className="btn-row">
                    <button type="button" className="btn" onClick={() => open(blankDraft())}>
                      {zh.timing.newChoice}
                    </button>
                    <button
                      type="button"
                      className="btn btn-tinted"
                      onClick={() => api.example().then(open, () => toast(zh.networkError))}
                    >
                      {zh.timing.choiceExample}
                    </button>
                  </div>
                </section>
                <section className="home-card" aria-labelledby="card-timing">
                  <div>
                    <h3 className="home-card-title" id="card-timing">
                      {zh.timing.timingCardTitle}
                    </h3>
                    <p className="home-card-lead">{zh.timing.timingCardLead}</p>
                  </div>
                  <div className="btn-row">
                    <button type="button" className="btn" onClick={() => open(writeTiming(blankTimingDraft()))}>
                      {zh.timing.newTiming}
                    </button>
                    <button
                      type="button"
                      className="btn btn-tinted"
                      onClick={() => api.timingExample().then(open, () => toast(zh.networkError))}
                    >
                      {zh.timing.timingExample}
                    </button>
                  </div>
                </section>
                <section className="home-card" aria-labelledby="card-allocation">
                  <div>
                    <h3 className="home-card-title" id="card-allocation">
                      {zh.allocation.cardTitle}
                    </h3>
                    <p className="home-card-lead">{zh.allocation.cardLead}</p>
                  </div>
                  <div className="btn-row">
                    <button type="button" className="btn" onClick={() => open(writeAllocation(blankAllocationDraft()))}>
                      {zh.allocation.newAllocation}
                    </button>
                    <button
                      type="button"
                      className="btn btn-tinted"
                      onClick={() => api.allocationExample().then(open, () => toast(zh.networkError))}
                    >
                      {zh.allocation.allocationExample}
                    </button>
                  </div>
                </section>
              </div>
              <div className="btn-row section-actions">
                <button type="button" className="btn btn-plain" onClick={() => fileInput.current?.click()}>
                  {zh.importFile}
                </button>
                <input
                  ref={fileInput}
                  type="file"
                  accept="application/json,.json"
                  hidden
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (file) void importFile(file);
                  }}
                />
              </div>
              {refused && (
                <div className="banner banner-red" role="alert">
                  <div>
                    <strong>{zh.damagedImport(refused.length)}</strong>
                    <ul className="plain-list row-gap">
                      {refused.map((place, i) => (
                        <li key={i}>
                          {place.path && <code className="finding-loc">{place.path}</code>} {place.message}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
              {loaded.decisions.length === 0 ? (
                <div className="group">
                  <div className="row-block">
                    <strong>{zh.emptyTitle}</strong>
                    <div className="row-secondary row-gap">{zh.emptyBody}</div>
                  </div>
                </div>
              ) : (
                <ul className="group lines">
                  {loaded.decisions.map((d) => (
                    <li key={d.id} className="row row-flush">
                      <button
                        type="button"
                        className="row row-link row-grow"
                        onClick={() => go({ page: "decision", id: d.id, step: d.valid ? "result" : "model" })}
                      >
                        <span className="row-grow">
                          <span className="row-title-line">
                            <span className="row-title">{d.title || zh.untitled}</span>
                            {d.kind === "timing" && <span className="badge">{zh.timing.badge}</span>}
                            {d.kind === "allocation" && <span className="badge">{zh.allocation.badge}</span>}
                          </span>
                          <span className="row-secondary">
                            {fmtWhen(d.updated_at, now, zh.justNow)}
                            {d.problem_title !== null && ` · ${fromProblem(d)}`}
                            {!d.valid && ` · ${zh.unfinished}`}
                          </span>
                        </span>
                        <span className="chevron" aria-hidden />
                      </button>
                      <div className="row-trailing">
                        <ConfirmButton label={zh.delete} confirmLabel={zh.confirmDelete} onConfirm={() => remove(d.id)} />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              <ul className="group lines">
                <li className="row row-flush">
                  <button type="button" className="row row-link row-grow" onClick={() => go({ page: "settings" })}>
                    <span className="row-grow">
                      <span className="row-title">{zh.llmOptionalRow}</span>
                      <span className="row-secondary">
                        {llm.configured
                          ? zh.llmRowConfigured(llm.model)
                          : llm.problem
                            ? zh.llmRowProblem
                            : zh.llmRowUnconfigured}
                      </span>
                    </span>
                    <span className="chevron" aria-hidden />
                  </button>
                </li>
              </ul>
            </Section>
          </div>
        )}
      </main>
    </>
  );
}
