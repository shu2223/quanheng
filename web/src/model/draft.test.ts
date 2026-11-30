import example from "../../../examples/rent-a-or-b.json";
import {
  addCriterion,
  addOption,
  blankDraft,
  normalize,
  problems,
  removeCriterion,
  setCell,
  shares,
  toModel,
  unconfirmed,
} from "./draft";

test("the example normalizes, including the shorthand values", () => {
  const d = normalize(example);
  expect(d.options.map((o) => o.id)).toEqual(["a", "b"]);
  expect(d.scores.a!.rent!.value).toEqual({ kind: "exact", value: 78000 });
  expect(d.scores.a!.commute!.value).toEqual({ kind: "range", low: 25, high: 35 });
  expect(d.scores.b!.light!.value).toEqual({ kind: "three_point", low: 4, mode: 5, high: 7 });
  expect(d.scores.b!.commute!.source).toEqual({ type: "llm_inferred", reason: "按地图估算，未实测" });
  expect(d.weights.values).toEqual({ rent: 30, commute: 35, light: 15, size: 20 });
  expect(problems(d)).toEqual([]);
  expect(unconfirmed(d)).toEqual([]);
});

test("toModel gives the engine every value in full form", () => {
  const m = toModel(normalize(example))!;
  expect(m).not.toBeNull();
  expect(m.scores.a!.light).toEqual({
    value: { kind: "range", low: 6, high: 8 },
    unit: "分",
    source: { type: "user_input" },
    confirmed: false,
  });
  expect(m.constraints).toEqual([{ criterion: "rent", op: "<=", threshold: 85000 }]);
});

test("a blank draft lists what is missing and is not a model yet", () => {
  const d = blankDraft();
  const paths = problems(d).map((p) => p.path);
  expect(paths).toContain("title");
  expect(paths).toContain("criteria.c1.bad");
  expect(paths).toContain("scores.o1.c1");
  expect(toModel(d)).toBeNull();
});

test("value problems name the cell", () => {
  let d = normalize(example);
  d = setCell(d, "a", "commute", { ...d.scores.a!.commute!, value: { kind: "range", low: 35, high: 25 } });
  expect(problems(d)).toEqual([{ path: "scores.a.commute", message: "最低必须小于最高" }]);
  d = setCell(d, "a", "commute", {
    ...d.scores.a!.commute!,
    value: { kind: "three_point", low: 1, mode: 9, high: 5 },
  });
  expect(problems(d)[0]!.message).toBe("最可能值必须在最低和最高之间");
});

test("equal anchors are a problem", () => {
  const d = normalize({ ...example, criteria: [{ id: "x", name: "x", bad: 1, good: 1 }] });
  expect(problems(d).some((p) => p.path === "criteria.x.good" && p.message === "“差”和“好”不能相等")).toBe(true);
});

test("adding and removing keeps every option × criterion cell and every weight", () => {
  let d = normalize(example);
  d = addOption(d);
  d = addCriterion(d);
  const optionIds = d.options.map((o) => o.id);
  const criterionIds = d.criteria.map((c) => c.id);
  for (const o of optionIds) expect(Object.keys(d.scores[o]!).sort()).toEqual([...criterionIds].sort());
  expect(Object.keys(d.weights.values).sort()).toEqual([...criterionIds].sort());
  d = removeCriterion(d, "rent");
  expect(d.constraints).toEqual([]); // the rent constraint went with it
  for (const o of optionIds) expect(d.scores[o]!.rent).toBeUndefined();
  expect(d.weights.values.rent).toBeUndefined();
});

test("values that passed through an LLM wait for confirmation", () => {
  const d = normalize({
    ...example,
    scores: {
      ...example.scores,
      a: { ...example.scores.a, rent: { value: { kind: "exact", value: 1 }, source: { type: "quoted", quote: "一万" } } },
    },
  });
  expect(unconfirmed(d)).toEqual(["scores.a.rent"]);
  expect(toModel(d)!.scores.a!.rent!.confirmed).toBe(false); // the engine refuses it, too
});

test("shares normalize the weights", () => {
  expect(shares(normalize(example))).toEqual({ rent: 0.3, commute: 0.35, light: 0.15, size: 0.2 });
});

test("normalize survives junk", () => {
  for (const junk of [null, 3, "x", [], { options: "no", criteria: [1, null] }]) {
    expect(() => normalize(junk)).not.toThrow();
  }
});
