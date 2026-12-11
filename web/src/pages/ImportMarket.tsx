import { useEffect, useRef, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";
import { go } from "../router";
import { copyText, NavBar, PageTitle, Section, useToast } from "../ui";
import { zh } from "../zh";

type Bytes = Uint8Array<ArrayBuffer>;

type Stage =
  | { at: "idle" }
  | { at: "checking"; name: string }
  | { at: "checked"; name: string; bytes: Bytes; report: S["MarketCheck"] }
  | { at: "failed"; message: string; findings: S["MarketFinding"][] };

const COPIED_FOR_MS = 2000;

function MarketFindings(props: { findings: S["MarketFinding"][] }) {
  return (
    <ul className="group lines">
      {props.findings.map((f, i) => (
        <li key={i} className="row-block">
          <div className="btn-row" style={{ gap: 8 }}>
            <span className={`badge ${f.severity === "error" ? "badge-orange" : "badge-blue"}`}>
              {f.rule} · {f.severity === "error" ? "错误" : "提醒"}
            </span>
            {f.loc && <code className="finding-loc">{f.loc}</code>}
          </div>
          <div className="row-gap">{f.message}</div>
          <div className="row-secondary row-gap">改法：{f.fix}</div>
        </li>
      ))}
    </ul>
  );
}

export function ImportMarket() {
  const toast = useToast();
  const [stage, setStage] = useState<Stage>({ at: "idle" });
  const [pasted, setPasted] = useState("");
  const [importing, setImporting] = useState(false);
  const [copied, setCopied] = useState(false);
  const [about, setAbout] = useState<"file" | "paste" | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const latest = useRef(0);
  const here = useRef(true);

  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  async function bring(bytes: Bytes) {
    setImporting(true);
    try {
      const imported = await api.importMarket(bytes);
      toast(imported.already ? zh.market.alreadyImported : zh.market.imported);
      if (here.current) go({ page: "market", hash: imported.market.hash });
    } catch (e) {
      const findings: S["MarketFinding"][] =
        e instanceof ApiFailure && Array.isArray(e.error.findings)
          ? e.error.findings.map((f) => ({
              rule: f.rule,
              severity: f.level,
              loc: f.loc,
              message: f.message,
              fix: f.fix,
            }))
          : [];
      setStage({ at: "failed", message: failureText(e), findings });
    } finally {
      setImporting(false);
    }
  }

  async function check(bytes: Bytes, name: string, from: "file" | "paste") {
    const id = ++latest.current;
    setCopied(false);
    setAbout(from);
    setStage({ at: "checking", name });
    try {
      const report = await api.checkMarket(bytes);
      if (id !== latest.current || !here.current) return;
      if (report.ok && report.total_findings === 0) {
        setStage({ at: "checked", name, bytes, report });
        await bring(bytes);
      } else {
        setStage({ at: "checked", name, bytes, report });
      }
    } catch (e) {
      if (id === latest.current) setStage({ at: "failed", message: failureText(e), findings: [] });
    }
  }

  async function copy(text: string) {
    if (await copyText(text)) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), COPIED_FOR_MS);
    }
  }

  const busy = stage.at === "checking" || importing;
  const report = stage.at === "checked" ? stage.report : null;

  return (
    <>
      <NavBar back={{ label: zh.home, onClick: () => go({ page: "home" }) }} />
      <main className="page fade-in">
        <PageTitle>{zh.market.importTitle}</PageTitle>
        <p className="lead">{zh.market.importLead}</p>

        <Section>
          <div className="group">
            <div className="row-block">
              <div className="btn-row">
                <button
                  type="button"
                  className="btn"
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
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    void file.arrayBuffer().then((buf) => check(new Uint8Array(buf), file.name, "file"));
                  }}
                />
                {stage.at === "checking" && (
                  <span className="row-secondary">{zh.market.checking}</span>
                )}
                {importing && (
                  <span className="row-secondary">{zh.market.importing}</span>
                )}
              </div>
            </div>
            <div className="row-block">
              <textarea
                className="field"
                rows={7}
                aria-label={zh.market.pastePlaceholder}
                placeholder={zh.market.pastePlaceholder}
                value={pasted}
                onChange={(e) => {
                  setPasted(e.target.value);
                  if (about === "paste") {
                    latest.current++;
                    setStage({ at: "idle" });
                  }
                }}
              />
              <div className="btn-row row-gap">
                <button
                  type="button"
                  className="btn btn-tinted"
                  disabled={busy || pasted.trim() === ""}
                  onClick={() => {
                    const bytes = new TextEncoder().encode(pasted);
                    void check(bytes as Bytes, "粘贴的内容", "paste");
                  }}
                >
                  {zh.market.checkButton}
                </button>
              </div>
            </div>
          </div>
        </Section>

        {stage.at === "failed" && (
          <Section title={zh.market.findingsTitle}>
            <div className="banner banner-red" role="alert">
              {stage.message}
            </div>
            {stage.findings.length > 0 && <MarketFindings findings={stage.findings} />}
          </Section>
        )}

        {report && (
          <Section title={zh.market.findingsTitle}>
            <div className={`banner ${report.ok ? "banner-orange" : "banner-red"}`} role="status">
              <strong>{report.summary}</strong>
            </div>
            <div className="btn-row row-gap">
              {report.findings.length > 0 && (
                <button
                  type="button"
                  className="btn btn-plain"
                  onClick={() => void copy(report.text)}
                >
                  {copied ? zh.market.copiedFindings : zh.market.copyFindings}
                </button>
              )}
              {report.ok && (
                <button
                  type="button"
                  className="btn"
                  disabled={importing}
                  onClick={() => {
                    if (stage.at === "checked") void bring(stage.bytes);
                  }}
                >
                  {report.total_findings > 0 ? zh.market.importWithWarnings : zh.market.importButton}
                </button>
              )}
            </div>
            {report.findings.length > 0 && (
              <div className="row-gap">
                <MarketFindings findings={report.findings} />
              </div>
            )}
          </Section>
        )}
      </main>
    </>
  );
}
