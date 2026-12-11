// The layer every decision page has, whatever kind of decision it is: checking that the saved
// file can be read faithfully, keeping the draft, saving it as it changes, and exporting it.
// What a kind of decision is (its steps and pages) is left to whoever uses it.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { api, ApiFailure } from "../api/client";
import type { Issue } from "../model/draft";
import type { ModelCodec } from "../model/registry";
import { go } from "../router";
import { NavBar, PageTitle, saveBlob, useTabTitle, useToast } from "../ui";
import { zh } from "../zh";

export type SaveState = "saved" | "saving" | "error" | "conflict";

const SAVE_DELAY_MS = 500;
const RETRY_MS = 3000; // a save that failed is tried again after this, until one succeeds

export type Update<T> = (change: (d: T) => T) => void;

export interface ShellContext<T> {
  draft: T;
  update: Update<T>;
  /** Back to the first page, saving what is not saved yet. */
  back: { label: string; onClick: () => void };
  /** The save state and the export button, for the end of the navigation bar. */
  status: ReactNode;
}

const Shell = createContext<ShellContext<unknown> | null>(null);

/** The draft and what goes with it, for the page of a decision inside its shell. */
export function useShell<T>(): ShellContext<T> {
  const ctx = useContext(Shell);
  if (ctx === null) throw new Error("useShell is used inside a DecisionShell");
  return ctx as ShellContext<T>;
}

type Opened<T> = { error: string } | { damaged: Issue[] } | { draft: T };

export function DecisionShell<T>(props: {
  id: string;
  /** What the page shows now; when it changes the page starts at the top. */
  stepKey: string;
  raw: unknown;
  updatedAt?: string;
  codec: ModelCodec<T>;
  children: ReactNode;
}) {
  const { id, codec } = props;
  const toast = useToast();
  // Decided once, when the file arrives: what is shown never changes under the person's hands.
  const opened = useMemo((): Opened<T> => {
    const newer = codec.tooNew(props.raw);
    if (newer !== null) return { error: newer };
    const damaged = codec.damage(props.raw);
    if (damaged.length > 0) return { damaged };
    return { draft: codec.read(props.raw) };
    // The file is read once, however the parent renders.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const initial = "draft" in opened ? opened.draft : null;
  const [draft, setDraft] = useState<T | null>(initial);
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const latest = useRef<T | null>(initial);
  const updatedAtRef = useRef<string | null>(props.updatedAt ?? null);
  const conflictRef = useRef(false);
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

  const flush = useCallback(() => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    const snapshot = latest.current;
    if (snapshot === null || conflictRef.current) return chain.current;
    // Saves run one after another, so an older draft can never overwrite a newer one.
    chain.current = chain.current.then(() =>
      api
        .save(id, codec.write(snapshot), { expectedUpdatedAt: updatedAtRef.current })
        .then(
          (saved) => {
            updatedAtRef.current = saved.updated_at;
            if (latest.current !== snapshot) return; // a newer draft is on its way
            dirty.current = false;
            setSaveState("saved");
          },
          (e: unknown) => {
            if (e instanceof ApiFailure && e.error.code === "conflict") {
              conflictRef.current = true;
              setSaveState("conflict");
              toast(e.message);
              return;
            }
            setSaveState("error");
            // Tried again later, as long as the page is open; leaving it tries once more.
            if (mounted.current && timer.current === undefined) {
              timer.current = window.setTimeout(() => void flushRef.current(), RETRY_MS);
            }
          },
        ),
    );
    return chain.current;
  }, [id, codec, toast]);
  useEffect(() => {
    flushRef.current = flush;
  }, [flush]);

  const update: Update<T> = useCallback(
    (change) => {
      const current = latest.current;
      if (current === null) return;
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
  }, [props.stepKey]);

  useEffect(() => {
    const beforeUnload = (e: BeforeUnloadEvent) => {
      if (!dirty.current || conflictRef.current) return;
      e.preventDefault();
      e.returnValue = "";
      const snapshot = latest.current;
      if (snapshot !== null) {
        const body = codec.write(snapshot);
        if (JSON.stringify(body).length <= 60_000) {
          void api.save(id, body, { expectedUpdatedAt: updatedAtRef.current, keepalive: true }).catch(() => {});
        }
      }
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
      if (dirty.current && !conflictRef.current) void flush();
    };
  }, [flush, id, codec]);

  useTabTitle(draft !== null ? codec.titleOf(draft).trim() || zh.untitled : null);

  const back = {
    label: zh.home,
    onClick: () => {
      if (!dirty.current) {
        go({ page: "home" });
        return;
      }
      void flush().then(() => {
        if (dirty.current) {
          toast(zh.saveFailedLeaveWarning);
          return;
        }
        go({ page: "home" });
      });
    },
  };

  if ("error" in opened) {
    return (
      <>
        <NavBar back={back} />
        <main className="page">
          <div className="center-state">{opened.error}</div>
        </main>
      </>
    );
  }
  if ("damaged" in opened) return <DamagedPage issues={opened.damaged} back={back} />;
  if (draft === null) return null; // not reachable: a draft is read whenever nothing is wrong

  const status = (
    <>
      <span className="save-status" data-state={saveState} aria-live="polite">
        {saveState === "saving"
          ? zh.saving
          : saveState === "conflict"
            ? zh.saveConflict
            : saveState === "error"
              ? zh.saveFailed
              : zh.saved}
      </span>
      <button type="button" className="btn btn-plain" onClick={() => download(codec.write(draft), codec.titleOf(draft))}>
        {zh.export}
      </button>
    </>
  );
  const ctx = { draft, update, back, status } as ShellContext<T>;
  return <Shell.Provider value={ctx as ShellContext<unknown>}>{props.children}</Shell.Provider>;
}

function download(file: unknown, title: string) {
  const text = JSON.stringify(file, null, 2) + "\n";
  const name = `${(title || zh.untitled).replace(/[\\/:*?"<>|]/g, "_")}.json`;
  saveBlob(new Blob([text], { type: "application/json" }), name);
}

/** Why a decision file is not opened: the places the interface cannot read. */
export function DamagedPage(props: { issues: Issue[]; back: { label: string; onClick: () => void } }) {
  return (
    <>
      <NavBar back={props.back} />
      <main className="page fade-in">
        <PageTitle>{zh.damagedTitle}</PageTitle>
        <p className="lead">{zh.damagedLead}</p>
        <ul className="group lines" aria-label={zh.damagedWhere}>
          {props.issues.map((place, i) => (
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
