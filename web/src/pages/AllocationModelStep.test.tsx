// AllocationModelStep component tests: quick-fill, log curve SVG, bounds notice,
// category kind switching with auto candidates, and provenance gating.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import twoHomes from "../../../examples/budget-two-homes.json";
import { blankAllocationDraft, normalizeAllocation, type AllocationDraft } from "../model/allocation";
import { zh } from "../zh";
import { AllocationModelStep } from "./AllocationModelStep";
import type { Update } from "./DecisionShell";

const A = zh.allocation;

function Harness(props: { initial: AllocationDraft; onDraft?: (d: AllocationDraft) => void; next?: () => void }) {
  const [draft, setDraft] = useState(props.initial);
  const update: Update<AllocationDraft> = (change) =>
    setDraft((d) => {
      const next = change(d);
      props.onDraft?.(next);
      return next;
    });
  return <AllocationModelStep draft={draft} update={update} next={props.next ?? (() => {})} />;
}

test("blank draft starts with empty half, quick-fill disabled until bounds filled, and renders curve", async () => {
  let latest = blankAllocationDraft();
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);

  const cat1 = latest.categories[0]!;
  expect(cat1.kind).toBe("flexible");
  if (cat1.kind === "flexible") {
    expect(cat1.half.value).toEqual({ kind: "exact", value: null });
  }
  expect(screen.getByRole("button", { name: A.toWeights })).toBeDisabled();
  expect(screen.queryByText(A.curveCaption)).not.toBeInTheDocument();

  // Fill lower and upper for category 1 -> quick-fill activates and computes 40%/30%/20%.
  const card1 = screen.getAllByRole("textbox", { name: new RegExp(A.lowerLabel) })[0]!;
  const card1Hi = screen.getAllByRole("textbox", { name: new RegExp(A.upperLabel) })[0]!;
  await userEvent.type(card1, "30000");
  await userEvent.type(card1Hi, "90000");

  const slowBtn = screen.getAllByRole("button", { name: A.halfQuickAria(A.halfQuickSlow) })[0]!;
  const fastBtn = screen.getAllByRole("button", { name: A.halfQuickAria(A.halfQuickFast) })[0]!;
  expect(slowBtn).toBeEnabled();
  await userEvent.click(slowBtn); // 30000 + 0.4 * 60000 = 54000
  expect(latest.categories[0]!.kind === "flexible" && latest.categories[0]!.half.value).toEqual({
    kind: "exact",
    value: 54000,
  });
  expect(screen.getByText(new RegExp(A.curveCaption))).toBeInTheDocument();

  await userEvent.click(fastBtn); // 30000 + 0.2 * 60000 = 42000
  expect(latest.categories[0]!.kind === "flexible" && latest.categories[0]!.half.value).toEqual({
    kind: "exact",
    value: 42000,
  });
});

test("editing lower/upper after half is filled shows dismissible bounds-changed reminder", async () => {
  const initial = normalizeAllocation(twoHomes);
  render(<Harness initial={initial} />);
  expect(screen.queryByText(A.boundsChangedNotice)).not.toBeInTheDocument();

  const lowerInput = screen.getByRole("textbox", { name: `伙食 ${A.lowerLabel}` });
  await userEvent.clear(lowerInput);
  await userEvent.type(lowerInput, "25000");
  expect(screen.getByText(A.boundsChangedNotice)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: A.boundsChangedDismiss }));
  expect(screen.queryByText(A.boundsChangedNotice)).not.toBeInTheDocument();
});

test("switching category to by_option opens candidate section and unconfirmed input gates step", async () => {
  let latest = normalizeAllocation({
    ...twoHomes,
    total: {
      value: { kind: "exact", value: 200000 },
      source: { type: "imported", file: "budget.csv", location: "B1" },
      confirmed: false,
    },
  });
  const r1 = render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  // Gated by unconfirmed total
  expect(screen.getByRole("button", { name: A.toWeights })).toBeDisabled();
  expect(screen.getByText(A.unconfirmedBlock(1))).toBeInTheDocument();

  // Confirm total -> button unlocks
  await userEvent.click(screen.getByRole("button", { name: zh.confirm }));
  expect(screen.getByRole("button", { name: A.toWeights })).toBeEnabled();
  r1.unmount();

  // Add a category and switch to by_option
  const blank = blankAllocationDraft();
  const r2 = render(<Harness initial={blank} onDraft={(d) => (latest = d)} />);
  expect(screen.queryByText(A.choiceSection)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: A.addCategory }));
  const radioGroups = screen.getAllByRole("group");
  const cat3Group = within(radioGroups[radioGroups.length - 1]!);
  await userEvent.click(cat3Group.getByRole("button", { name: A.kinds.by_option }));
  expect(screen.getByText(A.choiceSection)).toBeInTheDocument();
  r2.unmount();
});

test("a half point given as a range is drawn at the middle of the range, not at its low end", () => {
  const draft = normalizeAllocation({
    ...twoHomes,
    categories: twoHomes.categories.map((c) =>
      c.id === "food"
        ? { ...c, lower: 0, upper: 100, half: { value: { kind: "range", low: 20, high: 40 }, source: { type: "user_input" } } }
        : c,
    ),
  });
  render(<Harness initial={draft} />);
  const chart = screen.getAllByRole("img", { name: /0 到 100/ })[0]!;
  expect(within(chart as unknown as HTMLElement).getByText("30")).toBeInTheDocument();
  expect(within(chart as unknown as HTMLElement).queryByText("20")).not.toBeInTheDocument();
});

test("shows decision title in header and lets users enable candidate comparison with one click", async () => {
  let latest = blankAllocationDraft();
  render(<Harness initial={latest} onDraft={(d) => (latest = d)} />);
  expect(screen.getByRole("heading", { level: 1, name: A.defaultTitle })).toBeInTheDocument();
  expect(screen.queryByText(A.choiceSection)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: A.enableChoiceBtn }));
  expect(screen.getByText(A.choiceSection)).toBeInTheDocument();
  expect(latest.choice).not.toBeNull();
});
