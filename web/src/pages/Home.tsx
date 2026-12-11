import { useEffect, useRef, useState } from "react";

import { api, failureText, type S } from "../api/client";
import type { Issue } from "../model/draft";
import { fmtWhen } from "../model/format";
import { sourcesAreOld } from "../model/problem";
import { checkImportable, kindOf, specFor } from "../model/registry";
import { go } from "../router";
import { ConfirmButton, Loading, NavBar, PageTitle, Section, useToast } from "../ui";
import { zh } from "../zh";
import { downloadKit } from "./problemParts";

interface Loaded {
  problems: S["ProblemSummary"][];
  markets: S["MarketSummary"][];
  decisions: S["DecisionSummary"][];
}

function marketIsStale(collectedAt: string, today: Date): boolean {
  const parsed = Date.parse(`${collectedAt}T00:00:00Z`);
  if (!Number.isFinite(parsed)) return false;
  return (today.getTime() - parsed) / 86_400_000 > 30;
}

async function downloadMarketKit(toast: (msg: string) => void) {
  try {
    const blob = await api.marketKit();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "quanheng-market-kit.zip";
    a.click();
    URL.revokeObjectURL(url);
    toast(zh.market.kitDownloaded);
  } catch (e) {
    toast(failureText(e));
  }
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
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Why the decision file chosen last was not imported: the places that could not be read.
  const [refused, setRefused] = useState<Issue[] | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const now = new Date();

  useEffect(() => {
    Promise.all([api.problems(), api.markets(), api.list()]).then(
      ([problems, markets, decisions]) => setLoaded({ problems, markets, decisions }),
      (e: unknown) => setError(failureText(e)),
    );
  }, []);

  async function open(model: unknown, step: "model" | "result" = "model") {
    try {
      const created = await api.create(model);
      go({ page: "decision", id: created.id, step });
    } catch (e) {
      toast(failureText(e));
    }
  }

  async function openExample(loader: () => Promise<Record<string, unknown>>, kind: "choice" | "timing" | "allocation") {
    try {
      const model = await loader();
      const title = typeof model.title === "string" ? model.title : "";
      const existing = loaded?.decisions.find((d) => d.kind === kind && d.title === title && d.valid);
      if (existing) {
        go({ page: "decision", id: existing.id, step: "result" });
        return;
      }
      await open(model, "result");
    } catch {
      toast(zh.networkError);
    }
  }

  async function importFile(file: File) {
    let data: unknown;
    try {
      data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      const ok = typeof data === "object" && data !== null && !Array.isArray(data);
      if (!ok) throw new Error("not a decision");
    } catch {
      toast(zh.importFailed);
      return;
    }
    if (kindOf(data) === "problem") {
      toast(zh.importIsProblemHint);
      return;
    }
    const checked = checkImportable(data);
    if (!checked.ok) {
      if ("toast" in checked) {
        toast(checked.toast);
      } else {
        setRefused(checked.issues);
      }
      return;
    }
    setRefused(null);
    await open(data);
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
            <div className="home-cards">
              <section className="home-card" aria-labelledby="card-choice">
                <div>
                  <h3 className="home-card-title" id="card-choice">
                    {zh.timing.choiceCardTitle}
                  </h3>
                  <p className="home-card-lead">{zh.timing.choiceCardLead}</p>
                </div>
                <div className="btn-row">
                  <button type="button" className="btn" onClick={() => open(specFor("choice").blank())}>
                    {zh.timing.newChoice}
                  </button>
                  <button
                    type="button"
                    className="btn btn-tinted"
                    onClick={() => void openExample(() => api.example(), "choice")}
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
                  <button type="button" className="btn" onClick={() => open(specFor("timing").blank())}>
                    {zh.timing.newTiming}
                  </button>
                  <button
                    type="button"
                    className="btn btn-tinted"
                    onClick={() => void openExample(() => api.timingExample(), "timing")}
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
                  <button type="button" className="btn" onClick={() => open(specFor("allocation").blank())}>
                    {zh.allocation.newAllocation}
                  </button>
                  <button
                    type="button"
                    className="btn btn-tinted"
                    onClick={() => void openExample(() => api.allocationExample(), "allocation")}
                  >
                    {zh.allocation.allocationExample}
                  </button>
                </div>
              </section>
            </div>

            <Section title={zh.decisionsTitle}>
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
            </Section>

            <Section title={zh.problemsTitle} lead={zh.problemsLead}>
              <div className="btn-row section-actions">
                <button type="button" className="btn btn-tinted" onClick={() => go({ page: "import" })}>
                  {zh.importProblem}
                </button>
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

            <Section title={zh.market.sectionTitle} lead={zh.market.sectionLead}>
              <div className="btn-row section-actions">
                <button type="button" className="btn btn-tinted" onClick={() => go({ page: "market-import" })}>
                  {zh.market.importMarket}
                </button>
                <button type="button" className="btn btn-plain" onClick={() => void downloadMarketKit(toast)}>
                  {zh.market.downloadKit}
                </button>
              </div>
              {loaded.markets.length === 0 ? (
                <div className="group">
                  <div className="row-block">
                    <strong>{zh.market.emptyTitle}</strong>
                    <div className="row-secondary row-gap">{zh.market.emptyBody}</div>
                  </div>
                </div>
              ) : (
                <ul className="group lines">
                  {loaded.markets.map((m) => (
                    <li key={m.hash} className="row row-flush">
                      <button
                        type="button"
                        className="row row-link row-grow"
                        onClick={() => go({ page: "market", hash: m.hash })}
                      >
                        <span className="row-grow">
                          <span className="row-title-line">
                            <span className="row-title">{m.title}</span>
                            <span className="badge">
                              {m.mode === "listings" ? zh.market.modeListings : zh.market.modePriceSeries}
                            </span>
                          </span>
                          <span className="row-secondary">
                            {zh.market.recordsCount(m.record_count)} · {zh.market.collectedAt(m.collected_at)}
                          </span>
                          {marketIsStale(m.collected_at, now) && (
                            <span className="badge-line">
                              <span className="badge badge-orange">{zh.market.staleBadge}</span>
                            </span>
                          )}
                        </span>
                        <span className="chevron" aria-hidden />
                      </button>
                      <div className="row-trailing">
                        <ConfirmButton
                          label={zh.delete}
                          confirmLabel={zh.confirmDelete}
                          onConfirm={async () => {
                            try {
                              await api.removeMarket(m.hash);
                              setLoaded((all) => all && { ...all, markets: all.markets.filter((x) => x.hash !== m.hash) });
                              toast(zh.market.deleted);
                            } catch (e) {
                              toast(failureText(e));
                            }
                          }}
                        />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </div>
        )}
      </main>
    </>
  );
}
