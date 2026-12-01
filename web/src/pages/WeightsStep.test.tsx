import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import rentDraft from "../../../tests/data/interface/rent-one-room-tokyo.draft.json";
import { normalize, type Draft } from "../model/draft";
import { ToastProvider } from "../ui";
import type { Update } from "./Editor";
import { WeightsStep } from "./WeightsStep";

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
