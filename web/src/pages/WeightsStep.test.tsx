import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import rooms from "../../../examples/rent-three-rooms.json";
import rentDraft from "../../../tests/data/interface/rent-one-room-tokyo.draft.json";
import { normalize, type Draft } from "../model/draft";
import { ToastProvider } from "../ui";
import type { Update } from "./Editor";
import { judgmentsFrom, WeightsStep } from "./WeightsStep";

function Harness(props: { initial: Draft; onDraft: (d: Draft) => void }) {
  const [draft, setDraft] = useState(props.initial);
  const update: Update = (change) =>
    setDraft((d) => {
      const next = change(d);
      props.onDraft(next);
      return next;
    });
  return (
    <ToastProvider>
      <WeightsStep draft={draft} update={update} next={() => {}} back={() => {}} />
    </ToastProvider>
  );
}

test("moving a weight is remembered as the person's own setting", () => {
  let latest = normalize(rentDraft);
  expect(latest.weights.set_by_user).toBe(false);
  render(<Harness initial={latest} onDraft={(x) => (latest = x)} />);
  fireEvent.change(screen.getByRole("slider", { name: "房租" }), { target: { value: "80" } });
  expect(latest.weights.values.rent).toBe(80);
  expect(latest.weights.set_by_user).toBe(true);
});

test("saying how sure you are of the weights counts as setting them", async () => {
  let latest = normalize(rentDraft);
  render(<Harness initial={latest} onDraft={(x) => (latest = x)} />);
  await userEvent.click(screen.getByRole("button", { name: "很确定" }));
  expect(latest.weights).toMatchObject({ certainty: "high", set_by_user: true });
});

test("comparing in pairs starts from the weights the person set, not from all equal", () => {
  const d = normalize(rooms);
  const set = { ...d, weights: { ...d.weights, values: { ...d.weights.values, rent: 90, commute: 30 }, pairwise: null } };
  const judgments = judgmentsFrom(set)!;
  const rent = judgments.find((j) => j.a === "rent" && j.b === "commute")!;
  expect(rent.ratio).toBe(3); // 90 : 30
  expect(judgmentsFrom({ ...set, weights: { ...set.weights, values: { ...set.weights.values, rent: 0 } } })).toBeNull();
});

test("setting all weights to zero shows an inline error banner and hides the edit-model button", () => {
  const d = normalize(rooms);
  const zeroed = {
    ...d,
    weights: {
      ...d.weights,
      values: Object.fromEntries(d.criteria.map((c) => [c.id, 0])),
    },
  };
  render(<Harness initial={zeroed} onDraft={() => {}} />);
  expect(screen.getByRole("alert")).toHaveTextContent("权重合计必须大于 0");
  expect(screen.getByRole("button", { name: "计算" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "修改模型" })).not.toBeInTheDocument();
});

test("normalized 0..1 weights render as 0..100 direct sliders instead of zero", () => {
  const d = normalize(rooms);
  const cids = d.criteria.map((c) => c.id);
  const normalized = {
    ...d,
    weights: {
      ...d.weights,
      pairwise: null,
      values: Object.fromEntries(cids.map((id, i) => [id, i === 0 ? 0.4 : i === 1 ? 0.35 : 0.25 / Math.max(1, cids.length - 2)])),
    },
  };
  render(<Harness initial={normalized} onDraft={() => {}} />);
  const firstSlider = screen.getByRole("slider", { name: d.criteria[0]!.name }) as HTMLInputElement;
  expect(firstSlider.value).toBe("40");
});
