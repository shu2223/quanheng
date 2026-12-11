import example from "../../../examples/rent-a-or-b.json";
import rooms from "../../../examples/rent-three-rooms.json";
import laptopDraft from "../../../tests/data/interface/buy-a-laptop.draft.json";
import phoneDraft from "../../../tests/data/interface/buy-a-used-phone.draft.json";
import rentCarried from "../../../tests/data/interface/rent-one-room-tokyo.carried.json";
import rentCarriedPartly from "../../../tests/data/interface/rent-one-room-tokyo.carried-partly.json";
import rentDraft from "../../../tests/data/interface/rent-one-room-tokyo.draft.json";
import rentModel from "../../../tests/data/interface/rent-one-room-tokyo.model.json";
import rentSaved from "../../../tests/data/interface/rent-one-room-tokyo.saved.json";
import exampleModel from "../../../tests/data/interface/rent-a-or-b.model.json";
import {
  addCriterion,
  addOption,
  anchorWaiting,
  blankDraft,
  chooseLevel,
  confirmAnchor,
  confirmAnchors,
  confirmOrder,
  damage,
  issues,
  moveLevel,
  normalize,
  orderWaiting,
  removeCriterion,
  rescaleWeights,
  scoreDirectly,
  setAnchor,
  setCell,
  setCriterionText,
  setLevelScore,
  setWeightsByUser,
  shares,
  tooNew,
  toModel,
  unconfirmed,
  type Draft,
  type DraftCriterion,
  type DraftLevel,
  type SuggestedAnchor,
  type SuggestedOrder,
} from "./draft";

const FILES = "../../../tests/data/interface";

/** Whether every level sits at an equal step from its neighbours, as a new decision starts. */
function evenlySpaced(levels: DraftLevel[]): boolean {
  const steps = levels.length - 1;
  return levels.every((l, i) => Math.abs(l.score - (10 * i) / steps) < 1e-9);
}

/** What a file holds once it is written and read again. */
function saved(x: unknown): unknown {
  return JSON.parse(JSON.stringify(x));
}

function criterion(d: Draft, id: string): DraftCriterion {
  return d.criteria.find((c) => c.id === id)!;
}

function anchor(d: Draft, id: string, side: "bad" | "good"): SuggestedAnchor {
  return criterion(d, id).anchors![side] as SuggestedAnchor;
}

function order(d: Draft, id: string): SuggestedOrder {
  return criterion(d, id).level_order as SuggestedOrder;
}

function levelIds(d: Draft, id: string): string[] {
  return criterion(d, id).levels!.map((l) => l.id);
}

function fresh(): Draft {
  return normalize(rentDraft);
}

// ---------- version 1 files ----------

test("the example normalizes, including the shorthand values", () => {
  const d = normalize(example);
  expect(d.options.map((o) => o.id)).toEqual(["a", "b"]);
  expect(d.scores.a!.rent!.value).toEqual({ kind: "exact", value: 78000 });
  expect(d.scores.a!.commute!.value).toEqual({ kind: "range", low: 25, high: 35 });
  expect(d.scores.b!.light!.value).toEqual({ kind: "three_point", low: 4, mode: 5, high: 7 });
  expect(d.scores.b!.commute!.source).toEqual({ type: "user_input" });
  expect(d.weights.values).toEqual({ rent: 30, commute: 35, light: 15, size: 20 });
  expect(issues(d)).toEqual([]);
  expect(unconfirmed(d)).toEqual([]);
});

test("a version 1 file becomes version 2 with every reference value the person's own", async () => {
  const d = normalize(example);
  expect(d.schema_version).toBe(2);
  expect(d.problem).toBeNull();
  expect(d.dependencies).toEqual([]);
  expect(d.weights.set_by_user).toBe(false);
  for (const c of d.criteria) {
    expect(c.anchors).toEqual({ bad: { origin: "user" }, good: { origin: "user" } });
    expect([c.from_problem, c.levels, c.level_order]).toEqual([null, null, null]);
  }
  const m = toModel(d)!;
  expect(m.schema_version).toBe(2);
  expect(m.scores.a!.light).toEqual({
    value: { kind: "range", low: 6, high: 8 },
    unit: "分",
    source: { type: "user_input" },
    confirmed: false,
    level: null,
  });
  expect(m.constraints).toEqual([{ criterion: "rent", op: "<=", threshold: 85000 }]);
  // The engine's tests solve this file and compare with the version 1 file itself.
  await expect(JSON.stringify(m, null, 2) + "\n").toMatchFileSnapshot(`${FILES}/rent-a-or-b.model.json`);
});

test("a file from a newer version is recognised, and nothing older is", () => {
  expect(tooNew({ schema_version: 3 })).toBe(3);
  for (const fine of [{ schema_version: 2 }, { schema_version: 1 }, {}, null, { schema_version: "9" }]) {
    expect(tooNew(fine)).toBeNull();
  }
});

// ---------- version 2 files are read and written without loss ----------

test.each([
  ["rent-one-room-tokyo", rentDraft],
  ["buy-a-laptop", laptopDraft],
  ["buy-a-used-phone", phoneDraft],
])("the draft the engine builds from %s comes back unchanged", (_, file) => {
  // 往返测试：后端 instantiate 生成的草稿，读入再写出，内容相同。
  const d = normalize(file);
  expect(saved(d)).toEqual(file);
  expect(saved(normalize(saved(d)))).toEqual(file);
  // Every suggestion still waits, and the cells are still empty.
  expect(unconfirmed(d).length).toBeGreaterThan(0);
  expect(unconfirmed(d).every((path) => path.startsWith("criteria."))).toBe(true);
  expect(toModel(d)).toBeNull();
});

test.each([
  ["everything carried over", rentCarried],
  ["some of it carried over", rentCarriedPartly],
])("a draft with %s from the last decision comes back unchanged", (_, answer) => {
  // What the service writes when a new decision carries over from the last one: marks that
  // say "confirmed" and "changed" next to cells that are all still empty.
  const file = answer.model;
  const d = normalize(file);
  expect(saved(d)).toEqual(file);
  expect(saved(normalize(saved(d)))).toEqual(file);
  // What the service says it did not carry is exactly what still waits here...
  const said = answer.carried.filter((item) => !item.carried && item.target !== "weights").map((item) => item.target);
  expect(unconfirmed(d)).toEqual(said);
  // ...and what it carried reads as the person's own doing, with the suggestion kept beside it.
  expect(anchor(d, "area", "good")).toMatchObject({ state: "changed", suggested: 30 });
  expect(criterion(d, "area").good).toBe(35);
  expect(order(d, "light").state).toBe("confirmed");
  expect(criterion(d, "light").levels!.map((l) => l.score)).toEqual([0, 3, 10]);
  // Carried or not, there are no numbers yet: this is not a decision the engine would take.
  expect(issues(d).length).toBeGreaterThan(0);
  expect(toModel(d)).toBeNull();
});

test("carrying over everything leaves nothing to confirm, and carrying over some leaves the rest", () => {
  expect(unconfirmed(normalize(rentCarried.model))).toEqual([]);
  expect(normalize(rentCarried.model).weights.set_by_user).toBe(true);
  expect(levelIds(normalize(rentCarried.model), "noise")).toEqual(["loud", "calm", "heard", "silent"]);
  const partly = normalize(rentCarriedPartly.model);
  expect(unconfirmed(partly)).toEqual(["criteria.rent.bad", "criteria.commute.good", "criteria.noise.level_order"]);
  expect(anchorWaiting(criterion(partly, "rent"), "bad")).toBe(true);
  expect(anchorWaiting(criterion(partly, "rent"), "good")).toBe(false);
  expect(orderWaiting(criterion(partly, "noise"))).toBe(true);
  expect(partly.weights.set_by_user).toBe(false);
});

test("a finished decision made from a problem comes back unchanged, as a draft and as a model", () => {
  // One reference value changed, the middle levels rescored, one cell scored directly,
  // a constraint, weights set by the person: examples/rent-three-rooms.json has them all.
  const d = normalize(rooms);
  expect(saved(d)).toEqual(rooms);
  expect(issues(d)).toEqual([]);
  expect(unconfirmed(d)).toEqual([]);
  expect(saved(toModel(d))).toEqual(rooms);
});

test("what waits is listed in the engine's order", () => {
  expect(unconfirmed(fresh())).toEqual([
    "criteria.rent.bad",
    "criteria.rent.good",
    "criteria.commute.bad",
    "criteria.commute.good",
    "criteria.area.bad",
    "criteria.area.good",
    "criteria.light.level_order",
    "criteria.noise.level_order",
  ]);
});

test("a mark that is missing or unreadable waits, and is never read as confirmed", () => {
  const file = saved(rentDraft) as typeof rentDraft;
  const [rent, commute, area, light, noise] = file.criteria as unknown as Record<string, unknown>[];
  delete rent!.anchors; // gone altogether
  (commute!.anchors as Record<string, unknown>).bad = { origin: "problem", state: "confirmed" }; // no suggestion, no basis
  (area!.anchors as Record<string, unknown>).good = { origin: "me" };
  delete light!.level_order;
  (noise!.level_order as Record<string, unknown>).state = "approved";
  const d = normalize(file);
  expect(criterion(d, "rent").anchors).toEqual({ bad: null, good: null });
  expect(criterion(d, "commute").anchors!.bad).toBeNull();
  expect(criterion(d, "area").anchors!.good).toBeNull();
  expect(unconfirmed(d)).toEqual([
    "criteria.rent.bad",
    "criteria.rent.good",
    "criteria.commute.bad",
    "criteria.commute.good",
    "criteria.area.bad",
    "criteria.area.good",
    "criteria.light.level_order",
    "criteria.noise.level_order",
  ]);
  // Typing over a missing mark does not settle it. Confirming does: the person vouches for it.
  let next = setAnchor(d, "rent", "bad", 120000);
  expect(anchorWaiting(criterion(next, "rent"), "bad")).toBe(true);
  next = confirmAnchors(next, "rent");
  expect(criterion(next, "rent").anchors).toEqual({ bad: { origin: "user" }, good: { origin: "user" } });
  next = confirmOrder(next, "light");
  expect(criterion(next, "light").level_order).toEqual({ origin: "user" });
});

test("a mark that says confirmed about another value than the suggested one waits", () => {
  const file = saved(rentDraft) as typeof rentDraft;
  file.criteria[0]!.bad = 999;
  file.criteria[0]!.anchors!.bad.state = "confirmed";
  file.criteria[3]!.level_order!.state = "confirmed";
  file.criteria[3]!.levels!.reverse();
  const d = normalize(file);
  expect(anchorWaiting(criterion(d, "rent"), "bad")).toBe(true);
  expect(orderWaiting(criterion(d, "light"))).toBe(true);
  // Confirming it says what it is: the person's own value, not the suggestion.
  expect(anchor(confirmAnchor(d, "rent", "bad"), "rent", "bad").state).toBe("changed");
  expect(order(confirmOrder(d, "light"), "light").state).toBe("changed");
});

// ---------- reference values ----------

test("confirming the reference values of a criterion leaves every other criterion waiting", () => {
  const d = confirmAnchors(fresh(), "rent");
  expect(anchor(d, "rent", "bad")).toEqual({ ...anchor(fresh(), "rent", "bad"), state: "confirmed" });
  expect(anchor(d, "rent", "good").state).toBe("confirmed");
  expect(unconfirmed(d)).toEqual(unconfirmed(fresh()).slice(2));
  expect(confirmAnchors(d, "rent")).toEqual(d);
});

test("confirming one reference value leaves the other one waiting", () => {
  // 重点检查的情况第 10 条。
  const d = confirmAnchor(fresh(), "rent", "good");
  expect(anchor(d, "rent", "good").state).toBe("confirmed");
  expect(anchor(d, "rent", "bad").state).toBe("unconfirmed");
  expect(unconfirmed(d).slice(0, 2)).toEqual(["criteria.rent.bad", "criteria.commute.bad"]);
});

test("changing a reference value makes it the person's own and keeps what was suggested", () => {
  const before = anchor(fresh(), "area", "good");
  const d = setAnchor(fresh(), "area", "good", 35);
  expect(criterion(d, "area").good).toBe(35);
  expect(anchor(d, "area", "good")).toEqual({ ...before, state: "changed" });
  expect(anchor(d, "area", "bad").state).toBe("unconfirmed"); // the other one still waits
  expect(unconfirmed(d)).not.toContain("criteria.area.good");
  expect(unconfirmed(d)).toContain("criteria.area.bad");
});

test("typing a value and undoing it is not a confirmation", () => {
  let d = setAnchor(fresh(), "rent", "bad", 11000); // a digit deleted on the way
  expect(anchor(d, "rent", "bad").state).toBe("changed");
  d = setAnchor(d, "rent", "bad", null); // the field emptied
  expect(anchor(d, "rent", "bad").state).toBe("changed");
  d = setAnchor(d, "rent", "bad", 110000); // back at what the file suggested
  expect(anchor(d, "rent", "bad").state).toBe("unconfirmed");
  expect(unconfirmed(d)).toContain("criteria.rent.bad");
  // A value that was confirmed stays confirmed while it is the suggested one …
  d = confirmAnchor(d, "rent", "bad");
  expect(anchor(setAnchor(d, "rent", "bad", 110000), "rent", "bad").state).toBe("confirmed");
  // … and has to be confirmed again after it was something else in between.
  d = setAnchor(setAnchor(d, "rent", "bad", 1), "rent", "bad", 110000);
  expect(anchor(d, "rent", "bad").state).toBe("unconfirmed");
});

test("an empty reference value cannot be confirmed, and the scale of levels cannot be moved", () => {
  const emptied = setAnchor(fresh(), "rent", "bad", null);
  expect(confirmAnchor(emptied, "rent", "bad")).toEqual(emptied);
  expect(setAnchor(fresh(), "light", "bad", 3)).toEqual(fresh());
  expect(confirmAnchors(fresh(), "light")).toEqual(fresh());
});

// ---------- levels ----------

test("the order of levels is confirmed as it is, or adjusted", () => {
  const d = confirmOrder(fresh(), "light");
  expect(order(d, "light")).toEqual({ origin: "problem", suggested: ["dark", "fair", "bright"], state: "confirmed" });
  expect(unconfirmed(d)).not.toContain("criteria.light.level_order");
  expect(unconfirmed(d)).toContain("criteria.noise.level_order");

  const moved = moveLevel(fresh(), "noise", "heard", 1);
  expect(levelIds(moved, "noise")).toEqual(["loud", "calm", "heard", "silent"]);
  expect(order(moved, "noise")).toEqual({
    origin: "problem",
    suggested: ["loud", "heard", "calm", "silent"],
    state: "changed",
  });
  // The scores stay with the places: still 0 at the worst and 10 at the best.
  expect(criterion(moved, "noise").levels!.map((l) => l.score)).toEqual(
    criterion(fresh(), "noise").levels!.map((l) => l.score),
  );
  expect(criterion(moved, "noise").levels![1]).toMatchObject({ id: "calm", label: "关窗后安静" });
  // Moved back, it is the suggestion again and waits again.
  const back = moveLevel(moved, "noise", "heard", -1);
  expect(levelIds(back, "noise")).toEqual(["loud", "heard", "calm", "silent"]);
  expect(order(back, "noise").state).toBe("unconfirmed");
  // Nothing moves past either end.
  expect(moveLevel(fresh(), "noise", "loud", -1)).toEqual(fresh());
  expect(moveLevel(fresh(), "noise", "silent", 1)).toEqual(fresh());
  expect(moveLevel(fresh(), "rent", "loud", 1)).toEqual(fresh());
});

test("a new decision has its levels at equal steps", () => {
  expect(criterion(fresh(), "light").levels!.map((l) => l.score)).toEqual([0, 5, 10]);
  expect(evenlySpaced(criterion(fresh(), "noise").levels!)).toBe(true);
  expect(evenlySpaced(criterion(setLevelScore(fresh(), "noise", "heard", 2), "noise").levels!)).toBe(false);
});

test("choosing a level fills the cell with that level's score", () => {
  const d = chooseLevel(fresh(), "o1", "light", "fair");
  expect(d.scores.o1!.light).toEqual({
    value: { kind: "exact", value: 5 },
    unit: "",
    source: { type: "user_input" },
    confirmed: false,
    level: "fair",
  });
  expect(issues(d).map((p) => p.path)).not.toContain("scores.o1.light");
  expect(chooseLevel(fresh(), "o1", "light", "nope")).toEqual(fresh());
  expect(chooseLevel(fresh(), "o1", "rent", "fair")).toEqual(fresh());
});

test("moving the score of a level in between takes along the cells that chose it", () => {
  // 重点检查的情况第 6 条。
  let d = chooseLevel(fresh(), "o1", "noise", "heard");
  d = chooseLevel(d, "o2", "noise", "calm");
  d = chooseLevel(d, "o3", "noise", "heard");
  d = setLevelScore(d, "noise", "heard", 2);
  expect(criterion(d, "noise").levels!.map((l) => l.score)).toEqual([0, 2, (10 * 2) / 3, 10]);
  expect(d.scores.o1!.noise!.value).toEqual({ kind: "exact", value: 2 });
  expect(d.scores.o3!.noise!.value).toEqual({ kind: "exact", value: 2 });
  expect(d.scores.o2!.noise!.value).toEqual({ kind: "exact", value: (10 * 2) / 3 });
  expect(issues(d).filter((p) => p.message === "选的档位和格子里的分数对不上，请重新选一次")).toEqual([]);
  // The order of the levels is a different thing and still waits.
  expect(order(d, "noise").state).toBe("unconfirmed");
});

test("the scores of the levels never fall from worse to better, and the ends stay", () => {
  let d = setLevelScore(fresh(), "noise", "heard", 9); // past its better neighbour
  expect(criterion(d, "noise").levels!.map((l) => l.score)).toEqual([0, (10 * 2) / 3, (10 * 2) / 3, 10]);
  d = setLevelScore(d, "noise", "calm", -4); // past its worse neighbour
  expect(criterion(d, "noise").levels!.map((l) => l.score)).toEqual([0, (10 * 2) / 3, (10 * 2) / 3, 10]);
  d = setLevelScore(fresh(), "noise", "calm", 1);
  expect(criterion(d, "noise").levels!.map((l) => l.score)).toEqual([0, 10 / 3, 10 / 3, 10]);
  for (const end of ["loud", "silent"]) expect(setLevelScore(fresh(), "noise", end, 5)).toEqual(fresh());
  expect(setLevelScore(fresh(), "noise", "heard", Number.NaN)).toEqual(fresh());
});

test("moving a level takes along the cells that chose it", () => {
  let d = chooseLevel(fresh(), "o1", "noise", "heard");
  d = chooseLevel(d, "o2", "noise", "silent");
  d = moveLevel(d, "noise", "heard", 1); // "heard" now sits where "calm" sat
  expect(d.scores.o1!.noise).toMatchObject({ level: "heard", value: { kind: "exact", value: (10 * 2) / 3 } });
  expect(d.scores.o2!.noise).toMatchObject({ level: "silent", value: { kind: "exact", value: 10 } });
});

test("a cell can be scored directly instead, and then no longer follows a level", () => {
  let d = chooseLevel(fresh(), "o1", "light", "fair");
  d = scoreDirectly(d, "o1", "light");
  expect(d.scores.o1!.light).toMatchObject({ level: null, value: { kind: "exact", value: 5 } });
  d = setLevelScore(d, "light", "fair", 2);
  expect(d.scores.o1!.light!.value).toEqual({ kind: "exact", value: 5 }); // it is the person's number now
  d = setCell(d, "o1", "light", { ...d.scores.o1!.light!, value: { kind: "range", low: 3, high: 7 } });
  expect(issues(d).map((p) => p.path)).not.toContain("scores.o1.light");
  expect(scoreDirectly(fresh(), "o1", "rent")).toEqual(fresh());
});

test("a level that disagrees with the score in its cell is an issue; one the criterion lacks is dropped", () => {
  const file = saved(rentDraft) as typeof rentDraft;
  const cells = file.scores as unknown as Record<string, Record<string, Record<string, unknown>>>;
  cells.o1!.light = { value: { kind: "exact", value: 4 }, level: "fair" };
  cells.o2!.light = { value: { kind: "exact", value: 5 }, level: "medium" };
  cells.o3!.rent = { value: { kind: "exact", value: 80000 }, level: "fair" };
  const d = normalize(file);
  expect(issues(d)).toContainEqual({ path: "scores.o1.light", message: "选的档位和格子里的分数对不上，请重新选一次" });
  expect(d.scores.o2!.light).toMatchObject({ level: null, value: { kind: "exact", value: 5 } });
  expect(d.scores.o3!.rent!.level).toBeNull();
  expect(issues(chooseLevel(d, "o1", "light", "fair")).map((p) => p.path)).not.toContain("scores.o1.light");
});

test("a table of levels the engine would refuse is an issue", () => {
  const file = saved(rentDraft) as typeof rentDraft;
  file.criteria[3]!.levels![1]!.score = 11;
  expect(issues(normalize(file)).map((p) => p.path)).toContain("criteria.light.levels");
  file.criteria[3]!.levels = [file.criteria[3]!.levels![0]!];
  expect(issues(normalize(file)).map((p) => p.path)).toContain("criteria.light.levels");
});

// ---------- structure ----------

test("renaming a criterion, or changing its unit, makes it the person's own", () => {
  expect(criterion(fresh(), "rent").from_problem).toBe("rent");
  const renamed = setCriterionText(fresh(), "rent", { name: "月租" });
  expect(criterion(renamed, "rent")).toMatchObject({ name: "月租", from_problem: null });
  expect(criterion(renamed, "commute").from_problem).toBe("commute");
  expect(criterion(setCriterionText(fresh(), "rent", { unit: "万日元/月" }), "rent").from_problem).toBeNull();
  // Its reference values keep their marks: a new name confirms nothing.
  expect(unconfirmed(renamed)).toEqual(unconfirmed(fresh()));
  // Writing the same text again changes nothing.
  expect(setCriterionText(fresh(), "rent", { name: "房租", unit: "日元/月" })).toEqual(fresh());
});

test("a criterion cannot say it came from a problem when the decision names none", () => {
  const file = { ...(saved(rentDraft) as typeof rentDraft), problem: null };
  expect(normalize(file).criteria.map((c) => c.from_problem)).toEqual([null, null, null, null, null]);
});

test("removing a criterion removes everything that names it", () => {
  let d = fresh();
  expect(d.dependencies.map((dep) => dep.criteria)).toEqual([
    ["rent", "light"],
    ["rent", "area"],
    ["rent", "commute"],
  ]);
  d = { ...d, constraints: [{ criterion: "commute", op: "<=", threshold: 55 }] };
  d = removeCriterion(d, "commute");
  expect(d.dependencies.map((dep) => dep.criteria)).toEqual([
    ["rent", "light"],
    ["rent", "area"],
  ]);
  expect(d.constraints).toEqual([]);
  expect(d.weights.values.commute).toBeUndefined();
  for (const o of d.options) expect(d.scores[o.id]!.commute).toBeUndefined();
  expect(removeCriterion(d, "rent").dependencies).toEqual([]);
});

test("what cannot stand in a decision is not read from a file", () => {
  const file = saved(rentDraft) as Record<string, unknown>;
  file.constraints = [
    { criterion: "light", op: ">=", threshold: 5 }, // levels cannot carry a constraint
    { criterion: "nowhere", op: "<=", threshold: 1 },
    { criterion: "rent", op: "<=", threshold: 90000 },
  ];
  file.dependencies = [
    { criteria: ["rent", "nowhere"], note: "x" },
    { criteria: ["rent", "rent"], note: "x" },
    { criteria: ["rent"], note: "x" },
    { criteria: ["rent", "area"], note: "同一个地段里，面积越大房租越高。" },
  ];
  const d = normalize(file);
  expect(d.constraints).toEqual([{ criterion: "rent", op: "<=", threshold: 90000 }]);
  expect(d.dependencies).toEqual([{ criteria: ["rent", "area"], note: "同一个地段里，面积越大房租越高。" }]);
});

test("adding and removing keeps every option × criterion cell and every weight", () => {
  let d = normalize(example);
  d = addOption(d);
  d = addCriterion(d);
  const optionIds = d.options.map((o) => o.id);
  const criterionIds = d.criteria.map((c) => c.id);
  for (const o of optionIds) expect(Object.keys(d.scores[o]!).sort()).toEqual([...criterionIds].sort());
  expect(Object.keys(d.weights.values).sort()).toEqual([...criterionIds].sort());
  // A criterion the person adds is theirs from the start.
  expect(d.criteria.at(-1)).toMatchObject({
    from_problem: null,
    anchors: { bad: { origin: "user" }, good: { origin: "user" } },
    levels: null,
    level_order: null,
  });
  expect(d.weights.set_by_user).toBe(false);
  d = removeCriterion(d, "rent");
  expect(d.constraints).toEqual([]); // the rent constraint went with it
  for (const o of optionIds) expect(d.scores[o]!.rent).toBeUndefined();
  expect(d.weights.values.rent).toBeUndefined();
});

// ---------- weights ----------

test("setting weights is remembered; a conversion after a reference value moved is not", () => {
  expect(fresh().weights.set_by_user).toBe(false);
  const converted = rescaleWeights(fresh(), { rent: 40, commute: 15, area: 15, light: 15, noise: 15 });
  expect(converted.weights).toMatchObject({ set_by_user: false, pairwise: null });
  expect(converted.weights.values.rent).toBe(40);
  const set = setWeightsByUser(fresh(), { values: { ...fresh().weights.values, rent: 80 } });
  expect(set.weights).toMatchObject({ set_by_user: true, certainty: "medium" });
  expect(setWeightsByUser(fresh(), { certainty: "high" }).weights).toMatchObject({ set_by_user: true, certainty: "high" });
  // Once set, a later conversion does not take the mark away.
  expect(rescaleWeights(set, { rent: 1, commute: 1, area: 1, light: 1, noise: 1 }).weights.set_by_user).toBe(true);
});

test("shares normalize the weights", () => {
  expect(shares(normalize(example))).toEqual({ rent: 0.3, commute: 0.35, light: 0.15, size: 0.2 });
});

// ---------- from a draft to a decision the engine accepts ----------

test("filled in and confirmed criterion by criterion, a draft becomes a decision", async () => {
  let d = fresh();
  // The values: numbers, a range, levels, and one cell of a levels criterion scored directly.
  const numbers: Record<string, [number, number, number]> = {
    rent: [92000, 105000, 78000],
    area: [25, 22, 28],
  };
  d.options.forEach((o, i) => {
    for (const [id, column] of Object.entries(numbers)) {
      d = setCell(d, o.id, id, { ...d.scores[o.id]![id]!, value: { kind: "exact", value: column[i]! } });
    }
    const commute = [30, 12, 45][i]!;
    d = setCell(d, o.id, "commute", {
      ...d.scores[o.id]!.commute!,
      value: { kind: "range", low: commute, high: commute + 10 },
    });
    d = chooseLevel(d, o.id, "noise", ["calm", "heard", "silent"][i]!);
  });
  d = chooseLevel(d, "o1", "light", "fair");
  d = chooseLevel(d, "o2", "light", "bright");
  d = chooseLevel(d, "o3", "light", "dark");
  d = scoreDirectly(d, "o3", "light");
  d = setCell(d, "o3", "light", { ...d.scores.o3!.light!, value: { kind: "range", low: 3, high: 7 } });
  expect(issues(d)).toEqual([]);

  // Complete, and still nothing the engine would compute with.
  expect(unconfirmed(d)).toHaveLength(8);
  expect(toModel(d)).not.toBeNull();

  // The suggestions, one criterion at a time.
  d = confirmAnchors(d, "rent");
  d = confirmAnchors(d, "commute");
  d = setAnchor(d, "area", "good", 35);
  expect(unconfirmed(d)).toEqual([
    "criteria.area.bad",
    "criteria.light.level_order",
    "criteria.noise.level_order",
  ]);
  d = confirmAnchors(d, "area");
  d = confirmOrder(d, "light");
  d = moveLevel(d, "noise", "heard", 1);
  expect(unconfirmed(d)).toEqual([]);

  // The preferences.
  d = setLevelScore(d, "light", "fair", 3);
  d = setWeightsByUser(d, { values: { rent: 35, commute: 25, area: 10, light: 15, noise: 15 } });
  d = { ...d, constraints: [{ criterion: "commute", op: "<=", threshold: 55 }] };
  expect(issues(d)).toEqual([]);

  const model = toModel(d)!;
  expect(model.schema_version).toBe(2);
  expect(model.problem).toEqual(rentDraft.problem);
  expect(model.dependencies).toEqual(rentDraft.dependencies);
  expect(model.scores.o1!.light).toMatchObject({ level: "fair", value: { kind: "exact", value: 3 } });
  // Every suggestion is still there with its basis; only the states moved.
  model.criteria.forEach((c, i) => {
    const before = rentDraft.criteria[i]!;
    expect(c.from_problem).toBe(before.from_problem);
    for (const side of ["bad", "good"] as const) {
      const mark = c.anchors?.[side];
      if (mark?.origin === "problem") {
        expect(mark.suggested).toBe(before.anchors![side].suggested);
        expect(mark.basis).toEqual(before.anchors![side].basis);
      }
    }
  });
  // The engine's tests load these two files: what is sent to it, and what is saved.
  await expect(JSON.stringify(model, null, 2) + "\n").toMatchFileSnapshot(`${FILES}/rent-one-room-tokyo.model.json`);
  await expect(JSON.stringify(d, null, 2) + "\n").toMatchFileSnapshot(`${FILES}/rent-one-room-tokyo.saved.json`);
});

// ---------- unfinished drafts ----------

test("a blank draft lists what is missing and is not a model yet", () => {
  const d = blankDraft();
  const paths = issues(d).map((p) => p.path);
  expect(paths).toContain("title");
  expect(paths).toContain("criteria.c1.bad");
  expect(paths).toContain("scores.o1.c1");
  expect(toModel(d)).toBeNull();
  expect(unconfirmed(d)).toEqual([]);
});

test("value issues name the cell", () => {
  let d = normalize(example);
  d = setCell(d, "a", "commute", { ...d.scores.a!.commute!, value: { kind: "range", low: 35, high: 25 } });
  expect(issues(d)).toEqual([{ path: "scores.a.commute", message: "最低必须小于最高" }]);
  d = setCell(d, "a", "commute", {
    ...d.scores.a!.commute!,
    value: { kind: "three_point", low: 1, mode: 9, high: 5 },
  });
  expect(issues(d)[0]!.message).toBe("最可能值必须在最低和最高之间");
});

test("equal anchors are an issue", () => {
  const d = normalize({ ...example, criteria: [{ id: "x", name: "x", bad: 1, good: 1 }] });
  expect(issues(d).some((p) => p.path === "criteria.x.good" && p.message === "“差”和“好”不能相等")).toBe(true);
});

test("imported values wait for confirmation and removed sources count as damage", () => {
  const d = normalize({
    ...example,
    scores: {
      ...example.scores,
      a: {
        ...example.scores.a,
        rent: { value: { kind: "exact", value: 1 }, source: { type: "imported", file: "rent.csv", location: "B2" } },
      },
    },
  });
  expect(unconfirmed(d)).toEqual(["scores.a.rent"]);
  expect(toModel(d)!.scores.a!.rent!.confirmed).toBe(false); // the engine refuses it, too
  expect(
    damage({
      ...example,
      scores: {
        ...example.scores,
        a: { ...example.scores.a, rent: { value: { kind: "exact", value: 1 }, source: { type: "quoted", quote: "一万" } } },
      },
    }).map((p) => p.path),
  ).toContain("scores.a.rent.source");
  expect(
    damage({
      ...example,
      scores: {
        ...example.scores,
        a: {
          ...example.scores.a,
          rent: { value: { kind: "exact", value: 1 }, source: { type: "llm_inferred", reason: "x" } },
        },
      },
    }).map((p) => p.path),
  ).toContain("scores.a.rent.source");
});

test("normalize survives junk", () => {
  const junk = [
    null,
    3,
    "x",
    [],
    { options: "no", criteria: [1, null] },
    { schema_version: 2, problem: 7, criteria: [{ id: "a", levels: [1, { id: "x" }], level_order: 3 }], dependencies: [1] },
    { schema_version: 2, criteria: [{ id: "a", anchors: { bad: 1, good: { origin: "problem", basis: { reason: "r", quotes: [1] } } } }] },
  ];
  for (const x of junk) {
    expect(() => normalize(x)).not.toThrow();
    expect(() => issues(normalize(x))).not.toThrow();
    expect(() => unconfirmed(normalize(x))).not.toThrow();
    expect(() => toModel(normalize(x))).not.toThrow();
  }
});

// ---------- files that are not opened ----------

// A file as it comes off the disk, to be damaged at will: these tests write what no type allows.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Loose = Record<string, any>;

test("nothing the interface or the service writes counts as unreadable", () => {
  const drafts = [
    example,
    rooms,
    laptopDraft,
    phoneDraft,
    rentDraft,
    rentSaved,
    rentModel,
    exampleModel,
    rentCarried.model,
    rentCarriedPartly.model,
  ];
  for (const file of drafts) {
    expect(damage(file)).toEqual([]);
    // ...and neither does the same file once this interface has read it and written it back.
    expect(damage(saved(normalize(file)))).toEqual([]);
  }
  expect(damage(saved(blankDraft()))).toEqual([]);
  let edited = confirmAnchors(fresh(), "rent");
  edited = chooseLevel(edited, "o1", "light", "bright");
  edited = scoreDirectly(edited, "o1", "light");
  edited = removeCriterion(addCriterion(addOption(edited)), "area");
  expect(damage(saved(edited))).toEqual([]);
});

test("a file with what only version 2 has, that does not say it is version 2, is unreadable", () => {
  // Read as version 1 it would hand every reference value to the person as their own.
  const stripped = saved(rentDraft) as Loose;
  delete stripped.schema_version;
  for (const c of stripped.criteria) delete c.anchors;
  expect(damage(stripped).map((x) => x.path)).toContain("problem");
  expect(damage({ ...saved(rentDraft) as object, schema_version: 1 }).length).toBeGreaterThan(0);
  expect(damage({ ...saved(rentDraft) as object, schema_version: "2" }).map((x) => x.path)).toContain("schema_version");
  expect(damage({ schema_version: 1, criteria: [{ id: "a", anchors: "x" }] }).map((x) => x.path)).toEqual([
    "criteria.a.anchors",
  ]);
  expect(damage({ schema_version: 1, scores: { o: { a: { value: 1, level: "low" } } } })).toHaveLength(1);
  expect(damage({ schema_version: 1, weights: { set_by_user: false } })).toHaveLength(1);
  expect(damage(7)).toHaveLength(1);
});

test("version 2 content that cannot be read makes the file unreadable", () => {
  const base = saved(rentDraft) as Loose;
  const paths = (change: (d: Loose) => void) => {
    const d = saved(base) as Loose;
    change(d);
    return damage(d).map((x) => x.path);
  };
  expect(paths((d) => (d.problem.version = "1"))).toContain("problem");
  expect(paths((d) => (d.problem = null))).toContain("criteria.rent.from_problem");
  expect(paths((d) => (d.scores.o1.rent = { value: { kind: "exact", value: 1 }, source: { type: "llm_infered" } }))).toEqual([
    "scores.o1.rent.source",
  ]);
  expect(paths((d) => (d.scores.o1.rent = { value: { kind: "exact", value: 1 }, source: "web" }))).toEqual([
    "scores.o1.rent.source",
  ]);
  expect(paths((d) => (d.scores.o1.light = { value: { kind: "exact", value: 5 }, level: "nope" }))).toEqual([
    "scores.o1.light.level",
  ]);
  expect(paths((d) => (d.scores.o1.rent = { value: { kind: "exact", value: 5 }, level: "bright" }))).toEqual([
    "scores.o1.rent.level",
  ]);
  const light = (d: Loose) => d.criteria.find((c: Loose) => c.id === "light");
  expect(paths((d) => (light(d).levels[1].score = null))).toEqual(["criteria.light.levels"]);
  expect(paths((d) => (light(d).levels[0].score = 1))).toEqual(["criteria.light.levels"]);
  expect(paths((d) => (light(d).levels[1].id = light(d).levels[0].id))).toContain("criteria.light.levels");
  expect(paths((d) => (light(d).anchors = { bad: { origin: "user" }, good: { origin: "user" } }))).toEqual([
    "criteria.light.anchors",
  ]);
  expect(paths((d) => (d.criteria[0].level_order = { origin: "user" }))).toEqual(["criteria.rent.level_order"]);
  expect(paths((d) => d.constraints.push({ criterion: "light", op: ">=", threshold: 5 }))).toEqual(["constraints.0"]);
  expect(paths((d) => (d.dependencies = [{ criteria: ["rent", "gone"], note: "x" }]))).toEqual(["dependencies.0"]);
});

test("a mark that says \"user\" and something else besides waits", () => {
  const d = saved(rentDraft) as Loose;
  d.criteria[0].anchors.bad = { ...d.criteria[0].anchors.bad, origin: "user" };
  const light = d.criteria.find((c: Loose) => c.id === "light");
  light.level_order = { ...light.level_order, origin: "user" };
  const read = normalize(d);
  expect(criterion(read, "rent").anchors!.bad).toBeNull();
  expect(criterion(read, "light").level_order).toBeNull();
  expect(unconfirmed(read)).toEqual(expect.arrayContaining(["criteria.rent.bad", "criteria.light.level_order"]));
});

test("typing the suggested number over a mark that said \"confirmed\" about another number does not confirm it", () => {
  const d = saved(rentDraft) as Loose;
  const suggested = d.criteria[0].anchors.bad.suggested as number;
  d.criteria[0].anchors.bad.state = "confirmed";
  d.criteria[0].bad = suggested + 1;
  const read = normalize(d);
  expect(anchorWaiting(criterion(read, "rent"), "bad")).toBe(true);
  const typed = setAnchor(read, "rent", "bad", suggested);
  expect(anchor(typed, "rent", "bad").state).toBe("unconfirmed");
  expect(anchorWaiting(criterion(typed, "rent"), "bad")).toBe(true);
  // A confirmed value typed again as it stands is still confirmed.
  const confirmed = confirmAnchors(fresh(), "rent");
  expect(anchor(setAnchor(confirmed, "rent", "bad", suggested), "rent", "bad").state).toBe("confirmed");
});

test("ids that are also names of what every object inherits are ordinary ids", () => {
  const names = { rent: "__proto__", commute: "constructor", area: "toString", light: "hasOwnProperty", noise: "valueOf" };
  const text = Object.entries(names).reduce(
    (all, [from, to]) => all.replaceAll(`"${from}"`, `"${to}"`),
    JSON.stringify(rentSaved).replaceAll('"o1"', '"__proto__"'),
  );
  const file = JSON.parse(text) as Loose;
  expect(damage(file)).toEqual([]);
  const d = normalize(file);
  expect(saved(d)).toEqual(saved(normalize(saved(d)))); // nothing is lost on the way to disk and back
  const ids = Object.values(names);
  expect(Object.keys(d.weights.values)).toEqual(ids);
  for (const id of ids) expect(typeof d.weights.values[id]).toBe("number");
  expect(Object.keys(d.scores)).toContain("__proto__");
  expect(Object.keys(d.scores.__proto__!)).toEqual(ids);
  const model = toModel(d)!;
  expect(Object.keys(model.weights.values)).toEqual(ids);
  expect(Object.keys(model.scores)).toEqual(d.options.map((o) => o.id));
  expect(Object.keys(shares(d)!)).toEqual(ids);
  // A weight the file does not give is the default, not something inherited.
  const fewer = { ...file.weights.values };
  delete fewer.constructor;
  expect(normalize({ ...file, weights: { ...file.weights, values: fewer } }).weights.values.constructor).toBe(50);
  const grown = addCriterion(addOption(d));
  expect(Object.keys(grown.scores.__proto__!)).toHaveLength(ids.length + 1);
  expect(Object.keys(removeCriterion(grown, "__proto__").weights.values)).not.toContain("__proto__");
});

test("a conversion worked out before a criterion was added or removed does not replace the weights", () => {
  const before = fresh();
  const answer = { rent: 40, commute: 15, area: 15, light: 15, noise: 15 }; // for the five criteria of then
  const added = addCriterion(before);
  const newId = added.criteria.at(-1)!.id;
  const merged = rescaleWeights(added, answer);
  expect(Object.keys(merged.weights.values)).toEqual(added.criteria.map((c) => c.id));
  expect(merged.weights.values[newId]).toBe(added.weights.values[newId]); // untouched
  const held = (d: Draft) => ["rent", "commute", "area", "light", "noise"].reduce((sum, id) => sum + d.weights.values[id]!, 0);
  expect(held(merged)).toBeCloseTo(held(added)); // the others keep their share of the whole...
  expect(merged.weights.values.rent! / merged.weights.values.commute!).toBeCloseTo(40 / 15); // ...in the new proportions
  expect(issues(merged).filter((x) => x.path === "weights")).toEqual([]);

  const removed = removeCriterion(before, "noise");
  const kept = rescaleWeights(removed, answer);
  expect(Object.keys(kept.weights.values)).toEqual(["rent", "commute", "area", "light"]);
  expect(kept.weights.values.rent! / kept.weights.values.area!).toBeCloseTo(40 / 15);
  // A conversion ends the pairwise judgments (made in the old units) but keeps the consistency
  // ratio, which widens the weights' spread: a conversion must not change a verdict.
  const converted = rescaleWeights(
    { ...before, weights: { ...before.weights, consistency_ratio: 0.2, pairwise: [{ a: "rent", b: "commute", ratio: 3 }] } },
    answer,
  );
  expect(converted.weights.consistency_ratio).toBe(0.2);
  expect(converted.weights.pairwise).toBeNull();
});

test("a criterion renamed back to the file's name and unit stands for the file's criterion again", () => {
  const original = { id: "rent", name: criterion(fresh(), "rent").name, unit: criterion(fresh(), "rent").unit };
  const slip = setCriterionText(fresh(), "rent", { name: `${original.name}x` }, original);
  expect(criterion(slip, "rent").from_problem).toBeNull();
  const back = setCriterionText(slip, "rent", { name: original.name }, original);
  expect(criterion(back, "rent").from_problem).toBe("rent");
  // Only exactly back: the same name in another unit is still the person's own.
  const unit = setCriterionText(back, "rent", { unit: "美元" }, original);
  expect(criterion(unit, "rent").from_problem).toBeNull();
  // Without the file at hand nothing is restored.
  expect(criterion(setCriterionText(slip, "rent", { name: original.name }), "rent").from_problem).toBeNull();
  // The marks of the reference values are never touched by a rename.
  expect(criterion(back, "rent").anchors).toEqual(criterion(fresh(), "rent").anchors);
});
