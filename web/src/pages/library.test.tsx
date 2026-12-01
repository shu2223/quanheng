// The problem library: the two groups on the first page, importing, and the problem page.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import detailFile from "../../../tests/data/interface/rent-one-room-tokyo.problem-detail.json";
import { api, ApiFailure, type S } from "../api/client";
import { App } from "../App";
import { resolveBasis } from "./problemParts";

const detail = detailFile as unknown as S["ProblemDetail"];
const summary = detail.summary;

function finding(rule: string, level: "error" | "warning", loc: string): S["Finding"] {
  return { rule, level, loc, message: `${rule} 的说明`, fix: `${rule} 的改法` };
}

function report(findings: S["Finding"][], extra: Partial<S["ProblemCheck"]> = {}): S["ProblemCheck"] {
  const ok = findings.every((f) => f.level === "warning");
  return {
    ok,
    title: ok ? summary.title : null,
    findings,
    total: findings.length,
    text: `${findings.map((f) => f.rule).join("\n\n")}\n\n校验器的总结。`,
    ...extra,
  };
}

function show(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(api, "problems").mockResolvedValue([]);
  vi.spyOn(api, "list").mockResolvedValue([]);
});

// ---------- the first page ----------

test("the first page has a group of problems and a group of decisions", async () => {
  vi.spyOn(api, "problems").mockResolvedValue([
    summary,
    { ...summary, hash: "b".repeat(64), title: "买哪台二手手机？", author: "某个模型", version: 3, decisions: 0 },
  ]);
  vi.spyOn(api, "list").mockResolvedValue([
    { id: "abcdef123456", title: "租 A 还是租 B？", updated_at: "2026-11-01T00:00:00.000+00:00", valid: true },
  ]);
  show("#/");
  const problems = (await screen.findByRole("heading", { name: "问题" })).closest("section")!;
  const decisions = screen.getByRole("heading", { name: "决策" }).closest("section")!;
  expect(within(problems).getByText("在东京租一居室，这几套房子选哪套？")).toBeInTheDocument();
  expect(within(problems).getByText("示例作者 · 第 1 版 · 1 份决策")).toBeInTheDocument();
  expect(within(problems).getByText("某个模型 · 第 3 版")).toBeInTheDocument();
  expect(within(problems).queryByText("租 A 还是租 B？")).not.toBeInTheDocument();
  expect(within(decisions).getByText("租 A 还是租 B？")).toBeInTheDocument();
  expect(within(problems).queryByText(/资料较早|版本号相同/)).not.toBeInTheDocument();

  await userEvent.click(within(problems).getByText("买哪台二手手机？"));
  expect(window.location.hash).toBe(`#/p/${"b".repeat(64)}`);
});

test("old sources and a twin of the same version are marked in the list", async () => {
  vi.spyOn(api, "problems").mockResolvedValue([
    { ...summary, earliest_accessed: "2020-01-01", same_version_other: true },
  ]);
  show("#/");
  expect(await screen.findByText("资料较早")).toBeInTheDocument();
  expect(screen.getByText("版本号相同、内容不同")).toBeInTheDocument();
});

test("both groups say so when they are empty, and importing a problem has its own page", async () => {
  show("#/");
  expect(await screen.findByText("还没有问题文件")).toBeInTheDocument();
  expect(screen.getByText("还没有决策")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "导入问题文件" }));
  expect(window.location.hash).toBe("#/import");
});

// ---------- importing ----------

test("a file with errors is not imported; its findings are listed and can be copied", async () => {
  const found = [finding("P601", "error", "criteria.0.input.bad.basis.quotes.0.source"), finding("P003", "error", "")];
  const check = vi.spyOn(api, "checkProblem").mockResolvedValue(report(found));
  const bring = vi.spyOn(api, "importProblem");
  const user = userEvent.setup();
  const copy = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  show("#/import");

  await user.type(screen.getByLabelText("问题文件的全文"), "not a problem file");
  await user.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText("没有导入")).toBeInTheDocument();
  expect(new TextDecoder().decode(check.mock.calls[0]![0])).toBe("not a problem file");
  expect(screen.getByText("校验器的总结。")).toBeInTheDocument(); // the checker's own sentence
  expect(screen.getByText("P601 错误")).toBeInTheDocument();
  expect(screen.getByText("criteria.0.input.bad.basis.quotes.0.source")).toBeInTheDocument();
  expect(screen.getByText("P601 的说明")).toBeInTheDocument();
  expect(screen.getByText("改法：P601 的改法")).toBeInTheDocument();
  expect(screen.getByText("整份文件")).toBeInTheDocument(); // a finding about the file as a whole
  expect(screen.queryByRole("button", { name: "仍然导入" })).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "复制全部发现" }));
  expect(copy).toHaveBeenCalledWith("P601\n\nP003\n\n校验器的总结。"); // what `problem check` prints
  expect(screen.getByRole("button", { name: "已复制" })).toBeInTheDocument();
  expect(bring).not.toHaveBeenCalled();
  expect(window.location.hash).toBe("#/import");
});

test("when the browser will not copy, the report is shown as text to copy by hand", async () => {
  vi.spyOn(api, "checkProblem").mockResolvedValue(report([finding("P601", "error", "a.b")]));
  const user = userEvent.setup();
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
  document.execCommand = vi.fn(() => false);
  show("#/import");
  await user.type(screen.getByLabelText("问题文件的全文"), "x");
  await user.click(screen.getByRole("button", { name: "校验" }));
  await user.click(await screen.findByRole("button", { name: "复制全部发现" }));
  const text = await screen.findByLabelText(/浏览器不让复制/);
  expect(text).toHaveValue("P601\n\n校验器的总结。");
  expect(text).toHaveAttribute("readonly");
  expect(screen.queryByRole("button", { name: "已复制" })).not.toBeInTheDocument();
});

test("a file with reminders only shows them and is imported when the person says so", async () => {
  vi.spyOn(api, "checkProblem").mockResolvedValue(report([finding("P903", "warning", "excluded")]));
  const bring = vi
    .spyOn(api, "importProblem")
    .mockResolvedValue({ problem: summary, warnings: [], already: false });
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  show("#/import");

  await userEvent.type(screen.getByLabelText("问题文件的全文"), "a file");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText("可以导入")).toBeInTheDocument();
  expect(screen.getByText("P903 提醒")).toBeInTheDocument();
  expect(bring).not.toHaveBeenCalled(); // not before the reminders were shown

  await userEvent.click(screen.getByRole("button", { name: "仍然导入" }));
  await waitFor(() => expect(window.location.hash).toBe(`#/p/${summary.hash}`));
  expect(new TextDecoder().decode(bring.mock.calls[0]![0])).toBe("a file"); // what was checked
});

test("a file without findings is imported at once, as the bytes it is", async () => {
  const check = vi.spyOn(api, "checkProblem").mockResolvedValue(report([]));
  const bring = vi
    .spyOn(api, "importProblem")
    .mockResolvedValue({ problem: summary, warnings: [], already: true });
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  const { container } = show("#/import");

  // Bytes that are not UTF-8 at all: they must reach the checker untouched.
  const bytes = new Uint8Array([0xff, 0xfe, 0x7b, 0x00]);
  const file = new File([bytes], "x.problem.json", { type: "application/json" });
  await userEvent.upload(container.querySelector<HTMLInputElement>('input[type="file"]')!, file);
  await waitFor(() => expect(window.location.hash).toBe(`#/p/${summary.hash}`));
  expect([...check.mock.calls[0]![0]]).toEqual([0xff, 0xfe, 0x7b, 0x00]);
  expect([...bring.mock.calls[0]![0]]).toEqual([0xff, 0xfe, 0x7b, 0x00]);
  expect(await screen.findByText("这份问题文件已经在问题库里")).toBeInTheDocument();
});

test("a long report says how much of it is shown", async () => {
  const found = [finding("P106", "error", "sources.0"), finding("P106", "error", "sources.1")];
  vi.spyOn(api, "checkProblem").mockResolvedValue(report(found, { total: 300 }));
  show("#/import");
  await userEvent.type(screen.getByLabelText("问题文件的全文"), "x");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText("这里列出 2 条，一共 300 条。")).toBeInTheDocument();
});

test("a text the service refuses outright is reported, not imported", async () => {
  const refusal = { code: "too_large", message: "文件太大：问题文件不能超过 262,144 字节（规则 P002）" };
  vi.spyOn(api, "checkProblem").mockRejectedValue(new ApiFailure(413, refusal));
  show("#/import");
  await userEvent.type(screen.getByLabelText("问题文件的全文"), "x");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText(refusal.message)).toBeInTheDocument();
  expect(window.location.hash).toBe("#/import");
});

// ---------- the problem page ----------

test("the problem page shows everything the file says, marked as its author's words", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  show(`#/p/${summary.hash}`);
  expect(await screen.findByRole("heading", { level: 1, name: summary.title })).toBeInTheDocument();
  expect(screen.getByText("示例作者 写于 2026-11-30 · 第 1 版")).toBeInTheDocument();
  expect(screen.getByText("rent-one-room-tokyo")).toBeInTheDocument();
  expect(screen.getByText(/权衡只校验过它的格式，没有核实/)).toBeInTheDocument();

  // Scope, what a candidate is, every criterion with its definition and how to get the value.
  expect(screen.getByText("已经有两套以上具体的候选房源")).toBeInTheDocument();
  expect(screen.getByText("合租")).toBeInTheDocument();
  expect(screen.getByText("房子")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "准则（5 条）" })).toBeInTheDocument();
  expect(screen.getByText("每月固定付给房东的钱：租金加管理费，不含水电和网费。")).toBeInTheDocument();
  expect(screen.getByText("把房源页面上的租金和管理费两项相加。")).toBeInTheDocument();

  // Suggested reference values in full, each with its reason; quotes say they are unverified.
  expect(screen.getByText("110,000 日元/月")).toBeInTheDocument();
  expect(screen.getByText("接近常见范围的上端。")).toBeInTheDocument();
  expect(screen.getByText("70,000–120,000 日元/月")).toBeInTheDocument();
  expect(screen.getAllByText("引文（未经核实）").length).toBeGreaterThan(0);

  // Levels, worst first.
  const light = screen.getByText("采光").closest(".group") as HTMLElement;
  expect(within(light).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    expect.stringContaining("白天也要开灯"),
    expect.stringContaining("阴天要开灯"),
    expect.stringContaining("全天明亮"),
  ]);

  // Suggested constraints, dependencies, what was left out, sources, decisions made from it.
  expect(screen.getByText("房租 不超过：你每月最多能付多少？")).toBeInTheDocument();
  expect(screen.getByText("“房租”和“采光”")).toBeInTheDocument();
  expect(screen.getByText("房东是否好沟通")).toBeInTheDocument();
  expect(screen.getByText(/权衡不联网/)).toBeInTheDocument();
  const made = screen.getByRole("heading", { name: "用它做过的决策" }).closest("section")!;
  expect(within(made).getByText(/还没填完/)).toBeInTheDocument();
  expect(screen.queryByText(/资料是较早以前查的|版本号都相同/)).not.toBeInTheDocument();
});

test("a source opens in a new window without saying where the visitor came from", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  show(`#/p/${summary.hash}`);
  const sources = (await screen.findByRole("heading", { name: "资料" })).closest("section")!;
  const link = within(sources).getByRole("link", { name: "（虚构）东京 23 区一居室租金统计" });
  expect(link).toHaveAttribute("href", "https://example.org/rent-2026");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
  expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
});

test("what a file says is shown as text, whatever it says", async () => {
  const hostile: S["ProblemDetail"] = JSON.parse(JSON.stringify(detail));
  hostile.problem.title = '<img src=x onerror="alert(1)">';
  hostile.problem.summary = "<script>alert(1)</script>";
  hostile.problem.sources![0]!.url = "javascript:alert(1)";
  vi.spyOn(api, "problem").mockResolvedValue(hostile);
  const { container } = show(`#/p/${summary.hash}`);
  expect(await screen.findByText('<img src=x onerror="alert(1)">')).toBeInTheDocument();
  expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
  expect(container.querySelector("img, script")).toBeNull();
  expect(container.querySelector('a[href^="javascript"]')).toBeNull();
  expect(screen.getAllByText("（虚构）东京 23 区一居室租金统计").length).toBeGreaterThan(0); // still named
});

test("the page says when another file has the same version, and when the sources are old", async () => {
  vi.spyOn(api, "problem").mockResolvedValue({
    ...detail,
    summary: { ...summary, same_version_other: true, earliest_accessed: "2020-01-01" },
    warnings: [finding("P903", "warning", "excluded")],
  });
  show(`#/p/${summary.hash}`);
  expect(await screen.findByText(/标识和版本号都相同、内容却不同/)).toBeInTheDocument();
  expect(screen.getByText("这份问题文件的资料是较早以前查的，最早的一条查阅于 2020-01-01。")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "导入时的提醒" })).toBeInTheDocument();
  expect(screen.getByText("P903 提醒")).toBeInTheDocument();
});

test("deleting a problem says how many decisions use it, and asks once more", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  const remove = vi.spyOn(api, "removeProblem").mockResolvedValue();
  show(`#/p/${summary.hash}`);
  expect(await screen.findByText(/有 1 份决策用了它。删除之后，这些决策照常能打开、能计算/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "删除这份问题文件" }));
  expect(remove).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  expect(remove).toHaveBeenCalledWith(summary.hash);
  await waitFor(() => expect(window.location.hash).toBe("#/"));
});

test("the delete button stays armed until the person moves on: no timer, Escape disarms", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  const remove = vi.spyOn(api, "removeProblem").mockResolvedValue();
  show(`#/p/${summary.hash}`);
  const button = await screen.findByRole("button", { name: "删除这份问题文件" });
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    await userEvent.click(button);
    vi.advanceTimersByTime(60_000); // someone reading the note below takes their time
    expect(screen.getByRole("button", { name: "确认删除" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "删除这份问题文件" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "删除这份问题文件" }));
    await userEvent.tab(); // focus moves on
    expect(screen.getByRole("button", { name: "删除这份问题文件" })).toBeInTheDocument();
    expect(remove).not.toHaveBeenCalled();
  } finally {
    vi.useRealTimers();
  }
});

test("a problem that is not in the library says so", async () => {
  vi.spyOn(api, "problem").mockRejectedValue(new ApiFailure(404, { code: "not_found", message: "问题库里没有这份问题文件" }));
  show(`#/p/${"c".repeat(64)}`);
  expect(await screen.findByText("问题库里没有这份问题文件")).toBeInTheDocument();
});

test("a quote names its source even when the list of sources lacks it", () => {
  const basis = resolveBasis({ reason: "r", quotes: [{ source: "s9", text: "t" }] }, new Map());
  expect(basis.quotes[0]!.source).toEqual({ title: "s9", url: null, publisher: "", accessed: "" });
});
