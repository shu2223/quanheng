// Both kinds of decision on the first page and when one is opened: the two cards, the mark in the
// list, importing a file of either kind, and the pages a timing decision has.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import choiceExample from "../../../examples/rent-a-or-b.json";
import flight from "../../../examples/flight-now-or-wait.json";
import solved from "../../../tests/data/interface/timing-flight.solve.json";
import { api, type S } from "../api/client";
import { App } from "../App";
import { forgetTimingResults } from "./TimingResultStep";
import { zh } from "../zh";

const T = zh.timing;
const ID = "abcdef123456";

function made(model: unknown): S["Decision"] {
  const kind = (model as { kind?: string }).kind === "timing" ? "timing" : "choice";
  return { id: ID, kind, updated_at: "", model: model as S["Decision"]["model"], valid: false, issues: [] };
}

function summary(over: Partial<S["DecisionSummary"]>): S["DecisionSummary"] {
  return {
    id: ID,
    kind: "choice",
    title: "租 A 还是租 B？",
    updated_at: "2026-11-01T00:00:00.000+00:00",
    valid: true,
    problem_title: null,
    problem_version: null,
    ...over,
  };
}

function show(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

beforeEach(() => {
  vi.restoreAllMocks();
  forgetTimingResults();
  vi.spyOn(api, "problems").mockResolvedValue([]);
  vi.spyOn(api, "markets").mockResolvedValue([]);
  vi.spyOn(api, "list").mockResolvedValue([]);
});

async function cardOf(title: string) {
  return within(await screen.findByRole("region", { name: title }));
}

// ---------- the first page ----------

test("the first page has a card for each kind of decision, with its own two buttons", async () => {
  show("#/");
  const choice = await cardOf(T.choiceCardTitle);
  const timing = await cardOf(T.timingCardTitle);
  expect(choice.getByText(T.choiceCardLead)).toBeInTheDocument();
  expect(timing.getByText(T.timingCardLead)).toBeInTheDocument();
  for (const card of [choice, timing]) {
    expect(card.getByRole("button", { name: "新建" })).toBeInTheDocument();
    expect(card.getByRole("button", { name: "打开示例" })).toBeInTheDocument();
  }
  expect(screen.getByRole("button", { name: zh.importFile })).toBeInTheDocument();
});

test("a new timing decision is a blank timing file, and opens on the page to fill in", async () => {
  const create = vi.spyOn(api, "create").mockImplementation(async (m) => made(m));
  vi.spyOn(api, "get").mockImplementation(async () => made(create.mock.calls[0]![0]));
  vi.spyOn(api, "save").mockImplementation(async (_id, m) => made(m));
  show("#/");
  await userEvent.click((await cardOf(T.timingCardTitle)).getByRole("button", { name: "新建" }));
  expect(create.mock.calls[0]![0]).toMatchObject({ kind: "timing", schema_version: 1, title: "" });
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/model`));
  expect(await screen.findByRole("textbox", { name: T.nowNameLabel })).toHaveValue(T.defaultNowName);
});

test("the timing example is the service's example", async () => {
  const example = vi.spyOn(api, "timingExample").mockResolvedValue(flight);
  const create = vi.spyOn(api, "create").mockImplementation(async (m) => made(m));
  vi.spyOn(api, "get").mockImplementation(async () => made(flight));
  show("#/");
  await userEvent.click((await cardOf(T.timingCardTitle)).getByRole("button", { name: "打开示例" }));
  expect(example).toHaveBeenCalledTimes(1);
  expect(create).toHaveBeenCalledWith(flight);
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/result`));
});

test("the choice card still makes a blank choice and opens the choice example", async () => {
  const example = vi.spyOn(api, "example").mockResolvedValue(choiceExample);
  const create = vi.spyOn(api, "create").mockImplementation(async (m) => made(m));
  vi.spyOn(api, "get").mockImplementation(async () => made(choiceExample));
  show("#/");
  const choice = await cardOf(T.choiceCardTitle);
  await userEvent.click(choice.getByRole("button", { name: "新建" }));
  expect(create.mock.calls[0]![0]).toMatchObject({ schema_version: 2, title: "" });
  expect((create.mock.calls[0]![0] as { kind?: string }).kind).not.toBe("timing");
  window.location.hash = "#/";
  await userEvent.click((await cardOf(T.choiceCardTitle)).getByRole("button", { name: "打开示例" }));
  expect(example).toHaveBeenCalledTimes(1);
  expect(create).toHaveBeenLastCalledWith(choiceExample);
});

test("only a timing decision carries the mark in the list", async () => {
  vi.spyOn(api, "list").mockResolvedValue([
    summary({ id: "aaaaaaaaaaaa", title: "租 A 还是租 B？" }),
    summary({ id: "bbbbbbbbbbbb", kind: "timing", title: "机票，现在买还是等" }),
  ]);
  show("#/");
  const row = async (title: string) => (await screen.findByText(title)).closest("li")!;
  expect(within(await row("机票，现在买还是等")).getByText(T.badge)).toBeInTheDocument();
  expect(within(await row("租 A 还是租 B？")).queryByText(T.badge)).not.toBeInTheDocument();
});

// ---------- importing ----------

async function importing(model: unknown) {
  const view = show("#/");
  await cardOf(T.timingCardTitle);
  const file = new File([JSON.stringify(model)], "decision.json", { type: "application/json" });
  await userEvent.upload(view.container.querySelector<HTMLInputElement>('input[type="file"]')!, file);
}

test("a timing file is imported as it is", async () => {
  const create = vi.spyOn(api, "create").mockImplementation(async (m) => made(m));
  vi.spyOn(api, "get").mockImplementation(async () => made(flight));
  await importing(flight);
  await waitFor(() => expect(create).toHaveBeenCalledWith(flight));
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/model`));
});

test("a timing file of a newer version is not imported, and says why", async () => {
  const create = vi.spyOn(api, "create");
  await importing({ ...flight, schema_version: 2 });
  expect(await screen.findByText(zh.tooNew(2, 1))).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});

test("a timing file with a source it does not know, or a level on a number, is refused with the places", async () => {
  const create = vi.spyOn(api, "create");
  await importing({ ...flight, now: { ...flight.now, price: { value: { kind: "exact", value: 42000 }, source: { type: "telepathy" } } } });
  expect(await screen.findByText(zh.damagedImport(1))).toBeInTheDocument();
  expect(screen.getByText("now.price.source")).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});

test("a level on a number of a timing file is refused", async () => {
  const create = vi.spyOn(api, "create");
  await importing({ ...flight, drop: { ...flight.drop, size: { value: { kind: "exact", value: 5000 }, level: "high" } } });
  expect(await screen.findByText(zh.damagedImport(1))).toBeInTheDocument();
  expect(screen.getByText("drop.size")).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});

test("a file of a kind this interface does not know is not imported", async () => {
  const create = vi.spyOn(api, "create");
  await importing({ kind: "unknown_kind", schema_version: 1, title: "x" });
  expect(await screen.findByText(zh.unknownKind("unknown_kind"))).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});

test("a choice file is still imported by the choice rules", async () => {
  const create = vi.spyOn(api, "create").mockImplementation(async (m) => made(m));
  vi.spyOn(api, "get").mockImplementation(async () => made(choiceExample));
  await importing(choiceExample);
  await waitFor(() => expect(create).toHaveBeenCalledWith(choiceExample));
});

// ---------- opening a decision ----------

test("a timing decision has two steps, and no page of weights", async () => {
  vi.spyOn(api, "get").mockResolvedValue(made(flight));
  show(`#/d/${ID}/model`);
  const steps = await screen.findByRole("group", { name: T.steps.model });
  expect(within(steps).getAllByRole("button").map((b) => b.textContent)).toEqual([T.steps.model, T.steps.result]);
  expect(screen.queryByRole("button", { name: zh.steps.weights })).not.toBeInTheDocument();
});

test("an address for the weights of a timing decision becomes the page to fill in", async () => {
  vi.spyOn(api, "get").mockResolvedValue(made(flight));
  show(`#/d/${ID}/weights`);
  expect(await screen.findByRole("textbox", { name: T.nowNameLabel })).toBeInTheDocument();
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${ID}/model`));
});

test("computing goes to the result, and the way back goes to the form", async () => {
  vi.spyOn(api, "get").mockResolvedValue(made(flight));
  vi.spyOn(api, "timingSolve").mockResolvedValue(solved as unknown as S["TimingSolveResponse"]);
  show(`#/d/${ID}/model`);
  await userEvent.click(await screen.findByRole("button", { name: T.compute }));
  expect(window.location.hash).toBe(`#/d/${ID}/result`);
  expect(await screen.findByRole("heading", { level: 1, name: "倾向 现在买" })).toBeInTheDocument();
  await userEvent.click(within(screen.getByRole("group", { name: T.steps.model })).getByRole("button", { name: T.steps.model }));
  expect(window.location.hash).toBe(`#/d/${ID}/model`);
  expect(await screen.findByRole("textbox", { name: T.nowNameLabel })).toBeInTheDocument();
});

test("a file of a kind this interface does not know is not opened, and nothing is saved", async () => {
  const save = vi.spyOn(api, "save");
  vi.spyOn(api, "get").mockResolvedValue(made({ kind: "unknown_kind", schema_version: 1, title: "x" }) as S["Decision"]);
  show(`#/d/${ID}/model`);
  expect(await screen.findByText(zh.unknownKind("unknown_kind"))).toBeInTheDocument();
  expect(screen.getByRole("button", { name: zh.home })).toBeInTheDocument();
  expect(save).not.toHaveBeenCalled();
});

test("a timing file of a newer version is not opened for editing", async () => {
  vi.spyOn(api, "get").mockResolvedValue(made({ ...flight, schema_version: 2 }));
  const save = vi.spyOn(api, "save");
  show(`#/d/${ID}/model`);
  expect(await screen.findByText(zh.tooNew(2, 1))).toBeInTheDocument();
  expect(save).not.toHaveBeenCalled();
});

test("what is typed on the page to fill in is saved as a timing file", async () => {
  vi.spyOn(api, "get").mockResolvedValue(made(flight));
  const save = vi.spyOn(api, "save").mockImplementation(async (_id, m) => made(m));
  show(`#/d/${ID}/model`);
  const title = await screen.findByRole("textbox", { name: zh.titleLabel });
  await userEvent.type(title, "！");
  await waitFor(() => expect(save).toHaveBeenCalled(), { timeout: 3000 });
  const saved = save.mock.calls.at(-1)![1] as { kind: string; title: string };
  expect(saved.kind).toBe("timing");
  expect(saved.title).toBe(`${flight.title}！`);
  expect(JSON.stringify(saved)).not.toContain("level");
});
