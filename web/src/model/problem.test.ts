import detailFile from "../../../tests/data/interface/rent-one-room-tokyo.problem-detail.json";
import rentDraft from "../../../tests/data/interface/rent-one-room-tokyo.draft.json";
import type { ProblemFile } from "../api/client";
import { normalize, removeCriterion, setCriterionText } from "./draft";
import {
  farOutside,
  optionNames,
  reportSummary,
  sourceOf,
  sourcesAreOld,
  suggestedConstraints,
  switchSuggested,
  valueFarOutside,
  webAddress,
} from "./problem";

const problem = detailFile.problem as unknown as ProblemFile;

test("sources are old once the earliest was looked up more than twelve months ago", () => {
  const today = new Date(2026, 11, 1); // 1 December 2026
  expect(sourcesAreOld("2025-11-30", today)).toBe(true);
  expect(sourcesAreOld("2025-12-01", today)).toBe(false); // twelve months to the day
  expect(sourcesAreOld("2025-12-02", today)).toBe(false);
  expect(sourcesAreOld("2026-11-29", today)).toBe(false);
  expect(sourcesAreOld("2019-01-01", today)).toBe(true);
  expect(sourcesAreOld(null, today)).toBe(false); // no sources is another matter
  expect(sourcesAreOld("last year", today)).toBe(false);
  // The time of day does not matter.
  expect(sourcesAreOld("2025-12-01", new Date(2026, 11, 1, 23, 59))).toBe(false);
  expect(sourcesAreOld("2024-02-29", new Date(2025, 2, 1))).toBe(false);
  expect(sourcesAreOld("2024-02-29", new Date(2025, 2, 2))).toBe(true);
});

test("the summary of a report is its last paragraph", () => {
  const text = "P601 错误 a.b\n  说明\n  改法：改\n\n1 个错误。文件不合规。改完请再校验一次。";
  expect(reportSummary(text)).toBe("1 个错误。文件不合规。改完请再校验一次。");
  expect(reportSummary("没有错误，也没有提醒。")).toBe("没有错误，也没有提醒。");
});

test("only web addresses become links, as the browser will read them", () => {
  expect(webAddress("https://example.org/a")).toBe("https://example.org/a");
  expect(webAddress("http://example.org")).toBe("http://example.org/");
  for (const other of ["javascript:alert(1)", "data:text/html,x", " https://x", "ftp://x", "", null, undefined]) {
    expect(webAddress(other)).toBeNull();
  }
  // An address that is no address.
  expect(webAddress("https://")).toBeNull();
  // A name in front of the host makes an address look like another one: it is dropped, so the
  // text shown is the place the link leads to.
  expect(webAddress("https://www.stats.gov.cn@evil.example/x?y=1")).toBe("https://evil.example/x?y=1");
  expect(webAddress("http://javascript:alert(1)@evil.example/")).toBe("http://evil.example/");
  expect(webAddress("http:///evil.example")).toBe("http://evil.example/");
  expect(webAddress("https://evil.example/a b")).toBe("https://evil.example/a%20b");
});

test("an address on this machine is never made into a link", () => {
  for (const local of [
    "http://127.0.0.1:8765/#/import",
    "http://localhost:8765/",
    "http://app.localhost/",
    "http://[::1]:8765/",
    "http://0.0.0.0/",
    `http://${window.location.hostname}:1/`,
  ]) {
    expect(webAddress(local)).toBeNull();
  }
});

test("a value is far outside the typical range when it is further out than the range is wide", () => {
  // 设计 9.2 的例子：常见范围 7 万到 12 万，低于 2 万或高于 17 万才提示。
  expect(farOutside(20000, 70000, 120000)).toBe(false);
  expect(farOutside(19999, 70000, 120000)).toBe(true);
  expect(farOutside(170000, 70000, 120000)).toBe(false);
  expect(farOutside(170001, 70000, 120000)).toBe(true);
  expect(farOutside(60000, 70000, 120000)).toBe(false); // outside, but near
  expect(farOutside(95000, 70000, 120000)).toBe(false);

  const typical = { low: 70000, high: 120000 };
  expect(valueFarOutside({ kind: "exact", value: 92 }, typical)).toBe(true); // 万 mistaken for 日元
  expect(valueFarOutside({ kind: "exact", value: 92000 }, typical)).toBe(false);
  expect(valueFarOutside({ kind: "exact", value: null }, typical)).toBe(false);
  expect(valueFarOutside({ kind: "range", low: 80000, high: 900000 }, typical)).toBe(true);
  expect(valueFarOutside({ kind: "three_point", low: 80000, mode: null, high: 90000 }, typical)).toBe(false);
});

test("a criterion shows the file's notes only while it is still the file's criterion", () => {
  const d = normalize(rentDraft);
  const rent = d.criteria[0]!;
  expect(sourceOf(problem, rent)?.definition).toMatch(/^每月固定付给房东的钱/);
  expect(sourceOf(null, rent)).toBeNull(); // the file is not in the library
  expect(sourceOf(problem, setCriterionText(d, "rent", { name: "月租" }).criteria[0]!)).toBeNull();
  expect(sourceOf(problem, { ...rent, from_problem: "nowhere" })).toBeNull();
  expect(sourceOf(problem, { ...rent, from_problem: "light" })).toBeNull(); // levels there, numbers here
});

test("suggested constraints are off until the person switches them on", () => {
  let d = normalize(rentDraft);
  let suggested = suggestedConstraints(problem, d);
  expect(suggested.map((x) => [x.criterion.id, x.suggestion.op, x.index])).toEqual([
    ["rent", "<=", -1],
    ["commute", "<=", -1],
  ]);
  expect(d.constraints).toEqual([]);

  d = switchSuggested(d, suggested[1]!, true);
  expect(d.constraints).toEqual([{ criterion: "commute", op: "<=", threshold: null }]);
  suggested = suggestedConstraints(problem, d);
  expect(suggested.map((x) => x.index)).toEqual([-1, 0]);
  expect(switchSuggested(d, suggested[1]!, true)).toBe(d); // already on

  // A constraint of the person's own on the same criterion, the other way round, is not it.
  const own = { ...d, constraints: [{ criterion: "rent", op: ">=" as const, threshold: 1 }, ...d.constraints] };
  expect(suggestedConstraints(problem, own).map((x) => x.index)).toEqual([-1, 1]);

  d = switchSuggested(d, suggested[1]!, false);
  expect(d.constraints).toEqual([]);
});

test("a suggested constraint goes with its criterion", () => {
  const d = normalize(rentDraft);
  expect(suggestedConstraints(problem, removeCriterion(d, "rent")).map((x) => x.criterion.id)).toEqual(["commute"]);
  const renamed = setCriterionText(d, "commute", { unit: "小时" });
  expect(suggestedConstraints(problem, renamed).map((x) => x.criterion.id)).toEqual(["rent"]);
  expect(suggestedConstraints(null, d)).toEqual([]);
});

test("candidate names are trimmed, blanks are left out, and a decision needs 2 to 20 distinct ones", () => {
  expect(optionNames([" 樱台 ", "", "站前", "  "])).toEqual({ names: ["樱台", "站前"], duplicate: null, ready: true });
  expect(optionNames(["樱台", ""]).ready).toBe(false);
  expect(optionNames(["樱台", "站前", " 樱台"])).toEqual({ names: ["樱台", "站前", "樱台"], duplicate: "樱台", ready: false });
  const many = Array.from({ length: 21 }, (_, i) => `候选${i}`);
  expect(optionNames(many).ready).toBe(false);
  expect(optionNames(many.slice(0, 20)).ready).toBe(true);
});
