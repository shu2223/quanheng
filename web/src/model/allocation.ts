// The allocation decision being edited (design 5.6–5.8, 11.2): categories (flexible, fixed,
// by_option), optional candidate group, curves parameterized by half-points, and weights.
// Validation rules here mirror Python (`allocation/model.py`) and are tested against
// `tests/data/interface/allocation-validation.json`.
import type { AllocationModel, S } from "../api/client";
import { zh } from "../zh";
import type { Certainty, DraftValue, Issue, Kind, Num, Source } from "./draft";

export const ALLOCATION_SCHEMA_VERSION = 1;
export const MIN_FLEXIBLE = 2;
export const MAX_WEIGHTED = 10;
export const MAX_CATEGORIES = 20;
export const MIN_OPTIONS = 2;
export const MAX_OPTIONS = 8;
export const MIN_S = 0.01;
export const MAX_S = 0.49;

export interface AllocationQuantity {
  value: DraftValue;
  unit: string;
  source: Source;
  confirmed: boolean;
}

export type AllocationCategoryKind = "flexible" | "fixed" | "by_option";

export interface AllocationFlexibleCategory {
  kind: "flexible";
  id: string;
  name: string;
  lower: Num;
  upper: Num;
  half: AllocationQuantity;
}

export interface AllocationFixedCategory {
  kind: "fixed";
  id: string;
  name: string;
  amount: AllocationQuantity;
}

export interface AllocationByOptionCategory {
  kind: "by_option";
  id: string;
  name: string;
}

export type AllocationCategoryDraft =
  | AllocationFlexibleCategory
  | AllocationFixedCategory
  | AllocationByOptionCategory;

export interface AllocationOptionDraft {
  id: string;
  name: string;
  note: string;
  amounts: Record<string, AllocationQuantity>;
  value: AllocationQuantity;
}

export interface AllocationChoiceDraft {
  id: string;
  name: string;
  options: AllocationOptionDraft[];
}

export interface AllocationDraft {
  kind: "allocation";
  schema_version: 1;
  title: string;
  description: string;
  unit: string;
  total: AllocationQuantity;
  categories: AllocationCategoryDraft[];
  choice: AllocationChoiceDraft | null;
  weights: S["WeightSpec"];
}

const SOURCE_TYPES: readonly unknown[] = ["user_input", "quoted", "llm_inferred"];
const ID_SHAPE = /^[A-Za-z0-9_-]+$/;

function isRecord(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

const MAX_ABS_NUMBER = 1e15;

function num(x: unknown): Num {
  return typeof x === "number" && Number.isFinite(x) && Math.abs(x) <= MAX_ABS_NUMBER ? x : null;
}

function str(x: unknown, fallback = ""): string {
  return typeof x === "string" ? x : fallback;
}

function emptyValue(kind: Kind = "exact"): DraftValue {
  if (kind === "exact") return { kind, value: null };
  if (kind === "range") return { kind, low: null, high: null };
  return { kind, low: null, mode: null, high: null };
}

export function emptyAllocationQuantity(kind: Kind = "exact"): AllocationQuantity {
  return {
    value: emptyValue(kind),
    unit: "",
    source: { type: "user_input" },
    confirmed: false,
  };
}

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

export function readAllocationQuantity(raw: unknown, fallback: Kind = "exact"): AllocationQuantity {
  if (typeof raw === "number") {
    return { ...emptyAllocationQuantity("exact"), value: { kind: "exact", value: num(raw) } };
  }
  if (Array.isArray(raw)) {
    const n = raw.map(num);
    if (n.length === 2) return { ...emptyAllocationQuantity("range"), value: { kind: "range", low: n[0]!, high: n[1]! } };
    if (n.length === 3) {
      return {
        ...emptyAllocationQuantity("three_point"),
        value: { kind: "three_point", low: n[0]!, mode: n[1]!, high: n[2]! },
      };
    }
    return emptyAllocationQuantity(fallback);
  }
  if (!isRecord(raw)) return emptyAllocationQuantity(fallback);
  return {
    value: readValue(raw.value),
    unit: str(raw.unit),
    source: readSource(raw.source),
    confirmed: raw.confirmed === true,
  };
}

export function blankAllocationDraft(): AllocationDraft {
  return {
    kind: "allocation",
    schema_version: 1,
    title: "",
    description: "",
    unit: "",
    total: emptyAllocationQuantity("exact"),
    categories: [
      {
        kind: "flexible",
        id: "cat_1",
        name: "",
        lower: null,
        upper: null,
        half: emptyAllocationQuantity("exact"),
      },
      {
        kind: "flexible",
        id: "cat_2",
        name: "",
        lower: null,
        upper: null,
        half: emptyAllocationQuantity("exact"),
      },
    ],
    choice: null,
    weights: { values: { cat_1: 50, cat_2: 50 }, certainty: "medium", set_by_user: false },
  };
}

// ---------- version / damage / round-trip ----------

export function allocationTooNew(raw: unknown): number | null {
  if (!isRecord(raw)) return null;
  const v = raw.schema_version;
  return typeof v === "number" && Number.isInteger(v) && v > ALLOCATION_SCHEMA_VERSION ? v : null;
}

function collectRawQuantities(raw: Record<string, unknown>): [string, unknown][] {
  const out: [string, unknown][] = [];
  if (raw.total !== undefined && raw.total !== null) out.push(["total", raw.total]);
  if (Array.isArray(raw.categories)) {
    raw.categories.forEach((c, i) => {
      if (!isRecord(c)) return;
      if (c.kind === "fixed" && c.amount !== undefined) out.push([`categories.${i}.amount`, c.amount]);
      if (c.kind === "flexible" && c.half !== undefined) out.push([`categories.${i}.half`, c.half]);
    });
  }
  if (isRecord(raw.choice) && Array.isArray(raw.choice.options)) {
    raw.choice.options.forEach((o, i) => {
      if (!isRecord(o)) return;
      if (o.value !== undefined) out.push([`choice.options.${i}.value`, o.value]);
      if (isRecord(o.amounts)) {
        for (const [k, v] of Object.entries(o.amounts)) {
          out.push([`choice.options.${i}.amounts.${k}`, v]);
        }
      }
    });
  }
  return out;
}

export function allocationDamage(raw: unknown): Issue[] {
  if (!isRecord(raw)) return [{ path: "", message: zh.damage.notObject }];
  const out: Issue[] = [];
  const v = raw.schema_version;
  if (typeof v !== "number" || !Number.isInteger(v) || v < 1 || v > ALLOCATION_SCHEMA_VERSION) {
    out.push({ path: "schema_version", message: zh.allocation.damageVersion });
  }
  if (Array.isArray(raw.categories)) {
    for (let i = 0; i < raw.categories.length; i++) {
      const c = raw.categories[i];
      if (isRecord(c) && typeof c.id === "string" && !ID_SHAPE.test(c.id)) {
        out.push({ path: `categories.${i}.id`, message: zh.allocation.damageId });
      }
    }
  }
  if (isRecord(raw.choice)) {
    if (typeof raw.choice.id === "string" && !ID_SHAPE.test(raw.choice.id)) {
      out.push({ path: "choice.id", message: zh.allocation.damageId });
    }
    if (Array.isArray(raw.choice.options)) {
      for (let i = 0; i < raw.choice.options.length; i++) {
        const o = raw.choice.options[i];
        if (isRecord(o) && typeof o.id === "string" && !ID_SHAPE.test(o.id)) {
          out.push({ path: `choice.options.${i}.id`, message: zh.allocation.damageId });
        }
      }
    }
  }
  for (const [path, q] of collectRawQuantities(raw)) {
    if (!isRecord(q)) continue;
    const s = q.source;
    if (s !== undefined && s !== null && !(isRecord(s) && SOURCE_TYPES.includes(s.type))) {
      out.push({ path: `${path}.source`, message: zh.allocation.damageSource });
    }
    if (q.level !== undefined && q.level !== null) {
      out.push({ path, message: zh.allocation.damageLevel });
    }
  }
  return out;
}

export function normalizeAllocation(raw: unknown): AllocationDraft {
  const data = isRecord(raw) ? raw : {};
  const catsRaw = Array.isArray(data.categories) ? data.categories : [];
  const categories: AllocationCategoryDraft[] = [];
  for (let i = 0; i < catsRaw.length; i++) {
    const c = catsRaw[i];
    if (!isRecord(c)) continue;
    const id = str(c.id, `cat_${i + 1}`);
    const name = str(c.name);
    if (c.kind === "fixed") {
      categories.push({ kind: "fixed", id, name, amount: readAllocationQuantity(c.amount) });
    } else if (c.kind === "by_option") {
      categories.push({ kind: "by_option", id, name });
    } else {
      categories.push({
        kind: "flexible",
        id,
        name,
        lower: num(c.lower),
        upper: num(c.upper),
        half: readAllocationQuantity(c.half),
      });
    }
  }
  const byOptIds = categories.filter((c) => c.kind === "by_option").map((c) => c.id);

  let choice: AllocationChoiceDraft | null = null;
  if (isRecord(data.choice)) {
    const optsRaw = Array.isArray(data.choice.options) ? data.choice.options : [];
    const options: AllocationOptionDraft[] = optsRaw.map((o, i) => {
      const rec = isRecord(o) ? o : {};
      const amtsRaw = isRecord(rec.amounts) ? rec.amounts : {};
      const entries: [string, AllocationQuantity][] = [];
      for (const cid of byOptIds) {
        entries.push([cid, Object.hasOwn(amtsRaw, cid) ? readAllocationQuantity(amtsRaw[cid]) : emptyAllocationQuantity("exact")]);
      }
      for (const [cid, v] of Object.entries(amtsRaw)) {
        if (!byOptIds.includes(cid)) entries.push([cid, readAllocationQuantity(v)]);
      }
      const amounts = Object.fromEntries(entries);
      return {
        id: str(rec.id, `opt_${i + 1}`),
        name: str(rec.name),
        note: str(rec.note),
        amounts,
        value: readAllocationQuantity(rec.value),
      };
    });
    choice = {
      id: str(data.choice.id, "choice"),
      name: str(data.choice.name),
      options,
    };
  }

  const wRaw = isRecord(data.weights) ? data.weights : {};
  const weightEntries: [string, number][] = [];
  if (isRecord(wRaw.values)) {
    for (const [k, val] of Object.entries(wRaw.values)) {
      if (typeof val === "number" && Number.isFinite(val)) weightEntries.push([k, val]);
    }
  }
  const values = Object.fromEntries(weightEntries);
  const cert = wRaw.certainty;
  const certainty: Certainty =
    cert === "fixed" || cert === "high" || cert === "medium" || cert === "low" ? cert : "medium";
  const weights: S["WeightSpec"] = {
    values,
    certainty,
    set_by_user: wRaw.set_by_user === true,
    ...(typeof wRaw.consistency_ratio === "number" ? { consistency_ratio: wRaw.consistency_ratio } : {}),
    ...(Array.isArray(wRaw.pairwise) ? { pairwise: wRaw.pairwise as S["PairwiseJudgment"][] } : {}),
  };

  return {
    kind: "allocation",
    schema_version: 1,
    title: str(data.title),
    description: str(data.description),
    unit: str(data.unit),
    total: readAllocationQuantity(data.total),
    categories,
    choice,
    weights,
  };
}

export function writeAllocation(d: AllocationDraft): Record<string, unknown> {
  return {
    kind: "allocation",
    schema_version: ALLOCATION_SCHEMA_VERSION,
    title: d.title,
    description: d.description,
    unit: d.unit,
    total: d.total,
    categories: d.categories,
    choice: d.choice,
    weights: d.weights,
  };
}

// ---------- curve math (design 5.3, parity-tested against Python) ----------

export function halfRatio(lower: number, upper: number, half: number): number {
  return (half - lower) / (upper - lower);
}

export function curveParams(
  lower: number,
  upper: number,
  half: number,
): { a: number; d: number; ln1pa: number; zero: number; s: number } | null {
  if (!(lower >= 0 && upper > lower)) return null;
  const s = halfRatio(lower, upper, half);
  if (!(s >= MIN_S && s <= MAX_S)) return null;
  const a = (1 - 2 * s) / (s * s);
  const d = (upper - lower) / a;
  const ln1pa = Math.log1p(a);
  const zero = lower - d;
  return { a, d, ln1pa, zero, s };
}

export function curveUtility(amount: number, lower: number, d: number, ln1pa: number): number {
  if (amount <= lower) return 0;
  return Math.log1p((amount - lower) / d) / ln1pa;
}

export function curvePoints(
  lower: number,
  upper: number,
  half: number,
  steps = 40,
): { amount: number; utility: number }[] | null {
  const params = curveParams(lower, upper, half);
  if (!params) return null;
  const pts: { amount: number; utility: number }[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const amount = lower + t * (upper - lower);
    pts.push({ amount, utility: curveUtility(amount, lower, params.d, params.ln1pa) });
  }
  return pts;
}

// ---------- helpers over numbers ----------

function numbersOf(v: DraftValue): number[] {
  if (v.kind === "exact") return v.value === null ? [] : [v.value];
  if (v.kind === "range") {
    return [v.low, v.high].filter((x): x is number => x !== null);
  }
  return [v.low, v.mode, v.high].filter((x): x is number => x !== null);
}

export function quantityNumbers(v: DraftValue): number[] {
  return numbersOf(v);
}

export function isQuantityFilled(v: DraftValue): boolean {
  if (v.kind === "exact") return v.value !== null;
  if (v.kind === "range") return v.low !== null && v.high !== null;
  return v.low !== null && v.mode !== null && v.high !== null;
}

export function quantityBounds(v: DraftValue): [number, number] | null {
  if (v.kind === "exact") return v.value === null ? null : [v.value, v.value];
  if (v.kind === "range") return v.low !== null && v.high !== null ? [v.low, v.high] : null;
  return v.low !== null && v.mode !== null && v.high !== null ? [v.low, v.high] : null;
}

function quantityOrderIssue(v: DraftValue): string | null {
  if (v.kind === "exact") return v.value === null ? zh.required : null;
  if (v.kind === "range") {
    if (v.low === null || v.high === null) return zh.required;
    return v.low < v.high ? null : zh.lowHigh;
  }
  if (v.low === null || v.mode === null || v.high === null) return zh.required;
  if (!(v.low < v.high)) return zh.lowHigh;
  return v.low <= v.mode && v.mode <= v.high ? null : zh.modeOrder;
}

// ---------- validation parity with engine (design 5.7) ----------

export function weightedIds(d: AllocationDraft): string[] {
  const ids = d.categories.filter((c) => c.kind === "flexible").map((c) => c.id);
  if (d.choice !== null) ids.push(d.choice.id);
  return ids;
}

export function allocationIssues(d: AllocationDraft): Issue[] {
  const out: Issue[] = [];

  // Rule 2: unique ids across categories and options, choice id distinct from categories
  const seenCats = new Set<string>();
  d.categories.forEach((c, i) => {
    if (seenCats.has(c.id)) out.push({ path: `categories.${i}.id`, message: zh.allocation.duplicateId(c.id) });
    seenCats.add(c.id);
  });
  if (d.choice !== null) {
    if (seenCats.has(d.choice.id)) out.push({ path: "choice.id", message: zh.allocation.duplicateId(d.choice.id) });
    const seenOpts = new Set<string>();
    d.choice.options.forEach((o, i) => {
      if (seenOpts.has(o.id)) out.push({ path: `choice.options.${i}.id`, message: zh.allocation.duplicateId(o.id) });
      seenOpts.add(o.id);
    });
  }

  // Rule 3: counts
  const flexibles = d.categories.filter((c): c is AllocationFlexibleCategory => c.kind === "flexible");
  const weightedCount = flexibles.length + (d.choice !== null ? 1 : 0);
  if (flexibles.length < MIN_FLEXIBLE) out.push({ path: "categories", message: zh.allocation.tooFewFlexible });
  if (weightedCount > MAX_WEIGHTED) out.push({ path: "categories", message: zh.allocation.tooManyWeighted });
  if (d.categories.length > MAX_CATEGORIES) out.push({ path: "categories", message: zh.allocation.tooManyCategories });

  // Rule 10 & 11: by_option <-> choice coherence
  const byOptIds = d.categories.filter((c) => c.kind === "by_option").map((c) => c.id);
  if (byOptIds.length > 0 && d.choice === null) {
    out.push({ path: "choice", message: zh.allocation.byOptionNeedsChoice });
  } else if (byOptIds.length === 0 && d.choice !== null) {
    out.push({ path: "choice", message: zh.allocation.choiceNeedsByOption });
  }

  if (d.choice !== null) {
    if (d.choice.options.length < MIN_OPTIONS || d.choice.options.length > MAX_OPTIONS) {
      out.push({ path: "choice.options", message: zh.allocation.optionCount });
    }
    const expectedSet = new Set(byOptIds);
    d.choice.options.forEach((o, i) => {
      const keys = Object.keys(o.amounts);
      if (keys.length !== expectedSet.size || keys.some((k) => !expectedSet.has(k))) {
        out.push({ path: `choice.options.${i}.amounts`, message: zh.allocation.optionAmountsMismatch });
      }
      for (const cid of byOptIds) {
        const q = o.amounts[cid];
        if (!q) continue;
        const p = `choice.options.${i}.amounts.${cid}`;
        const ord = quantityOrderIssue(q.value);
        if (ord) {
          out.push({ path: p, message: ord });
        } else {
          const b = quantityBounds(q.value);
          if (b && b[0] < 0) out.push({ path: p, message: zh.allocation.amountNegative });
        }
      }
      const vp = `choice.options.${i}.value`;
      const vOrd = quantityOrderIssue(o.value.value);
      if (vOrd) {
        out.push({ path: vp, message: vOrd });
      } else {
        const b = quantityBounds(o.value.value);
        if (b && (b[0] < 0 || b[1] > 10)) out.push({ path: vp, message: zh.allocation.optionValueRange });
      }
    });
  }

  // Rule 6: total > 0
  const totOrd = quantityOrderIssue(d.total.value);
  if (totOrd) {
    out.push({ path: "total", message: totOrd });
  } else {
    const b = quantityBounds(d.total.value);
    if (b && b[0] <= 0) out.push({ path: "total", message: zh.allocation.totalPositive });
  }

  // Rule 4, 5, 7, 9 per category
  d.categories.forEach((c, i) => {
    if (c.kind === "fixed") {
      const p = `categories.${i}.amount`;
      const ord = quantityOrderIssue(c.amount.value);
      if (ord) {
        out.push({ path: p, message: ord });
      } else {
        const b = quantityBounds(c.amount.value);
        if (b && b[0] < 0) out.push({ path: p, message: zh.allocation.amountNegative });
      }
    } else if (c.kind === "flexible") {
      const lp = `categories.${i}.lower`;
      const up = `categories.${i}.upper`;
      const hp = `categories.${i}.half`;
      let boundsOk = true;
      if (c.lower === null) {
        out.push({ path: lp, message: zh.required });
        boundsOk = false;
      } else if (c.lower < 0) {
        out.push({ path: lp, message: zh.allocation.boundsNegative });
        boundsOk = false;
      }
      if (c.upper === null) {
        out.push({ path: up, message: zh.required });
        boundsOk = false;
      } else if (c.lower !== null && !(c.lower < c.upper)) {
        out.push({ path: up, message: zh.allocation.boundsOrder });
        boundsOk = false;
      }
      if (c.half.source.type !== "user_input") {
        out.push({ path: hp, message: zh.allocation.halfNotUserInput });
      }
      const hOrd = quantityOrderIssue(c.half.value);
      if (hOrd) {
        out.push({ path: hp, message: hOrd });
      } else if (boundsOk && c.lower !== null && c.upper !== null) {
        const pts = numbersOf(c.half.value);
        if (pts.some((x) => !curveParams(c.lower!, c.upper!, x))) {
          out.push({ path: hp, message: zh.allocation.halfOutOfRange });
        }
      }
    }
  });

  // Rule 12: weights keys & positivity
  const expectedWeights = weightedIds(d);
  const wKeys = Object.keys(d.weights.values);
  if (wKeys.length !== expectedWeights.length || expectedWeights.some((k) => !Object.hasOwn(d.weights.values, k))) {
    out.push({ path: "weights.values", message: zh.allocation.weightsMismatch });
  } else {
    const vals = Object.values(d.weights.values);
    if (vals.some((v) => v < 0) || vals.reduce((a, b) => a + b, 0) <= 0) {
      out.push({ path: "weights.values", message: zh.allocation.weightsInvalid });
    }
  }

  return out;
}

export function validateRawAllocation(raw: unknown): { valid: boolean; places: string[] } {
  if (allocationTooNew(raw) !== null) return { valid: false, places: ["schema_version"] };
  const dmg = allocationDamage(raw);
  if (dmg.length > 0) return { valid: false, places: dmg.map((i) => i.path) };
  const found = allocationIssues(normalizeAllocation(raw));
  return { valid: found.length === 0, places: found.map((i) => i.path) };
}

export function allocationMissing(d: AllocationDraft): string[] {
  const out: string[] = [];
  if (!isQuantityFilled(d.total.value)) out.push("total");
  for (const c of d.categories) {
    if (c.kind === "fixed" && !isQuantityFilled(c.amount.value)) out.push(`categories.${c.id}.amount`);
    if (c.kind === "flexible") {
      if (c.lower === null) out.push(`categories.${c.id}.lower`);
      if (c.upper === null) out.push(`categories.${c.id}.upper`);
      if (!isQuantityFilled(c.half.value)) out.push(`categories.${c.id}.half`);
    }
  }
  if (d.choice !== null) {
    for (const o of d.choice.options) {
      for (const c of d.categories) {
        if (c.kind === "by_option" && (!o.amounts[c.id] || !isQuantityFilled(o.amounts[c.id]!.value))) {
          out.push(`options.${o.id}.amounts.${c.id}`);
        }
      }
      if (!isQuantityFilled(o.value.value)) out.push(`options.${o.id}.value`);
    }
  }
  return out;
}

export function allocationUnconfirmed(d: AllocationDraft): string[] {
  const out: string[] = [];
  const check = (target: string, q: AllocationQuantity) => {
    if ((q.source.type === "quoted" || q.source.type === "llm_inferred") && !q.confirmed) out.push(target);
  };
  check("total", d.total);
  for (const c of d.categories) {
    if (c.kind === "fixed") check(`categories.${c.id}.amount`, c.amount);
    else if (c.kind === "flexible") check(`categories.${c.id}.half`, c.half);
  }
  if (d.choice !== null) {
    for (const o of d.choice.options) {
      for (const c of d.categories) {
        if (c.kind === "by_option" && o.amounts[c.id]) check(`options.${o.id}.amounts.${c.id}`, o.amounts[c.id]!);
      }
      check(`options.${o.id}.value`, o.value);
    }
  }
  return out;
}

export function toAllocationModel(d: AllocationDraft): AllocationModel | null {
  return allocationIssues(d).length > 0 ? null : (writeAllocation(d) as unknown as AllocationModel);
}

/** Sync `weights.values` and candidate `amounts` keys cleanly when categories or options change. */
export function syncAllocationStructure(d: AllocationDraft): AllocationDraft {
  const byOpts = d.categories.filter((c) => c.kind === "by_option");
  const wids = weightedIds(d);
  let choice = d.choice;

  if (byOpts.length > 0 && choice === null) {
    choice = {
      id: d.categories.some((c) => c.id === "choice") ? "choice_grp" : "choice",
      name: zh.allocation.defaultChoiceName,
      options: [
        {
          id: "opt_1",
          name: "",
          note: "",
          amounts: Object.fromEntries(byOpts.map((c) => [c.id, emptyAllocationQuantity("exact")])),
          value: emptyAllocationQuantity("exact"),
        },
        {
          id: "opt_2",
          name: "",
          note: "",
          amounts: Object.fromEntries(byOpts.map((c) => [c.id, emptyAllocationQuantity("exact")])),
          value: emptyAllocationQuantity("exact"),
        },
      ],
    };
  } else if (byOpts.length === 0) {
    choice = null;
  } else if (choice !== null) {
    choice = {
      ...choice,
      options: choice.options.map((o) => {
        const nextAmts = Object.fromEntries(
          byOpts.map((bc) => [
            bc.id,
            Object.hasOwn(o.amounts, bc.id) ? o.amounts[bc.id]! : emptyAllocationQuantity("exact"),
          ]),
        );
        return { ...o, amounts: nextAmts };
      }),
    };
  }

  const nextWids = d.categories.filter((c) => c.kind === "flexible").map((c) => c.id);
  if (choice !== null) nextWids.push(choice.id);
  const existingVals = d.weights.values;
  const knownVals = Object.values(existingVals).filter((v) => v > 0);
  const avgWeight = knownVals.length > 0 ? knownVals.reduce((a, b) => a + b, 0) / knownVals.length : 50;
  const values = Object.fromEntries(
    nextWids.map((id) => [
      id,
      Object.hasOwn(existingVals, id) ? existingVals[id]! : Number(avgWeight.toFixed(2)),
    ]),
  );
  const sameWids = wids.length === nextWids.length && wids.every((w, i) => w === nextWids[i]);
  return {
    ...d,
    choice,
    weights: {
      ...d.weights,
      values,
      pairwise: sameWids ? d.weights.pairwise : null,
      consistency_ratio: sameWids ? d.weights.consistency_ratio : null,
    },
  };
}
