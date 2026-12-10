// The timing decision being edited: a decision file of kind "timing", whose numbers may still
// be missing. `normalizeTiming` turns a saved file into a complete draft, `writeTiming` turns a
// draft back into the file, and `timingIssues` is a copy in the browser of the engine's rules
// (design 5.6), kept for prompt hints: the service has the last word. A test reads the same
// list of files the engine is tested with, so the two cannot drift apart unseen.
import type { TimingModel } from "../api/client";
import { zh } from "../zh";
import type { DraftValue, Issue, Kind, Num, Source } from "./draft";
import { fmtRate } from "./format";

export const TIMING_SCHEMA_VERSION = 1;
export const PROBABILITY_SUM_TOLERANCE = 1e-9;
const MAX_ABS_NUMBER = 1e15;

/** A number of a timing decision: like a cell of a choice, but it never holds a level. */
export interface TimingQuantity {
  value: DraftValue;
  unit: string;
  source: Source;
  confirmed: boolean;
}

export interface TimingPriceChange {
  probability: TimingQuantity;
  size: TimingQuantity;
  /** The size is a share of the price, not an amount. */
  relative: boolean;
}

export interface TimingUnavailable {
  probability: TimingQuantity;
  cost: TimingQuantity;
}

export interface TimingPlanChange {
  probability: TimingQuantity;
  loss: TimingQuantity;
  relative: boolean;
}

export interface TimingDraft {
  kind: "timing";
  schema_version: 1;
  title: string;
  description: string;
  unit: string;
  now: { name: string; price: TimingQuantity };
  /** `cost` is null while nothing is written: waiting then costs nothing, and it is said so. */
  wait: { name: string; cost: TimingQuantity | null };
  drop: TimingPriceChange | null;
  rise: TimingPriceChange | null;
  unavailable: TimingUnavailable | null;
  plan_change: TimingPlanChange | null;
}

/** The inputs in the fixed order the engine lists them. */
export const TIMING_TARGETS = [
  "now.price",
  "wait.cost",
  "drop.probability",
  "drop.size",
  "rise.probability",
  "rise.size",
  "unavailable.probability",
  "unavailable.cost",
  "plan_change.probability",
  "plan_change.loss",
] as const;
export type TimingTarget = (typeof TIMING_TARGETS)[number];

const SOURCE_TYPES: readonly unknown[] = ["user_input", "quoted", "llm_inferred", "imported"];

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

function num(x: unknown): Num {
  return typeof x === "number" && Number.isFinite(x) && Math.abs(x) <= MAX_ABS_NUMBER ? x : null;
}

function str(x: unknown, fallback = ""): string {
  return typeof x === "string" ? x : fallback;
}

function noNegativeZero(x: number): number {
  return x === 0 ? 0 : x;
}

// ---------- blanks ----------

function emptyValue(kind: Kind): DraftValue {
  if (kind === "exact") return { kind, value: null };
  if (kind === "range") return { kind, low: null, high: null };
  return { kind, low: null, mode: null, high: null };
}

export function emptyTimingQuantity(kind: Kind = "exact"): TimingQuantity {
  return { value: emptyValue(kind), unit: "", source: { type: "user_input" }, confirmed: false };
}

/** A probability starts as a range and empty: the tool never gives a chance of its own. */
export function emptyProbability(): TimingQuantity {
  return emptyTimingQuantity("range");
}

export function emptyDrop(): TimingPriceChange {
  return { probability: emptyProbability(), size: emptyTimingQuantity(), relative: false };
}

export function emptyRise(): TimingPriceChange {
  return { probability: emptyProbability(), size: emptyTimingQuantity(), relative: false };
}

export function emptyUnavailable(): TimingUnavailable {
  return { probability: emptyProbability(), cost: emptyTimingQuantity() };
}

export function emptyPlanChange(): TimingPlanChange {
  return { probability: emptyProbability(), loss: emptyTimingQuantity(), relative: false };
}

export function blankTimingDraft(): TimingDraft {
  return {
    kind: "timing",
    schema_version: 1,
    title: "",
    description: "",
    unit: "",
    now: { name: zh.timing.defaultNowName, price: emptyTimingQuantity() },
    wait: { name: zh.timing.defaultWaitName, cost: null },
    drop: null,
    rise: null,
    unavailable: null,
    plan_change: null,
  };
}

// ---------- files this interface does not open ----------

/** The version a saved file says it is, when this interface does not know that version yet. */
export function timingTooNew(raw: unknown): number | null {
  const version = isRecord(raw) ? raw.schema_version : undefined;
  return typeof version === "number" && !Number.isNaN(version) && version > TIMING_SCHEMA_VERSION
    ? version
    : null;
}

/** Where, in a quantity of the file, the number is. The engine's order of listing. */
function fileQuantities(raw: Record<string, unknown>): [TimingTarget, unknown][] {
  const out: [TimingTarget, unknown][] = [];
  const part = (group: string): Record<string, unknown> | null => {
    const x = raw[group];
    return isRecord(x) ? x : null;
  };
  for (const target of TIMING_TARGETS) {
    const [group, field] = target.split(".") as [string, string];
    const holder = part(group);
    if (holder !== null && holder[field] !== undefined && holder[field] !== null) {
      out.push([target, holder[field]]);
    }
  }
  return out;
}

/**
 * What in a saved timing file this interface cannot read faithfully, and where. A file with any
 * such place is not opened: reading it generously would decide, on the person's behalf, what
 * they have confirmed or which level they chose, and the next save would write that down.
 */
export function timingDamage(raw: unknown): Issue[] {
  if (!isRecord(raw)) return [{ path: "", message: zh.damage.notObject }];
  const out: Issue[] = [];
  if (raw.schema_version !== TIMING_SCHEMA_VERSION) {
    out.push({ path: "schema_version", message: zh.timing.damageVersion });
  }
  for (const [target, q] of fileQuantities(raw)) {
    if (!isRecord(q)) continue;
    const source = q.source;
    if (source !== undefined && source !== null && !(isRecord(source) && SOURCE_TYPES.includes(source.type))) {
      out.push({ path: `${target}.source`, message: zh.timing.damageSource });
    }
    if (q.level !== undefined && q.level !== null) {
      out.push({ path: target, message: zh.timing.damageLevel });
    }
  }
  return out;
}

// ---------- reading and writing ----------

function readSource(x: unknown): Source {
  if (isRecord(x)) {
    if (x.type === "quoted") return { type: "quoted", quote: str(x.quote) };
    if (x.type === "llm_inferred") return { type: "llm_inferred", reason: str(x.reason) };
    if (x.type === "imported") return { type: "imported", file: str(x.file), location: str(x.location) };
  }
  return { type: "user_input" };
}

function readValue(x: unknown): DraftValue {
  if (!isRecord(x)) return emptyValue("exact");
  if (x.kind === "range") return { kind: "range", low: num(x.low), high: num(x.high) };
  if (x.kind === "three_point") {
    return { kind: "three_point", low: num(x.low), mode: num(x.mode), high: num(x.high) };
  }
  return { kind: "exact", value: num(x.value) };
}

/** A number as a hand-written file gives it: 5, [4, 6], [4, 5, 7], or the full form. */
export function readTimingQuantity(raw: unknown, fallback: Kind = "exact"): TimingQuantity {
  if (typeof raw === "number") {
    return { ...emptyTimingQuantity(), value: { kind: "exact", value: num(raw) } };
  }
  if (Array.isArray(raw)) {
    const n = raw.map(num);
    if (n.length === 2) return { ...emptyTimingQuantity(), value: { kind: "range", low: n[0]!, high: n[1]! } };
    if (n.length === 3) {
      return { ...emptyTimingQuantity(), value: { kind: "three_point", low: n[0]!, mode: n[1]!, high: n[2]! } };
    }
    return emptyTimingQuantity(fallback);
  }
  if (!isRecord(raw)) return emptyTimingQuantity(fallback);
  return {
    value: readValue(raw.value),
    unit: str(raw.unit),
    source: readSource(raw.source),
    confirmed: raw.confirmed === true,
  };
}

function readChange(raw: unknown): TimingPriceChange | null {
  if (!isRecord(raw)) return null;
  return {
    probability: readTimingQuantity(raw.probability, "range"),
    size: readTimingQuantity(raw.size),
    relative: raw.relative === true,
  };
}

/** A saved file as a complete draft; what is not there becomes what the file would mean. */
export function normalizeTiming(raw: unknown): TimingDraft {
  const data = isRecord(raw) ? raw : {};
  const now = isRecord(data.now) ? data.now : {};
  const wait = isRecord(data.wait) ? data.wait : {};
  const unavailable = isRecord(data.unavailable) ? data.unavailable : null;
  const plan = isRecord(data.plan_change) ? data.plan_change : null;
  const cost = wait.cost === undefined || wait.cost === null ? null : readTimingQuantity(wait.cost);
  return {
    kind: "timing",
    schema_version: 1,
    title: str(data.title),
    description: str(data.description),
    unit: str(data.unit),
    now: {
      name: typeof now.name === "string" ? now.name : zh.timing.defaultNowName,
      price: readTimingQuantity(now.price),
    },
    wait: { name: typeof wait.name === "string" ? wait.name : zh.timing.defaultWaitName, cost },
    drop: readChange(data.drop),
    rise: readChange(data.rise),
    unavailable:
      unavailable === null
        ? null
        : { probability: readTimingQuantity(unavailable.probability, "range"), cost: readTimingQuantity(unavailable.cost) },
    plan_change:
      plan === null
        ? null
        : {
            probability: readTimingQuantity(plan.probability, "range"),
            loss: readTimingQuantity(plan.loss),
            relative: plan.relative === true,
          },
  };
}

/** Whether the person has put nothing in a number yet. */
export function isEmptyTimingQuantity(q: TimingQuantity | null): boolean {
  if (q === null) return true;
  const v = q.value;
  if (v.kind === "exact") return v.value === null;
  if (v.kind === "range") return v.low === null && v.high === null;
  return v.low === null && v.mode === null && v.high === null;
}

function writeValue(v: DraftValue): Record<string, unknown> {
  if (v.kind === "exact") return { kind: "exact", value: v.value };
  if (v.kind === "range") return { kind: "range", low: v.low, high: v.high };
  return { kind: "three_point", low: v.low, mode: v.mode, high: v.high };
}

function writeQuantity(q: TimingQuantity): Record<string, unknown> {
  return { value: writeValue(q.value), unit: q.unit, source: q.source, confirmed: q.confirmed };
}

/** The file a draft is saved and exported as: no level anywhere, and only what is written. */
export function writeTiming(d: TimingDraft): Record<string, unknown> {
  const out: Record<string, unknown> = {
    kind: "timing",
    schema_version: 1,
    title: d.title,
    description: d.description,
    unit: d.unit,
    now: { name: d.now.name, price: writeQuantity(d.now.price) },
    wait: {
      name: d.wait.name,
      ...(d.wait.cost !== null && !isEmptyTimingQuantity(d.wait.cost) ? { cost: writeQuantity(d.wait.cost) } : {}),
    },
  };
  if (d.drop) {
    out.drop = { probability: writeQuantity(d.drop.probability), size: writeQuantity(d.drop.size), relative: d.drop.relative };
  }
  if (d.rise) {
    out.rise = { probability: writeQuantity(d.rise.probability), size: writeQuantity(d.rise.size), relative: d.rise.relative };
  }
  if (d.unavailable) {
    out.unavailable = { probability: writeQuantity(d.unavailable.probability), cost: writeQuantity(d.unavailable.cost) };
  }
  if (d.plan_change) {
    out.plan_change = {
      probability: writeQuantity(d.plan_change.probability),
      loss: writeQuantity(d.plan_change.loss),
      relative: d.plan_change.relative,
    };
  }
  return out;
}

// ---------- reading a number ----------

/** The lowest and the highest a number can be, when it is complete and in order. */
export function boundsOf(v: DraftValue): [number, number] | null {
  if (v.kind === "exact") return v.value === null ? null : [v.value, v.value];
  if (v.kind === "range") {
    return v.low === null || v.high === null || !(v.low < v.high) ? null : [v.low, v.high];
  }
  if (v.low === null || v.mode === null || v.high === null) return null;
  return v.low < v.high && v.low <= v.mode && v.mode <= v.high ? [v.low, v.high] : null;
}

/** Its average: the value, the middle of a range, the mean of a three-point estimate. */
export function meanOf(v: DraftValue): number | null {
  if (boundsOf(v) === null) return null;
  if (v.kind === "exact") return v.value;
  if (v.kind === "range") return (v.low! + v.high!) / 2;
  return (v.low! + v.mode! + v.high!) / 3;
}

/** The number a draft holds at a place, if that thing is written. */
export function timingQuantityAt(d: TimingDraft, target: TimingTarget): TimingQuantity | null {
  switch (target) {
    case "now.price":
      return d.now.price;
    case "wait.cost":
      return d.wait.cost !== null && !isEmptyTimingQuantity(d.wait.cost) ? d.wait.cost : null;
    case "drop.probability":
      return d.drop?.probability ?? null;
    case "drop.size":
      return d.drop?.size ?? null;
    case "rise.probability":
      return d.rise?.probability ?? null;
    case "rise.size":
      return d.rise?.size ?? null;
    case "unavailable.probability":
      return d.unavailable?.probability ?? null;
    case "unavailable.cost":
      return d.unavailable?.cost ?? null;
    case "plan_change.probability":
      return d.plan_change?.probability ?? null;
    case "plan_change.loss":
      return d.plan_change?.loss ?? null;
  }
}

/** The draft with the number at a place changed; the draft itself when that thing is not written. */
export function withTimingQuantity(
  d: TimingDraft,
  target: TimingTarget,
  change: (q: TimingQuantity) => TimingQuantity,
): TimingDraft {
  switch (target) {
    case "now.price":
      return { ...d, now: { ...d.now, price: change(d.now.price) } };
    case "wait.cost":
      return d.wait.cost === null ? d : { ...d, wait: { ...d.wait, cost: change(d.wait.cost) } };
    case "drop.probability":
      return d.drop === null ? d : { ...d, drop: { ...d.drop, probability: change(d.drop.probability) } };
    case "drop.size":
      return d.drop === null ? d : { ...d, drop: { ...d.drop, size: change(d.drop.size) } };
    case "rise.probability":
      return d.rise === null ? d : { ...d, rise: { ...d.rise, probability: change(d.rise.probability) } };
    case "rise.size":
      return d.rise === null ? d : { ...d, rise: { ...d.rise, size: change(d.rise.size) } };
    case "unavailable.probability":
      return d.unavailable === null
        ? d
        : { ...d, unavailable: { ...d.unavailable, probability: change(d.unavailable.probability) } };
    case "unavailable.cost":
      return d.unavailable === null ? d : { ...d, unavailable: { ...d.unavailable, cost: change(d.unavailable.cost) } };
    case "plan_change.probability":
      return d.plan_change === null
        ? d
        : { ...d, plan_change: { ...d.plan_change, probability: change(d.plan_change.probability) } };
    case "plan_change.loss":
      return d.plan_change === null ? d : { ...d, plan_change: { ...d.plan_change, loss: change(d.plan_change.loss) } };
  }
}

function valueIssue(path: string, q: TimingQuantity): Issue[] {
  const v = q.value;
  const missing = (x: Num) => x === null;
  if (v.kind === "exact") return missing(v.value) ? [{ path, message: zh.required }] : [];
  if (v.kind === "range") {
    if (missing(v.low) || missing(v.high)) return [{ path, message: zh.required }];
    return v.low! < v.high! ? [] : [{ path, message: zh.lowHigh }];
  }
  if (missing(v.low) || missing(v.mode) || missing(v.high)) return [{ path, message: zh.required }];
  if (!(v.low! < v.high!)) return [{ path, message: zh.lowHigh }];
  return v.low! <= v.mode! && v.mode! <= v.high! ? [] : [{ path, message: zh.modeOrder }];
}

// ---------- checking ----------

// The three chances that cannot overlap: rule 8 adds them up.
const PROBABILITIES = ["drop.probability", "rise.probability", "unavailable.probability"] as const;
// Every chance there is, the plan changing too: rule 7 holds each of them to 0..1.
const CHANCES = [...PROBABILITIES, "plan_change.probability"] as const;
const AMOUNTS = ["drop.size", "rise.size", "unavailable.cost", "plan_change.loss", "wait.cost"] as const;

/** Something that keeps the draft from being a decision yet, and where: design 5.6. */
export function timingIssues(d: TimingDraft): Issue[] {
  const out: Issue[] = [];
  if (!d.title.trim()) out.push({ path: "title", message: zh.titleRequired });
  const present = TIMING_TARGETS.flatMap((t) => {
    const q = timingQuantityAt(d, t);
    return q === null ? [] : [[t, q] as const];
  });
  for (const [target, q] of present) {
    out.push(...valueIssue(target, q));
    if (q.unit !== "" && q.unit !== d.unit) {
      out.push({ path: target, message: zh.timing.unitMismatch(d.unit) });
    }
  }
  // 3: the two ways are told apart by name, and the names are in the verdict.
  const now = d.now.name.trim();
  const wait = d.wait.name.trim();
  if (!now) out.push({ path: "now.name", message: zh.timing.nameBlank });
  if (!wait) out.push({ path: "wait.name", message: zh.timing.nameBlank });
  if (now && wait && now === wait) out.push({ path: "wait.name", message: zh.timing.namesSame });
  // 4: something has to be able to happen.
  if (d.drop === null && d.rise === null && d.unavailable === null && d.plan_change === null) {
    out.push({ path: "", message: zh.timing.noEvent });
  }
  // 6: no price, no question.
  const price = boundsOf(d.now.price.value);
  if (price !== null && !(price[0] > 0)) out.push({ path: "now.price", message: zh.timing.priceNotPositive });
  // 7: a chance is from 0 to 1.
  for (const target of CHANCES) {
    const q = timingQuantityAt(d, target);
    const b = q === null ? null : boundsOf(q.value);
    if (b !== null && !(b[0] >= 0 && b[1] <= 1)) out.push({ path: target, message: zh.timing.probabilityRange });
  }
  // 8: the three that cannot overlap cannot add up to more than everything.
  const sums = sumOfUpper(d);
  if (sums.total > 1 + PROBABILITY_SUM_TOLERANCE) {
    for (const target of sums.targets) {
      out.push({ path: target, message: zh.timing.probabilitySum(fmtRate(sums.total)), code: "probability_sum" });
    }
  }
  // 9: amounts and shares are not negative.
  for (const target of AMOUNTS) {
    const q = timingQuantityAt(d, target);
    const b = q === null ? null : boundsOf(q.value);
    if (b !== null && b[0] < 0) {
      out.push({ path: target, message: target === "drop.size" ? zh.timing.dropNotNegative : zh.timing.notNegative });
    }
  }
  // 10: a price cannot drop below nothing.
  if (d.drop !== null) {
    const size = boundsOf(d.drop.size.value);
    if (size !== null) {
      if (d.drop.relative) {
        if (size[1] > 1) out.push({ path: "drop.size", message: zh.timing.dropShareAboveOne });
      } else if (price !== null && size[1] > price[0]) {
        out.push({ path: "drop.size", message: zh.timing.dropAbovePrice });
      }
    }
  }
  return out;
}

/** Change the model's unit and clear per-quantity units so imported files never trap the editor. */
export function setTimingUnit(d: TimingDraft, unit: string): TimingDraft {
  let next: TimingDraft = { ...d, unit };
  for (const target of TIMING_TARGETS) {
    if (timingQuantityAt(next, target) !== null) {
      next = withTimingQuantity(next, target, (q) => (q.unit ? { ...q, unit: "" } : q));
    }
  }
  return next;
}

/** The three chances, upper end each, added in the engine's order; and which of them are written. */
function sumOfUpper(d: TimingDraft): { total: number; targets: (typeof PROBABILITIES)[number][] } {
  let total = 0;
  const targets: (typeof PROBABILITIES)[number][] = [];
  for (const target of PROBABILITIES) {
    const q = timingQuantityAt(d, target);
    if (q === null) continue;
    targets.push(target);
    const b = boundsOf(q.value);
    if (b !== null) total = total + b[1];
  }
  return { total, targets };
}

/** What waits for the person's confirmation: a number that came from a quote or an LLM. */
export function timingUnconfirmed(d: TimingDraft): TimingTarget[] {
  return TIMING_TARGETS.filter((t) => {
    const q = timingQuantityAt(d, t);
    return q !== null && (q.source.type === "quoted" || q.source.type === "llm_inferred") && !q.confirmed;
  });
}

/** The decision as the engine takes it, when the draft is one. */
export function toTimingModel(d: TimingDraft): TimingModel | null {
  return timingIssues(d).length > 0 ? null : (writeTiming(d) as unknown as TimingModel);
}

/** What the interface's checks say of a file: whether it is a decision, and where it is not. */
export function validateRawTiming(raw: unknown): { valid: boolean; places: string[] } {
  if (timingTooNew(raw) !== null) return { valid: false, places: ["schema_version"] };
  const damaged = timingDamage(raw);
  if (damaged.length > 0) return { valid: false, places: damaged.map((p) => p.path) };
  const found = timingIssues(normalizeTiming(raw));
  return { valid: found.length === 0, places: found.map((p) => p.path) };
}

// ---------- the bar of what may happen ----------

export interface OutcomeShares {
  drop: number;
  rise: number;
  unavailable: number;
  unchanged: number;
  /** The three chances, upper end each, added: it is what rule 8 holds under 1. */
  upperSum: number;
  /** The chances written are over what can be: the bar says so and the inputs are marked. */
  overLimit: boolean;
  /** Which of the three chances count. */
  targets: (typeof PROBABILITIES)[number][];
}

/** The four things that may happen if the plan stays, each by the average of what is written. */
export function outcomeShares(d: TimingDraft): OutcomeShares {
  const mean = (q: TimingQuantity | null) => (q === null ? 0 : (meanOf(q.value) ?? 0));
  const drop = mean(d.drop?.probability ?? null);
  const rise = mean(d.rise?.probability ?? null);
  const unavailable = mean(d.unavailable?.probability ?? null);
  const sums = sumOfUpper(d);
  return {
    drop: noNegativeZero(drop),
    rise: noNegativeZero(rise),
    unavailable: noNegativeZero(unavailable),
    unchanged: noNegativeZero(Math.max(0, 1 - (drop + rise + unavailable))),
    upperSum: sums.total,
    overLimit: sums.total > 1 + PROBABILITY_SUM_TOLERANCE,
    targets: sums.targets,
  };
}
