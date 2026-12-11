// End-to-end UI flow tests for Allocation on Home, Editor (3 steps), Weights, and File import.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import twoHomes from "../../../examples/budget-two-homes.json";
import budgetSolved from "../../../tests/data/interface/allocation-budget.solve.json";
import { api, type S } from "../api/client";
import { App } from "../App";
import { forgetAllocationResults } from "./AllocationResultStep";
import { zh } from "../zh";

const A = zh.allocation;
const ID = "alloc1234567";

function show(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

beforeEach(() => {
  vi.restoreAllMocks();
  forgetAllocationResults();
  vi.spyOn(api, "problems").mockResolvedValue([]);
  vi.spyOn(api, "markets").mockResolvedValue([]);
  vi.spyOn(api, "list").mockResolvedValue([]);
});

test("Home renders three cards including allocation and badge on allocation items", async () => {
  vi.spyOn(api, "list").mockResolvedValue([
    {
      id: ID,
      kind: "allocation",
      title: "预算分配",
      updated_at: "2026-12-01T00:00:00.000+00:00",
      valid: true,
      problem_title: null,
      problem_version: null,
    },
  ]);
  show("#/");

  const allocCard = within(await screen.findByRole("region", { name: A.cardTitle }));
  expect(allocCard.getByText(A.cardLead)).toBeInTheDocument();
  expect(allocCard.getByRole("button", { name: A.newAllocation })).toBeInTheDocument();
  expect(allocCard.getByRole("button", { name: A.allocationExample })).toBeInTheDocument();

  // Decision row carries the "分配" badge
  const row = await screen.findByText("预算分配");
  expect(within(row.closest("li")!).getByText(A.badge)).toBeInTheDocument();
});

test("opening allocation example flows through Fill -> Weights -> Result", async () => {
  vi.spyOn(api, "allocationExample").mockResolvedValue(twoHomes);
  vi.spyOn(api, "create").mockResolvedValue({
    id: ID,
    kind: "allocation",
    updated_at: "2026-12-01T00:00:00Z",
    model: twoHomes as unknown as S["Decision"]["model"],
    valid: true,
    issues: [],
  });
  vi.spyOn(api, "get").mockResolvedValue({
    id: ID,
    kind: "allocation",
    updated_at: "2026-12-01T00:00:00Z",
    model: twoHomes as unknown as S["Decision"]["model"],
    valid: true,
    issues: [],
  });
  vi.spyOn(api, "save").mockResolvedValue({
    id: ID,
    kind: "allocation",
    updated_at: "2026-12-01T00:00:00Z",
    model: twoHomes as unknown as S["Decision"]["model"],
    valid: true,
    issues: [],
  });
  vi.spyOn(api, "allocationSolve").mockResolvedValue(budgetSolved as unknown as S["AllocationSolveResponse"]);

  show("#/");
  const allocCard = within(await screen.findByRole("region", { name: A.cardTitle }));
  await userEvent.click(allocCard.getByRole("button", { name: A.allocationExample }));

  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/result`));
  expect(await screen.findByText(/公寓 B 在/)).toBeInTheDocument();

  // Navigate to Model -> Weights -> Result works seamlessly too
  await userEvent.click(screen.getByRole("button", { name: A.steps.model }));
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/model`));
  expect(await screen.findByDisplayValue(twoHomes.title)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: A.toWeights }));
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/weights`));
  expect(await screen.findByText(A.weightsLead)).toBeInTheDocument();
  expect(screen.getByText(/从 30,000 加到 90,000/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: zh.compute }));
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/result`));
  expect(await screen.findByText(/公寓 B 在/)).toBeInTheDocument();
});

test("importing damaged allocation file refuses import and lists exact places", async () => {
  const { container } = show("#/");
  await screen.findByRole("region", { name: A.cardTitle });
  const badFile = new File(
    [JSON.stringify({ kind: "allocation", schema_version: 1, total: { value: 1, level: "高" } })],
    "bad.json",
    { type: "application/json" },
  );
  const input = container.querySelector('input[type="file"]') as HTMLInputElement;
  await userEvent.upload(input, badFile);
  expect(await screen.findByText(A.damageLevel)).toBeInTheDocument();
});
