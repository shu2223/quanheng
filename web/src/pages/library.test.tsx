// The problem library: the two groups on the first page, importing, and the problem page.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import detailFile from "../../../tests/data/interface/rent-one-room-tokyo.problem-detail.json";
import { api, ApiFailure, type S } from "../api/client";
import { App } from "../App";
import { zh } from "../zh";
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
    summary: "校验器的总结。",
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
  vi.spyOn(api, "markets").mockResolvedValue([]);
  vi.spyOn(api, "list").mockResolvedValue([]);
});

// ---------- the first page ----------

test("the first page has a group of problems and a group of decisions", async () => {
  vi.spyOn(api, "problems").mockResolvedValue([
    summary,
    { ...summary, hash: "b".repeat(64), title: "买哪台二手手机？", author: "某个模型", version: 3, decisions: 0 },
  ]);
  vi.spyOn(api, "list").mockResolvedValue([
    { id: "abcdef123456", kind: "choice", title: "租 A 还是租 B？", updated_at: "2026-11-01T00:00:00.000+00:00", valid: true, problem_title: null, problem_version: null },
  ]);
  show("#/");
  const problems = (await screen.findByRole("heading", { name: zh.problemsTitle })).closest("section")!;
  const decisions = screen.getByRole("heading", { name: "决策" }).closest("section")!;
  expect(within(problems).getByText("在东京租一居室，这几套房子选哪套？")).toBeInTheDocument();
  expect(within(problems).getByText("署名 示例作者 · 第 1 版 · 1 份决策")).toBeInTheDocument();
  expect(within(problems).getByText("署名 某个模型 · 第 3 版")).toBeInTheDocument();
  expect(within(problems).queryByText("租 A 还是租 B？")).not.toBeInTheDocument();
  expect(within(decisions).getByText("租 A 还是租 B？")).toBeInTheDocument();
  expect(within(problems).queryByText(/资料较早|版本号相同/)).not.toBeInTheDocument();
  // The three decision cards sit above both the Decisions and Problems sections.
  const firstCard = screen.getByRole("heading", { name: "几个里面选一个" });
  expect(firstCard.compareDocumentPosition(decisions) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(decisions.compareDocumentPosition(problems) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.queryByText(/二选一/)).not.toBeInTheDocument();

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
  expect(await screen.findByText(zh.noProblemsTitle)).toBeInTheDocument();
  expect(screen.getByText("还没有决策")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: zh.importProblem }));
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

  await user.type(screen.getByLabelText(zh.pasteLabel), "not a problem file");
  await user.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText(zh.importBlocked)).toBeInTheDocument();
  expect(new TextDecoder().decode(check.mock.calls[0]![0])).toBe("not a problem file");
  expect(screen.getByText("校验器的总结。")).toBeInTheDocument(); // the checker's own sentence
  expect(screen.getByText("P601 错误")).toBeInTheDocument();
  expect(screen.getByText("criteria.0.input.bad.basis.quotes.0.source")).toBeInTheDocument();
  expect(screen.getByText("P601 的说明")).toBeInTheDocument();
  expect(screen.getByText("改法：P601 的改法")).toBeInTheDocument();
  expect(screen.getByText("整份文件")).toBeInTheDocument(); // a finding about the file as a whole
  expect(screen.queryByRole("button", { name: zh.importAnyway })).not.toBeInTheDocument();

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
  await user.type(screen.getByLabelText(zh.pasteLabel), "x");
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

  await userEvent.type(screen.getByLabelText(zh.pasteLabel), "a file");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText(zh.importReady)).toBeInTheDocument();
  expect(screen.getByText("P903 提醒")).toBeInTheDocument();
  expect(bring).not.toHaveBeenCalled(); // not before the reminders were shown

  await userEvent.click(screen.getByRole("button", { name: zh.importAnyway }));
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
  expect(await screen.findByText(zh.alreadyImported)).toBeInTheDocument();
});

test("a long report says how much of it is shown", async () => {
  const found = [finding("P106", "error", "sources.0"), finding("P106", "error", "sources.1")];
  vi.spyOn(api, "checkProblem").mockResolvedValue(report(found, { total: 300 }));
  show("#/import");
  await userEvent.type(screen.getByLabelText(zh.pasteLabel), "x");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText("这里列出 2 条，一共 300 条。")).toBeInTheDocument();
});

test("a text the service refuses outright is reported, not imported", async () => {
  const refusal = { code: "too_large", message: "文件太大：问题文件不能超过 262,144 字节（规则 P002）" };
  vi.spyOn(api, "checkProblem").mockRejectedValue(new ApiFailure(413, refusal));
  show("#/import");
  await userEvent.type(screen.getByLabelText(zh.pasteLabel), "x");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByText(refusal.message)).toBeInTheDocument();
  expect(window.location.hash).toBe("#/import");
});

// ---------- the problem page ----------

test("the problem page shows everything the file says, marked as its author's words", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  show(`#/p/${summary.hash}`);
  expect(await screen.findByRole("heading", { level: 1, name: summary.title })).toBeInTheDocument();
  expect(screen.getByText("署名 示例作者，写于 2026-11-30 · 第 1 版")).toBeInTheDocument();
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
  // The link's text is where it leads. The title is the author's and is not part of the link.
  const link = within(sources).getByRole("link", { name: "https://example.org/rent-2026" });
  expect(link).toHaveAttribute("href", "https://example.org/rent-2026");
  expect(within(sources).getByText("（虚构）东京 23 区一居室租金统计").closest("a")).toBeNull();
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
    // Someone reading the note below takes their time. Inside `act`, so that a timer that
    // disarmed the button would be seen to have done so.
    act(() => {
      vi.advanceTimersByTime(60_000);
    });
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

// ---------- fixes after the independent review ----------

test("editing the pasted text takes its report, and the button that would import it, away", async () => {
  vi.spyOn(api, "checkProblem").mockResolvedValue(report([finding("P903", "warning", "excluded")]));
  const bring = vi.spyOn(api, "importProblem");
  show("#/import");
  const box = screen.getByLabelText(zh.pasteLabel);
  await userEvent.type(box, "a file");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  expect(await screen.findByRole("button", { name: zh.importAnyway })).toBeInTheDocument();
  // The title is the file's wording: it is quoted and said to be the file's.
  expect(screen.getByText(zh.fileTitleIs(summary.title))).toBeInTheDocument();

  await userEvent.type(box, " that is now another text");
  expect(screen.queryByRole("button", { name: zh.importAnyway })).not.toBeInTheDocument();
  expect(screen.queryByText(zh.importReady)).not.toBeInTheDocument();
  expect(bring).not.toHaveBeenCalled();
});

test("leaving the import page while the check runs imports nothing and pulls nobody back", async () => {
  let answer: (r: S["ProblemCheck"]) => void = () => {};
  vi.spyOn(api, "checkProblem").mockReturnValue(new Promise((resolve) => (answer = resolve)));
  const bring = vi.spyOn(api, "importProblem").mockResolvedValue({ problem: summary, warnings: [], already: false });
  show("#/import");
  await userEvent.type(screen.getByLabelText(zh.pasteLabel), "a clean file");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  await userEvent.click(screen.getByRole("button", { name: "权衡" })); // back to the first page
  expect(await screen.findByText(zh.noProblemsTitle)).toBeInTheDocument();
  await act(async () => {
    answer(report([]));
    await Promise.resolve();
  });
  expect(bring).not.toHaveBeenCalled();
  expect(window.location.hash).toBe("#/");
});

test("an address that names nothing leads to the first page instead of breaking it", async () => {
  for (const address of ["#/p/%", "#/d/%", "#/p/..", "#/d/../result", "#/p/abc", `#/d/${"x".repeat(13)}`]) {
    const view = show(address);
    expect(await screen.findByText(zh.noProblemsTitle)).toBeInTheDocument();
    view.unmount();
  }
});

test("a source's link reads as the address it leads to, whatever its title claims", async () => {
  const claimed: S["ProblemDetail"] = JSON.parse(JSON.stringify(detail));
  claimed.problem.sources![0] = {
    ...claimed.problem.sources![0]!,
    title: "国家统计局 https://www.stats.gov.cn/",
    url: "https://www.stats.gov.cn@evil.example/x",
  };
  claimed.problem.sources![1] = { ...claimed.problem.sources![1]!, title: "本机", url: "http://127.0.0.1:8765/#/import" };
  vi.spyOn(api, "problem").mockResolvedValue(claimed);
  show(`#/p/${summary.hash}`);
  const sources = (await screen.findByRole("heading", { name: "资料" })).closest("section")!;
  const link = within(sources).getByRole("link", { name: "https://evil.example/x" });
  expect(link).toHaveAttribute("href", "https://evil.example/x");
  expect(within(sources).getByText("国家统计局 https://www.stats.gov.cn/").closest("a")).toBeNull();
  // Nothing on this machine is ever linked to.
  expect(within(sources).getByText("本机")).toBeInTheDocument();
  expect(within(sources).queryByRole("link", { name: /127\.0\.0\.1/ })).not.toBeInTheDocument();
});

test("a double click does not delete, and a press elsewhere disarms", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  const remove = vi.spyOn(api, "removeProblem").mockResolvedValue();
  show(`#/p/${summary.hash}`);
  await userEvent.dblClick(await screen.findByRole("button", { name: "删除这份问题文件" }));
  expect(remove).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "确认删除" })).toBeInTheDocument(); // armed, and waiting
  fireEvent.pointerDown(document.body);
  expect(screen.getByRole("button", { name: "删除这份问题文件" })).toBeInTheDocument();
  expect(remove).not.toHaveBeenCalled();
});

test("deleting a decision brings the counts on the problem rows up to date", async () => {
  vi.spyOn(api, "problems")
    .mockResolvedValueOnce([{ ...summary, decisions: 1 }])
    .mockResolvedValue([{ ...summary, decisions: 0 }]);
  vi.spyOn(api, "list").mockResolvedValue([
    { id: "abcdef123456", kind: "choice", title: "租哪套", updated_at: "2026-11-01T00:00:00.000+00:00", valid: false, problem_title: null, problem_version: null },
  ]);
  vi.spyOn(api, "remove").mockResolvedValue();
  show("#/");
  expect(await screen.findByText(/1 份决策/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "删除" }));
  await userEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(screen.queryByText(/1 份决策/)).not.toBeInTheDocument());
});

test("a decision file that cannot be read faithfully is not imported, and the places are named", async () => {
  const create = vi.spyOn(api, "create");
  const { container } = show("#/");
  await screen.findByText("还没有决策");
  const file = new File([JSON.stringify({ kind: "choice", schema_version: 1, problem: { id: "x" } })], "d.json", {
    type: "application/json",
  });
  await userEvent.upload(container.querySelector<HTMLInputElement>('input[type="file"]')!, file);
  expect(await screen.findByText("没有导入：这份决策文件里有 1 处权衡读不懂。")).toBeInTheDocument();
  expect(screen.getByText("problem")).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
});

test("after a change of address the new page's title takes the focus and names the tab", async () => {
  vi.spyOn(api, "problems").mockResolvedValue([summary]);
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  show("#/");
  await userEvent.click(await screen.findByText(summary.title));
  const title = await screen.findByRole("heading", { level: 1, name: summary.title });
  await waitFor(() => expect(title).toHaveFocus());
  expect(document.title).toBe(`${summary.title} · 权衡`);
});

test("two problem files of one title are told apart by their identifiers", async () => {
  vi.spyOn(api, "problems").mockResolvedValue([
    summary,
    { ...summary, hash: "b".repeat(64), id: "rent-one-room-tokyo-2" },
    { ...summary, hash: "c".repeat(64), id: "other", title: "买哪台二手手机？" },
  ]);
  show("#/");
  expect(await screen.findByText("rent-one-room-tokyo-2")).toBeInTheDocument();
  expect(screen.getByText(summary.id)).toBeInTheDocument();
  expect(screen.queryByText("other")).not.toBeInTheDocument(); // its title is its own
});

test("a screen reader is told what the check found in one sentence; the findings are not read out", async () => {
  vi.spyOn(api, "checkProblem").mockResolvedValue(report([finding("P601", "error", "a.b")]));
  show("#/import");
  await userEvent.type(screen.getByLabelText(zh.pasteLabel), "x");
  await userEvent.click(screen.getByRole("button", { name: "校验" }));
  await screen.findByText("P601 的说明");
  const live = screen.getAllByRole("status").find((x) => x.classList.contains("visually-hidden"))!;
  expect(live).toHaveTextContent(`${zh.importBlocked}。校验器的总结。`);
  expect(screen.getByText("P601 的说明").closest('[aria-live], [role="alert"], [role="status"]')).toBeNull();
});

test("the message about a name typed twice is tied to the fields it is about", async () => {
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  show(`#/p/${summary.hash}/new`);
  await userEvent.type(await screen.findByLabelText("候选 1"), "甲");
  await userEvent.type(screen.getByLabelText("候选 2"), "甲");
  const message = screen.getByText(/甲/, { selector: ".field-error" });
  for (const field of [screen.getByLabelText("候选 1"), screen.getByLabelText("候选 2")]) {
    expect(field).toHaveAttribute("aria-describedby", message.id);
  }
});

test("a decision row says which problem it came from, without repeating a title it shares", async () => {
  vi.spyOn(api, "list").mockResolvedValue([
    { id: "abcdef123456", kind: "choice", title: summary.title, updated_at: "2026-11-01T00:00:00.000+00:00", valid: true, problem_title: summary.title, problem_version: 1 },
    { id: "bcdefa123456", kind: "choice", title: "我们家的房子", updated_at: "2026-11-01T00:00:00.000+00:00", valid: true, problem_title: summary.title, problem_version: 2 },
    { id: "cdefab123456", kind: "choice", title: "租 A 还是租 B？", updated_at: "2026-11-01T00:00:00.000+00:00", valid: true, problem_title: null, problem_version: null },
  ]);
  show("#/");
  expect(await screen.findByText(/出自同名问题文件，第 1 版/)).toBeInTheDocument();
  expect(screen.getByText(new RegExp(`出自“${summary.title.replace(/[？?]/g, ".")}”第 2 版`))).toBeInTheDocument();
  expect(screen.getAllByText(/出自/)).toHaveLength(2); // a decision of no problem says nothing about one
});

test("opening an example navigates directly to result and reuses existing matching example", async () => {
  const existingId = "abcdef123456";
  vi.spyOn(api, "list").mockResolvedValue([
    { id: existingId, kind: "choice", title: "租 A 还是租 B？", updated_at: "2026-11-01T00:00:00.000+00:00", valid: true, problem_title: null, problem_version: null },
  ]);
  vi.spyOn(api, "example").mockResolvedValue({ title: "租 A 还是租 B？" });
  const create = vi.spyOn(api, "create");
  show("#/");
  const choice = await screen.findByRole("region", { name: zh.timing.choiceCardTitle });
  await userEvent.click(within(choice).getByRole("button", { name: zh.timing.choiceExample }));
  await waitFor(() => expect(window.location.hash).toBe(`#/d/${existingId}/result`));
  expect(create).not.toHaveBeenCalled();
});
