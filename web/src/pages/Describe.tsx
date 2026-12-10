import { useEffect, useRef, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { failureWithReason, hostOf, providerMessage, saveDescription, useLlmSettings } from "../model/llm";
import { go } from "../router";
import { NavBar, PageTitle, Section, useToast } from "../ui";
import { zh } from "../zh";
import { Findings } from "./problemParts";

const MAX_ATTEMPTS = 3;
const MAX_TEXT_CHARS = 8000;

type Stage =
  | { at: "idle" }
  | { at: "working"; attempt: number }
  | { at: "cannot" }
  | { at: "ready"; text: string; check: S["ProblemCheck"] }
  | { at: "failedAll"; check: S["ProblemCheck"] | null }
  | { at: "error"; message: string; provider?: string | null };

export function Describe() {
  const toast = useToast();
  const { settings } = useLlmSettings();
  const [text, setText] = useState("");
  const [stage, setStage] = useState<Stage>({ at: "idle" });
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);

  const here = useRef(true);
  const runId = useRef(0);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
      runId.current += 1;
    };
  }, []);

  async function draft() {
    const id = ++runId.current;
    setImportError(null);
    let previous: string | null = null;
    for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
      if (!here.current || id !== runId.current) return;
      setStage({ at: "working", attempt });
      try {
        const res = await api.llmProblem(text, previous);
        if (!here.current || id !== runId.current) return;
        if (res.cannot) {
          setStage({ at: "cannot" });
          return;
        }
        if (res.check && res.check.ok && typeof res.text === "string") {
          setStage({ at: "ready", text: res.text, check: res.check });
          return;
        }
        previous = res.text ?? null;
        if (attempt === MAX_ATTEMPTS) {
          setStage({ at: "failedAll", check: res.check ?? null });
          return;
        }
      } catch (e) {
        if (!here.current || id !== runId.current) return;
        const said = e instanceof ApiFailure ? providerMessage(e.error.issues) : null;
        setStage({ at: "error", message: failureWithReason(e), provider: said });
        return;
      }
    }
  }

  async function importDrafted(draftedText: string) {
    setImporting(true);
    setImportError(null);
    try {
      const bytes = new TextEncoder().encode(draftedText);
      const imported = await api.importProblem(bytes);
      saveDescription(imported.problem.hash, text);
      toast(imported.already ? zh.alreadyImported : zh.imported);
      if (here.current) go({ page: "problem", hash: imported.problem.hash, view: "page" });
    } catch (e) {
      if (!here.current) return;
      setImportError(failureText(e));
    } finally {
      if (here.current) setImporting(false);
    }
  }

  const busy = stage.at === "working" || importing;

  return (
    <>
      <NavBar back={{ label: zh.home, onClick: () => go({ page: "home" }) }} />
      <main className="page fade-in">
        <PageTitle>{zh.describeTitle}</PageTitle>
        <p className="lead">{zh.describeLead}</p>

        {!settings.configured && (
          <div className="banner banner-neutral" role="status">
            <div>
              <div>{zh.describeNeedSettings}</div>
              <div className="btn-row row-gap">
                <button type="button" className="btn btn-tinted" onClick={() => go({ page: "settings" })}>
                  {zh.describeGoSettings}
                </button>
              </div>
            </div>
          </div>
        )}

        <Section footer={zh.describeLimitsNote}>
          <div className="group">
            <div className="row-block">
              <textarea
                className="field field-boxed paste-area"
                aria-label={zh.describeTitle}
                placeholder={zh.describePlaceholder}
                maxLength={MAX_TEXT_CHARS}
                value={text}
                onChange={(e) => {
                  setText(e.target.value);
                  runId.current += 1;
                  setImportError(null);
                  if (stage.at !== "idle") setStage({ at: "idle" });
                }}
              />
              {settings.configured && (
                <div className="llm-inline-note">{zh.describeSending(hostOf(settings.base_url))}</div>
              )}
              <div className="btn-row row-gap">
                <button
                  type="button"
                  className="btn"
                  disabled={!text.trim() || busy || !settings.configured}
                  onClick={() => void draft()}
                >
                  {stage.at === "working" && <span className="spinner spinner-small" aria-hidden />}
                  {stage.at === "working"
                    ? zh.describeProgress(stage.attempt, MAX_ATTEMPTS)
                    : zh.describeStart}
                </button>
              </div>
            </div>
          </div>
        </Section>

        <div className="visually-hidden" role="status" aria-live="polite">
          {stage.at === "working"
            ? zh.describeProgress(stage.attempt, MAX_ATTEMPTS)
            : stage.at === "ready"
              ? zh.describePassed
              : stage.at === "error"
                ? stage.message
                : ""}
        </div>

        {stage.at === "cannot" && (
          <div className="banner banner-neutral" role="status">
            <div>
              <div>{zh.describeCannot}</div>
              <div className="btn-row row-gap">
                <button type="button" className="btn btn-tinted" onClick={() => go({ page: "home" })}>
                  {zh.describeBackHome}
                </button>
              </div>
            </div>
          </div>
        )}

        {stage.at === "error" && (
          <div className="banner banner-red" role="alert">
            <div>
              <div>{stage.message}</div>
              {stage.provider && (
                <details className="inline-details">
                  <summary>{zh.providerSaidTitle}</summary>
                  <pre className="provider-said">{stage.provider}</pre>
                </details>
              )}
            </div>
          </div>
        )}

        {stage.at === "ready" && (
          <Section>
            <div className="banner" role="status">
              <div>
                <strong>{zh.describePassed}</strong>
                <div>{zh.describePassedNote}</div>
                {stage.check.title && <div className="row-secondary">{zh.fileTitleIs(stage.check.title)}</div>}
                <div className="row-secondary">{stage.check.summary}</div>
              </div>
            </div>
            {stage.check.findings.length > 0 && <Findings findings={stage.check.findings} />}
            {importError && (
              <div className="banner banner-red row-gap" role="alert">
                {importError}
              </div>
            )}
            <div className="btn-row section-actions section-actions-after">
              <button
                type="button"
                className="btn"
                disabled={importing}
                onClick={() => void importDrafted(stage.text)}
              >
                {importing && <span className="spinner spinner-small" aria-hidden />}
                {importing ? zh.importing : zh.describeImportBtn}
              </button>
            </div>
          </Section>
        )}

        {stage.at === "failedAll" && (
          <Section>
            <div className="banner banner-red" role="alert">
              <div>
                <div>{zh.describeFailedAll}</div>
                {stage.check && <div className="row-secondary row-gap">{stage.check.summary}</div>}
              </div>
            </div>
            {stage.check && stage.check.findings.length > 0 && <Findings findings={stage.check.findings} />}
            <div className="btn-row section-actions section-actions-after">
              <button type="button" className="btn btn-tinted" onClick={() => go({ page: "home" })}>
                {zh.describeBackHome}
              </button>
            </div>
          </Section>
        )}
      </main>
    </>
  );
}
