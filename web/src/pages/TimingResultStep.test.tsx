// The result page of a timing decision, drawn from what the service answers for the example.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import flight from "../../../examples/flight-now-or-wait.json";
import solved from "../../../tests/data/interface/timing-flight.solve.json";
import { api, ApiFailure, type S } from "../api/client";
import { normalizeTiming, blankTimingDraft, writeTiming } from "../model/timing";
import { zh } from "../zh";
import { forgetTimingResults, pastTimingTipping, TimingResultStep } from "./TimingResultStep";

const T = zh.timing;
const answer = solved as unknown as S["TimingSolveResponse"];
const draft = normalizeTiming(flight);

function copy(): S["TimingSolveResponse"] {
  return JSON.parse(JSON.stringify(answer));
}

function whatif(): S["TimingWhatIfResponse"] {
  return {
    result: {
      changes: [{ target: "rise.size", before: [0.125], after: [0.07303] }],
      before: answer.result,
      after: answer.result,
      win_rate_delta: { now: 0, wait: 0 },
      winner_changed: false,
      level_changed: false,
    },
    explanation: {
      changes: ["涨价的幅度：现价的 5%–20% → 现价的 7.303%"],
      before: answer.explanation.verdict,
      after: answer.explanation.verdict,
      flipped: "结论没有翻转。",
      notes: ["改完之后新出现的提醒：一句话"],
    },
  };
}

function point(over: Partial<S["TimingTippingPoint"]>): S["TimingTippingPoint"] {
  return {
    target: "rise.size",
    current: 0.125,
    flips_at: 0.0740474,
    until: null,
    new_leader: "wait",
    within_stated_range: false,
    search_low: 0,
    search_high: 3.33333,
    ...over,
  };
}

beforeEach(() => forgetTimingResults());
afterEach(() => vi.restoreAllMocks());

function show(response = answer, edit = () => {}) {
  vi.spyOn(api, "timingSolve").mockResolvedValue(response);
  return render(<TimingResultStep draft={draft} edit={edit} />);
}

// ---------- what is shown ----------

test("every sentence of the engine is on the page as the engine wrote it", async () => {
  const e = answer.explanation;
  show();
  const [headline, detail] = e.verdict.split("　");
  expect(await screen.findByRole("heading", { level: 1, name: headline })).toBeInTheDocument();
  expect(screen.getByText(detail!)).toBeInTheDocument();
  expect(screen.getByText(e.reminder)).toBeInTheDocument();
  for (const line of e.costs.items) expect(screen.getByText(line.text)).toBeInTheDocument();
  for (const item of e.tipping!.items) expect(screen.getByText(item.text)).toBeInTheDocument();
  for (const note of e.tipping!.notes) expect(screen.getByText(note)).toBeInTheDocument();
  for (const item of e.info!.items) expect(screen.getByText(item.text)).toBeInTheDocument();
  for (const line of e.why!.lines) expect(screen.getByText(line.text)).toBeInTheDocument();
  for (const a of e.assumptions.notes) expect(screen.getByText(a)).toBeInTheDocument();
  expect(screen.getByText(e.meta)).toBeInTheDocument();
  expect(screen.getByText(new RegExp(e.outcomes.note))).toBeInTheDocument();
});

test("the legend says how many of the draws each way won, and the bar says it in words", async () => {
  const { container } = show();
  await screen.findByRole("heading", { level: 1 });
  expect(container.querySelector(".legend")!.textContent).toContain("现在买 78% 的组");
  expect(container.querySelector(".legend")!.textContent).toContain("等到 12 月 20 日 22% 的组");
  expect(
    screen.getByRole("img", { name: T.winRatesAria(["现在买 78% 的组", "等到 12 月 20 日 22% 的组"]) }),
  ).toBeInTheDocument();
});

test("what may happen is a real table, and no row says which way is better", async () => {
  show();
  const table = await screen.findByRole("table");
  const heads = within(table).getAllByRole("columnheader").map((h) => h.textContent);
  expect(heads).toEqual([T.outcomeCols.outcome, T.outcomeCols.probability, "现在买", "等到 12 月 20 日"]);
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(answer.explanation.outcomes.rows.length);
  answer.explanation.outcomes.rows.forEach((row, i) => {
    const cells = within(rows[i]!).getAllByRole("cell").map((c) => c.textContent);
    expect(cells).toEqual([row.probability, row.now, row.wait]);
    expect(within(rows[i]!).getByRole("rowheader")).toHaveTextContent(row.label);
  });
  expect(table.textContent).not.toContain("更划算");
});

test("what waiting saves is a histogram with the percentiles and the zero line", async () => {
  const { container } = show();
  await screen.findByRole("table");
  const label = screen.getByRole("img", { name: new RegExp(`^${T.savingsTitle}：5% 分位`) }).getAttribute("aria-label")!;
  expect(label).toMatch(/50% 分位 .*日元/);
  expect(screen.getByText(T.savingsCaption("等到 12 月 20 日", "现在买"))).toBeInTheDocument();
  expect(container.querySelectorAll("svg.histogram rect").length).toBe(answer.result.savings.counts.length);
  expect(container.querySelector('svg.histogram line[stroke-dasharray]')).not.toBeNull(); // zero
});

test("the page never says 情况", async () => {
  show();
  await screen.findByRole("table");
  expect(document.body.textContent).not.toContain("情况");
});

test("when every draw gives the same answer there is no bar, only the sentences", async () => {
  const fixed = copy();
  fixed.result.verdict.level = "fixed";
  fixed.explanation.verdict = "按你填的数 现在买　按这些数算，现在买 的期望成本更低。每一组算出来都一样，所以没有稳健度可报";
  fixed.explanation.verdict_headline = "按你填的数 现在买";
  fixed.explanation.verdict_detail = "按这些数算，现在买 的期望成本更低。每一组算出来都一样，所以没有稳健度可报";
  fixed.explanation.caveats = ["你填的数里没有会改变结论的范围。"];
  const { container } = show(fixed);
  expect(await screen.findByRole("heading", { level: 1, name: "按你填的数 现在买" })).toBeInTheDocument();
  expect(container.querySelector(".stack")).toBeNull();
  expect(screen.getByText("你填的数里没有会改变结论的范围。")).toBeInTheDocument();
  expect(screen.getByText(fixed.explanation.reminder)).toBeInTheDocument();
});

// ---------- trying a value past a tipping point ----------

test("a value to try lies past the point where the verdict turns, inside what was searched", () => {
  const below = pastTimingTipping(point({}))!;
  expect(below).toBeLessThan(0.0740474);
  expect(below).toBeGreaterThanOrEqual(0);
  const above = pastTimingTipping(point({ current: 0.1, flips_at: 0.4, search_high: 1 }))!;
  expect(above).toBeGreaterThan(0.4);
  expect(above).toBeLessThanOrEqual(1);
  for (const p of answer.result.tipping_points ?? []) {
    const value = pastTimingTipping(p);
    if (p.flips_at === null) {
      expect(value).toBeNull();
    } else if (value !== null) {
      expect(value).toBeGreaterThanOrEqual(p.search_low);
      expect(value).toBeLessThanOrEqual(p.search_high);
      expect(p.flips_at < p.current ? value < p.flips_at : value > p.flips_at).toBe(true);
    }
  }
});

test("nothing is offered to try when the search ended before the point could be passed", () => {
  expect(pastTimingTipping(point({ current: 5, flips_at: 0, search_low: 0 }))).toBeNull();
  expect(pastTimingTipping(point({ current: 0.1, flips_at: 1, search_high: 1 }))).toBeNull();
  expect(pastTimingTipping(point({ flips_at: null }))).toBeNull();
});

test("between two points the try is between them, and at the current value it is that value", () => {
  const between = pastTimingTipping(point({ current: 0.1, flips_at: 0.2, until: 0.4 }))!;
  expect(between).toBeGreaterThan(0.2);
  expect(between).toBeLessThan(0.4);
  expect(pastTimingTipping(point({ current: 0.125, flips_at: 0.125 }))).toBe(0.125);
  expect(pastTimingTipping(point({ current: 5, flips_at: 5, search_high: 3 }))).toBeNull();
});

test("a row with nothing to try has no button, and the others fill the form for a share as a percent", async () => {
  const none = copy();
  none.result.tipping_points = (none.result.tipping_points ?? []).map((p) =>
    p.target === "plan_change.loss" ? { ...p, flips_at: 0, current: 8000, search_low: 0 } : p,
  );
  show(none);
  const lines = await screen.findAllByRole("listitem");
  const rowOf = (text: string) => lines.find((li) => li.textContent?.includes(text))!;
  expect(within(rowOf("计划有变时的损失高于")).queryByRole("button", { name: zh.tryThis })).toBeNull();
  const rise = rowOf("涨价的幅度低于");
  await userEvent.click(within(rise).getByRole("button", { name: zh.tryThis }));
  expect(screen.getByRole("combobox", { name: zh.whatifTarget })).toHaveValue("rise.size");
  expect(screen.getByRole("button", { name: zh.whatifOps.set })).toHaveAttribute("aria-pressed", "true");
  const typed = Number((screen.getByRole("textbox", { name: zh.whatifValue }) as HTMLInputElement).value);
  expect(typed).toBeGreaterThan(0);
  expect(typed / 100).toBeLessThan(0.0740474);
  expect(screen.getByText(T.whatifUnitPercent)).toBeInTheDocument();
});

// ---------- what if ----------

test("a share is added to in points, sent as a share, and the answer shows what changed", async () => {
  show();
  const compare = vi.spyOn(api, "timingWhatIf").mockResolvedValue(whatif());
  await screen.findByRole("table");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: zh.whatifTarget }), "drop.probability");
  await userEvent.click(screen.getByRole("button", { name: zh.whatifOps.shift }));
  await userEvent.type(screen.getByRole("textbox", { name: zh.whatifValue }), "5");
  await userEvent.click(screen.getByRole("button", { name: zh.whatifCompare }));
  expect(compare).toHaveBeenCalledTimes(1);
  const [model, ops, samples, seed] = compare.mock.calls[0]!;
  expect(ops).toEqual([{ target: "drop.probability", op: "shift", value: 0.05 }]);
  expect([samples, seed]).toEqual([10_000, 0]);
  expect(writeTiming(draft)).toMatchObject({ title: (model as { title: string }).title });
  const w = whatif().explanation;
  expect(await screen.findByText(w.changes[0]!)).toBeInTheDocument();
  expect(screen.getByText(w.flipped)).toBeInTheDocument();
  expect(screen.getByText(w.notes[0]!)).toBeInTheDocument();
  // The verdict has an ideographic space the text matcher would fold, so it is compared whole.
  const sentences = Array.from(document.querySelectorAll("dd")).map((d) => d.textContent);
  expect(sentences).toEqual([w.before, w.before]);
  expect(screen.getByText(/现在买 78% → 78%/)).toBeInTheDocument();
});

test("multiplying takes a plain factor, not a percent", async () => {
  show();
  const compare = vi.spyOn(api, "timingWhatIf").mockResolvedValue(whatif());
  await screen.findByRole("table");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: zh.whatifTarget }), "rise.size");
  expect(screen.getByRole("button", { name: zh.whatifOps.set })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText(T.whatifUnitPercent)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: zh.whatifOps.scale }));
  expect(screen.getByText(T.whatifUnitTimes)).toBeInTheDocument();
  await userEvent.type(screen.getByRole("textbox", { name: zh.whatifValue }), "0.1");
  await userEvent.click(screen.getByRole("button", { name: zh.whatifCompare }));
  expect(compare.mock.calls[0]![1]).toEqual([{ target: "rise.size", op: "scale", value: 0.1 }]);
  // Changing how it is written clears what was typed for the other way.
  await userEvent.click(screen.getByRole("button", { name: zh.whatifOps.set }));
  expect(screen.getByRole("textbox", { name: zh.whatifValue })).toHaveValue("");
  expect(screen.getByText(T.whatifUnitPercent)).toBeInTheDocument();
});

test("money is changed in the unit of the money", async () => {
  show();
  await screen.findByRole("table");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: zh.whatifTarget }), "now.price");
  expect(screen.getByText("日元", { selector: ".op-value .unit" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: zh.whatifOps.scale }));
  expect(screen.getByText(T.whatifUnitTimes, { selector: ".op-value .unit" })).toBeInTheDocument(); // a factor
  await userEvent.click(screen.getByRole("button", { name: zh.whatifOps.shift }));
  expect(screen.getByText("日元", { selector: ".op-value .unit" })).toBeInTheDocument();
});

test("a change the service refuses is said, with where", async () => {
  show();
  const refused = new ApiFailure(400, {
    code: "patch",
    message: "改过之后的决策不成立，没有计算",
    issues: [{ loc: "drop.size", message: "降价的幅度不能超过现价", code: "patch" }],
    targets: [],
    findings: [],
  });
  vi.spyOn(api, "timingWhatIf").mockRejectedValue(refused);
  await screen.findByRole("table");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: zh.whatifTarget }), "drop.size");
  await userEvent.click(screen.getByRole("button", { name: zh.whatifOps.set }));
  await userEvent.type(screen.getByRole("textbox", { name: zh.whatifValue }), "999999");
  await userEvent.click(screen.getByRole("button", { name: zh.whatifCompare }));
  expect(await screen.findByText("改过之后的决策不成立，没有计算")).toBeInTheDocument();
  expect(screen.getByText("降价的幅度不能超过现价")).toBeInTheDocument();
  expect(screen.getByText("drop.size")).toBeInTheDocument();
});

// ---------- what stops the page ----------

test("an unfinished or unconfirmed decision is not computed, and offers the way back", async () => {
  const solve = vi.spyOn(api, "timingSolve");
  const edit = vi.fn();
  const first = render(<TimingResultStep draft={blankTimingDraft()} edit={edit} />);
  expect(screen.getByText(T.problemsBlock(3))).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: T.editTiming }));
  expect(edit).toHaveBeenCalledTimes(1);
  first.unmount();

  const raw = writeTiming(draft) as { now: { price: unknown } };
  raw.now.price = {
    value: { kind: "exact", value: 42000 },
    source: { type: "imported", file: "flights.csv", location: "B2" },
  };
  render(<TimingResultStep draft={normalizeTiming(raw)} edit={edit} />);
  expect(screen.getByText(T.unconfirmedBlock(1))).toBeInTheDocument();
  expect(solve).not.toHaveBeenCalled();
});

test("when the service says something still waits for confirmation, it names what", async () => {
  vi.spyOn(api, "timingSolve").mockRejectedValue(
    new ApiFailure(409, {
      code: "unconfirmed",
      message: "还有未确认的数值，引擎拒绝计算",
      targets: ["drop.probability"],
      issues: [],
      findings: [],
    }),
  );
  render(<TimingResultStep draft={draft} edit={() => {}} />);
  expect(await screen.findByText(T.unconfirmed409)).toBeInTheDocument();
  expect(screen.getByText("drop.probability")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: T.editTiming })).toBeInTheDocument();
});

test("a request the service finds wrong is shown with its places", async () => {
  vi.spyOn(api, "timingSolve").mockRejectedValue(
    new ApiFailure(422, {
      code: "invalid",
      message: "请求的内容有误",
      issues: [{ loc: "model.drop.probability", message: "概率必须在 0 到 1 之间", code: "value_error" }],
      targets: [],
      findings: [],
    }),
  );
  render(<TimingResultStep draft={draft} edit={() => {}} />);
  expect(await screen.findByText("请求的内容有误")).toBeInTheDocument();
  expect(screen.getByText("概率必须在 0 到 1 之间")).toBeInTheDocument();
  expect(screen.getByText("model.drop.probability")).toBeInTheDocument();
});
