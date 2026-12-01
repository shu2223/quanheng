import { useEffect, useRef, useState } from "react";

import { api, ApiFailure, type S } from "../api/client";
import { blankDraft, SCHEMA_VERSION, tooNew } from "../model/draft";
import { go } from "../router";
import { Loading, NavBar, Section, useToast } from "../ui";
import { zh } from "../zh";

function when(iso: string): string {
  const t = new Date(iso);
  const minutes = (Date.now() - t.getTime()) / 60000;
  if (minutes < 1) return zh.justNow;
  const sameDay = new Date().toDateString() === t.toDateString();
  return sameDay
    ? t.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })
    : t.toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric" });
}

function DeleteButton(props: { onDelete: () => void }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(false), 3000);
    return () => window.clearTimeout(timer);
  }, [armed]);
  return (
    <button
      type="button"
      className={`btn ${armed ? "btn-danger" : "btn-quiet"}`}
      onClick={(e) => {
        e.stopPropagation();
        if (armed) props.onDelete();
        else setArmed(true);
      }}
      onBlur={() => setArmed(false)}
    >
      {armed ? zh.confirmDelete : zh.delete}
    </button>
  );
}

export function Home() {
  const toast = useToast();
  const [items, setItems] = useState<S["DecisionSummary"][] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .list()
      .then(setItems)
      .catch((e: unknown) => setError(e instanceof ApiFailure ? e.message : zh.networkError));
  }, []);

  async function open(model: unknown) {
    try {
      const created = await api.create(model);
      go({ page: "decision", id: created.id, step: "model" });
    } catch (e) {
      toast(e instanceof ApiFailure ? e.message : zh.networkError);
    }
  }

  async function importFile(file: File) {
    let data: unknown;
    try {
      data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      const ok = typeof data === "object" && data !== null && !Array.isArray(data);
      const kind = ok ? (data as Record<string, unknown>).kind : undefined;
      if (!ok || (kind !== undefined && kind !== "choice")) throw new Error("not a decision");
    } catch {
      toast(zh.importFailed);
      return;
    }
    const newer = tooNew(data);
    if (newer !== null) toast(zh.tooNew(newer, SCHEMA_VERSION));
    else await open(data);
  }

  async function remove(id: string) {
    try {
      await api.remove(id);
      setItems((list) => list?.filter((d) => d.id !== id) ?? null);
      toast(zh.deleted);
    } catch (e) {
      toast(e instanceof ApiFailure ? e.message : zh.networkError);
    }
  }

  const actions = (
    <div className="btn-row">
      <button type="button" className="btn" onClick={() => open(blankDraft())}>
        {zh.newDecision}
      </button>
      <button
        type="button"
        className="btn btn-tinted"
        onClick={() => api.example().then(open, () => toast(zh.networkError))}
      >
        {zh.openExample}
      </button>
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
  );

  return (
    <>
      <NavBar />
      <main className="page">
        <h1 className="large-title">{zh.appName}</h1>
        <p className="lead">{zh.tagline}</p>
        <div className="section">{actions}</div>
        {error && <div className="banner banner-red">{error}</div>}
        {!items && !error && <Loading label="" />}
        {items && items.length === 0 && (
          <div className="group fade-in">
            <div className="row-block">
              <strong>{zh.emptyTitle}</strong>
              <div className="row-secondary" style={{ marginTop: 4 }}>
                {zh.emptyBody}
              </div>
            </div>
          </div>
        )}
        {items && items.length > 0 && (
          <Section>
            <ul className="group lines fade-in">
              {items.map((d) => (
                <li key={d.id} className="row" style={{ padding: 0 }}>
                  <button
                    type="button"
                    className="row row-link row-grow"
                    onClick={() => go({ page: "decision", id: d.id, step: d.valid ? "result" : "model" })}
                  >
                    <span className="row-grow">
                      <span style={{ display: "block" }}>{d.title || zh.untitled}</span>
                      <span className="row-secondary">
                        {when(d.updated_at)}
                        {!d.valid && ` · ${zh.unfinished}`}
                      </span>
                    </span>
                    <span className="chevron" aria-hidden />
                  </button>
                  <div style={{ paddingRight: "0.75rem" }}>
                    <DeleteButton onDelete={() => remove(d.id)} />
                  </div>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </main>
    </>
  );
}
