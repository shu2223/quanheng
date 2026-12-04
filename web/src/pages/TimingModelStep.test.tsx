// The page where a timing decision is filled in.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import flight from "../../../examples/flight-now-or-wait.json";
import { zh } from "../zh";
import { blankTimingDraft, normalizeTiming, timingUnconfirmed, writeTiming, type TimingDraft } from "../model/timing";
import type { Update } from "./DecisionShell";
import { TimingModelStep } from "./TimingModelStep";

const T = zh.timing;
type Raw = { now: { price: unknown }; drop: { size: unknown } } & Record<string, unknown>;

function Harness(props: { initial: TimingDraft; onDraft?: (d: TimingDraft) => void; next?: () => void }) {
  const [draft, setDraft] = useState(props.initial);
  const update: Update<TimingDraft> = (change) =>
    setDraft((d) => {
      const next = change(d);
      props.onDraft?.(next);
      return next;
    });
  return <TimingModelStep draft={draft} update={update} next={props.next ?? (() => {})} />;
}

const compute = () => screen.getByRole("button", { name: T.compute });
const input = (name: string) => screen.getByRole("textbox", { name });

test("a blank draft has nothing switched on, cannot be computed, and says what is missing", () => {
  render(<Harness initial={blankTimingDraft()} />);
  for (const label of [T.dropSwitch, T.riseSwitch, T.unavailableSwitch, T.planSwitch]) {
    expect(screen.getByRole("switch", { name: label })).not.toBeChecked();
  }
  expect(compute()).toBeDisabled();
  expect(screen.getByText(T.noEvent)).toBeInTheDocument();
  expect(input(T.nowNameLabel)).toHaveValue(T.defaultNowName);
  expect(input(T.waitNameLabel)).toHaveValue(T.defaultWaitName);
});

test("switching a thing on opens its chance empty, as a range, marked as the person's own estimate", async () => {
  let latest = blankTimingDraft();
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  await userEvent.click(screen.getByRole("switch", { name: T.dropSwitch }));
  expect(latest.drop?.probability.value).toEqual({ kind: "range", low: null, high: null });
  expect(input(`${T.dropProbLabel} ${zh.low}`)).toHaveValue("");
  expect(input(`${T.dropProbLabel} ${zh.high}`)).toHaveValue("");
  expect(screen.getAllByText(T.probabilityHint).length).toBeGreaterThan(0);
  // The same for the others.
  await userEvent.click(screen.getByRole("switch", { name: T.planSwitch }));
  expect(latest.plan_change?.probability.value).toEqual({ kind: "range", low: null, high: null });
});

test("a chance is typed as a percent and stored as a share, without float noise", async () => {
  let latest = blankTimingDraft();
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  await userEvent.click(screen.getByRole("switch", { name: T.dropSwitch }));
  await userEvent.type(input(`${T.dropProbLabel} ${zh.low}`), "15");
  await userEvent.type(input(`${T.dropProbLabel} ${zh.high}`), "35");
  expect(latest.drop?.probability.value).toEqual({ kind: "range", low: 0.15, high: 0.35 });
  expect(input(`${T.dropProbLabel} ${zh.low}`)).toHaveValue("15");
  await userEvent.clear(input(`${T.dropProbLabel} ${zh.high}`));
  await userEvent.type(input(`${T.dropProbLabel} ${zh.high}`), "33.3");
  expect(latest.drop?.probability.value).toMatchObject({ high: 0.333 });
  expect(String((latest.drop!.probability.value as { high: number }).high)).toBe("0.333");
});

test("what was typed is kept while a thing is switched off, but the file has nothing of it", async () => {
  let latest = normalizeTiming(flight);
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  expect(input(`${T.riseProbLabel} ${zh.low}`)).toHaveValue("30");
  await userEvent.click(screen.getByRole("switch", { name: T.riseSwitch }));
  expect(latest.rise).toBeNull();
  expect(writeTiming(latest)).not.toHaveProperty("rise");
  expect(screen.queryByRole("textbox", { name: `${T.riseProbLabel} ${zh.low}` })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("switch", { name: T.riseSwitch }));
  expect(input(`${T.riseProbLabel} ${zh.low}`)).toHaveValue("30");
  expect(latest.rise?.probability.value).toEqual({ kind: "range", low: 0.3, high: 0.5 });
  expect(latest.rise?.relative).toBe(true);
});

test("writing a drop as a share does not convert the amount, and each way keeps its own number", async () => {
  let latest = blankTimingDraft();
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  await userEvent.click(screen.getByRole("switch", { name: T.dropSwitch }));
  await userEvent.type(input(T.dropSizeLabel), "5000");
  expect(latest.drop?.size.value).toEqual({ kind: "exact", value: 5000 });
  expect(screen.queryByText(T.dropRatioHint)).not.toBeInTheDocument();

  const way = screen.getByRole("group", { name: T.modeLabel(T.dropSizeLabel) });
  await userEvent.click(within(way).getByRole("button", { name: T.modeRatio }));
  expect(latest.drop?.relative).toBe(true);
  expect(latest.drop?.size.value).toEqual({ kind: "exact", value: null });
  expect(input(T.dropSizeLabel)).toHaveValue("");
  expect(screen.getByText(T.dropRatioHint)).toBeInTheDocument();
  await userEvent.type(input(T.dropSizeLabel), "30");
  expect(latest.drop?.size.value).toEqual({ kind: "exact", value: 0.3 });

  await userEvent.click(within(way).getByRole("button", { name: T.modeAmount }));
  expect(latest.drop?.relative).toBe(false);
  expect(latest.drop?.size.value).toEqual({ kind: "exact", value: 5000 });
  await userEvent.click(within(way).getByRole("button", { name: T.modeRatio }));
  expect(latest.drop?.size.value).toEqual({ kind: "exact", value: 0.3 });
});

test("the loss of a plan that changes is written the same two ways", async () => {
  let latest = blankTimingDraft();
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  await userEvent.click(screen.getByRole("switch", { name: T.planSwitch }));
  await userEvent.type(input(T.planLossLabel), "8000");
  const way = screen.getByRole("group", { name: T.modeLabel(T.planLossLabel) });
  await userEvent.click(within(way).getByRole("button", { name: T.modeRatio }));
  expect(latest.plan_change?.relative).toBe(true);
  expect(latest.plan_change?.loss.value).toEqual({ kind: "exact", value: null });
  await userEvent.click(within(way).getByRole("button", { name: T.modeAmount }));
  expect(latest.plan_change?.loss.value).toEqual({ kind: "exact", value: 8000 });
});

test("the bar of what may happen follows the chances, and says so when they cannot all happen", async () => {
  let latest = normalizeTiming(flight);
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  const bar = screen.getByRole("img", { name: new RegExp(T.barAria([]).split("：")[0]!) });
  expect(bar.getAttribute("aria-label")).toBe(T.barAria(["降价 25%", "涨价 40%", "买不到 5%", "价格没变 30%"]));
  expect(screen.queryByRole("status")).not.toBeInTheDocument();

  await userEvent.clear(input(`${T.dropProbLabel} ${zh.high}`));
  await userEvent.type(input(`${T.dropProbLabel} ${zh.high}`), "70");
  const said = screen.getByRole("status");
  expect(said).toHaveTextContent(T.probabilitySum("128%"));
  for (const label of [T.dropProbLabel, T.riseProbLabel, T.unavailableProbLabel]) {
    expect(input(`${label} ${zh.low}`)).toHaveAttribute("aria-invalid", "true");
  }
  expect(compute()).toBeDisabled();
});

test("a number from a quote or a guess waits for confirmation, and nothing is computed before", async () => {
  const raw = writeTiming(normalizeTiming(flight)) as Raw;
  raw.now.price = { value: { kind: "exact", value: 42000 }, source: { type: "quoted", quote: "机票 42,000 日元" } };
  raw.drop.size = { value: { kind: "range", low: 3000, high: 8000 }, source: { type: "llm_inferred", reason: "常见降幅" } };
  const next = vi.fn();
  let latest = normalizeTiming(raw);
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} next={next} />);
  expect(timingUnconfirmed(latest)).toEqual(["now.price", "drop.size"]);
  expect(compute()).toBeDisabled();
  expect(screen.getByText(T.quotedBanner(1))).toBeInTheDocument();
  expect(screen.getByText(T.inferredBanner(1))).toBeInTheDocument();
  expect(screen.getByText(/机票 42,000 日元/)).toBeInTheDocument();
  expect(screen.getByText(T.unconfirmedBlock(2))).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: zh.confirmAllQuoted }));
  expect(timingUnconfirmed(latest)).toEqual(["drop.size"]);
  expect(compute()).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: zh.confirm }));
  expect(timingUnconfirmed(latest)).toEqual([]);
  expect(compute()).toBeEnabled();
  await userEvent.click(compute());
  expect(next).toHaveBeenCalledTimes(1);
});

test("typing over a guess makes the number the person's own", async () => {
  const raw = writeTiming(normalizeTiming(flight)) as Raw;
  raw.now.price = { value: { kind: "exact", value: 42000 }, source: { type: "llm_inferred", reason: "猜的" } };
  let latest = normalizeTiming(raw);
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  expect(compute()).toBeDisabled();
  await userEvent.clear(input(T.nowPriceLabel));
  await userEvent.type(input(T.nowPriceLabel), "43000");
  expect(latest.now.price.source).toEqual({ type: "user_input" });
  expect(compute()).toBeEnabled();
});

test("a complete page can be computed, and the waiting cost left empty stays out of the file", async () => {
  const next = vi.fn();
  let latest = normalizeTiming(flight);
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} next={next} />);
  expect(compute()).toBeEnabled();
  await userEvent.clear(input(T.waitCostLabel));
  expect(latest.wait.cost).not.toBeNull();
  expect(writeTiming(latest)).toMatchObject({ wait: { name: "等到 12 月 20 日" } });
  expect((writeTiming(latest) as { wait: object }).wait).not.toHaveProperty("cost");
  expect(compute()).toBeEnabled();
  await userEvent.click(compute());
  expect(next).toHaveBeenCalledTimes(1);
});

test("a problem is shown where it is once the person asks, and the money unit rides along", async () => {
  let latest = normalizeTiming(flight);
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  await userEvent.clear(input(T.nowPriceLabel));
  expect(screen.queryByText(zh.required)).not.toBeInTheDocument(); // not told off before asking
  expect(compute()).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: zh.show }));
  expect(screen.getAllByText(zh.required).length).toBeGreaterThan(0);
  expect(screen.getAllByText("日元").length).toBeGreaterThan(0);
});

test("the page never says 情况", () => {
  render(<Harness initial={normalizeTiming(flight)} />);
  expect(document.body.textContent).not.toContain("情况");
  render(<Harness initial={blankTimingDraft()} />);
  expect(document.body.textContent).not.toContain("情况");
});
