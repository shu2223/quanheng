// What the interface works out about problem files. Checking them is the service's job.
import type { ProblemFile, S } from "../api/client";
import type { Draft, DraftConstraint, DraftCriterion, DraftValue } from "./draft";

const STALE_AFTER_MONTHS = 12;

/**
 * Whether the oldest source of a problem file was looked up more than twelve months ago.
 * `earliest` is a date as the file writes it, YYYY-MM-DD; null when it lists no sources.
 */
export function sourcesAreOld(earliest: string | null, today: Date): boolean {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(earliest ?? "");
  if (!match) return false;
  const [, year, month, day] = match.map(Number);
  const stale = new Date(year!, month! - 1 + STALE_AFTER_MONTHS, day!);
  const now = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return stale < now;
}

function onThisMachine(host: string): boolean {
  return (
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host === "[::1]" ||
    host === "0.0.0.0" ||
    /^127\.\d+\.\d+\.\d+$/.test(host) ||
    host === globalThis.location?.hostname
  );
}

/**
 * The address a source's link goes to, exactly as the browser will read it, or null when it
 * is not made into a link. Only web addresses of other machines are: never another scheme,
 * never this application or anything else on this computer. A name and password in front of
 * the host are dropped; their only use here would be to make an address look like another.
 * The result is shown as the link's text, so what is read is where the link leads.
 */
export function webAddress(url: string | null | undefined): string | null {
  if (typeof url !== "string" || !/^https?:\/\//.test(url)) return null;
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return null;
  }
  if (parsed.hostname === "" || onThisMachine(parsed.hostname)) return null;
  parsed.username = "";
  parsed.password = "";
  return parsed.href;
}

/** The criterion of the problem file that a criterion of a decision still stands for. */
export function sourceOf(problem: ProblemFile | null, c: DraftCriterion): S["ProblemCriterion"] | null {
  if (problem === null || c.from_problem === null) return null;
  const source = problem.criteria.find((x) => x.id === c.from_problem);
  // A file that says "levels" where the decision has numbers is not talking about this criterion.
  if (!source || (source.input.type === "levels") !== (c.levels !== null)) return null;
  return source;
}

/**
 * The criterion of the problem file a criterion of a decision was made from, even after the
 * person renamed it: by `from_problem` while it has one, otherwise by its id, which a decision
 * made from a problem file takes from the file. Null when the file is not at hand or has no
 * criterion of that id and kind.
 */
export function originalOf(problem: ProblemFile | null, c: DraftCriterion): S["ProblemCriterion"] | null {
  if (problem === null) return null;
  const id = c.from_problem ?? c.id;
  const source = problem.criteria.find((x) => x.id === id);
  if (!source || (source.input.type === "levels") !== (c.levels !== null)) return null;
  return source;
}

/** The name and unit a criterion had in its problem file: what "back as it was" means. */
export function originalText(source: S["ProblemCriterion"], c: DraftCriterion): { id: string; name: string; unit: string } {
  return { id: source.id, name: source.name, unit: source.input.type === "number" ? source.input.unit : c.unit };
}

/**
 * Whether a value lies far outside the typical range: outside it, and further from its nearest
 * end than the range is wide. With a typical range of 70,000 to 120,000 that is below 20,000
 * or above 170,000. A hint to look again, never a limit.
 */
export function farOutside(x: number, low: number, high: number): boolean {
  const width = high - low;
  return x < low - width || x > high + width;
}

/** Whether any number of a cell's value lies far outside the typical range. */
export function valueFarOutside(v: DraftValue, typical: { low: number; high: number }): boolean {
  const numbers = v.kind === "exact" ? [v.value] : v.kind === "range" ? [v.low, v.high] : [v.low, v.mode, v.high];
  return numbers.some((x) => x !== null && farOutside(x, typical.low, typical.high));
}

/** A constraint the problem file suggests, and where it stands in the decision. */
export interface SuggestedConstraint {
  suggestion: S["ProblemConstraint"];
  criterion: DraftCriterion;
  /** Its position among the decision's constraints; -1 while it is switched off. */
  index: number;
}

/**
 * The file's suggested constraints that still have their criterion in the decision. A
 * suggestion is switched on when the decision has a constraint on that criterion in that
 * direction. Nothing is on unless the person switched it on: the file only suggests.
 */
export function suggestedConstraints(problem: ProblemFile | null, d: Draft): SuggestedConstraint[] {
  const out: SuggestedConstraint[] = [];
  for (const suggestion of problem?.constraints ?? []) {
    const criterion = d.criteria.find((c) => c.from_problem === suggestion.criterion && c.levels === null);
    if (!criterion) continue;
    const index = d.constraints.findIndex((k) => k.criterion === criterion.id && k.op === suggestion.op);
    out.push({ suggestion, criterion, index });
  }
  return out;
}

/** Switch a suggested constraint on (its threshold still to be filled in) or off. */
export function switchSuggested(d: Draft, item: SuggestedConstraint, on: boolean): Draft {
  if (on === item.index >= 0) return d;
  const added: DraftConstraint = { criterion: item.criterion.id, op: item.suggestion.op, threshold: null };
  const constraints = on ? [...d.constraints, added] : d.constraints.filter((_, i) => i !== item.index);
  return { ...d, constraints };
}

const MIN_OPTIONS = 2;
const MAX_OPTIONS = 20;
export const OPTION_LIMITS = { min: MIN_OPTIONS, max: MAX_OPTIONS };

/**
 * The candidate names as they will be sent: trimmed, empty ones left out. `duplicate` is a
 * name that appears twice, if there is one; `ready` says whether a decision can be made.
 */
export function optionNames(typed: string[]): { names: string[]; duplicate: string | null; ready: boolean } {
  const names = typed.map((name) => name.trim()).filter((name) => name !== "");
  const duplicate = names.find((name, i) => names.indexOf(name) !== i) ?? null;
  const ready = duplicate === null && names.length >= MIN_OPTIONS && names.length <= MAX_OPTIONS;
  return { names, duplicate, ready };
}
