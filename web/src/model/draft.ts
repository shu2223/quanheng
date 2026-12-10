// The decision being edited: a decision file, version 2, whose numbers may still be missing.
// `normalize` turns any saved file into a structurally complete draft; `toModel` checks a draft
// and, if it is complete, returns the ChoiceModel the engine accepts.
//
// What a problem file suggested stays marked as a suggestion until the person confirms it or
// replaces it. Nothing here may turn such a mark into "the person's own" on its own: a mark
// that is missing or unreadable counts as waiting, exactly as in the engine.
import type { ChoiceModel, S } from "../api/client";
import { zh } from "../zh";

export type Num = number | null;
export type Kind = "exact" | "range" | "three_point";
export type Certainty = S["WeightSpec"]["certainty"];
export type Source = S["Quantity"]["source"];
export type State = S["SuggestedAnchor"]["state"];
export type Side = "bad" | "good";

export const SCHEMA_VERSION = 2;
/** The scale of a criterion with levels: the worst level scores 0, the best 10. */
export const LEVEL_BAD = 0;
export const LEVEL_GOOD = 10;
export const MIN_LEVELS = 2;
export const MAX_LEVELS = 7;

export type DraftValue =
  | { kind: "exact"; value: Num }
  | { kind: "range"; low: Num; high: Num }
  | { kind: "three_point"; low: Num; mode: Num; high: Num };

export interface DraftQuantity {
  value: DraftValue;
  unit: string;
  source: Source;
  confirmed: boolean;
  /** The level chosen, in a cell of a criterion with levels; null when scored directly. */
  level: string | null;
}

export interface QuoteSource {
  title: string;
  url: string | null;
  publisher: string;
  accessed: string;
}

export interface Basis {
  reason: string;
  quotes: { text: string; source: QuoteSource }[];
}

export interface ByUser {
  origin: "user";
}

/** A reference value a problem file suggested. `suggested` stays after the person changes it. */
export interface SuggestedAnchor {
  origin: "problem";
  suggested: number;
  basis: Basis;
  state: State;
}

/** An order of levels, worst first, that a problem file suggested. */
export interface SuggestedOrder {
  origin: "problem";
  suggested: string[];
  state: State;
}

/** null: the file had no readable mark. That is never read as "confirmed". */
export type AnchorOrigin = ByUser | SuggestedAnchor | null;
export type OrderOrigin = ByUser | SuggestedOrder | null;

export interface DraftLevel {
  id: string;
  label: string;
  score: number;
}

export interface DraftCriterion {
  id: string;
  name: string;
  unit: string;
  bad: Num;
  good: Num;
  cap_at_good: boolean;
  /** This criterion's id in the problem file, while its name and unit are still the file's. */
  from_problem: string | null;
  /** Where the two reference values came from; null on a criterion with levels. */
  anchors: { bad: AnchorOrigin; good: AnchorOrigin } | null;
  /** Worst first; null on a number criterion. */
  levels: DraftLevel[] | null;
  /** Where the order of the levels came from; always null on a number criterion. */
  level_order: OrderOrigin;
}

export interface DraftConstraint {
  criterion: string;
  op: "<=" | ">=";
  threshold: Num;
}

export interface DraftWeights {
  values: Record<string, Num>;
  certainty: Certainty;
  consistency_ratio: number | null;
  pairwise: S["PairwiseJudgment"][] | null;
  /** The person has set these weights; they are not the defaults. */
  set_by_user: boolean;
}

export interface Dependency {
  criteria: [string, string];
  note: string;
}

export interface Draft {
  kind: "choice";
  schema_version: 2;
  title: string;
  description: string;
  /** The problem file this decision was built from. A reference only: the file may be gone. */
  problem: S["ProblemRef"] | null;
  options: S["Option"][];
  criteria: DraftCriterion[];
  constraints: DraftConstraint[];
  dependencies: Dependency[];
  scores: Record<string, Record<string, DraftQuantity>>;
  weights: DraftWeights;
}

/** Something that keeps the draft from being a decision yet, and where. */
export interface Issue {
  path: string; // e.g. "scores.a.rent", "criteria.rent.good", "title"
  message: string;
  code?: string;
}

export const DEFAULT_WEIGHT = 50;

// ---------- reading saved files ----------

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

const MAX_ABS_NUMBER = 1e15;
const MAX_OPTIONS = 50;
const MAX_CRITERIA = 20;

function num(x: unknown): Num {
  return typeof x === "number" && Number.isFinite(x) && Math.abs(x) <= MAX_ABS_NUMBER ? x : null;
}

function str(x: unknown, fallback = ""): string {
  return typeof x === "string" ? x : fallback;
}

/** The value a record holds under a key itself. Ids come from files, and "constructor" or
 * "__proto__" are valid ids: what an object inherits must never be read as file content. */
function own(record: Record<string, unknown>, key: string): unknown {
  return Object.prototype.hasOwnProperty.call(record, key) ? record[key] : undefined;
}

/** A record with these entries. Unlike `record[key] = value`, it holds any key as its own,
 * "__proto__" included. */
export function recordOf<T>(entries: Iterable<readonly [string, T]>): Record<string, T> {
  return Object.fromEntries(entries) as Record<string, T>;
}

/**
 * The version a saved file says it is, when this interface does not know that version yet.
 * Such a file must not be opened for editing: saving it would drop whatever the newer
 * version added.
 */
export function tooNew(raw: unknown): number | null {
  const version = isRecord(raw) ? raw.schema_version : undefined;
  return typeof version === "number" && version > SCHEMA_VERSION ? version : null;
}

// ---------- files this interface does not open ----------

const SOURCE_TYPES: readonly unknown[] = ["user_input", "quoted", "llm_inferred", "imported"];
const LATER_CRITERION_FIELDS = ["from_problem", "anchors", "levels", "level_order"] as const;

function present(x: unknown): boolean {
  return x !== undefined && x !== null;
}

function levelsReadable(x: unknown): x is { id: string; score: number }[] {
  if (!Array.isArray(x) || x.length < MIN_LEVELS || x.length > MAX_LEVELS) return false;
  const seen = new Set<string>();
  let last = LEVEL_BAD;
  for (const [i, level] of x.entries()) {
    if (!isRecord(level) || typeof level.id !== "string" || !ID.test(level.id) || seen.has(level.id)) return false;
    const score = num(level.score);
    if (score === null || score < last) return false;
    if ((i === 0 && score !== LEVEL_BAD) || (i === x.length - 1 && score !== LEVEL_GOOD)) return false;
    seen.add(level.id);
    last = score;
  }
  return true;
}

/**
 * What in a saved file this interface cannot read faithfully, and where. A file with any such
 * place is not opened for editing. `normalize` reads generously, which is right for a draft
 * that is merely unfinished; but where a file says something about where a value came from, or
 * about levels, and says it in a way that cannot be read, a generous reading would decide on
 * the person's behalf what they have confirmed, and the next save would write that guess down.
 *
 * Empty for every file this interface or the service has written.
 */
export function damage(raw: unknown): Issue[] {
  if (!isRecord(raw)) return [{ path: "", message: zh.damage.notObject }];
  const out: Issue[] = [];
  const add = (path: string, message: string) => out.push({ path, message });
  const version = raw.schema_version;
  if (version !== undefined && version !== 1 && version !== SCHEMA_VERSION) add("schema_version", zh.damage.version);
  const second = version === SCHEMA_VERSION;
  // Fields that only version 2 has, in a file that does not say it is version 2. Read as
  // version 1, every reference value in it would count as the person's own.
  const later = (path: string, x: unknown) => {
    if (!second && present(x)) add(path, zh.damage.laterField);
  };

  later("problem", raw.problem);
  const hasProblem = readProblemRef(raw.problem) !== null;
  if (second && present(raw.problem) && !hasProblem) add("problem", zh.damage.problemRef);

  const levelIds = new Map<string, Set<string> | null>(); // per criterion; null: a number criterion
  for (const [i, c] of (Array.isArray(raw.criteria) ? raw.criteria : []).entries()) {
    if (!isRecord(c)) continue;
    const at = `criteria.${typeof c.id === "string" ? c.id : i}`;
    for (const field of LATER_CRITERION_FIELDS) later(`${at}.${field}`, c[field]);
    const levelled = present(c.levels);
    if (typeof c.id === "string") {
      const ids = levelsReadable(c.levels) ? new Set(c.levels.map((l) => l.id)) : new Set<string>();
      levelIds.set(c.id, levelled ? ids : null);
    }
    if (!second) continue;
    if (present(c.from_problem) && (typeof c.from_problem !== "string" || !hasProblem)) {
      add(`${at}.from_problem`, zh.damage.fromProblem);
    }
    if (levelled) {
      if (!levelsReadable(c.levels)) add(`${at}.levels`, zh.damage.levels);
      if (present(c.anchors)) add(`${at}.anchors`, zh.damage.anchorsOnLevels);
    } else if (present(c.level_order)) add(`${at}.level_order`, zh.damage.orderOnNumbers);
  }

  for (const [o, row] of Object.entries(isRecord(raw.scores) ? raw.scores : {})) {
    if (!isRecord(row)) continue;
    for (const [c, cell] of Object.entries(row)) {
      if (!isRecord(cell)) continue;
      const at = `scores.${o}.${c}`;
      // A source this interface does not know cannot be shown, so it cannot be confirmed.
      if (present(cell.source) && !(isRecord(cell.source) && SOURCE_TYPES.includes(cell.source.type))) {
        add(`${at}.source`, zh.damage.source);
      }
      later(`${at}.level`, cell.level);
      if (second && present(cell.level)) {
        const known = typeof cell.level === "string" && (levelIds.get(c)?.has(cell.level) ?? false);
        if (!known) add(`${at}.level`, zh.damage.cellLevel);
      }
    }
  }

  for (const [i, k] of (Array.isArray(raw.constraints) ? raw.constraints : []).entries()) {
    if (isRecord(k) && typeof k.criterion === "string" && present(levelIds.get(k.criterion))) {
      add(`constraints.${i}`, zh.damage.constraintOnLevels);
    }
  }

  if (!second) {
    if (Array.isArray(raw.dependencies) ? raw.dependencies.length > 0 : present(raw.dependencies)) {
      add("dependencies", zh.damage.laterField);
    }
    if (isRecord(raw.weights)) later("weights.set_by_user", raw.weights.set_by_user);
    return out;
  }
  if (present(raw.dependencies) && !Array.isArray(raw.dependencies)) add("dependencies", zh.damage.dependency);
  for (const [i, dep] of (Array.isArray(raw.dependencies) ? raw.dependencies : []).entries()) {
    const pair = isRecord(dep) && Array.isArray(dep.criteria) ? (dep.criteria as unknown[]) : [];
    const [a, b] = pair;
    const readable =
      pair.length === 2 && typeof a === "string" && typeof b === "string" && a !== b && levelIds.has(a) && levelIds.has(b);
    if (!readable) add(`dependencies.${i}`, zh.damage.dependency);
  }
  return out;
}

export function emptyValue(kind: Kind): DraftValue {
  if (kind === "exact") return { kind, value: null };
  if (kind === "range") return { kind, low: null, high: null };
  return { kind, low: null, mode: null, high: null };
}

export function emptyQuantity(unit = ""): DraftQuantity {
  return { value: emptyValue("exact"), unit, source: { type: "user_input" }, confirmed: false, level: null };
}

function readValue(x: unknown): DraftValue {
  if (!isRecord(x)) return emptyValue("exact");
  if (x.kind === "range") return { kind: "range", low: num(x.low), high: num(x.high) };
  if (x.kind === "three_point") {
    return { kind: "three_point", low: num(x.low), mode: num(x.mode), high: num(x.high) };
  }
  return { kind: "exact", value: num(x.value) };
}

function readSource(x: unknown): Source {
  if (isRecord(x)) {
    if (x.type === "quoted") return { type: "quoted", quote: str(x.quote) };
    if (x.type === "llm_inferred") return { type: "llm_inferred", reason: str(x.reason) };
    if (x.type === "imported") {
      return { type: "imported", file: str(x.file), location: str(x.location) };
    }
  }
  return { type: "user_input" };
}

/** A score cell, accepting the shorthand of hand-written files: 5, [4, 6], [4, 5, 7]. */
export function readQuantity(x: unknown, unit: string): DraftQuantity {
  if (typeof x === "number") {
    return { ...emptyQuantity(unit), value: { kind: "exact", value: num(x) } };
  }
  if (Array.isArray(x)) {
    const [a, b, c] = x.map(num);
    if (x.length === 2) return { ...emptyQuantity(unit), value: { kind: "range", low: a ?? null, high: b ?? null } };
    if (x.length === 3) {
      return {
        ...emptyQuantity(unit),
        value: { kind: "three_point", low: a ?? null, mode: b ?? null, high: c ?? null },
      };
    }
    return emptyQuantity(unit);
  }
  if (!isRecord(x)) return emptyQuantity(unit);
  return {
    value: readValue(x.value),
    unit: typeof x.unit === "string" ? x.unit : unit,
    source: readSource(x.source),
    confirmed: x.confirmed === true,
    level: typeof x.level === "string" ? x.level : null,
  };
}

const ID = /^[A-Za-z0-9_-]+$/;
const STATES: readonly unknown[] = ["unconfirmed", "confirmed", "changed"];
const BY_USER: ByUser = { origin: "user" };

function readState(x: unknown): State | null {
  return STATES.includes(x) ? (x as State) : null;
}

function readBasis(x: unknown): Basis | null {
  if (!isRecord(x) || typeof x.reason !== "string") return null;
  const quotes: Basis["quotes"] = [];
  for (const q of Array.isArray(x.quotes) ? x.quotes : []) {
    if (!isRecord(q) || !isRecord(q.source)) return null;
    quotes.push({
      text: str(q.text),
      source: {
        title: str(q.source.title),
        url: typeof q.source.url === "string" ? q.source.url : null,
        publisher: str(q.source.publisher),
        accessed: str(q.source.accessed),
      },
    });
  }
  return { reason: x.reason, quotes };
}

/** A mark as it stands in the file, or null when it is missing or cannot be read. */
function readAnchorOrigin(x: unknown): AnchorOrigin {
  if (!isRecord(x)) return null;
  // "The person's own" says nothing else. With anything else beside it the mark contradicts
  // itself, and a mark that cannot be read waits.
  if (x.origin === "user") return Object.keys(x).length === 1 ? { origin: "user" } : null;
  const suggested = num(x.suggested);
  const basis = readBasis(x.basis);
  const state = readState(x.state);
  if (x.origin !== "problem" || suggested === null || basis === null || state === null) return null;
  return { origin: "problem", suggested, basis, state };
}

function readOrderOrigin(x: unknown): OrderOrigin {
  if (!isRecord(x)) return null;
  if (x.origin === "user") return Object.keys(x).length === 1 ? { origin: "user" } : null;
  const state = readState(x.state);
  const suggested = Array.isArray(x.suggested) ? x.suggested : null;
  if (x.origin !== "problem" || state === null || suggested === null) return null;
  if (!suggested.every((id): id is string => typeof id === "string")) return null;
  return { origin: "problem", suggested: [...suggested], state };
}

function readLevels(x: unknown[]): DraftLevel[] {
  const levels: DraftLevel[] = [];
  for (const level of x) {
    if (!isRecord(level) || typeof level.id !== "string" || !ID.test(level.id)) continue;
    if (levels.some((l) => l.id === level.id)) continue;
    levels.push({ id: level.id, label: str(level.label), score: num(level.score) ?? Number.NaN });
  }
  return levels;
}

function readProblemRef(x: unknown): S["ProblemRef"] | null {
  if (!isRecord(x)) return null;
  const { id, version, hash, title } = x;
  if (typeof id !== "string" || typeof hash !== "string" || typeof title !== "string") return null;
  if (typeof version !== "number" || !Number.isInteger(version)) return null;
  return { id, version, hash, title };
}

export function newId(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  for (let n = 1; ; n++) {
    const id = `${prefix}${n}`;
    if (!used.has(id)) return id;
  }
}

function readCriterion(c: Record<string, unknown>, id: string, legacy: boolean, hasProblem: boolean): DraftCriterion {
  const from_problem = hasProblem && typeof c.from_problem === "string" ? c.from_problem : null;
  const common = { id, name: str(c.name), cap_at_good: c.cap_at_good === true, from_problem };
  if (Array.isArray(c.levels)) {
    return {
      ...common,
      unit: str(c.unit),
      bad: LEVEL_BAD,
      good: LEVEL_GOOD,
      anchors: null,
      levels: readLevels(c.levels),
      level_order: readOrderOrigin(c.level_order),
    };
  }
  // In a version 1 file every reference value is the person's own: that is what version 1
  // means. In a version 2 file a mark that is not there stays missing.
  const anchors = isRecord(c.anchors)
    ? { bad: readAnchorOrigin(c.anchors.bad), good: readAnchorOrigin(c.anchors.good) }
    : legacy
      ? { bad: BY_USER, good: BY_USER }
      : { bad: null, good: null };
  return { ...common, unit: str(c.unit), bad: num(c.bad), good: num(c.good), anchors, levels: null, level_order: null };
}

/** Any JSON object → a complete draft: every option has a cell for every criterion. */
export function normalize(raw: unknown): Draft {
  const data = isRecord(raw) ? raw : {};
  const legacy = data.schema_version !== SCHEMA_VERSION;
  const problem = readProblemRef(data.problem);
  const options: S["Option"][] = [];
  for (const o of Array.isArray(data.options) ? data.options : []) {
    if (!isRecord(o)) continue;
    const id = typeof o.id === "string" && ID.test(o.id) ? o.id : newId("o", options.map((x) => x.id));
    if (options.some((x) => x.id === id)) continue;
    options.push({ id, name: str(o.name), note: str(o.note) });
  }
  const criteria: DraftCriterion[] = [];
  for (const c of Array.isArray(data.criteria) ? data.criteria : []) {
    if (!isRecord(c)) continue;
    const id = typeof c.id === "string" && ID.test(c.id) ? c.id : newId("c", criteria.map((x) => x.id));
    if (criteria.some((x) => x.id === id)) continue;
    criteria.push(readCriterion(c, id, legacy, problem !== null));
  }
  const rawScores = isRecord(data.scores) ? data.scores : {};
  const scores: Draft["scores"] = recordOf(
    options.map((o) => {
      const rawRow = own(rawScores, o.id);
      const row = isRecord(rawRow) ? rawRow : {};
      const cells = criteria.map((c) => {
        const q = readQuantity(own(row, c.id), c.unit);
        // A level the criterion does not have says nothing; the number in the cell stays.
        const known = q.level !== null && (c.levels?.some((l) => l.id === q.level) ?? false);
        return [c.id, known ? q : { ...q, level: null }] as const;
      });
      return [o.id, recordOf(cells)] as const;
    }),
  );
  const numeric = new Set(criteria.filter((c) => c.levels === null).map((c) => c.id));
  const constraints: DraftConstraint[] = [];
  for (const k of Array.isArray(data.constraints) ? data.constraints : []) {
    // A constraint needs a number criterion to stand on.
    if (!isRecord(k) || typeof k.criterion !== "string" || !numeric.has(k.criterion)) continue;
    constraints.push({ criterion: k.criterion, op: k.op === ">=" ? ">=" : "<=", threshold: num(k.threshold) });
  }
  const dependencies: Dependency[] = [];
  for (const dep of Array.isArray(data.dependencies) ? data.dependencies : []) {
    if (!isRecord(dep) || !Array.isArray(dep.criteria) || dep.criteria.length !== 2) continue;
    const [a, b] = dep.criteria as unknown[];
    if (typeof a !== "string" || typeof b !== "string" || a === b) continue;
    if (!criteria.some((c) => c.id === a) || !criteria.some((c) => c.id === b)) continue;
    dependencies.push({ criteria: [a, b], note: str(dep.note) });
  }
  const w = isRecord(data.weights) ? data.weights : {};
  const rawValues = isRecord(w.values) ? w.values : {};
  const values: Record<string, Num> = recordOf(
    criteria.map((c) => {
      const weight = own(rawValues, c.id);
      return [c.id, weight === undefined ? DEFAULT_WEIGHT : num(weight)] as const;
    }),
  );
  const certainty: Certainty =
    w.certainty === "fixed" || w.certainty === "high" || w.certainty === "low" ? w.certainty : "medium";
  const pairwise = Array.isArray(w.pairwise)
    ? w.pairwise.filter(
        (j): j is S["PairwiseJudgment"] =>
          isRecord(j) && typeof j.a === "string" && typeof j.b === "string" && typeof j.ratio === "number",
      )
    : null;
  return {
    kind: "choice",
    schema_version: SCHEMA_VERSION,
    title: str(data.title),
    description: str(data.description),
    problem,
    options,
    criteria,
    constraints,
    dependencies,
    scores,
    weights: {
      values,
      certainty,
      consistency_ratio: typeof w.consistency_ratio === "number" ? w.consistency_ratio : null,
      pairwise,
      set_by_user: w.set_by_user === true,
    },
  };
}

export function blankDraft(): Draft {
  return normalize({
    title: "",
    options: [
      { id: "o1", name: "" },
      { id: "o2", name: "" },
    ],
    criteria: [{ id: "c1", name: "", unit: "", bad: null, good: null }],
  });
}

// ---------- what waits for confirmation ----------

function sameOrder(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((x, i) => x === b[i]);
}

/**
 * Whether a reference value still waits for the person. A mark that is missing waits; so does
 * one that says "confirmed" about a value other than the suggested one.
 */
export function anchorWaiting(c: DraftCriterion, side: Side): boolean {
  if (c.levels !== null) return false;
  const origin = c.anchors?.[side] ?? null;
  if (origin === null) return true;
  if (origin.origin === "user" || origin.state === "changed") return false;
  return origin.state === "unconfirmed" || c[side] !== origin.suggested;
}

/** Whether the order of a criterion's levels still waits for the person. */
export function orderWaiting(c: DraftCriterion): boolean {
  if (c.levels === null) return false;
  const origin = c.level_order;
  if (origin === null) return true;
  if (origin.origin === "user" || origin.state === "changed") return false;
  return (
    origin.state === "unconfirmed" ||
    !sameOrder(
      c.levels.map((l) => l.id),
      origin.suggested,
    )
  );
}

/**
 * Everything the engine will refuse to compute with until the person has confirmed it, in the
 * engine's order: per criterion its reference values or its order of levels, then the cells
 * whose value passed through an LLM.
 */
export function unconfirmed(d: Draft): string[] {
  const out: string[] = [];
  for (const c of d.criteria) {
    if (c.levels === null) {
      for (const side of ["bad", "good"] as const) {
        if (anchorWaiting(c, side)) out.push(`criteria.${c.id}.${side}`);
      }
    } else if (orderWaiting(c)) out.push(`criteria.${c.id}.level_order`);
  }
  for (const o of d.options) {
    for (const c of d.criteria) {
      const q = d.scores[o.id]![c.id]!;
      if ((q.source.type === "quoted" || q.source.type === "llm_inferred") && !q.confirmed) {
        out.push(`scores.${o.id}.${c.id}`);
      }
    }
  }
  return out;
}

// ---------- checking ----------

function quantityIssues(path: string, q: DraftQuantity): Issue[] {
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

function levelsValid(levels: DraftLevel[]): boolean {
  if (levels.length < MIN_LEVELS || levels.length > MAX_LEVELS) return false;
  if (levels[0]!.score !== LEVEL_BAD || levels[levels.length - 1]!.score !== LEVEL_GOOD) return false;
  return levels.every((l, i) => Number.isFinite(l.score) && (i === 0 || l.score >= levels[i - 1]!.score));
}

function cellIssues(path: string, c: DraftCriterion, q: DraftQuantity): Issue[] {
  if (q.level === null) return quantityIssues(path, q);
  // A cell that names a level holds exactly that level's score, as the person's own input.
  const level = c.levels?.find((l) => l.id === q.level);
  const agrees =
    level !== undefined && q.value.kind === "exact" && q.value.value === level.score && q.source.type === "user_input";
  return agrees ? [] : [{ path, message: zh.levelMismatch }];
}

export function issues(d: Draft): Issue[] {
  const out: Issue[] = [];
  if (!d.title.trim()) out.push({ path: "title", message: zh.titleRequired });
  if (d.options.length < 2) out.push({ path: "options", message: zh.atLeastTwoOptions });
  else if (d.options.length > MAX_OPTIONS) out.push({ path: "options", message: zh.tooManyOptions });
  d.options.forEach((o) => {
    if (!o.name.trim()) out.push({ path: `options.${o.id}`, message: zh.nameRequired });
  });
  if (d.criteria.length < 1) out.push({ path: "criteria", message: zh.atLeastOneCriterion });
  else if (d.criteria.length > MAX_CRITERIA) out.push({ path: "criteria", message: zh.tooManyCriteria });
  for (const c of d.criteria) {
    if (!c.name.trim()) out.push({ path: `criteria.${c.id}.name`, message: zh.nameRequired });
    if (c.levels !== null) {
      if (!levelsValid(c.levels)) out.push({ path: `criteria.${c.id}.levels`, message: zh.levelsBroken });
    } else {
      if (c.bad === null) out.push({ path: `criteria.${c.id}.bad`, message: zh.required });
      if (c.good === null) out.push({ path: `criteria.${c.id}.good`, message: zh.required });
      if (c.bad !== null && c.good !== null && c.bad === c.good) {
        out.push({ path: `criteria.${c.id}.good`, message: zh.anchorsEqual });
      }
    }
    for (const o of d.options) {
      out.push(...cellIssues(`scores.${o.id}.${c.id}`, c, d.scores[o.id]![c.id]!));
    }
  }
  d.constraints.forEach((k, i) => {
    if (k.threshold === null) out.push({ path: `constraints.${i}`, message: zh.required });
  });
  const ws = d.criteria.map((c) => d.weights.values[c.id] ?? null);
  if (ws.some((w) => w === null)) out.push({ path: "weights", message: zh.required });
  else if (ws.some((w) => w! < 0)) out.push({ path: "weights", message: zh.weightNegative });
  else if (d.criteria.length > 0 && ws.reduce<number>((a, w) => a + w!, 0) <= 0) {
    out.push({ path: "weights", message: zh.weightsZero });
  }
  return out;
}

function value(v: DraftValue): S["Quantity"]["value"] {
  if (v.kind === "exact") return { kind: "exact", value: v.value! };
  if (v.kind === "range") return { kind: "range", low: v.low!, high: v.high! };
  return { kind: "three_point", low: v.low!, mode: v.mode!, high: v.high! };
}

function criterionOf(c: DraftCriterion): S["Criterion"] | null {
  const common = { id: c.id, name: c.name.trim(), unit: c.unit, cap_at_good: c.cap_at_good, from_problem: c.from_problem };
  if (c.levels !== null) {
    if (c.level_order === null) return null;
    return { ...common, bad: LEVEL_BAD, good: LEVEL_GOOD, anchors: null, levels: c.levels, level_order: c.level_order };
  }
  if (!c.anchors || c.anchors.bad === null || c.anchors.good === null) return null;
  return {
    ...common,
    bad: c.bad!,
    good: c.good!,
    anchors: { bad: c.anchors.bad, good: c.anchors.good },
    levels: null,
    level_order: null,
  };
}

/**
 * The engine's model: a decision file, version 2, with every mark as the draft holds it.
 * Null while the draft still has issues, or while a mark is missing. A model that still has
 * something unconfirmed is returned as it is; the engine refuses to compute with it.
 */
export function toModel(d: Draft): ChoiceModel | null {
  if (issues(d).length > 0) return null;
  const criteria: S["Criterion"][] = [];
  for (const c of d.criteria) {
    const criterion = criterionOf(c);
    if (criterion === null) return null;
    criteria.push(criterion);
  }
  const scores: ChoiceModel["scores"] = recordOf(
    d.options.map((o) => {
      const cells = d.criteria.map((c) => {
        const q = d.scores[o.id]![c.id]!;
        const cell = { value: value(q.value), unit: c.unit, source: q.source, confirmed: q.confirmed, level: q.level };
        return [c.id, cell] as const;
      });
      return [o.id, recordOf(cells)] as const;
    }),
  );
  const values = recordOf(d.criteria.map((c) => [c.id, d.weights.values[c.id]!] as const));
  return {
    kind: "choice",
    schema_version: SCHEMA_VERSION,
    title: d.title.trim(),
    description: d.description,
    problem: d.problem,
    options: d.options.map((o) => ({ id: o.id, name: o.name.trim(), note: o.note })),
    criteria,
    constraints: d.constraints.map((k) => ({ criterion: k.criterion, op: k.op, threshold: k.threshold! })),
    dependencies: d.dependencies,
    scores,
    weights: {
      values,
      certainty: d.weights.certainty,
      consistency_ratio: d.weights.consistency_ratio,
      pairwise: d.weights.pairwise,
      set_by_user: d.weights.set_by_user,
    },
  };
}

// ---------- edits that keep the draft complete ----------

function mapCriterion(d: Draft, id: string, change: (c: DraftCriterion) => DraftCriterion): Draft {
  return { ...d, criteria: d.criteria.map((c) => (c.id === id ? change(c) : c)) };
}

export function addOption(d: Draft): Draft {
  const id = newId("o", d.options.map((o) => o.id));
  const row = recordOf(d.criteria.map((c) => [c.id, emptyQuantity(c.unit)] as const));
  return { ...d, options: [...d.options, { id, name: "", note: "" }], scores: { ...d.scores, [id]: row } };
}

export function removeOption(d: Draft, id: string): Draft {
  const scores = { ...d.scores };
  delete scores[id];
  return { ...d, options: d.options.filter((o) => o.id !== id), scores };
}

/** A new number criterion of the person's own. */
export function addCriterion(d: Draft): Draft {
  const id = newId("c", d.criteria.map((c) => c.id));
  const scores: Draft["scores"] = recordOf(
    d.options.map((o) => [o.id, { ...d.scores[o.id], [id]: emptyQuantity() }] as const),
  );
  const criterion: DraftCriterion = {
    id,
    name: "",
    unit: "",
    bad: null,
    good: null,
    cap_at_good: false,
    from_problem: null,
    anchors: { bad: BY_USER, good: BY_USER },
    levels: null,
    level_order: null,
  };
  return {
    ...d,
    criteria: [...d.criteria, criterion],
    scores,
    weights: { ...d.weights, values: { ...d.weights.values, [id]: DEFAULT_WEIGHT }, pairwise: null },
  };
}

/** Remove a criterion with everything that names it: its cells, weight, constraints, notes. */
export function removeCriterion(d: Draft, id: string): Draft {
  const scores: Draft["scores"] = recordOf(
    d.options.map((o) => {
      const row = { ...d.scores[o.id] };
      delete row[id];
      return [o.id, row] as const;
    }),
  );
  const values = { ...d.weights.values };
  delete values[id];
  return {
    ...d,
    criteria: d.criteria.filter((c) => c.id !== id),
    constraints: d.constraints.filter((k) => k.criterion !== id),
    dependencies: d.dependencies.filter((dep) => !dep.criteria.includes(id)),
    scores,
    weights: { ...d.weights, values, pairwise: null },
  };
}

/**
 * Rename a criterion, or change its unit. A criterion that came from a problem file becomes
 * the person's own with that: the file's definition was written for the name and unit it gave.
 * Given `original`, the name and unit the file gave, a criterion that is back at exactly those
 * stands for the file's criterion again, so a slip of the keyboard can be undone.
 */
export function setCriterionText(
  d: Draft,
  id: string,
  patch: { name?: string; unit?: string },
  original?: { id: string; name: string; unit: string } | null,
): Draft {
  return mapCriterion(d, id, (c) => {
    const next = { ...c, ...patch };
    const changed = next.name !== c.name || next.unit !== c.unit;
    if (!changed) return c;
    const back = original != null && next.name === original.name && next.unit === original.unit;
    return { ...next, from_problem: back ? original.id : null };
  });
}

export function setCell(d: Draft, option: string, criterion: string, q: DraftQuantity): Draft {
  return { ...d, scores: { ...d.scores, [option]: { ...d.scores[option], [criterion]: q } } };
}

// ---------- reference values ----------

function anchorAfterEdit(origin: AnchorOrigin, before: Num, value: Num): AnchorOrigin {
  // A value typed over a missing mark does not settle it; only confirming does.
  if (origin === null || origin.origin === "user") return origin;
  if (value !== origin.suggested) return { ...origin, state: "changed" };
  // Back at the suggested number. It stays confirmed only if it was confirmed and never left
  // that number; otherwise it waits again: typing must never count as a confirmation, not
  // after an undo and not over a mark that said "confirmed" about some other value.
  const stood = origin.state === "confirmed" && before === origin.suggested;
  return { ...origin, state: stood ? "confirmed" : "unconfirmed" };
}

/** Type a reference value. One that differs from the suggestion becomes the person's own. */
export function setAnchor(d: Draft, id: string, side: Side, value: Num): Draft {
  return mapCriterion(d, id, (c) => {
    if (c.levels !== null || c.anchors === null) return c; // the scale of levels is fixed
    return { ...c, [side]: value, anchors: { ...c.anchors, [side]: anchorAfterEdit(c.anchors[side], c[side], value) } };
  });
}

function confirmedAnchor(c: DraftCriterion, side: Side): AnchorOrigin {
  const origin = c.anchors?.[side] ?? null;
  if (origin === null) return BY_USER; // the person vouches for a value that had no mark
  if (origin.origin === "user" || !anchorWaiting(c, side)) return origin;
  return { ...origin, state: c[side] === origin.suggested ? "confirmed" : "changed" };
}

/** Confirm one reference value. The other one of the criterion is left as it is. */
export function confirmAnchor(d: Draft, id: string, side: Side): Draft {
  return mapCriterion(d, id, (c) => {
    if (c.levels !== null || c[side] === null) return c;
    return { ...c, anchors: { bad: c.anchors?.bad ?? null, good: c.anchors?.good ?? null, [side]: confirmedAnchor(c, side) } };
  });
}

/** Confirm the reference values of one criterion that still wait. Never more than one criterion. */
export function confirmAnchors(d: Draft, id: string): Draft {
  return confirmAnchor(confirmAnchor(d, id, "bad"), id, "good");
}

// ---------- levels ----------

/** Cells that hold a level always carry that level's score. */
function followLevels(d: Draft, c: DraftCriterion): Draft {
  if (c.levels === null) return d;
  const scoreOf = new Map(c.levels.map((l) => [l.id, l.score]));
  const scores: Draft["scores"] = recordOf(
    d.options.map((o) => {
      const q = d.scores[o.id]![c.id]!;
      const score = q.level === null ? undefined : scoreOf.get(q.level);
      const row: Record<string, DraftQuantity> =
        score === undefined
          ? d.scores[o.id]!
          : { ...d.scores[o.id], [c.id]: { ...q, value: { kind: "exact", value: score } } };
      return [o.id, row] as const;
    }),
  );
  return { ...d, scores };
}

function withLevels(d: Draft, id: string, change: (c: DraftCriterion, levels: DraftLevel[]) => DraftCriterion): Draft {
  const next = mapCriterion(d, id, (c) => (c.levels === null ? c : change(c, c.levels)));
  const criterion = next.criteria.find((c) => c.id === id);
  return criterion ? followLevels(next, criterion) : next;
}

export function confirmOrder(d: Draft, id: string): Draft {
  return mapCriterion(d, id, (c) => {
    if (c.levels === null || !orderWaiting(c)) return c;
    const origin = c.level_order;
    if (origin === null || origin.origin === "user") return { ...c, level_order: BY_USER };
    const same = sameOrder(
      c.levels.map((l) => l.id),
      origin.suggested,
    );
    return { ...c, level_order: { ...origin, state: same ? "confirmed" : "changed" } };
  });
}

/**
 * Move a level one place towards "worse" (-1) or "better" (+1). The scores stay with the
 * places: the first is still 0 and the last still 10, and the levels trade them.
 */
export function moveLevel(d: Draft, id: string, levelId: string, by: -1 | 1): Draft {
  return withLevels(d, id, (c, levels) => {
    const from = levels.findIndex((l) => l.id === levelId);
    const to = from + by;
    if (from < 0 || to < 0 || to >= levels.length) return c;
    const order = levels.map((l) => ({ id: l.id, label: l.label }));
    [order[from], order[to]] = [order[to]!, order[from]!];
    const moved = order.map((l, i) => ({ ...l, score: levels[i]!.score }));
    const origin = c.level_order;
    if (origin === null || origin.origin === "user") return { ...c, levels: moved };
    const back = sameOrder(
      moved.map((l) => l.id),
      origin.suggested,
    );
    // Back in the suggested order it waits again, as a reference value typed back does.
    return { ...c, levels: moved, level_order: { ...origin, state: back ? "unconfirmed" : "changed" } };
  });
}

/**
 * Set the score of a level in between. It is kept between its neighbours, so the scores never
 * fall from worse to better; the worst and the best level are the scale and do not move.
 */
export function setLevelScore(d: Draft, id: string, levelId: string, score: number): Draft {
  return withLevels(d, id, (c, levels) => {
    const i = levels.findIndex((l) => l.id === levelId);
    if (i <= 0 || i >= levels.length - 1 || !Number.isFinite(score)) return c;
    const clamped = Math.min(Math.max(score, levels[i - 1]!.score), levels[i + 1]!.score);
    return { ...c, levels: levels.map((l, j) => (j === i ? { ...l, score: clamped } : l)) };
  });
}

/** Choose a level for a cell: the cell then holds that level's score. */
export function chooseLevel(d: Draft, option: string, criterion: string, levelId: string): Draft {
  const level = d.criteria.find((c) => c.id === criterion)?.levels?.find((l) => l.id === levelId);
  const q = d.scores[option]?.[criterion];
  if (!level || !q) return d;
  return setCell(d, option, criterion, {
    value: { kind: "exact", value: level.score },
    unit: q.unit,
    source: { type: "user_input" },
    confirmed: false,
    level: level.id,
  });
}

/** Score a cell directly instead: it keeps its number and no longer names a level. */
export function scoreDirectly(d: Draft, option: string, criterion: string): Draft {
  const q = d.scores[option]?.[criterion];
  return q && q.level !== null ? setCell(d, option, criterion, { ...q, level: null }) : d;
}

// ---------- weights ----------

/** A change to the weights that the person made. */
export function setWeightsByUser(d: Draft, patch: Partial<Omit<DraftWeights, "set_by_user">>): Draft {
  return { ...d, weights: { ...d.weights, ...patch, set_by_user: true } };
}

/**
 * New weights after a reference value moved: the same preference in new units. This is a
 * conversion, not the person setting weights, so `set_by_user` stays as it was.
 */
export function rescaleWeights(d: Draft, values: Record<string, number>): Draft {
  const ids = d.criteria.map((c) => c.id);
  const answered = (id: string) => typeof own(values, id) === "number";
  // The pairwise judgments were made in the old units and are dropped; the consistency ratio
  // stays, because it widens the weights' spread and a conversion must not change a verdict.
  const settled = { pairwise: null };
  if (ids.length === Object.keys(values).length && ids.every(answered)) {
    return { ...d, weights: { ...d.weights, ...settled, values: recordOf(ids.map((id) => [id, values[id]!] as const)) } };
  }
  // The answer was worked out for other criteria than the draft has now: one was added or
  // removed while the request was under way. The criteria it does cover keep the share of
  // the whole they hold now and take the new proportions among themselves; the others keep
  // their weights.
  const common = ids.filter((id) => answered(id) && typeof d.weights.values[id] === "number");
  const held = common.reduce((sum, id) => sum + d.weights.values[id]!, 0);
  const given = common.reduce((sum, id) => sum + values[id]!, 0);
  if (common.length === 0 || !(held > 0) || !(given > 0)) return d;
  const merged = recordOf(
    ids.map((id) => [id, common.includes(id) ? (values[id]! * held) / given : (d.weights.values[id] ?? null)] as const),
  );
  return { ...d, weights: { ...d.weights, ...settled, values: merged } };
}

/** Normalized weights (sum 1), or null if they cannot be normalized yet. */
export function shares(d: Draft): Record<string, number> | null {
  const ws = d.criteria.map((c) => d.weights.values[c.id] ?? null);
  if (ws.some((w) => w === null || w < 0)) return null;
  const total = ws.reduce<number>((a, w) => a + w!, 0);
  if (total <= 0) return null;
  return recordOf(d.criteria.map((c, i) => [c.id, ws[i]! / total] as const));
}
