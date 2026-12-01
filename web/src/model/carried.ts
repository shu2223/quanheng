// What a new decision brought from the last one, kept until the person has read it.
//
// The list is made once, when the decision is made, and the decision file has no place for
// it. So it is kept here, by the decision's id, and the decision's own page shows it before
// anything else: also when the person had left the form before the answer came, and after a
// reload. It lasts as long as this tab does.
import type { ProblemFile, S } from "../api/client";
import type { Draft } from "./draft";

export interface CarriedReport {
  from: S["CarrySource"];
  items: S["Carried"][];
}

const key = (id: string) => `quanheng.carried.${id}`;
// Where the browser gives a page no storage (some private modes), the list lasts until the page is left.
const memory = new Map<string, string>();

function storage(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function remember(id: string, report: CarriedReport): void {
  const text = JSON.stringify(report);
  memory.set(id, text);
  try {
    storage()?.setItem(key(id), text);
  } catch {
    // Full, or refused: the copy in memory serves.
  }
}

function isText(x: unknown): x is string {
  return typeof x === "string";
}

/** What was kept, if it still has the shape it was kept in; anything else is not a list. */
function read(text: string | null | undefined): CarriedReport | null {
  if (!text) return null;
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof data !== "object" || data === null) return null;
  const { from, items } = data as { from?: unknown; items?: unknown };
  if (typeof from !== "object" || from === null || !Array.isArray(items)) return null;
  const source = from as Record<string, unknown>;
  if (!isText(source.title) || !isText(source.updated_at)) return null;
  const whole = items.every(
    (item: unknown) =>
      typeof item === "object" &&
      item !== null &&
      isText((item as Record<string, unknown>).target) &&
      isText((item as Record<string, unknown>).text) &&
      typeof (item as Record<string, unknown>).carried === "boolean",
  );
  return whole ? (data as CarriedReport) : null;
}

export function recall(id: string): CarriedReport | null {
  let kept: string | null | undefined;
  try {
    kept = storage()?.getItem(key(id));
  } catch {
    kept = null;
  }
  return read(kept ?? memory.get(id));
}

export function forget(id: string): void {
  memory.delete(id);
  try {
    storage()?.removeItem(key(id));
  } catch {
    // Nothing was kept there.
  }
}

/** The criterion and side an item is about, when it is about one reference value. */
function anchorOf(target: string): { criterion: string; side: "bad" | "good" } | null {
  const match = /^criteria\.([^.]+)\.(bad|good)$/.exec(target);
  return match ? { criterion: match[1]!, side: match[2] as "bad" | "good" } : null;
}

export type ReasonOf = (target: string) => string | null;

/**
 * The reason the problem file gives for the reference value an item is about, as the decision
 * keeps it. A carried value is one whose suggestion and reason are what they were when the
 * person confirmed them, so this is the reason they agreed to then.
 */
export function reasonInDraft(draft: Draft): ReasonOf {
  return (target) => {
    const at = anchorOf(target);
    const origin = at ? draft.criteria.find((c) => c.id === at.criterion)?.anchors?.[at.side] : null;
    return origin && origin.origin === "problem" ? origin.basis.reason : null;
  };
}

/** The same, read from the problem file a new decision is about to be made from. */
export function reasonInProblem(problem: ProblemFile): ReasonOf {
  return (target) => {
    const at = anchorOf(target);
    const criterion = at ? problem.criteria.find((c) => c.id === at.criterion) : undefined;
    return criterion && criterion.input.type === "number" ? criterion.input[at!.side].basis.reason : null;
  };
}
