import { normalize } from "../model/draft";
import { href, parse, type Route } from "../router";
import { pastTippingPoint, splitVerdict } from "./ResultStep";
import { positionOf, RATIOS, reconcile } from "./WeightsStep";

test("the verdict splits at the ideographic space", () => {
  expect(splitVerdict("倾向 A　A 在 81% 的情况下胜出（±0.8%）")).toEqual(["倾向 A", "A 在 81% 的情况下胜出（±0.8%）"]);
  expect(splitVerdict("没有空格")).toEqual(["没有空格", ""]);
});

test("a suggested what-if value lies past the tipping point", () => {
  expect(pastTippingPoint(73050, 70000)).toBeGreaterThan(73050);
  expect(pastTippingPoint(74950, 78000)).toBeLessThan(74950);
  expect(pastTippingPoint(0.23, 0.16)).toBeGreaterThan(0.23);
  expect(pastTippingPoint(5, 5)).not.toBe(5);
});

test("slider positions map onto the 1–9 scale and back", () => {
  RATIOS.forEach((r, i) => expect(positionOf(r)).toBe(i));
  expect(positionOf(4)).toBe(2); // on a log scale 4 is nearer 5 than 3
  expect(positionOf(3.5)).toBe(3);
  expect(RATIOS[4]).toBe(1);
});

test("reconcile keeps existing judgments and fills new pairs with 'equal'", () => {
  const c = (id: string) => normalize({ criteria: [{ id, name: id, bad: 0, good: 1 }] }).criteria[0]!;
  const out = reconcile([c("x"), c("y"), c("z")], [{ a: "y", b: "x", ratio: 3 }]);
  expect(out).toEqual([
    { a: "x", b: "y", ratio: 1 / 3 },
    { a: "x", b: "z", ratio: 1 },
    { a: "y", b: "z", ratio: 1 },
  ]);
});

test("routes are read from the hash and written back the same", () => {
  const hash = "a".repeat(64);
  const routes: Route[] = [
    { page: "home" },
    { page: "import" },
    { page: "problem", hash, view: "page" },
    { page: "problem", hash, view: "new" },
    { page: "decision", id: "abcdef123456", step: "weights" },
  ];
  for (const route of routes) expect(parse(href(route))).toEqual(route);
  expect(parse("#/p/")).toEqual({ page: "home" });
  expect(parse("#/nowhere")).toEqual({ page: "home" });
  expect(parse(`#/p/${hash}/else`)).toEqual({ page: "problem", hash, view: "page" });
  expect(parse("#/d/abcdef123456/else")).toEqual({ page: "decision", id: "abcdef123456", step: "model" });
});
