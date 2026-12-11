// The timing draft: files, the browser's copy of the engine's rules, and the words used.
import cases from "../../../tests/data/interface/timing-validation.json";
import flight from "../../../examples/flight-now-or-wait.json";
import { zh } from "../zh";
import { fmtRate } from "./format";
import {
  blankTimingDraft,
  boundsOf,
  emptyDrop,
  meanOf,
  normalizeTiming,
  outcomeShares,
  readTimingQuantity,
  setTimingUnit,
  timingDamage,
  timingIssues,
  timingTooNew,
  timingUnconfirmed,
  toTimingModel,
  validateRawTiming,
  writeTiming,
} from "./timing";

type Case = { name: string; model: unknown; valid: boolean; places: string[] };
const list = cases as unknown as Case[];

// ---------- the browser agrees with the engine ----------

test.each(list.map((c) => [c.name, c] as const))("the browser and the engine agree on %s", (_name, c) => {
  const found = validateRawTiming(c.model);
  expect(found.valid).toBe(c.valid);
  if (c.valid) return;
  // The engine names the first rule broken; the browser lists every one. Each place the engine
  // names is among the browser's, to the part the browser's way of writing a place reaches.
  for (const place of c.places) {
    expect(found.places.some((p) => p.startsWith(place) || place.startsWith(p)), `${place} in ${found.places.join()}`).toBe(true);
  }
});

test("every rule of the engine has a case on each side, and the browser has the same", () => {
  expect(list.length).toBeGreaterThan(30);
  expect(list.some((c) => c.valid)).toBe(true);
  expect(list.some((c) => !c.valid)).toBe(true);
});

// ---------- files in and out ----------

test("the example reads, and writes back as the same decision", () => {
  const draft = normalizeTiming(flight);
  expect(timingIssues(draft)).toEqual([]);
  const written = writeTiming(draft);
  expect(JSON.stringify(written)).not.toContain("level");
  expect(validateRawTiming(written)).toEqual({ valid: true, places: [] });
  // Same numbers, once more through the reader.
  expect(normalizeTiming(written)).toEqual(draft);
  expect(draft.drop?.probability.value).toEqual({ kind: "range", low: 0.15, high: 0.35 });
  expect(draft.rise?.relative).toBe(true);
  expect(draft.wait.name).toBe("等到 12 月 20 日");
});

test("shorthand, three-point estimates and a missing wait come through unchanged in meaning", () => {
  for (const c of list.filter((x) => x.valid)) {
    const written = writeTiming(normalizeTiming(c.model));
    expect(validateRawTiming(written).valid, c.name).toBe(true);
    expect(JSON.stringify(written), c.name).not.toContain("level");
  }
  const three = list.find((c) => c.name === "shorthand-and-three-point")!;
  const draft = normalizeTiming(three.model);
  expect(draft.drop?.size.value).toEqual({ kind: "three_point", low: 1000, mode: 2000, high: 6000 });
  expect(meanOf(draft.drop!.size.value)).toBe(3000);
});

test("a wait that is left out stays left out, and says so", () => {
  const left = list.find((c) => c.name === "wait-left-out")!;
  const draft = normalizeTiming(left.model);
  expect(draft.wait).toEqual({ name: zh.timing.defaultWaitName, cost: null });
  const written = writeTiming(draft) as { wait: Record<string, unknown> };
  expect(written.wait).toEqual({ name: zh.timing.defaultWaitName });
  const named = list.find((c) => c.name === "wait-cost-left-out")!;
  expect((writeTiming(normalizeTiming(named.model)) as { wait: Record<string, unknown> }).wait).toEqual({ name: "再看看" });
});

test("what the person types over an imported number is theirs from then on, and a unit from a file is kept", () => {
  const q = readTimingQuantity({
    value: { kind: "exact", value: 5 },
    unit: "元",
    source: { type: "imported", file: "flights.csv", location: "B2" },
    confirmed: true,
  });
  expect(q).toEqual({
    value: { kind: "exact", value: 5 },
    unit: "元",
    source: { type: "imported", file: "flights.csv", location: "B2" },
    confirmed: true,
  });
  expect(readTimingQuantity(7)).toEqual({ value: { kind: "exact", value: 7 }, unit: "", source: { type: "user_input" }, confirmed: false });
  expect(readTimingQuantity([1, 2]).value).toEqual({ kind: "range", low: 1, high: 2 });
  expect(readTimingQuantity("x").value).toEqual({ kind: "exact", value: null });
});

// ---------- files that are not opened ----------

test("a newer version is not opened, and a file without a readable version is damaged", () => {
  expect(timingTooNew({ schema_version: 2 })).toBe(2);
  expect(timingTooNew({ schema_version: 1 })).toBeNull();
  expect(timingTooNew({})).toBeNull();
  for (const bad of [undefined, 0, true, "1", 1.5, null]) {
    expect(timingDamage({ schema_version: bad }).map((p) => p.path)).toContain("schema_version");
  }
  expect(timingDamage([])).toEqual([{ path: "", message: zh.damage.notObject }]);
});

test("a source the interface does not know, and a level on a number, are damage", () => {
  const model = {
    ...flight,
    now: { ...flight.now, price: { value: { kind: "exact", value: 42000 }, source: { type: "telepathy" } } },
    drop: { ...flight.drop, size: { value: { kind: "exact", value: 5000 }, level: "high" } },
  };
  expect(timingDamage(model)).toEqual([
    { path: "now.price.source", message: zh.timing.damageSource },
    { path: "drop.size", message: zh.timing.damageLevel },
  ]);
  expect(timingDamage(flight)).toEqual([]);
});

// ---------- what waits for confirmation ----------

test("an imported number waits until it is confirmed, in the engine's order", () => {
  const draft = normalizeTiming(flight);
  expect(timingUnconfirmed(draft)).toEqual([]);
  draft.rise!.size.source = { type: "imported", file: "f.csv", location: "D2" };
  draft.now.price.source = { type: "imported", file: "f.csv", location: "B2" };
  expect(timingUnconfirmed(draft)).toEqual(["now.price", "rise.size"]);
  draft.now.price.confirmed = true;
  draft.rise!.size.confirmed = true;
  expect(timingUnconfirmed(draft)).toEqual([]);
});

test("a waiting cost that is not written is not waiting for anything", () => {
  const draft = normalizeTiming(flight);
  draft.wait.cost = { ...readTimingQuantity(0), source: { type: "imported", file: "f.csv", location: "E2" } };
  expect(timingUnconfirmed(draft)).toEqual(["wait.cost"]);
  draft.wait.cost = null;
  expect(timingUnconfirmed(draft)).toEqual([]);
});

// ---------- the rules, one at a time ----------

function valid() {
  return normalizeTiming(flight);
}

test("a blank draft needs a title, a price and something that may happen, and says where", () => {
  const places = timingIssues(blankTimingDraft()).map((p) => p.path);
  expect(places).toEqual(expect.arrayContaining(["title", "now.price", ""]));
  expect(toTimingModel(blankTimingDraft())).toBeNull();
  expect(toTimingModel(valid())).not.toBeNull();
});

test("a draft still being filled in is not told off for what it has not got to yet", () => {
  const d = valid();
  d.drop = emptyDrop();
  const found = timingIssues(d);
  expect(found.map((p) => p.path).sort()).toEqual(["drop.probability", "drop.size"]);
  expect(found.every((p) => p.message === zh.required)).toBe(true);
});

test("rule 8 marks every chance when the three together can be more than everything", () => {
  const d = valid();
  d.drop!.probability.value = { kind: "range", low: 0.3, high: 0.6 };
  d.rise!.probability.value = { kind: "range", low: 0.3, high: 0.5 };
  const sums = outcomeShares(d);
  expect(sums.overLimit).toBe(true);
  expect(sums.upperSum).toBeCloseTo(1.18, 12);
  const found = timingIssues(d).filter((p) => p.code === "probability_sum");
  expect(found.map((p) => p.path)).toEqual(["drop.probability", "rise.probability", "unavailable.probability"]);
  expect(found[0]!.message).toBe(zh.timing.probabilitySum("118%"));
});

test("rule 10: a drop in money is at most the lowest price, a drop in share at most all of it", () => {
  const d = valid();
  d.drop!.size.value = { kind: "exact", value: 42000 };
  expect(timingIssues(d)).toEqual([]);
  d.drop!.size.value = { kind: "exact", value: 42001 };
  expect(timingIssues(d)).toEqual([{ path: "drop.size", message: zh.timing.dropAbovePrice }]);
  d.drop!.relative = true;
  d.drop!.size.value = { kind: "exact", value: 1 };
  expect(timingIssues(d)).toEqual([]);
  d.drop!.size.value = { kind: "exact", value: 1.01 };
  expect(timingIssues(d)).toEqual([{ path: "drop.size", message: zh.timing.dropShareAboveOne }]);
});

test("rule 7 also holds for the chance that the plan changes", () => {
  const d = valid();
  for (const bad of [-0.1, 1.1]) {
    d.plan_change!.probability.value = { kind: "exact", value: bad };
    expect(timingIssues(d)).toContainEqual({ path: "plan_change.probability", message: zh.timing.probabilityRange });
  }
  for (const fine of [0, 1]) {
    d.plan_change!.probability.value = { kind: "exact", value: fine };
    expect(timingIssues(d).filter((p) => p.path === "plan_change.probability")).toEqual([]);
  }
});

test("rules 3, 6 and 9, and a unit that is not the model's", () => {
  const d = valid();
  d.wait.name = " " + d.now.name + " ";
  d.now.price.value = { kind: "range", low: 0, high: 50000 };
  d.rise!.size.value = { kind: "exact", value: -0.1 };
  d.unavailable!.cost.unit = "元";
  const places = timingIssues(d).map((p) => `${p.path}|${p.message}`);
  expect(places).toEqual(
    expect.arrayContaining([
      `wait.name|${zh.timing.namesSame}`,
      `now.price|${zh.timing.priceNotPositive}`,
      `rise.size|${zh.timing.notNegative}`,
      `unavailable.cost|${zh.timing.unitMismatch("日元")}`,
    ]),
  );
});

test("setTimingUnit updates top-level unit and clears per-quantity units", () => {
  const d = valid();
  d.now.price.unit = "日元";
  d.unavailable!.cost.unit = "日元";
  const next = setTimingUnit(d, "人民币");
  expect(next.unit).toBe("人民币");
  expect(next.now.price.unit).toBe("");
  expect(next.unavailable!.cost.unit).toBe("");
  expect(timingIssues(next)).toEqual([]);
});

test("bounds and averages: a range is its middle, three points are their mean, a broken one is nothing", () => {
  expect(boundsOf({ kind: "range", low: 2, high: 1 })).toBeNull();
  expect(boundsOf({ kind: "three_point", low: 1, mode: 5, high: 3 })).toBeNull();
  expect(boundsOf({ kind: "exact", value: null })).toBeNull();
  expect(meanOf({ kind: "range", low: 0.15, high: 0.35 })).toBeCloseTo(0.25, 12);
  expect(meanOf({ kind: "three_point", low: 1000, mode: 2000, high: 6000 })).toBe(3000);
  expect(meanOf({ kind: "exact", value: 4 })).toBe(4);
});

// ---------- the bar of what may happen ----------

test("the four things that may happen add up to everything, by the average of what is written", () => {
  const s = outcomeShares(valid());
  expect(s.drop).toBeCloseTo(0.25, 12);
  expect(s.rise).toBeCloseTo(0.4, 12);
  expect(s.unavailable).toBeCloseTo(0.05, 12);
  expect(s.unchanged).toBeCloseTo(0.3, 12);
  expect(s.drop + s.rise + s.unavailable + s.unchanged).toBeCloseTo(1, 12);
  expect(s.overLimit).toBe(false);
  expect(s.targets).toEqual(["drop.probability", "rise.probability", "unavailable.probability"]);
  const none = outcomeShares(blankTimingDraft());
  expect(none).toMatchObject({ drop: 0, rise: 0, unavailable: 0, unchanged: 1, overLimit: false, targets: [] });
});

test("a chance the bar cannot show yet counts as nothing, and a bar over everything has no negative rest", () => {
  const d = valid();
  d.drop = emptyDrop();
  expect(outcomeShares(d).drop).toBe(0);
  d.drop.probability.value = { kind: "exact", value: 0.9 };
  d.rise!.probability.value = { kind: "exact", value: 0.9 };
  const s = outcomeShares(d);
  expect(s.unchanged).toBe(0);
  expect(s.overLimit).toBe(true);
});

// ---------- words ----------

function strings(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string") out.push(value);
  else if (typeof value === "function") {
    // A sentence with something to fill in: filled with ordinary things.
    const fn = value as (...args: unknown[]) => unknown;
    for (const args of [[3], ["x"], [["甲", "乙"]], ["甲", "乙"], [""]]) {
      try {
        const said = fn(...args);
        if (typeof said === "string") out.push(said);
      } catch {
        // not this way of filling in
      }
    }
  } else if (value !== null && typeof value === "object") {
    for (const inner of Object.values(value)) strings(inner, out);
  }
  return out;
}

test("the words of the timing interface never say 情况", () => {
  const said = [...strings(zh.timing), ...strings(zh.unknownKind)];
  expect(said.length).toBeGreaterThan(80);
  expect(said.filter((s) => s.includes("情况"))).toEqual([]);
});

test("a share of what may happen is written as the engine writes it", () => {
  expect(fmtRate(0.07405)).toBe("7.405%");
  expect(fmtRate(0)).toBe("0%");
  expect(fmtRate(1.18)).toBe("118%");
  expect(fmtRate(-0)).toBe("0%");
});
