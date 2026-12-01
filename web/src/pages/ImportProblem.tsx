import { useEffect, useRef, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { go } from "../router";
import { copyText, NavBar, PageTitle, Section, useToast } from "../ui";
import { zh } from "../zh";
import { Findings } from "./problemParts";

type Bytes = Uint8Array<ArrayBuffer>;

type Stage =
  | { at: "idle" }
  | { at: "checking"; name: string }
  | { at: "checked"; name: string; bytes: Bytes; report: S["ProblemCheck"] }
  | { at: "failed"; message: string; findings: S["Finding"][] };

const COPIED_FOR_MS = 2000;

/** Check a problem file, show what the checker says, and import it when it complies. */
export function ImportProblem() {
  const toast = useToast();
  const [stage, setStage] = useState<Stage>({ at: "idle" });
  const [pasted, setPasted] = useState("");
  const [importing, setImporting] = useState(false);
  const [copied, setCopied] = useState(false);
  const [manual, setManual] = useState(false);
  // What the report on screen is about. A report on pasted text holds only while that text
  // stands in the box: once it is edited, the report and its "import" button describe
  // something that is no longer there.
  const [about, setAbout] = useState<"file" | "paste" | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const latest = useRef(0); // a newer check makes the answers to older ones void
  const here = useRef(true); // false once the person has left this page
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  async function bring(bytes: Bytes) {
    setImporting(true);
    try {
      const imported = await api.importProblem(bytes);
      toast(imported.already ? zh.alreadyImported : zh.imported);
      // Someone who has gone elsewhere meanwhile is told, not pulled back.
      if (here.current) go({ page: "problem", hash: imported.problem.hash, view: "page" });
    } catch (e) {
      const findings = e instanceof ApiFailure ? (e.error.findings ?? []) : [];
      setStage({ at: "failed", message: failureText(e), findings });
    } finally {
      setImporting(false);
    }
  }

  async function check(bytes: Bytes, name: string, from: "file" | "paste") {
    const id = ++latest.current;
    setCopied(false);
    setManual(false);
    setAbout(from);
    setStage({ at: "checking", name });
    try {
      const report = await api.checkProblem(bytes);
      // Void if a newer check was started, the checked text was edited, or the page was left:
      // nothing is imported on behalf of someone who is no longer asking for it.
      if (id !== latest.current || !here.current) return;
      // Nothing to read and nothing to decide: import it straight away.
      if (report.ok && report.total === 0) {
        setStage({ at: "checked", name, bytes, report });
        await bring(bytes);
      } else setStage({ at: "checked", name, bytes, report });
    } catch (e) {
      if (id === latest.current) setStage({ at: "failed", message: failureText(e), findings: [] });
    }
  }

  async function copy(text: string) {
    if (await copyText(text)) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), COPIED_FOR_MS);
    } else setManual(true); // the browser will not copy: show the text to copy by hand
  }

  const busy = stage.at === "checking" || importing;
  const report = stage.at === "checked" ? stage.report : null;
  const clean = report !== null && report.ok && report.total === 0;

  return (
    <>
      <NavBar back={{ label: zh.home, onClick: () => go({ page: "home" }) }} />
      <main className="page fade-in">
        <PageTitle>{zh.importTitle}</PageTitle>
        <p className="lead">{zh.importLead}</p>

        <Section>
          <div className="group">
            <div className="row">
              {/* The one filled button is the next step: choosing a file, until a report is up. */}
              <button
                type="button"
                className={`btn ${report !== null ? "btn-tinted" : ""}`}
                disabled={busy}
                onClick={() => fileInput.current?.click()}
              >
                {zh.chooseFile}
              </button>
              <input
                ref={fileInput}
                type="file"
                accept="application/json,.json"
                hidden
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  // The bytes as they are on disk: a file in the wrong encoding is the
                  // checker's to report, not something to decode around.
                  if (!file) return;
                  let bytes: Bytes;
                  try {
                    bytes = new Uint8Array(await file.arrayBuffer());
                  } catch {
                    latest.current++;
                    setAbout("file");
                    setStage({ at: "failed", message: zh.fileUnreadable, findings: [] });
                    return;
                  }
                  await check(bytes, file.name, "file");
                }}
              />
            </div>
            <div className="row-block">
              <label className="caption" htmlFor="pasted-problem">
                {zh.orPaste}
              </label>
              <textarea
                id="pasted-problem"
                className="field field-boxed paste-area"
                aria-label={zh.pasteLabel}
                spellCheck={false}
                autoComplete="off"
                value={pasted}
                onChange={(e) => {
                  setPasted(e.target.value);
                  if (about === "paste") {
                    latest.current++; // the answer to a check still under way is void, too
                    setAbout(null);
                    setStage({ at: "idle" });
                  }
                }}
              />
              <div className="btn-row row-gap">
                <button
                  type="button"
                  className="btn btn-tinted"
                  disabled={busy || pasted.trim() === ""}
                  onClick={() => void check(new TextEncoder().encode(pasted), zh.pastedText, "paste")}
                >
                  {zh.check}
                </button>
              </div>
            </div>
          </div>
        </Section>

        {/* What a screen reader is told: one sentence on what happened. The findings below are
            there to be read at one's own pace, not read out all at once. */}
        <div className="visually-hidden" role="status" aria-live="polite">
          {stage.at === "checking"
            ? zh.checking
            : stage.at === "failed"
              ? `${zh.importBlocked}。${stage.message}`
              : report !== null && importing
                ? zh.importing
                : report !== null && !clean
                  ? `${report.ok ? zh.importReady : zh.importBlocked}。${report.summary}`
                  : ""}
        </div>
        <div>
          {stage.at === "checking" && (
            <div className="banner banner-neutral">
              <span className="banner-busy">
                <span className="spinner spinner-small" aria-hidden />
                {zh.checking}
              </span>
            </div>
          )}

          {stage.at === "failed" && (
            <>
              <div className="banner banner-red">
                <div>
                  <strong>{zh.importBlocked}</strong>
                  <div>{stage.message}</div>
                </div>
              </div>
              {stage.findings.length > 0 && <Findings findings={stage.findings} />}
            </>
          )}

          {report !== null && clean && importing && (
            <div className="banner banner-neutral">
              <span className="banner-busy">
                <span className="spinner spinner-small" aria-hidden />
                {zh.importing}
              </span>
            </div>
          )}

          {report !== null && !clean && stage.at === "checked" && (
            <Section>
              <div className={`banner ${report.ok ? "" : "banner-red"}`}>
                <div>
                  <strong>{report.ok ? zh.importReady : zh.importBlocked}</strong>
                  <div>{report.summary}</div>
                  <div className="row-secondary row-gap">{zh.checkedWhat(stage.name)}</div>
                  {/* The title is the file's own wording, so it is quoted and said to be the
                      file's: it must not read as part of what the checker says. */}
                  {report.title !== null && <div className="row-secondary">{zh.fileTitleIs(report.title)}</div>}
                </div>
              </div>
              <Findings findings={report.findings} />
              <div className="section-footer">
                {report.total > report.findings.length && (
                  <div>{zh.shownOfTotal(report.findings.length, report.total)}</div>
                )}
                {!report.ok && <div>{zh.copyHint}</div>}
              </div>
              <div className="btn-row section-actions section-actions-after">
                {report.ok && (
                  <button type="button" className="btn" disabled={importing} onClick={() => void bring(stage.bytes)}>
                    {importing && <span className="spinner spinner-small" aria-hidden />}
                    {importing ? zh.importing : zh.importAnyway}
                  </button>
                )}
                <button
                  type="button"
                  className={`btn ${report.ok ? "btn-plain" : ""}`}
                  onClick={() => void copy(report.text)}
                >
                  {copied ? zh.copied : zh.copyFindings}
                </button>
              </div>
              {manual && (
                <div className="row-gap">
                  <label className="caption caption-inset" htmlFor="report-text">
                    {zh.copyFailed}
                  </label>
                  <textarea
                    id="report-text"
                    className="field field-boxed paste-area"
                    readOnly
                    value={report.text}
                    onFocus={(e) => e.currentTarget.select()}
                  />
                </div>
              )}
            </Section>
          )}
        </div>
      </main>
    </>
  );
}
