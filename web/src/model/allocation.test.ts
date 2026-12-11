// Allocation draft validation parity with engine, curve math, and draft serialization.
import cases from "../../../tests/data/interface/allocation-validation.json";
import twoHomes from "../../../examples/budget-two-homes.json";
import { zh } from "../zh";
import {
  ALLOCATION_SCHEMA_VERSION,
  allocationDamage,
  allocationMissing,
  allocationTooNew,
  allocationUnconfirmed,
  blankAllocationDraft,
  curveParams,
  curvePoints,
  curveUtility,
  halfRatio,
  normalizeAllocation,
  syncAllocationStructure,
  toAllocationModel,
  validateRawAllocation,
  writeAllocation,
} from "./allocation";

type Case = { name: string; model: unknown; valid: boolean; places: string[] };
const list = cases as unknown as Case[];

test.each(list.map((c) => [c.name, c] as const))("browser and engine agree on %s", (_name, c) => {
  const found = validateRawAllocation(c.model);
  expect(found.valid).toBe(c.valid);
  if (c.valid) return;
  for (const place of c.places) {
    expect(
      found.places.some((p) => p.startsWith(place) || place.startsWith(p)),
      `${place} not in [${found.places.join(", ")}]`,
    ).toBe(true);
  }
});

test("curve formula matches Section 5.3 and Section 6.3 numbers", () => {
  expect(halfRatio(30_000, 90_000, 50_000)).toBeCloseTo(1 / 3, 12);
  const p = curveParams(30_000, 90_000, 50_000);
  expect(p).not.toBeNull();
  expect(p!.a).toBeCloseTo(3, 10);
  expect(p!.d).toBeCloseTo(20_000, 8);
  expect(curveUtility(30_000, 30_000, p!.d, p!.ln1pa)).toBeCloseTo(0, 12);
  expect(curveUtility(50_000, 30_000, p!.d, p!.ln1pa)).toBeCloseTo(0.5, 12);
  expect(curveUtility(90_000, 30_000, p!.d, p!.ln1pa)).toBeCloseTo(1, 12);

  // s=0.01 and s=0.49 allowed; 0.009 and 0.50 rejected
  expect(curveParams(0, 1000, 10)).not.toBeNull();
  expect(curveParams(0, 1000, 490)).not.toBeNull();
  expect(curveParams(0, 1000, 9)).toBeNull();
  expect(curveParams(0, 1000, 500)).toBeNull();

  const pts = curvePoints(30_000, 90_000, 50_000, 10);
  expect(pts).toHaveLength(11);
  expect(pts![0]).toEqual({ amount: 30_000, utility: 0 });
  expect(pts![10]!.utility).toBeCloseTo(1, 12);
});

test("normalize, write, tooNew, damage, unconfirmed, and sync structure", () => {
  const draft = normalizeAllocation(twoHomes);
  expect(draft.title).toBe(twoHomes.title);
  expect(draft.categories).toHaveLength(4);
  expect(draft.choice?.options).toHaveLength(2);
  expect(allocationMissing(draft)).toEqual([]);
  expect(allocationUnconfirmed(draft)).toEqual([]);
  expect(toAllocationModel(draft)).not.toBeNull();
  expect(normalizeAllocation(writeAllocation(draft))).toEqual(draft);

  // Blank draft starts with half empty
  const blank = blankAllocationDraft();
  expect(blank.categories[0]!.kind).toBe("flexible");
  if (blank.categories[0]!.kind === "flexible") {
    expect(blank.categories[0]!.half.value).toEqual({ kind: "exact", value: null });
  }
  expect(allocationMissing(blank).length).toBeGreaterThan(0);

  // Too new & damage guards
  expect(allocationTooNew({ schema_version: 2 })).toBe(2);
  expect(allocationTooNew({ schema_version: ALLOCATION_SCHEMA_VERSION })).toBeNull();
  expect(allocationDamage({ schema_version: 1, total: { value: 100, level: "高" } })[0]!.message).toBe(
    zh.allocation.damageLevel,
  );
  expect(
    allocationDamage({ schema_version: 1, total: { value: 100, source: { type: "mystery" } } })[0]!.path,
  ).toBe("total.source");

  // Unconfirmed tracks imported until confirmed
  const withImported = {
    ...twoHomes,
    total: {
      value: { kind: "exact", value: 200000 },
      source: { type: "imported", file: "budget.csv", location: "B1" },
      confirmed: false,
    },
  };
  expect(allocationUnconfirmed(normalizeAllocation(withImported))).toEqual(["total"]);

  // Adding a by_option category auto-creates choice with 2 options & updates weights
  const switched = syncAllocationStructure({
    ...blank,
    categories: [...blank.categories, { kind: "by_option", id: "rent", name: "房租" }],
  });
  expect(switched.choice).not.toBeNull();
  expect(switched.choice!.options).toHaveLength(2);
  expect(switched.weights.values).toHaveProperty("choice");
});
