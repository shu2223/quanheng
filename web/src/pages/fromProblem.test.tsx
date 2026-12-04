// A decision made from a problem file: naming the candidates, and filling it in.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import carriedFile from "../../../tests/data/interface/rent-one-room-tokyo.carried.json";
import carriedPartlyFile from "../../../tests/data/interface/rent-one-room-tokyo.carried-partly.json";
import detailFile from "../../../tests/data/interface/rent-one-room-tokyo.problem-detail.json";
import rentDraft from "../../../tests/data/interface/rent-one-room-tokyo.draft.json";
import { api, ApiFailure, type ProblemFile, type S } from "../api/client";
import { App } from "../App";
import { forget, recall, remember } from "../model/carried";
import { normalize, unconfirmed, type Draft, type SuggestedAnchor } from "../model/draft";
import { fmtDayTime } from "../model/format";
import { ToastProvider } from "../ui";
import type { Update } from "./Editor";
import { ModelStep } from "./ModelStep";

const detail = detailFile as unknown as S["ProblemDetail"];
const problem: ProblemFile = detail.problem;
const HASH = detail.summary.hash;
// What the service answers when a new decision carries over from the last one: everything,
// and, from a revised problem file, only some of it.
const carried = carriedFile as unknown as S["DecisionFromProblem"];
const carriedPartly = carriedPartlyFile as unknown as S["DecisionFromProblem"];
const SWITCH = "沿用上次的参照值和权重";

function Harness(props: { initial: Draft; problem: ProblemFile | null; onDraft: (d: Draft) => void }) {
  const [draft, setDraft] = useState(props.initial);
  const update: Update = (change) =>
    setDraft((d) => {
      const next = change(d);
      props.onDraft(next);
      return next;
    });
  return (
    <ToastProvider>
      <ModelStep draft={draft} update={update} next={() => {}} problem={props.problem} />
    </ToastProvider>
  );
}

function open(file: unknown = rentDraft, withProblem: ProblemFile | null = problem) {
  const state = { draft: normalize(file) };
  render(<Harness initial={state.draft} problem={withProblem} onDraft={(d) => (state.draft = d)} />);
  return state;
}

function card(id: string): HTMLElement {
  return document.querySelector<HTMLElement>(`[data-path="criteria.${id}"]`)!;
}

function anchor(d: Draft, id: string, side: "bad" | "good"): SuggestedAnchor {
  return d.criteria.find((c) => c.id === id)!.anchors![side] as SuggestedAnchor;
}

beforeEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
  for (const id of ["abcdef123456", "0123456789ab"]) forget(id);
});

// ---------- naming the candidates ----------

test("a new decision starts with naming the candidates as the file says to", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  const made = vi.spyOn(api, "newFromProblem").mockResolvedValue({
    id: "abcdef123456",
    kind: "choice",
    updated_at: "",
    model: rentDraft,
    valid: false,
    issues: [],
    carried_from: null,
    carried: [],
  });
  vi.spyOn(api, "get").mockResolvedValue({ id: "abcdef123456", kind: "choice", updated_at: "", model: rentDraft, valid: false, issues: [] });
  window.location.hash = `#/p/${HASH}`;
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "用它新建决策" }));
  expect(window.location.hash).toBe(`#/p/${HASH}/new`);

  expect(await screen.findByText("问题文件作者的说明")).toBeInTheDocument();
  expect(screen.getByText(/每个候选是一套你能实际签约的房子/)).toBeInTheDocument();
  const create = screen.getByRole("button", { name: "新建决策" });
  expect(create).toBeDisabled();
  await userEvent.type(screen.getByLabelText("候选 1"), " 樱台 ");
  expect(create).toBeDisabled(); // one candidate is no choice
  await userEvent.type(screen.getByLabelText("候选 2"), "樱台");
  expect(screen.getByText("“樱台”出现了两次")).toBeInTheDocument();
  expect(create).toBeDisabled();
  await userEvent.clear(screen.getByLabelText("候选 2"));
  await userEvent.type(screen.getByLabelText("候选 2"), "站前");
  await userEvent.click(screen.getByRole("button", { name: "添加候选" }));
  expect(screen.getByLabelText("候选 3")).toBeInTheDocument(); // left empty: it does not count
  await userEvent.click(create);
  expect(made).toHaveBeenCalledWith(HASH, ["樱台", "站前"], null);
  await waitFor(() => expect(window.location.hash).toBe("#/d/abcdef123456/model"));
  // No decision of this problem is filled in whole: there is nothing to carry over from.
  expect(detail.carry_over).toBeNull();
  expect(screen.queryByRole("switch", { name: SWITCH })).not.toBeInTheDocument();
});

test("no more than twenty candidates can be named, and a refusal is shown", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  vi.spyOn(api, "newFromProblem").mockRejectedValue(new ApiFailure(404, { code: "not_found", message: "问题库里没有这份问题文件" }));
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  const add = await screen.findByRole("button", { name: "添加候选" });
  for (let i = 0; i < 18; i++) await userEvent.click(add);
  expect(screen.getByLabelText("候选 20")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "添加候选" })).not.toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("候选 1"), "甲");
  await userEvent.type(screen.getByLabelText("候选 2"), "乙{Enter}"); // Enter submits
  expect(await screen.findByText("问题库里没有这份问题文件")).toBeInTheDocument();
});

// ---------- carrying over from the last decision ----------

async function nameTwo() {
  await userEvent.type(await screen.findByLabelText("候选 1"), "南向");
  await userEvent.type(screen.getByLabelText("候选 2"), "北向");
}

function offering(source: S["CarrySource"] | null | undefined) {
  return vi.spyOn(api, "problem").mockResolvedValue({ ...detail, carry_over: source ?? null });
}

/** A saved decision as the request to carry over from it names it. */
function named(source: S["CarrySource"]) {
  return { id: source.id, updated_at: source.updated_at };
}

/** The service's sentence on each line of a list, without what the page adds under it. */
function listed(region: HTMLElement): (string | null)[] {
  return within(region)
    .getAllByRole("listitem")
    .map((li) => li.querySelector(".carried-line")?.textContent ?? li.textContent);
}

test("carrying over is offered switched off, and names the decision and the day it comes from", async () => {
  const source = carried.carried_from!;
  offering(source);
  const made = vi.spyOn(api, "newFromProblem").mockResolvedValue({ ...carried, carried_from: null, carried: [] });
  vi.spyOn(api, "get").mockResolvedValue({ ...carried });
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);

  const toggle = await screen.findByRole("switch", { name: SWITCH });
  expect(toggle).not.toBeChecked();
  // Which decision, saved when, and what it compared: decisions of one problem share a title.
  const row = toggle.closest("label")!;
  const when = fmtDayTime(source.updated_at);
  expect(within(row).getByText(`来自“在东京租一居室，这几套房子选哪套？”，${when} 保存`)).toBeInTheDocument();
  expect(within(row).getByText("那一次比较的是：樱台、站前、河畔")).toBeInTheDocument();
  expect(toggle).toHaveAccessibleDescription(new RegExp(`${when} 保存.*樱台、站前、河畔`));
  expect(within(row).queryByText(/另一份文件/)).not.toBeInTheDocument();
  expect(screen.getByText(/^只沿用你上次确认过或改过、.*候选、数值、硬约束和“不再加分”的开关不沿用。/)).toBeInTheDocument();

  // Left alone, nothing is carried over: the request does not even name the decision.
  await nameTwo();
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  expect(made).toHaveBeenCalledWith(HASH, ["南向", "北向"], null);
  await waitFor(() => expect(window.location.hash).toBe("#/d/abcdef123456/model"));
  expect(await screen.findByLabelText("问题")).toBeInTheDocument(); // straight to filling it in
  expect(screen.queryByText("决策已建好")).not.toBeInTheDocument();
  expect(recall("abcdef123456")).toBeNull();
});

test("switched on, what was carried is listed item by item before the decision is filled in", async () => {
  offering(carried.carried_from);
  const made = vi.spyOn(api, "newFromProblem").mockResolvedValue(carried);
  vi.spyOn(api, "get").mockResolvedValue({ ...carried });
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  await nameTwo();
  // The whole row switches, not only the switch at its end.
  await userEvent.click(screen.getByText(SWITCH));
  expect(screen.getByRole("switch", { name: SWITCH })).toBeChecked();
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  // The request names the decision as the form named it: its id and when it was saved.
  expect(made).toHaveBeenCalledWith(HASH, ["南向", "北向"], named(carried.carried_from!));

  // The list is the first thing the decision's own page shows.
  const heading = await screen.findByRole("heading", { name: "决策已建好" });
  expect(window.location.hash).toBe("#/d/abcdef123456/model");
  expect(heading).toHaveFocus();
  expect(screen.getByText(/^这份决策新建时沿用了“在东京租一居室，这几套房子选哪套？”/)).toBeInTheDocument();
  expect(screen.queryByLabelText("问题")).not.toBeInTheDocument(); // not the form yet
  const section = screen.getByRole("region", { name: "沿用了 9 项" });
  // Every sentence is the service's, to the letter and in its order.
  expect(listed(section)).toEqual(carried.carried.map((x) => x.text));
  // A carried reference value comes with the reason the person agreed to last time.
  const rentBad = section.querySelector<HTMLElement>('[data-target="criteria.rent.bad"]')!;
  expect(within(rentBad).getByText("问题文件给的理由：接近常见范围的上端。")).toBeInTheDocument();
  expect(
    within(section).getByText('“面积”的“好”：沿用上次你改成的 35 平方米（问题文件建议的是 30 平方米）'),
  ).toBeInTheDocument();
  expect(within(section).getByText("权重：沿用上次你设定的权重和把握程度")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: /^没有沿用/ })).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "开始填写" }));
  expect(await screen.findByLabelText("问题")).toBeInTheDocument();
  expect(screen.queryByText("决策已建好")).not.toBeInTheDocument();
  expect(recall("abcdef123456")).toBeNull(); // read once
});

test("what was not carried is listed with its reason, apart from what was", async () => {
  const source = carriedPartly.carried_from!;
  offering(source);
  vi.spyOn(api, "newFromProblem").mockResolvedValue(carriedPartly);
  vi.spyOn(api, "get").mockResolvedValue({ ...carriedPartly });
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  // The last decision was made from another file of this problem, and the form says so.
  expect(await screen.findByText(/那一次用的是这个问题的另一份文件（第 1 版），两份文件不一样的地方不会沿用。/)).toBeInTheDocument();
  await nameTwo();
  await userEvent.click(screen.getByRole("switch", { name: SWITCH }));
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));

  const kept = await screen.findByRole("region", { name: "沿用了 5 项" });
  const waiting = screen.getByRole("region", { name: "没有沿用 4 项" });
  expect(listed(kept)).toEqual(carriedPartly.carried.filter((x) => x.carried).map((x) => x.text));
  expect(listed(waiting)).toEqual(carriedPartly.carried.filter((x) => !x.carried).map((x) => x.text));
  expect(listed(waiting)[0]).toBe(
    '“房租”的“差”没有沿用，要重新确认：问题文件这次建议的是 120,000 日元/月，上次建议的是 110,000 日元/月',
  );
  expect(within(waiting).getByText(/^权重没有沿用，从默认值开始/)).toBeInTheDocument();
  expect(within(waiting).getByText(/仍然等你确认/)).toBeInTheDocument();
  // What the list says waits is what the decision's own page will ask to confirm.
  expect(unconfirmed(normalize(carriedPartly.model))).toEqual(
    carriedPartly.carried.filter((x) => !x.carried && x.target !== "weights").map((x) => x.target),
  );
});

test("when nothing at all could be carried, the list says so", async () => {
  offering(carriedPartly.carried_from);
  const nothing = carriedPartly.carried.map((x) => ({ ...x, carried: false }));
  vi.spyOn(api, "newFromProblem").mockResolvedValue({ ...carriedPartly, carried: nothing });
  vi.spyOn(api, "get").mockResolvedValue({ ...carriedPartly });
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  await nameTwo();
  await userEvent.click(screen.getByRole("switch", { name: SWITCH }));
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  const kept = await screen.findByRole("region", { name: "沿用了 0 项" });
  expect(within(kept).getByText("没有沿用任何一项。")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "没有沿用 9 项" })).toBeInTheDocument();
});

test("the list is shown when the decision is opened, also to someone who left before it was made", async () => {
  offering(carriedPartly.carried_from);
  let answer!: (made: S["DecisionFromProblem"]) => void;
  vi.spyOn(api, "newFromProblem").mockReturnValue(new Promise((resolve) => (answer = resolve)));
  vi.spyOn(api, "get").mockResolvedValue({ ...carriedPartly });
  window.location.hash = `#/p/${HASH}/new`;
  const view = render(<App />);
  await nameTwo();
  await userEvent.click(screen.getByRole("switch", { name: SWITCH }));
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  // They go back to the problem's page while the decision is being made, and are not pulled away from it.
  await userEvent.click(screen.getByRole("button", { name: "问题文件" }));
  answer(carriedPartly);
  await screen.findByRole("heading", { name: problem.title });
  expect(window.location.hash).toBe(`#/p/${HASH}`);

  // Later they open the decision, as from the list of decisions; and once more after a reload.
  window.location.hash = "#/d/abcdef123456/model";
  expect(await screen.findByRole("heading", { name: "决策已建好" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "没有沿用 4 项" })).toBeInTheDocument();
  view.unmount();
  render(<App />);
  expect(await screen.findByRole("region", { name: "沿用了 5 项" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "开始填写" }));
  expect(await screen.findByLabelText("问题")).toBeInTheDocument();

  // A decision that carried nothing over, or whose list was read, opens as it always did.
  view.unmount();
  window.location.hash = "#/d/abcdef123456/weights";
  render(<App />);
  expect(await screen.findByText("这些准则对你有多重要")).toBeInTheDocument();
  expect(screen.queryByText("决策已建好")).not.toBeInTheDocument();
});

test("what was kept of a list is shown only if it is a list", () => {
  const report = { from: carried.carried_from!, items: carried.carried };
  remember("abcdef123456", report);
  expect(recall("abcdef123456")).toEqual(report);
  expect(recall("0123456789ab")).toBeNull();
  for (const junk of ["", "{", "null", "[]", '{"from":{},"items":[]}', '{"from":{"title":"x","updated_at":"y"},"items":[{"text":1}]}']) {
    forget("abcdef123456");
    window.sessionStorage.setItem("quanheng.carried.abcdef123456", junk);
    expect(recall("abcdef123456")).toBeNull();
  }
  // Ids that are names of what every object has are ordinary ids here too.
  remember("constructor", report);
  expect(recall("constructor")).toEqual(report);
  expect(recall("__proto__")).toBeNull();
  forget("constructor");
  expect(recall("constructor")).toBeNull();
});

test("when the decision to carry over from has changed meanwhile, nothing is made and the choice is asked again", async () => {
  const first = carried.carried_from!;
  const second = { ...first, id: "0123456789ab", options: ["东边", "西边"] };
  let refetched!: (d: S["ProblemDetail"]) => void;
  const fetched = vi
    .spyOn(api, "problem")
    .mockResolvedValueOnce({ ...detail, carry_over: first })
    .mockReturnValue(new Promise((resolve) => (refetched = resolve)));
  const refusal = "可以沿用的那份决策变了：它被改过或删掉了，或者有了更新的一份。这次没有新建决策，请重新看一下要不要沿用";
  const made = vi
    .spyOn(api, "newFromProblem")
    .mockRejectedValue(new ApiFailure(409, { code: "carry_over_changed", message: refusal }));
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  await nameTwo();
  await userEvent.click(screen.getByRole("switch", { name: SWITCH }));
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(refusal);
  expect(made).toHaveBeenCalledTimes(1);
  expect(window.location.hash).toBe(`#/p/${HASH}/new`);
  // While the form asks which decision it would be now, the old one is no longer named and
  // there is nothing to switch on: carrying over cannot be asked for a decision not yet shown.
  expect(fetched).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("switch", { name: SWITCH })).not.toBeInTheDocument();
  expect(screen.queryByText("那一次比较的是：樱台、站前、河畔")).not.toBeInTheDocument();
  refetched({ ...detail, carry_over: second });
  expect(await screen.findByText("那一次比较的是：东边、西边")).toBeInTheDocument();
  expect(screen.getByRole("switch", { name: SWITCH })).not.toBeChecked();
  expect(screen.getByLabelText("候选 1")).toHaveValue("南向"); // what was typed is kept

  // Left off, the next request carries nothing over, whatever was switched on before.
  made.mockResolvedValue({ ...carried, carried_from: null, carried: [] });
  vi.spyOn(api, "get").mockResolvedValue({ ...carried });
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  expect(made).toHaveBeenLastCalledWith(HASH, ["南向", "北向"], null);
});

test("the switch is on only for the decision it was switched on for, as it was named", async () => {
  const first = carried.carried_from!;
  // The same decision, saved again since: not what the person agreed to carry over from.
  const again = { ...first, updated_at: "2026-12-01T08:00:00.000+00:00" };
  let later!: (d: S["ProblemDetail"]) => void;
  vi.spyOn(api, "problem")
    .mockResolvedValueOnce({ ...detail, carry_over: first })
    .mockReturnValue(new Promise((resolve) => (later = resolve)));
  vi.spyOn(api, "newFromProblem").mockRejectedValue(
    new ApiFailure(409, { code: "carry_over_changed", message: "可以沿用的那份决策变了" }),
  );
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  await nameTwo();
  await userEvent.click(screen.getByRole("switch", { name: SWITCH }));
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  await screen.findByRole("alert");
  later({ ...detail, carry_over: again });
  const toggle = await screen.findByRole("switch", { name: SWITCH });
  expect(toggle).not.toBeChecked();
  expect(screen.getByText(new RegExp(`${fmtDayTime(again.updated_at)} 保存`))).toBeInTheDocument();
});

test("when the file of last time is gone from the library, carrying over cannot be switched on", async () => {
  const source = { ...carriedPartly.carried_from!, file_at_hand: false };
  offering(source);
  const made = vi.spyOn(api, "newFromProblem").mockResolvedValue({ ...carried, carried_from: null, carried: [] });
  vi.spyOn(api, "get").mockResolvedValue({ ...carried });
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  const toggle = await screen.findByRole("switch", { name: SWITCH });
  expect(toggle).toBeDisabled();
  expect(toggle).not.toBeChecked();
  expect(
    screen.getByText(/它已经不在问题库里。两份文件没法比较，所以这次沿用不了；把那份文件重新导入就可以。/),
  ).toBeInTheDocument();
  await userEvent.click(screen.getByText(SWITCH)); // the row does nothing either
  expect(toggle).not.toBeChecked();
  await nameTwo();
  await userEvent.click(screen.getByRole("button", { name: "新建决策" }));
  expect(made).toHaveBeenCalledWith(HASH, ["南向", "北向"], null);
});

// ---------- what the author wrote ----------

test("each criterion shows what the file's author wrote about it, marked as the author's words", () => {
  open();
  const rent = card("rent");
  expect(within(rent).getByText("问题文件作者的说明")).toBeInTheDocument();
  expect(within(rent).getByText("每月固定付给房东的钱：租金加管理费，不含水电和网费。")).toBeInTheDocument();
  expect(within(rent).getByText("租期内每个月都要付。")).toBeInTheDocument();
  expect(within(rent).getByText("把房源页面上的租金和管理费两项相加。")).toBeInTheDocument();
  expect(screen.getByText(/这份决策按问题文件“在东京租一居室/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "查看问题文件" })).toBeInTheDocument();
});

test("without the problem file the decision is filled in as before, only without the notes", () => {
  // 重点检查的情况第 7 条：问题文件被删了。
  const state = open(rentDraft, null);
  expect(screen.getByText(/问题库里已经没有这份文件/)).toBeInTheDocument();
  expect(screen.queryByText("问题文件作者的说明")).not.toBeInTheDocument();
  expect(screen.queryByText(/每月固定付给房东的钱/)).not.toBeInTheDocument();
  // What has to be confirmed is in the decision itself, with the reasons it came with.
  expect(within(card("rent")).getByText("接近常见范围的上端。")).toBeInTheDocument();
  expect(within(card("rent")).getByRole("button", { name: "确认这两个参照值" })).toBeInTheDocument();
  expect(unconfirmed(state.draft)).toHaveLength(8);
});

test("the notes go when the criterion is renamed, for that criterion only", async () => {
  open();
  await userEvent.type(within(card("rent")).getByDisplayValue("房租"), "x");
  expect(within(card("rent")).queryByText("问题文件作者的说明")).not.toBeInTheDocument();
  expect(within(card("commute")).getByText("问题文件作者的说明")).toBeInTheDocument();
});

// ---------- reference values ----------

test("the two reference values of a criterion are shown with reasons and quotes, and confirmed together", async () => {
  const state = open();
  const rent = card("rent");
  expect(within(rent).getByText("问题文件建议的是 110,000 日元/月")).toBeInTheDocument();
  expect(within(rent).getByText("问题文件建议的是 70,000 日元/月")).toBeInTheDocument();
  expect(within(rent).getByText("接近常见范围的上端。")).toBeInTheDocument();
  expect(within(rent).getByText("常见范围的下端。")).toBeInTheDocument();
  expect(within(rent).getByText("引文（未经核实）")).toBeInTheDocument();
  expect(within(rent).getByText("一居室的月租金多在 7 万至 12 万日元之间。")).toBeInTheDocument();
  // The link reads as the address it leads to; the title beside it is the author's wording.
  expect(within(rent).getAllByRole("link", { name: "https://example.org/rent-2026" })[0]).toHaveAttribute("target", "_blank");
  expect(within(rent).getAllByText(/（虚构）东京 23 区一居室租金统计/).length).toBeGreaterThan(0);
  expect(within(rent).getAllByText("等待确认")).toHaveLength(2);
  expect(screen.getByText("还有 8 项未确认，引擎拒绝计算。")).toBeInTheDocument();

  await userEvent.click(within(rent).getByRole("button", { name: "确认这两个参照值" }));
  expect(anchor(state.draft, "rent", "bad").state).toBe("confirmed");
  expect(anchor(state.draft, "rent", "good").state).toBe("confirmed");
  // This criterion, and no other.
  expect(unconfirmed(state.draft)).toEqual([
    "criteria.commute.bad",
    "criteria.commute.good",
    "criteria.area.bad",
    "criteria.area.good",
    "criteria.light.level_order",
    "criteria.noise.level_order",
  ]);
  expect(screen.getByText("还有 6 项未确认，引擎拒绝计算。")).toBeInTheDocument();
  expect(within(rent).queryByRole("button", { name: /确认/ })).not.toBeInTheDocument();
  expect(within(rent).getAllByText("已确认")).toHaveLength(2);
  // The reasons stay at hand.
  expect(within(rent).getByText("建议和依据")).toBeInTheDocument();
  expect(within(rent).getByText("接近常见范围的上端。")).toBeInTheDocument();
});

test("there is no way to confirm the suggestions of several criteria at once", () => {
  open();
  expect(screen.queryByRole("button", { name: /全部确认/ })).not.toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: /^确认/ })).toHaveLength(5); // one per criterion
});

test("changing one reference value leaves only the other one to confirm", async () => {
  const state = open();
  const area = card("area");
  const good = within(area).getByLabelText("面积 好");
  await userEvent.clear(good);
  await userEvent.type(good, "35");
  expect(anchor(state.draft, "area", "good").state).toBe("changed");
  expect(within(area).getByText("你改过")).toBeInTheDocument();
  expect(within(area).getByText("问题文件建议的是 30 平方米")).toBeInTheDocument(); // still shown
  await userEvent.click(within(area).getByRole("button", { name: "确认“差”这个参照值" }));
  expect(anchor(state.draft, "area", "bad").state).toBe("confirmed");
  expect(anchor(state.draft, "area", "good").state).toBe("changed");
  expect(unconfirmed(state.draft).filter((p) => p.includes("area"))).toEqual([]);
});

// ---------- levels ----------

test("the order of levels is shown from worst to best, and confirmed or adjusted", async () => {
  const state = open();
  const noise = card("noise");
  expect(within(noise).getByText("从差到好：关窗也吵 → 关窗后还听得到 → 关窗后安静 → 开窗也安静")).toBeInTheDocument();
  expect(within(noise).getByText("等待确认")).toBeInTheDocument();

  await userEvent.click(within(noise).getByRole("button", { name: "调整顺序" }));
  await userEvent.click(within(noise).getByRole("button", { name: "把“关窗后还听得到”往好的方向移一位" }));
  expect(within(noise).getByText("从差到好：关窗也吵 → 关窗后安静 → 关窗后还听得到 → 开窗也安静")).toBeInTheDocument();
  expect(within(noise).getByText("你改过")).toBeInTheDocument();
  expect(within(noise).getByText("问题文件建议的是：关窗也吵 → 关窗后还听得到 → 关窗后安静 → 开窗也安静")).toBeInTheDocument();
  expect(unconfirmed(state.draft)).not.toContain("criteria.noise.level_order");
  expect(within(noise).getByRole("button", { name: "把“关窗也吵”往差的方向移一位" })).toBeDisabled();

  const light = card("light");
  await userEvent.click(within(light).getByRole("button", { name: "确认这个顺序" }));
  expect(unconfirmed(state.draft)).not.toContain("criteria.light.level_order");
  expect(within(light).getByText("已确认")).toBeInTheDocument();
  // The scale of a criterion with levels is fixed: no reference values, no unit, no cap.
  expect(within(light).queryByLabelText("采光 差")).not.toBeInTheDocument();
  expect(within(light).queryByRole("switch")).not.toBeInTheDocument();
});

test("each candidate gets a level, or a direct score when the level is unclear", async () => {
  const state = open();
  const light = card("light");
  const select = within(light).getByLabelText("樱台 采光：档位");
  expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
    "选一档",
    "白天也要开灯",
    "阴天要开灯",
    "全天明亮",
    "直接打分（0–10）",
  ]);
  await userEvent.selectOptions(select, "阴天要开灯");
  expect(state.draft.scores.o1!.light).toMatchObject({ level: "fair", value: { kind: "exact", value: 5 } });

  await userEvent.selectOptions(select, "直接打分（0–10）");
  expect(state.draft.scores.o1!.light).toMatchObject({ level: null, value: { kind: "exact", value: 5 } });
  expect(within(light).getByText(/拿不准是哪一档时直接打分/)).toBeInTheDocument();
  await userEvent.selectOptions(within(light).getByLabelText("樱台 采光：写法"), "范围");
  await userEvent.type(within(light).getByLabelText("樱台 采光 最高"), "7");
  expect(state.draft.scores.o1!.light).toMatchObject({ level: null, value: { kind: "range", low: 5, high: 7 } });

  await userEvent.click(within(light).getByRole("button", { name: "改回选档位" }));
  expect(state.draft.scores.o1!.light).toMatchObject({ level: null, value: { kind: "exact", value: null } });
  expect(within(light).getByLabelText("樱台 采光：档位")).toHaveValue("");
});

test("the scores of the levels in between are the person's, and cells follow them", async () => {
  const state = open();
  const light = card("light");
  expect(within(light).getByText(/中间各档的分数是你的偏好，默认等距/)).toBeInTheDocument();
  expect(within(light).getAllByRole("slider")).toHaveLength(1); // only what lies in between
  expect(within(card("noise")).getAllByRole("slider")).toHaveLength(2);

  await userEvent.selectOptions(within(light).getByLabelText("站前 采光：档位"), "阴天要开灯");
  fireEvent.change(within(light).getByRole("slider", { name: "采光：“阴天要开灯”的分数" }), { target: { value: "3" } });
  expect(state.draft.criteria.find((c) => c.id === "light")!.levels!.map((l) => l.score)).toEqual([0, 3, 10]);
  expect(state.draft.scores.o2!.light).toMatchObject({ level: "fair", value: { kind: "exact", value: 3 } });
  expect(within(light).getByText("3 分")).toBeInTheDocument();
  expect(within(card("noise")).getByText("3.3 分")).toBeInTheDocument(); // equal steps, shown short
});

test("a criterion with two levels has no scores to set", () => {
  // 重点检查的情况第 9 条：只有两个档位的准则，没有中间档位可调。
  const file = JSON.parse(JSON.stringify(rentDraft)) as typeof rentDraft;
  const light = file.criteria[3]!;
  light.levels = [light.levels![0]!, { ...light.levels![2]!, score: 10 }];
  light.level_order!.suggested = ["dark", "bright"];
  open(file);
  expect(within(card("light")).queryByRole("slider")).not.toBeInTheDocument();
  expect(within(card("light")).queryByText("各档的分数")).not.toBeInTheDocument();
  expect(within(card("light")).getByText("从差到好：白天也要开灯 → 全天明亮")).toBeInTheDocument();
});

// ---------- the typical range ----------

test("a value far outside the typical range gets a hint with the range and its basis, and is kept", async () => {
  const state = open();
  const rent = card("rent");
  const field = within(rent).getByLabelText("樱台 房租");
  await userEvent.type(field, "92"); // 万 for 日元
  expect(within(rent).getByText(/这个值离常见范围（70,000–120,000 日元\/月）比较远/)).toBeInTheDocument();
  expect(within(rent).getByText("常见范围的依据")).toBeInTheDocument();
  expect(within(rent).getByText("直接采用统计里的说法。")).toBeInTheDocument();
  expect(state.draft.scores.o1!.rent!.value).toEqual({ kind: "exact", value: 92 }); // a hint, not a limit
  await userEvent.type(field, "000");
  expect(within(rent).queryByText(/比较远/)).not.toBeInTheDocument();
});

// ---------- constraints ----------

test("suggested constraints are listed switched off, and need a threshold once switched on", async () => {
  const state = open();
  const section = screen.getByRole("heading", { name: "硬约束" }).closest("section")!;
  expect(within(section).getByText("你每月最多能付多少？")).toBeInTheDocument();
  expect(within(section).getByText("超出预算的房子再好也租不了。")).toBeInTheDocument();
  const toggle = within(section).getByRole("switch", { name: "启用：你每月最多能付多少？" });
  expect(toggle).not.toBeChecked();
  expect(state.draft.constraints).toEqual([]);

  await userEvent.click(toggle);
  expect(state.draft.constraints).toEqual([{ criterion: "rent", op: "<=", threshold: null }]);
  await userEvent.type(within(section).getByLabelText("房租 的门槛"), "100000");
  expect(state.draft.constraints).toEqual([{ criterion: "rent", op: "<=", threshold: 100000 }]);

  await userEvent.click(toggle);
  expect(state.draft.constraints).toEqual([]);
});

test("a constraint of one's own can only stand on a number criterion", async () => {
  const state = open();
  const section = screen.getByRole("heading", { name: "硬约束" }).closest("section")!;
  await userEvent.click(within(section).getByRole("button", { name: "添加硬约束" }));
  expect(state.draft.constraints).toEqual([{ criterion: "rent", op: "<=", threshold: null }]);
  // It is the same constraint as the first suggestion, so that is where it shows.
  expect(within(section).getByRole("switch", { name: "启用：你每月最多能付多少？" })).toBeChecked();

  const own = normalize({ ...rentDraft, constraints: [{ criterion: "area", op: ">=", threshold: 20 }] });
  render(<Harness initial={own} problem={problem} onDraft={() => {}} />);
  const select = screen.getAllByRole("combobox", { name: "准则" }).at(-1)!;
  expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["房租", "通勤时间", "面积"]);
});

// ---------- the editor ----------

test("the editor fetches the problem file by its hash, and works when it is gone", async () => {
  vi.spyOn(api, "get").mockResolvedValue({ id: "abcdef123456", kind: "choice", updated_at: "", model: rentDraft, valid: false, issues: [] });
  const fetched = vi.spyOn(api, "problem").mockResolvedValue(detail);
  window.location.hash = "#/d/abcdef123456/model";
  const first = render(<App />);
  expect(await screen.findByText("每月固定付给房东的钱：租金加管理费，不含水电和网费。")).toBeInTheDocument();
  expect(fetched).toHaveBeenCalledWith(HASH);
  first.unmount();

  fetched.mockRejectedValue(new ApiFailure(404, { code: "not_found", message: "问题库里没有这份问题文件" }));
  render(<App />);
  expect(await screen.findByText(/问题库里已经没有这份文件/)).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "确认这两个参照值" })).toHaveLength(3);
});

test("going from one step to the next keeps the page alive", async () => {
  // Found in the walkthrough: the editor handed scrollTo's promise to React as a cleanup,
  // and the whole page went blank on the first change of step.
  vi.spyOn(api, "get").mockResolvedValue({ id: "abcdef123456", kind: "choice", updated_at: "", model: rentDraft, valid: false, issues: [] });
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  window.location.hash = "#/d/abcdef123456/model";
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "下一步：设定权重" }));
  expect(await screen.findByRole("heading", { name: "这些准则对你有多重要" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "模型" }));
  expect(await screen.findByRole("heading", { name: "硬约束" })).toBeInTheDocument();
});

// ---------- fixes after the independent review ----------

function copyOf(file: unknown): Record<string, unknown> {
  return JSON.parse(JSON.stringify(file)) as Record<string, unknown>;
}

test("a score typed in place of a level that came from elsewhere shows where from, and is confirmed there", async () => {
  const file = copyOf(rentDraft);
  const scores = file.scores as Record<string, Record<string, unknown>>;
  scores.o1!.light = {
    value: { kind: "exact", value: 5 },
    unit: "",
    source: { type: "llm_inferred", reason: "照片里看着偏暗" },
    confirmed: false,
    level: null,
  };
  const state = open(file);
  expect(unconfirmed(state.draft)).toContain("scores.o1.light");
  const cell = document.querySelector<HTMLElement>('[data-path="scores.o1.light"]')!;
  expect(within(cell).getByText(/照片里看着偏暗/)).toBeInTheDocument();
  await userEvent.click(within(cell).getByRole("button", { name: "确认" }));
  expect(state.draft.scores.o1!.light!.confirmed).toBe(true);
  expect(unconfirmed(state.draft)).not.toContain("scores.o1.light");
});

test("after the unit is changed, the suggested number is no longer shown in the new unit", () => {
  open();
  const rent = card("rent");
  expect(within(rent).getByText("问题文件建议的是 110,000 日元/月")).toBeInTheDocument();
  fireEvent.change(within(rent).getByLabelText(/单位$/), { target: { value: "美元" } });
  expect(within(rent).getByText("问题文件建议的是 110,000")).toBeInTheDocument();
  expect(within(rent).queryByText(/110,000 美元/)).not.toBeInTheDocument();
  expect(within(rent).getAllByText("这个数是按问题文件原来的名称和单位建议的。")).toHaveLength(2);
});

function decision(model: unknown): S["Decision"] {
  return { id: "abcdef123456", kind: "choice", updated_at: "", model: model as S["Decision"]["model"], valid: false, issues: [] };
}

test("a decision file that cannot be read faithfully is not opened, and nothing is saved over it", async () => {
  const file = copyOf(rentDraft);
  delete file.schema_version; // read as version 1, its reference values would all be the person's own
  vi.spyOn(api, "get").mockResolvedValue(decision(file));
  const save = vi.spyOn(api, "save");
  const fetched = vi.spyOn(api, "problem");
  window.location.hash = "#/d/abcdef123456/model";
  const view = render(<App />);
  expect(await screen.findByRole("heading", { name: "这份决策文件没有打开" })).toBeInTheDocument();
  expect(screen.getByText("problem")).toBeInTheDocument();
  expect(screen.getAllByText("这是第 2 版才有的内容，文件却没有写明自己是第 2 版").length).toBeGreaterThan(1);
  expect(screen.queryByRole("button", { name: /确认这两个参照值/ })).not.toBeInTheDocument();
  view.unmount(); // leaving flushes whatever was waiting to be saved: nothing was
  expect(save).not.toHaveBeenCalled();
  expect(fetched).not.toHaveBeenCalled();
});

test("a problem file that is loading or could not be fetched is not said to be gone", async () => {
  vi.spyOn(api, "get").mockResolvedValue(decision(rentDraft));
  let fail: (e: unknown) => void = () => {};
  vi.spyOn(api, "problem").mockReturnValue(new Promise((_, reject) => (fail = reject)));
  window.location.hash = "#/d/abcdef123456/model";
  const view = render(<App />);
  expect(await screen.findByText(/这份决策按问题文件/)).toBeInTheDocument();
  expect(screen.queryByText(/问题库里已经没有这份文件/)).not.toBeInTheDocument(); // still loading
  await waitFor(() => fail(new TypeError("Failed to fetch")));
  expect(await screen.findByText(/这次没能读到问题文件/)).toBeInTheDocument();
  expect(screen.queryByText(/问题库里已经没有这份文件/)).not.toBeInTheDocument();
  view.unmount();

  vi.spyOn(api, "problem").mockRejectedValue(new ApiFailure(404, { code: "not_found", message: "没有" }));
  render(<App />);
  expect(await screen.findByText(/问题库里已经没有这份文件/)).toBeInTheDocument();
});

test("a criterion renamed by a slip can be put back, and its author's notes come back with it", async () => {
  const state = open();
  const rent = card("rent");
  const name = within(rent).getByLabelText("准则") as HTMLInputElement;
  const was = name.value;
  await userEvent.type(name, "x");
  expect(within(rent).queryByText("问题文件作者的说明")).not.toBeInTheDocument();
  expect(within(rent).getByText(/问题文件作者对“房租”的说明已经收起/)).toBeInTheDocument();
  await userEvent.click(within(rent).getByRole("button", { name: "改回原来的名称和单位" }));
  expect(name.value).toBe(was);
  expect(within(rent).getByText("问题文件作者的说明")).toBeInTheDocument();
  expect(state.draft.criteria.find((c) => c.id === "rent")!.from_problem).toBe("rent");
});

test("a level cell that no longer holds its level's score can be put right by choosing it again", async () => {
  const file = copyOf(rentDraft);
  const scores = file.scores as Record<string, Record<string, unknown>>;
  scores.o1!.light = { value: { kind: "exact", value: 7 }, unit: "", source: { type: "user_input" }, confirmed: false, level: "bright" };
  const state = open(file);
  const cell = document.querySelector<HTMLElement>('[data-path="scores.o1.light"]')!;
  const select = within(cell).getByRole("combobox") as HTMLSelectElement;
  expect(select.value).toBe(""); // not shown as chosen: its score says otherwise
  await userEvent.selectOptions(select, "全天明亮");
  expect(state.draft.scores.o1!.light).toMatchObject({ level: "bright", value: { kind: "exact", value: 10 } });
});

test("a save that failed is tried again until it succeeds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    vi.spyOn(api, "get").mockResolvedValue(decision(rentDraft));
    vi.spyOn(api, "problem").mockResolvedValue(detail);
    const save = vi
      .spyOn(api, "save")
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValue(decision(rentDraft));
    window.location.hash = "#/d/abcdef123456/model";
    render(<App />);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await waitFor(() => expect(card("rent")).not.toBeNull());
    const rent = card("rent");
    await user.click(within(rent).getByRole("button", { name: "确认这两个参照值" }));
    await act(async () => {
      vi.advanceTimersByTime(600);
    });
    expect(await screen.findByText("保存失败，稍后自动重试")).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(3100);
    });
    expect(await screen.findByText("已保存")).toBeInTheDocument();
    expect(save).toHaveBeenCalledTimes(2);
    expect(save.mock.calls[1]![1]).toEqual(save.mock.calls[0]![1]); // the same draft, sent again
  } finally {
    vi.useRealTimers();
  }
});

test("before anything is made, the form lists item by item what switching carrying over on would do", async () => {
  const source = carriedPartly.carried_from!;
  offering(source);
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  const toggle = await screen.findByRole("switch", { name: SWITCH });
  const yes = source.carried.filter((x) => x.carried);
  const no = source.carried.filter((x) => !x.carried);
  expect(screen.getByText(`打开后会沿用 ${yes.length} 项；另有 ${no.length} 项不沿用，仍要你自己确认。`)).toBeInTheDocument();
  expect(screen.queryByText(`会沿用 ${yes.length} 项`)).not.toBeInTheDocument(); // the list waits for the switch

  await userEvent.click(toggle);
  // Switched on, the list says it all: the one-line forecast above it goes.
  expect(screen.queryByText(/^打开后会沿用/)).not.toBeInTheDocument();
  const preview = document.querySelector<HTMLElement>(".carry-preview")!;
  // The service's sentences, to the letter: the same list the decision's page shows afterwards.
  expect(listed(preview)).toEqual([...yes, ...no].map((x) => x.text));
  expect(within(preview).getByText(`会沿用 ${yes.length} 项`)).toBeInTheDocument();
  expect(within(preview).getByText(`不沿用 ${no.length} 项，仍要你确认`)).toBeInTheDocument();
});

test("a decision names the browser tab on each of its steps", async () => {
  vi.spyOn(api, "get").mockResolvedValue(decision(rentDraft));
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  const title = `${(rentDraft as { title: string }).title} · 权衡`;
  for (const step of ["model", "weights", "result"]) {
    window.location.hash = `#/d/abcdef123456/${step}`;
    const view = render(<App />);
    await waitFor(() => expect(document.title).toBe(title));
    view.unmount();
  }
});
