// AllocationResultStep tests against golden service fixtures (with and without choice).
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import budgetExample from "../../../examples/budget-two-homes.json";
import monthlyExample from "../../../examples/budget-monthly.json";
import budgetSolved from "../../../tests/data/interface/allocation-budget.solve.json";
import monthlySolved from "../../../tests/data/interface/allocation-monthly.solve.json";
import { api, ApiFailure, type S } from "../api/client";
import { normalizeAllocation } from "../model/allocation";
import { zh } from "../zh";
import {
  AllocationResultStep,
  forgetAllocationResults,
  pastAllocationTipping,
} from "./AllocationResultStep";

const A = zh.allocation;
const budgetAns = budgetSolved as unknown as S["AllocationSolveResponse"];
const monthlyAns = monthlySolved as unknown as S["AllocationSolveResponse"];

beforeEach(() => forgetAllocationResults());
afterEach(() => vi.restoreAllMocks());

test("renders budget choice allocation result verbatim, candidate switcher, and interval tracks", async () => {
  vi.spyOn(api, "allocationSolve").mockResolvedValue(JSON.parse(JSON.stringify(budgetAns)));
  render(<AllocationResultStep draft={normalizeAllocation(budgetExample)} edit={() => {}} />);

  expect(await screen.findByText(/公寓 B 在/)).toBeInTheDocument();
  expect(screen.getByText(budgetAns.explanation.reminder)).toBeInTheDocument();
  expect(screen.getByText(budgetAns.explanation.headline_plan!.title)).toBeInTheDocument();
  expect(screen.getByText(budgetAns.explanation.why_plan!.principle)).toBeInTheDocument();
  expect(screen.getByText(budgetAns.explanation.why_choice!.title)).toBeInTheDocument();

  // Horizontal interval tracks exist for categories
  expect(screen.getAllByRole("img", { name: /建议区间/ }).length).toBeGreaterThanOrEqual(2);

  // Switch plan view to 公寓 A
  const switcher = screen.getByRole("group", { name: A.planSwitchLabel });
  await userEvent.click(within(switcher).getByRole("button", { name: A.planSwitchFor("公寓 A") }));
  expect(screen.getByText(budgetAns.explanation.other_plans![0]!.title)).toBeInTheDocument();
});

test("renders single no-choice monthly allocation cleanly without choice sections", async () => {
  vi.spyOn(api, "allocationSolve").mockResolvedValue(JSON.parse(JSON.stringify(monthlyAns)));
  render(<AllocationResultStep draft={normalizeAllocation(monthlyExample)} edit={() => {}} />);

  expect(await screen.findByText(monthlyAns.explanation.title)).toBeInTheDocument();
  expect(screen.getByText(monthlyAns.explanation.headline_plan!.title)).toBeInTheDocument();
  expect(screen.queryByRole("radiogroup", { name: A.planSwitchLabel })).not.toBeInTheDocument();
});

test("try-it tipping fills crossed value and what-if shows bounds extrapolated comparison", async () => {
  const ans = JSON.parse(JSON.stringify(budgetAns)) as S["AllocationSolveResponse"];
  vi.spyOn(api, "allocationSolve").mockResolvedValue(ans);
  const whatifSpy = vi.spyOn(api, "allocationWhatIf").mockResolvedValue({
    result: {
      changes: [{ target: "total", before: [190000, 210000], after: [230000] }],
      before: ans.result,
      after: ans.result,
      win_rate_delta: { a: 0.1, b: -0.1 },
      winner_changed: false,
      level_changed: false,
      plan_level_changed: false,
    },
    explanation: {
      changes: ["总量：190,000–210,000 → 230,000"],
      before_choice: ans.explanation.choice_verdict,
      after_choice: ans.explanation.choice_verdict,
      choice_flipped: "结论没有翻转。",
      before_plan: ans.explanation.plan_verdict,
      after_plan: ans.explanation.plan_verdict,
      plan_level_note: "分法稳健度没变（仍是说不准）。",
      plan_handoff: null,
      plan_title: "按 公寓 B 的分法：",
      plan_lines: ["伙食：83,200 日元/月 → 90,000 日元/月"],
      warnings: ["已把“伙食”的下限改到原来的范围之外：外推"],
    },
  });

  // Check pastAllocationTipping produces crossed value
  const tp = ans.result.tipping_points![0]!;
  const crossed = pastAllocationTipping(tp)!;
  expect(crossed).not.toBeNull();
  expect(crossed >= tp.search_low && crossed <= tp.search_high).toBe(true);

  Element.prototype.scrollIntoView = vi.fn();
  render(<AllocationResultStep draft={normalizeAllocation(budgetExample)} edit={() => {}} />);
  const tryButtons = await screen.findAllByRole("button", { name: A.tryTipping });
  await userEvent.click(tryButtons[0]!);

  await userEvent.click(screen.getByRole("button", { name: zh.whatifCompare }));
  expect(whatifSpy).toHaveBeenCalledTimes(1);
  expect(await screen.findByText("总量：190,000–210,000 → 230,000")).toBeInTheDocument();
  expect(screen.getByText(/外推/)).toBeInTheDocument();
});

test("server 409 unconfirmed shows friendly retry screen", async () => {
  vi.spyOn(api, "allocationSolve").mockRejectedValue(
    new ApiFailure(409, { code: "unconfirmed", message: "refused", targets: ["total"] }),
  );
  render(<AllocationResultStep draft={normalizeAllocation(budgetExample)} edit={() => {}} />);
  expect(await screen.findByText(zh.timing.unconfirmed409)).toBeInTheDocument();
});

test("a weight in what-if is typed as a percent and sent as a share; multiplying takes a plain factor", async () => {
  const ans = JSON.parse(JSON.stringify(budgetAns)) as S["AllocationSolveResponse"];
  vi.spyOn(api, "allocationSolve").mockResolvedValue(ans);
  const whatifSpy = vi.spyOn(api, "allocationWhatIf").mockRejectedValue(new Error("stop"));
  render(<AllocationResultStep draft={normalizeAllocation(budgetExample)} edit={() => {}} />);

  await screen.findByText(ans.explanation.reminder);
  const form = within(document.getElementById("allocation-whatif")!);
  if (form.queryAllByRole("combobox", { name: zh.whatifTarget }).length === 0) {
    await userEvent.click(form.getByRole("button", { name: zh.whatifAdd }));
  }
  await userEvent.selectOptions(form.getByRole("combobox", { name: zh.whatifTarget }), "weights.food");
  await userEvent.click(form.getByRole("button", { name: zh.whatifOps.set }));
  expect(form.getByText("%")).toBeInTheDocument();
  await userEvent.type(form.getByRole("textbox", { name: zh.whatifValue }), "50");
  await userEvent.click(form.getByRole("button", { name: zh.whatifCompare }));
  expect(whatifSpy).toHaveBeenLastCalledWith(
    expect.anything(),
    [{ target: "weights.food", op: "set", value: 0.5 }],
    expect.any(Number),
    expect.any(Number),
  );

  await userEvent.click(form.getByRole("button", { name: zh.whatifOps.scale }));
  expect(form.getByText(zh.timing.whatifUnitTimes)).toBeInTheDocument();
  await userEvent.type(form.getByRole("textbox", { name: zh.whatifValue }), "1.2");
  await userEvent.click(form.getByRole("button", { name: zh.whatifCompare }));
  expect(whatifSpy).toHaveBeenLastCalledWith(
    expect.anything(),
    [{ target: "weights.food", op: "scale", value: 1.2 }],
    expect.any(Number),
    expect.any(Number),
  );
});

test("when the top two candidates cannot be compared line by line, what the engine says about it is still shown", async () => {
  const ans = JSON.parse(JSON.stringify(budgetAns)) as S["AllocationSolveResponse"];
  ans.explanation.why_choice = {
    title: "为什么是 公寓 B",
    heading: "为什么是 公寓 B",
    subtitle: "",
    lines: [],
    allocatable_note: "按中心值，公寓 A 的下限不够分",
    disagrees_note: null,
  };
  vi.spyOn(api, "allocationSolve").mockResolvedValue(ans);
  render(<AllocationResultStep draft={normalizeAllocation(budgetExample)} edit={() => {}} />);
  expect(await screen.findByText("为什么是 公寓 B")).toBeInTheDocument();
  expect(screen.getByText("按中心值，公寓 A 的下限不够分")).toBeInTheDocument();
});

test("switching candidates updates the why_plan explanation to the selected candidate", async () => {
  const ans = JSON.parse(JSON.stringify(budgetAns)) as S["AllocationSolveResponse"];
  const runnerUpPlan = ans.explanation.other_plans![0]!;
  const runnerUp = runnerUpPlan.option_name!;
  vi.spyOn(api, "allocationSolve").mockResolvedValue(ans);
  render(<AllocationResultStep draft={normalizeAllocation(budgetExample)} edit={() => {}} />);
  expect(await screen.findByText(ans.explanation.why_plan!.title)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: `选 ${runnerUp}` }));
  expect(screen.getByText(runnerUpPlan.why_plan!.title)).toBeInTheDocument();
});
