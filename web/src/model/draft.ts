// The decision being edited. Unlike ChoiceModel it may be unfinished: numbers can be missing.
// `normalize` turns any saved file into a structurally complete draft; `toModel` checks a draft
// and, if it is complete, returns the ChoiceModel the engine accepts.
import type { ChoiceModel, S } from "../api/client";
import { zh } from "../zh";

export type Num = number | null;
export type Kind = "exact" | "range" | "three_point";
export type Certainty = S["WeightSpec"]["certainty"];
export type Source = S["Quantity"]["source"];

export type DraftValue =
  | { kind: "exact"; value: Num }
  | { kind: "range"; low: Num; high: Num }
  | { kind: "three_point"; low: Num; mode: Num; high: Num };

export interface DraftQuantity {
  value: DraftValue;
  unit: string;
  source: Source;
  confirmed: boolean;
}

export interface DraftCriterion {
  id: string;
  name: string;
  unit: string;
  bad: Num;
  good: Num;
  cap_at_good: boolean;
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
}

export interface Draft {
  kind: "choice";
  schema_version: 1;
  title: string;
  description: string;
  options: S["Option"][];
  criteria: DraftCriterion[];
  constraints: DraftConstraint[];
  scores: Record<string, Record<string, DraftQuantity>>;
  weights: DraftWeights;
}

export interface Problem {
  path: string; // e.g. "scores.a.rent", "criteria.rent.good", "title"
  message: string;
}

export const DEFAULT_WEIGHT = 50;

// ---------- reading saved files ----------

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

function num(x: unknown): Num {
  return typeof x === "number" && Number.isFinite(x) ? x : null;
}

function str(x: unknown, fallback = ""): string {
  return typeof x === "string" ? x : fallback;
}

export function emptyValue(kind: Kind): DraftValue {
  if (kind === "exact") return { kind, value: null };
  if (kind === "range") return { kind, low: null, high: null };
  return { kind, low: null, mode: null, high: null };
}

export function emptyQuantity(unit = ""): DraftQuantity {
  return { value: emptyValue("exact"), unit, source: { type: "user_input" }, confirmed: false };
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
  };
}

const ID = /^[A-Za-z0-9_-]+$/;

export function newId(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  for (let n = 1; ; n++) {
    const id = `${prefix}${n}`;
    if (!used.has(id)) return id;
  }
}

/** Any JSON object → a complete draft: every option has a cell for every criterion. */
export function normalize(raw: unknown): Draft {
  const data = isRecord(raw) ? raw : {};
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
    criteria.push({
      id,
      name: str(c.name),
      unit: str(c.unit),
      bad: num(c.bad),
      good: num(c.good),
      cap_at_good: c.cap_at_good === true,
    });
  }
  const rawScores = isRecord(data.scores) ? data.scores : {};
  const scores: Draft["scores"] = {};
  for (const o of options) {
    const row = isRecord(rawScores[o.id]) ? (rawScores[o.id] as Record<string, unknown>) : {};
    scores[o.id] = {};
    for (const c of criteria) scores[o.id]![c.id] = readQuantity(row[c.id], c.unit);
  }
  const constraints: DraftConstraint[] = [];
  for (const k of Array.isArray(data.constraints) ? data.constraints : []) {
    if (!isRecord(k) || typeof k.criterion !== "string") continue;
    constraints.push({ criterion: k.criterion, op: k.op === ">=" ? ">=" : "<=", threshold: num(k.threshold) });
  }
  const w = isRecord(data.weights) ? data.weights : {};
  const rawValues = isRecord(w.values) ? w.values : {};
  const values: Record<string, Num> = {};
  for (const c of criteria) values[c.id] = c.id in rawValues ? num(rawValues[c.id]) : DEFAULT_WEIGHT;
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
    schema_version: 1,
    title: str(data.title),
    description: str(data.description),
    options,
    criteria,
    constraints,
    scores,
    weights: {
      values,
      certainty,
      consistency_ratio: typeof w.consistency_ratio === "number" ? w.consistency_ratio : null,
      pairwise,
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

// ---------- checking ----------

function quantityProblems(path: string, q: DraftQuantity): Problem[] {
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

export function problems(d: Draft): Problem[] {
  const out: Problem[] = [];
  if (!d.title.trim()) out.push({ path: "title", message: zh.titleRequired });
  if (d.options.length < 2) out.push({ path: "options", message: zh.atLeastTwoOptions });
  d.options.forEach((o) => {
    if (!o.name.trim()) out.push({ path: `options.${o.id}`, message: zh.nameRequired });
  });
  if (d.criteria.length < 1) out.push({ path: "criteria", message: zh.atLeastOneCriterion });
  for (const c of d.criteria) {
    if (!c.name.trim()) out.push({ path: `criteria.${c.id}.name`, message: zh.nameRequired });
    if (c.bad === null) out.push({ path: `criteria.${c.id}.bad`, message: zh.required });
    if (c.good === null) out.push({ path: `criteria.${c.id}.good`, message: zh.required });
    if (c.bad !== null && c.good !== null && c.bad === c.good) {
      out.push({ path: `criteria.${c.id}.good`, message: zh.anchorsEqual });
    }
    for (const o of d.options) {
      out.push(...quantityProblems(`scores.${o.id}.${c.id}`, d.scores[o.id]![c.id]!));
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

/** Cells whose value passed through an LLM and still waits for the user's confirmation. */
export function unconfirmed(d: Draft): string[] {
  const out: string[] = [];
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

function value(v: DraftValue): S["Quantity"]["value"] {
  if (v.kind === "exact") return { kind: "exact", value: v.value! };
  if (v.kind === "range") return { kind: "range", low: v.low!, high: v.high! };
  return { kind: "three_point", low: v.low!, mode: v.mode!, high: v.high! };
}

/** The engine's model, or null while the draft still has problems. */
export function toModel(d: Draft): ChoiceModel | null {
  if (problems(d).length > 0) return null;
  const scores: ChoiceModel["scores"] = {};
  for (const o of d.options) {
    scores[o.id] = {};
    for (const c of d.criteria) {
      const q = d.scores[o.id]![c.id]!;
      scores[o.id]![c.id] = { value: value(q.value), unit: c.unit, source: q.source, confirmed: q.confirmed };
    }
  }
  const values: Record<string, number> = {};
  for (const c of d.criteria) values[c.id] = d.weights.values[c.id]!;
  // Still a version 1 file, which the engine upgrades when it loads it: this interface does
  // not read or write what version 2 added yet. The types describe version 2, hence the cast.
  const model = {
    kind: "choice",
    schema_version: 1,
    title: d.title.trim(),
    description: d.description,
    options: d.options.map((o) => ({ id: o.id, name: o.name.trim(), note: o.note })),
    criteria: d.criteria.map((c) => ({
      id: c.id,
      name: c.name.trim(),
      unit: c.unit,
      bad: c.bad!,
      good: c.good!,
      cap_at_good: c.cap_at_good,
    })),
    constraints: d.constraints.map((k) => ({ criterion: k.criterion, op: k.op, threshold: k.threshold! })),
    scores,
    weights: {
      values,
      certainty: d.weights.certainty,
      consistency_ratio: d.weights.consistency_ratio,
      pairwise: d.weights.pairwise,
    },
  };
  return model as unknown as ChoiceModel;
}

// ---------- edits that keep the draft complete ----------

export function addOption(d: Draft): Draft {
  const id = newId("o", d.options.map((o) => o.id));
  const row: Record<string, DraftQuantity> = {};
  for (const c of d.criteria) row[c.id] = emptyQuantity(c.unit);
  return { ...d, options: [...d.options, { id, name: "", note: "" }], scores: { ...d.scores, [id]: row } };
}

export function removeOption(d: Draft, id: string): Draft {
  const scores = { ...d.scores };
  delete scores[id];
  return { ...d, options: d.options.filter((o) => o.id !== id), scores };
}

export function addCriterion(d: Draft): Draft {
  const id = newId("c", d.criteria.map((c) => c.id));
  const scores: Draft["scores"] = {};
  for (const o of d.options) scores[o.id] = { ...d.scores[o.id], [id]: emptyQuantity() };
  return {
    ...d,
    criteria: [...d.criteria, { id, name: "", unit: "", bad: null, good: null, cap_at_good: false }],
    scores,
    weights: { ...d.weights, values: { ...d.weights.values, [id]: DEFAULT_WEIGHT }, pairwise: null },
  };
}

export function removeCriterion(d: Draft, id: string): Draft {
  const scores: Draft["scores"] = {};
  for (const o of d.options) {
    const row = { ...d.scores[o.id] };
    delete row[id];
    scores[o.id] = row;
  }
  const values = { ...d.weights.values };
  delete values[id];
  return {
    ...d,
    criteria: d.criteria.filter((c) => c.id !== id),
    constraints: d.constraints.filter((k) => k.criterion !== id),
    scores,
    weights: { ...d.weights, values, pairwise: null },
  };
}

export function setCell(d: Draft, option: string, criterion: string, q: DraftQuantity): Draft {
  return { ...d, scores: { ...d.scores, [option]: { ...d.scores[option], [criterion]: q } } };
}

/** Normalized weights (sum 1), or null if they cannot be normalized yet. */
export function shares(d: Draft): Record<string, number> | null {
  const ws = d.criteria.map((c) => d.weights.values[c.id] ?? null);
  if (ws.some((w) => w === null || w < 0)) return null;
  const total = ws.reduce<number>((a, w) => a + w!, 0);
  if (total <= 0) return null;
  const out: Record<string, number> = {};
  d.criteria.forEach((c, i) => (out[c.id] = ws[i]! / total));
  return out;
}
