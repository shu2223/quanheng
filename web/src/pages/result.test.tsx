// The weights and result pages of a decision that has criteria with levels.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import example from "../../../examples/rent-a-or-b.json";
import rooms from "../../../examples/rent-three-rooms.json";
import solved from "../../../tests/data/interface/rent-three-rooms.solve.json";
import { api, ApiFailure, type ChoiceModel, type S } from "../api/client";
import { normalize, toModel } from "../model/draft";
import { ToastProvider } from "../ui";
import { zh } from "../zh";
import { forgetResults, levelsOfTarget, opReady, patchOf, ResultStep } from "./ResultStep";
import { swing, WeightsStep } from "./WeightsStep";

const draft = normalize(rooms);
const model = toModel(draft) as ChoiceModel;
const { level_line: levelLine, ...answer } = solved;
const response = answer as unknown as S["SolveResponse"];

/** The service's answer, with the engine's sentence about a level among the tipping points. */
function withLevelLine(): S["SolveResponse"] {
  const copy: S["SolveResponse"] = JSON.parse(JSON.stringify(response));
  copy.explanation.tipping!.items.unshift(levelLine);
  return copy;
}

const whatif = {
  result: { winner_changed: true, before: response.result, after: response.result },
  explanation: { changes: ["改动"], before: "之前的结论", after: "之后的结论", flipped: "结论翻转了。" },
};

beforeEach(() => {
  vi.restoreAllMocks();
  forgetResults(); // each test gets the answer its own mock gives, not one remembered from another
});

// ---------- weights ----------

test("the weight of a levels criterion is about the way from its worst level to its best", () => {
  const byId = Object.fromEntries(draft.criteria.map((c) => [c.id, c]));
  expect(swing(byId.light!)).toBe("从“白天也要开灯”变到“全天明亮”");
  expect(swing(byId.noise!)).toBe("从“关窗也吵”变到“开窗也安静”");
  expect(swing(byId.rent!)).toBe("从 110,000 变到 70,000 日元/月");
});

test("pairwise comparison words the two kinds of criteria each in its own way", async () => {
  vi.spyOn(api, "pairwise").mockResolvedValue({ weights: {}, consistency_ratio: 0, most_inconsistent: null });
  const pairwise = { ...draft, weights: { ...draft.weights, pairwise: [] } };
  render(
    <ToastProvider>
      <WeightsStep draft={pairwise} update={() => {}} next={() => {}} back={() => {}} />
    </ToastProvider>,
  );
  expect(screen.getAllByText("从“白天也要开灯”变到“全天明亮”").length).toBeGreaterThan(0);
  expect(screen.getAllByText("从 110,000 变到 70,000 日元/月").length).toBeGreaterThan(0);
  expect(screen.queryByText(/从 0 变到 10/)).not.toBeInTheDocument();
});

// ---------- what-if on a cell that holds a level ----------

test("a what-if target that holds a level can only be set to another level", () => {
  expect(levelsOfTarget(model, "scores.o1.noise")!.map((l) => l.id)).toEqual(["loud", "heard", "calm", "silent"]);
  expect(levelsOfTarget(model, "scores.o3.light")).toBeNull(); // scored directly: a number
  expect(levelsOfTarget(model, "scores.o1.rent")).toBeNull();
  expect(levelsOfTarget(model, "weights.light")).toBeNull();
  expect(levelsOfTarget(model, "constraints.0.threshold")).toBeNull();

  const level = { target: "scores.o1.noise", op: "scale" as const, value: 2, level: "heard" };
  expect(patchOf(model, level)).toEqual({ target: "scores.o1.noise", op: "set", level: "heard" });
  expect(opReady(model, { ...level, level: null })).toBe(false); // a number is not enough
  expect(opReady(model, level)).toBe(true);
  const number = { target: "scores.o1.rent", op: "scale" as const, value: 1.2, level: "heard" };
  expect(patchOf(model, number)).toEqual({ target: "scores.o1.rent", op: "scale", value: 1.2 });
  expect(opReady(model, { ...number, value: null })).toBe(false);
});

test("the result page shows the engine's sentences, and trying a level fills in that level", async () => {
  vi.spyOn(api, "solve").mockResolvedValue(withLevelLine());
  const asked = vi.spyOn(api, "whatif").mockResolvedValue(whatif as unknown as S["WhatIfResponse"]);
  render(<ResultStep draft={draft} edit={() => {}} />);

  const line = await screen.findByText(levelLine.text);
  const section = screen.getByRole("heading", { name: "如果……会怎样？" }).closest("section")!;
  await userEvent.click(within(line.closest("li")!).getByRole("button", { name: "试一试" }));

  // "Set to a level": the level the engine named, in a select of the criterion's levels.
  expect(within(section).getByLabelText("改哪个")).toHaveValue("scores.o1.noise");
  const level = within(section).getByLabelText("设为哪一档");
  expect(level).toHaveValue("heard");
  expect(within(level).getAllByRole("option").map((o) => o.textContent)).toEqual([
    "选一档",
    "关窗也吵",
    "关窗后还听得到",
    "关窗后安静",
    "开窗也安静",
  ]);
  expect(within(section).queryByLabelText("数值")).not.toBeInTheDocument();
  expect(within(section).getByRole("button", { name: "设为" })).toHaveAttribute("aria-pressed", "true");
  expect(within(section).getByRole("button", { name: "乘以" })).toBeDisabled();
  expect(within(section).getByRole("button", { name: "加上" })).toBeDisabled();
  expect(within(section).getByText(/只能设为另一档；“乘以”和“加上”对档位没有意义/)).toBeInTheDocument();

  await userEvent.click(within(section).getByRole("button", { name: "对比" }));
  expect(asked.mock.calls[0]![1]).toEqual([{ target: "scores.o1.noise", op: "set", level: "heard" }]);
  expect(await screen.findByText("结论翻转了。")).toBeInTheDocument();
});

test("choosing a target by hand swaps the number field for a level select, and back", async () => {
  vi.spyOn(api, "solve").mockResolvedValue(response);
  render(<ResultStep draft={draft} edit={() => {}} />);
  const section = (await screen.findByRole("heading", { name: "如果……会怎样？" })).closest("section")!;
  const target = within(section).getByLabelText("改哪个");
  expect(within(section).getByLabelText("数值")).toBeInTheDocument();
  expect(within(section).getByRole("button", { name: "对比" })).toBeDisabled();

  await userEvent.selectOptions(target, "scores.o2.light");
  expect(within(section).queryByLabelText("数值")).not.toBeInTheDocument();
  expect(within(section).getByLabelText("设为哪一档")).toHaveValue("");
  expect(within(section).getByRole("button", { name: "对比" })).toBeDisabled(); // no level chosen yet
  await userEvent.selectOptions(within(section).getByLabelText("设为哪一档"), "全天明亮");
  expect(within(section).getByRole("button", { name: "对比" })).toBeEnabled();

  // A cell of the same criterion that was scored directly is an ordinary number.
  await userEvent.selectOptions(target, "scores.o3.light");
  expect(within(section).getByLabelText("数值")).toBeInTheDocument();
  expect(within(section).getByRole("button", { name: "乘以" })).toBeEnabled();
  expect(within(section).getByRole("button", { name: "对比" })).toBeDisabled(); // the level is not carried over
});

test("a number is still tried just past its tipping point", async () => {
  vi.spyOn(api, "solve").mockResolvedValue(response);
  render(<ResultStep draft={draft} edit={() => {}} />);
  const first = (await screen.findByText(/河畔 的“通勤时间”低于 50.44 分钟/)).closest("li")!;
  await userEvent.click(within(first).getByRole("button", { name: "试一试" }));
  const section = screen.getByRole("heading", { name: "如果……会怎样？" }).closest("section")!;
  expect(within(section).getByLabelText("改哪个")).toHaveValue("scores.o3.commute");
  expect(Number((within(section).getByLabelText("数值") as HTMLInputElement).value)).toBeLessThan(50.44);
});

// ---------- what the page says about levels and suggestions ----------

test("the page says that the scores of levels are outside these analyses, and where values came from", async () => {
  vi.spyOn(api, "solve").mockResolvedValue(response);
  render(<ResultStep draft={draft} edit={() => {}} />);
  expect(await screen.findByText(/档位分数的影响不在这些分析里/)).toBeInTheDocument();
  expect(screen.getByText(/回到模型页改掉之后重新计算/)).toBeInTheDocument();

  // Every sentence here is the engine's: the assumptions, with each dependency …
  expect(screen.getByText("分档准则各档的分数是你设定的偏好，没改过的按等距计算")).toBeInTheDocument();
  expect(screen.getByText(/“房租”和“采光”有关联，计算时仍按相互独立处理。问题文件作者的说明：/)).toBeInTheDocument();
  // … and where each reference value came from, with its reason and its unverified quotes.
  const origins = screen.getByText("参照值的来历").closest("details")!;
  expect(within(origins).getByText('“房租”的“差”是 110,000 日元/月：问题文件的建议，你已确认')).toBeInTheDocument();
  expect(within(origins).getByText('“面积”的“好”是 35 平方米：你改过，问题文件建议的是 30 平方米')).toBeInTheDocument();
  expect(within(origins).getByText("理由（未经核实）：接近常见范围的上端。")).toBeInTheDocument();
  expect(within(origins).getAllByText(/^引文（未经核实）：/).length).toBeGreaterThan(0);
  expect(within(origins).getByText(/“采光”的档位从差到好是 白天也要开灯 → 阴天要开灯 → 全天明亮/)).toBeInTheDocument();
  expect(screen.getByText(/问题文件 rent-one-room-tokyo 第 1 版$/)).toBeInTheDocument();
});

test("a decision without levels or a problem file says none of that", async () => {
  const plain = normalize(example);
  const copy: S["SolveResponse"] = JSON.parse(JSON.stringify(response));
  copy.explanation.origins = null;
  vi.spyOn(api, "solve").mockResolvedValue(copy);
  render(<ResultStep draft={{ ...plain, title: "另一个决策" }} edit={() => {}} />);
  await waitFor(() => expect(screen.getByRole("heading", { name: "如果……会怎样？" })).toBeInTheDocument());
  expect(screen.queryByText(/档位分数的影响/)).not.toBeInTheDocument();
  expect(screen.queryByText("参照值的来历")).not.toBeInTheDocument();
});

test("an answer is shown only under the question it answers", async () => {
  vi.spyOn(api, "solve").mockResolvedValue(withLevelLine());
  vi.spyOn(api, "whatif").mockResolvedValue(whatif as unknown as S["WhatIfResponse"]);
  render(<ResultStep draft={draft} edit={() => {}} />);
  const line = await screen.findByText(levelLine.text);
  const section = screen.getByRole("heading", { name: "如果……会怎样？" }).closest("section")!;
  await userEvent.click(within(line.closest("li")!).getByRole("button", { name: "试一试" }));
  await userEvent.click(within(section).getByRole("button", { name: "对比" }));
  expect(await screen.findByText("结论翻转了。")).toBeInTheDocument();
  // Another target is another question; the old answer does not stay under it.
  await userEvent.selectOptions(within(section).getByLabelText("改哪个"), "scores.o2.light");
  expect(screen.queryByText("结论翻转了。")).not.toBeInTheDocument();
});

test("one test's result does not stand in for another's", async () => {
  // The cache is cleared before each test, so a rejected call is seen as one.
  const solve = vi.spyOn(api, "solve").mockRejectedValue(new Error("down"));
  render(<ResultStep draft={draft} edit={() => {}} />);
  await waitFor(() => expect(solve).toHaveBeenCalled());
  expect(screen.queryByRole("heading", { name: "如果……会怎样？" })).not.toBeInTheDocument();
});

test("a refusal names the places it is about", async () => {
  vi.spyOn(api, "solve").mockRejectedValue(
    new ApiFailure(400, {
      code: "invalid",
      message: "有数值离它的参照值太远，算不出有意义的结果",
      issues: [{ loc: "scores.o1.rent", message: "离参照范围超过 10^15 倍", code: "scale" }],
    }),
  );
  render(<ResultStep draft={draft} edit={() => {}} />);
  expect(await screen.findByText("有数值离它的参照值太远，算不出有意义的结果")).toBeInTheDocument();
  expect(screen.getByText("scores.o1.rent")).toBeInTheDocument();
  expect(screen.getByText(/离参照范围超过 10\^15 倍/)).toBeInTheDocument();
});

test("renders verdict headline, detail, and why heading/subtitle directly from structured fields", async () => {
  const custom: S["SolveResponse"] = JSON.parse(JSON.stringify(response));
  custom.explanation.verdict = "ignored　ignored";
  custom.explanation.verdict_headline = "结构化主结论";
  custom.explanation.verdict_detail = "结构化补充细节";
  custom.explanation.why!.title = "ignored（ignored）";
  custom.explanation.why!.heading = "结构化原因标题";
  custom.explanation.why!.subtitle = "结构化原因副标题";
  vi.spyOn(api, "solve").mockResolvedValue(custom);
  render(<ResultStep draft={draft} edit={() => {}} />);
  expect(await screen.findByRole("heading", { name: "结构化主结论" })).toBeInTheDocument();
  expect(screen.getByText("结构化补充细节")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "结构化原因标题" })).toBeInTheDocument();
  expect(screen.getByText("结构化原因副标题")).toBeInTheDocument();
});

test("renders provisional preview when anchors are unconfirmed and allows inline confirmation", async () => {
  const unconfirmedDraft = {
    ...draft,
    criteria: draft.criteria.map((c, i) =>
      i === 0
        ? {
            ...c,
            anchors: c.anchors
              ? {
                  bad: c.anchors.bad ? { ...c.anchors.bad, state: "unconfirmed" as const } : null,
                  good: c.anchors.good ? { ...c.anchors.good, state: "unconfirmed" as const } : null,
                }
              : null,
          }
        : c,
    ),
  };
  const solve = vi.spyOn(api, "solve").mockResolvedValue({ ...response, provisional: true, unconfirmed_targets: ["criteria.rent.bad"] });
  const update = vi.fn();
  render(<ResultStep draft={unconfirmedDraft} update={update} edit={() => {}} />);
  expect(await screen.findByText(/草稿预演/)).toBeInTheDocument();
  expect(solve.mock.calls[0]![3]).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: zh.provisionalConfirmBtn }));
  expect(update).toHaveBeenCalledTimes(1);
});

test("choice what-if accepts percent weights", async () => {
  vi.spyOn(api, "solve").mockResolvedValue(response);
  const whatif = vi.spyOn(api, "whatif").mockResolvedValue({
    result: {
      changes: [],
      before: response.result,
      after: response.result,
      winner_changed: false,
      level_changed: false,
      win_rate_delta: {},
    },
    explanation: { changes: [], before: "a", after: "b", flipped: "结论没变" },
  });
  render(<ResultStep draft={draft} edit={() => {}} />);
  await screen.findByText("难分高下");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: zh.whatifTarget }), "weights.rent");
  expect(screen.getByText("%", { selector: ".op-value .unit" })).toBeInTheDocument();
  await userEvent.type(screen.getByRole("textbox", { name: zh.whatifValue }), "60");
  await userEvent.click(screen.getByRole("button", { name: zh.whatifCompare }));
  expect(whatif.mock.calls[0]![1]).toEqual([{ target: "weights.rent", op: "set", value: 0.6 }]);
});
