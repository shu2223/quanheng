import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";

import example from "../../../examples/rent-a-or-b.json";
import rentDraft from "../../../tests/data/interface/rent-one-room-tokyo.draft.json";
import { normalize, unconfirmed, type Draft } from "../model/draft";
import { ToastProvider } from "../ui";
import { zh } from "../zh";
import type { Update } from "./Editor";
import { ModelStep } from "./ModelStep";

function Harness(props: { initial: Draft; onDraft?: (d: Draft) => void }) {
  const [draft, setDraft] = useState(props.initial);
  const update: Update = (change) =>
    setDraft((d) => {
      const next = change(d);
      props.onDraft?.(next);
      return next;
    });
  return (
    <ToastProvider>
      <ModelStep draft={draft} update={update} next={() => {}} />
    </ToastProvider>
  );
}

test("imported values from a file wait for individual confirmation", async () => {
  const imported = {
    value: { kind: "exact", value: 78000 },
    source: { type: "imported", file: "rent.csv", location: "B2" },
  };
  const d = normalize({ ...example, scores: { ...example.scores, a: { ...example.scores.a, rent: imported } } });
  let latest = d;
  render(<Harness initial={d} onDraft={(x) => (latest = x)} />);
  expect(screen.getByText(/还有 1 个数值未确认/)).toBeInTheDocument();
  expect(screen.getByText(/rent\.csv（B2）/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: zh.confirm }));
  expect(latest.scores.a!.rent!.confirmed).toBe(true);
  expect(screen.queryByText(/未确认/)).not.toBeInTheDocument();
});

test("typing a reversed range shows the problem next to the cell", async () => {
  render(<Harness initial={normalize(example)} />);
  const low = screen.getByLabelText("A 通勤 最低");
  await userEvent.clear(low);
  await userEvent.type(low, "40");
  expect(screen.getByText("最低必须小于最高")).toBeInTheDocument();
});

test("editing an imported value makes it the person's own", async () => {
  const d = normalize({
    ...example,
    scores: {
      ...example.scores,
      b: {
        ...example.scores.b,
        commute: {
          value: { kind: "range", low: 40, high: 55 },
          source: { type: "imported", file: "rent.csv", location: "C3" },
        },
      },
    },
  });
  let latest = d;
  render(<Harness initial={latest} onDraft={(x) => (latest = x)} />);
  const high = screen.getByLabelText("B 通勤 最高");
  await userEvent.clear(high);
  await userEvent.type(high, "50");
  expect(latest.scores.b!.commute!.value).toEqual({ kind: "range", low: 40, high: 50 });
  expect(latest.scores.b!.commute!.source).toEqual({ type: "user_input" });
});

test("typing over a suggested reference value makes it the person's own; the other one still waits", async () => {
  let latest = normalize(rentDraft);
  render(<Harness initial={latest} onDraft={(x) => (latest = x)} />);
  const good = screen.getByLabelText("面积 好");
  await userEvent.clear(good);
  await userEvent.type(good, "35");
  const area = latest.criteria.find((c) => c.id === "area")!;
  expect(area.good).toBe(35);
  expect(area.anchors!.good).toMatchObject({ origin: "problem", suggested: 30, state: "changed" });
  expect(area.anchors!.bad).toMatchObject({ origin: "problem", state: "unconfirmed" });
  expect(unconfirmed(latest)).toContain("criteria.area.bad");
  expect(unconfirmed(latest)).not.toContain("criteria.area.good");
  // Typed back to what the file suggested, it waits again.
  await userEvent.clear(good);
  await userEvent.type(good, "30");
  expect(unconfirmed(latest)).toContain("criteria.area.good");
});

test("renaming a criterion from a problem file makes it the person's own", async () => {
  let latest = normalize(rentDraft);
  render(<Harness initial={latest} onDraft={(x) => (latest = x)} />);
  await userEvent.type(screen.getByDisplayValue("房租"), "（含管理费）");
  const rent = latest.criteria.find((c) => c.id === "rent")!;
  expect(rent.name).toBe("房租（含管理费）");
  expect(rent.from_problem).toBeNull();
  expect(latest.criteria.find((c) => c.id === "area")!.from_problem).toBe("area");
});

test("removing a criterion removes the notes about it", async () => {
  let latest = normalize(rentDraft);
  render(<Harness initial={latest} onDraft={(x) => (latest = x)} />);
  expect(latest.dependencies).toHaveLength(3);
  const card = document.querySelector<HTMLElement>('[data-path="criteria.rent"]')!;
  await userEvent.click(within(card).getByRole("button", { name: "移除准则“房租”" }));
  expect(latest.criteria.map((c) => c.id)).not.toContain("rent");
  expect(latest.dependencies).toEqual([]);
});

test("every remove button says what it removes", () => {
  render(<Harness initial={normalize(rentDraft)} onDraft={() => {}} />);
  const names = screen.getAllByRole("button", { name: /^移除/ }).map((b) => b.getAttribute("aria-label"));
  expect(new Set(names).size).toBe(names.length); // no two the same
  expect(names).toContain("移除准则“房租”");
  expect(names.every((n) => n !== null && n.startsWith("移除"))).toBe(true); // the visible word is in the name
});
