// In-app LLM UI flows: unconfigured state, settings, explain, ask-whatif, describe, and fill.
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import example from "../../../examples/rent-a-or-b.json";
import detailFile from "../../../tests/data/interface/rent-one-room-tokyo.problem-detail.json";
import solveFile from "../../../tests/data/interface/rent-three-rooms.solve.json";
import { api, ApiFailure, type S } from "../api/client";
import { App } from "../App";
import { normalize } from "../model/draft";
import {
  clearDescription,
  failureWithReason,
  rejectedReason,
  saveDescription,
  setAutoExplain,
  UNCONFIGURED_LLM,
} from "../model/llm";
import { forgetResults, ResultStep } from "./ResultStep";

const detail = detailFile as unknown as S["ProblemDetail"];
const HASH = detail.summary.hash;
const solveResp = solveFile as unknown as S["SolveResponse"];

const CONFIGURED: S["LlmSettings"] = {
  configured: true,
  source: "memory",
  base_url: "https://api.example.com/v1",
  model: "deepseek-chat",
  key_set: true,
  remembered: false,
  problem: null,
};

function show(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

beforeEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  window.sessionStorage.clear();
  forgetResults();
  vi.spyOn(api, "problems").mockResolvedValue([detail.summary]);
  vi.spyOn(api, "list").mockResolvedValue([]);
  vi.spyOn(api, "problem").mockResolvedValue(detail);
  vi.spyOn(api, "solve").mockResolvedValue(solveResp);
});

// ---------- 1. unconfigured hides all four entries ----------

test("when unconfigured, all four LLM entries are absent while home still links to settings", async () => {
  vi.spyOn(api, "llmSettings").mockResolvedValue(UNCONFIGURED_LLM);
  show("#/");
  expect(await screen.findByText("语言模型（可选）")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "描述一个决策" })).not.toBeInTheDocument();

  cleanup();
  window.location.hash = `#/p/${HASH}/new`;
  render(<App />);
  expect(await screen.findByRole("button", { name: "新建决策" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "找出候选和数值" })).not.toBeInTheDocument();

  cleanup();
  const plain = normalize(example);
  render(<ResultStep draft={plain} edit={() => {}} />);
  expect(await screen.findByRole("heading", { name: "如果……会怎样？" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "生成补充说明" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "翻译成改动" })).not.toBeInTheDocument();
});

// ---------- 2. settings page & provider folded secret-safe error ----------

test("settings saves, clears password input, folds provider message, and supports env-managed mode", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(UNCONFIGURED_LLM);
  const save = vi.spyOn(api, "saveLlmSettings").mockResolvedValue({
    ...CONFIGURED,
    source: "file",
    remembered: true,
  });
  vi.spyOn(api, "testLlm").mockRejectedValue(
    new ApiFailure(502, {
      code: "llm_refused",
      message: "语言模型的服务拒绝了这次请求（HTTP 401）。多半是密钥不对。",
      issues: [{ loc: "provider", message: "invalid key ending in ***", code: "llm_refused" }],
    }),
  );

  show("#/settings");
  const urlInput = await screen.findByLabelText("服务地址");
  // A row of the form is a block box, never an inline label that lets its input run to the edge.
  expect(urlInput.closest(".row-block")?.tagName).toBe("DIV");
  expect(screen.getByLabelText("模型名").closest(".row-block")?.tagName).toBe("DIV");
  await user.type(urlInput, "https://api.example.com/v1");
  await user.type(screen.getByLabelText("模型名"), "deepseek-chat");
  const keyInput = screen.getByLabelText("密钥") as HTMLInputElement;
  await user.type(keyInput, "sk-secret-9999");
  await user.click(screen.getByRole("switch", { name: "保存到这台电脑" }));
  await user.click(screen.getByRole("button", { name: "保存设置" }));

  expect(save).toHaveBeenCalledWith({
    base_url: "https://api.example.com/v1",
    model: "deepseek-chat",
    api_key: "sk-secret-9999",
    remember: true,
  });
  expect(keyInput.value).toBe("");

  await user.click(screen.getByRole("button", { name: "测试连接" }));
  expect(await screen.findByText(/HTTP 401/)).toBeInTheDocument();
  const details = screen.getByText("服务商的原话").closest("details")!;
  expect(details.open).toBe(false);
  expect(within(details).getByText("invalid key ending in ***")).toBeInTheDocument();
});

test("env-managed settings are read-only", async () => {
  vi.spyOn(api, "llmSettings").mockResolvedValue({ ...CONFIGURED, source: "env" });
  show("#/settings");
  expect(await screen.findByText(/当前设置由环境变量/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "保存设置" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "忘掉这些设置" })).not.toBeInTheDocument();
});

// ---------- 3. explain: facts separated from prose, never displays rejected output ----------

test("llm explain marks code-filled facts distinctly and shows nothing from rejected model text", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  const explain = vi
    .spyOn(api, "llmExplain")
    .mockRejectedValueOnce(
      new ApiFailure(422, {
        code: "llm_output_rejected",
        message: "语言模型的回答没有通过检查，已经丢弃。",
        issues: [{ loc: "E4", message: "占位符之外出现了中文数字", code: "E4" }],
      }),
    )
    .mockResolvedValueOnce({
      model: "deepseek-chat",
      paragraphs: [
        [
          { kind: "fact", key: "verdict", text: "倾向 A" },
          { kind: "text", key: null, text: "主要原因很清楚。" },
        ],
      ],
    });

  render(<ResultStep draft={normalize(example)} edit={() => {}} />);
  const btn = await screen.findByRole("button", { name: "生成补充说明" });
  await user.click(btn);
  expect(await screen.findByText(/语言模型的说明没有通过检查，已丢弃/)).toBeInTheDocument();
  expect(screen.getByText(/占位符之外出现了中文数字/)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "再试一次" }));
  const mark = await screen.findByText("倾向 A");
  expect(mark.tagName).toBe("MARK");
  expect(mark).toHaveClass("llm-fact");
  const prose = screen.getByText("主要原因很清楚。");
  expect(prose.tagName).toBe("SPAN");
  expect(prose).toHaveClass("llm-prose");
  expect(explain).toHaveBeenCalledTimes(2);
});

test("auto explain fires on fresh solve only when local preference is enabled", async () => {
  setAutoExplain(true);
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  const explain = vi.spyOn(api, "llmExplain").mockResolvedValue({
    model: "deepseek-chat",
    paragraphs: [[{ kind: "text", key: null, text: "这是自动生成的说明。" }]],
  });

  render(<ResultStep draft={normalize(example)} edit={() => {}} />);
  expect(await screen.findByText("这是自动生成的说明。")).toBeInTheDocument();
  expect(explain).toHaveBeenCalledTimes(1);
});

// ---------- 4. ask whatif: fills form without calling whatif, editing clears marker ----------

test("ask whatif fills the form without running compare, and editing a row drops its LLM marker", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  const whatifSpy = vi.spyOn(api, "whatif");
  vi.spyOn(api, "llmWhatIf").mockResolvedValue({
    ops: [
      {
        op: { target: "scores.a.rent", op: "scale", value: 1.2, level: null },
        quote: "A 的房租涨 20%",
        text: "A 的“房租”：78,000 → 93,600",
      },
    ],
  });

  render(<ResultStep draft={normalize(example)} edit={() => {}} />);
  const box = await screen.findByLabelText("用自然语言描述改动");
  await user.click(screen.getByRole("button", { name: "A" }));
  await user.type(box, " 的房租涨 20%");
  await user.click(screen.getByRole("button", { name: "翻译成改动" }));

  expect(await screen.findByText("这是语言模型按你的话填的，核对之后再点“对比”。")).toBeInTheDocument();
  expect(screen.getByText(/依据“A 的房租涨 20%”/)).toBeInTheDocument();
  expect(whatifSpy).not.toHaveBeenCalled();

  const valInput = screen.getByLabelText("数值") as HTMLInputElement;
  await user.clear(valInput);
  await user.type(valInput, "1.3");
  await waitFor(() => expect(screen.queryByText(/依据“A 的房租涨 20%”/)).not.toBeInTheDocument());
});

// ---------- 5. describe: up to 3 attempts, stops on leave, requires clicking import ----------

test("describe retries up to 3 times, stops on leaving page, and imports only when clicked", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  const badCheck: S["ProblemCheck"] = {
    ok: false,
    title: null,
    findings: [{ rule: "P401", level: "error", loc: "criteria", message: "坏了", fix: "改" }],
    total: 1,
    text: "P401",
    summary: "1 条错误",
  };
  const okCheck: S["ProblemCheck"] = {
    ok: true,
    title: "新问题",
    findings: [],
    total: 0,
    text: "通过",
    summary: "没有错误",
  };
  const llmProblem = vi
    .spyOn(api, "llmProblem")
    .mockResolvedValueOnce({ cannot: false, text: '{"v":1}', check: badCheck })
    .mockResolvedValueOnce({ cannot: false, text: '{"ok":true}', check: okCheck });
  const importSpy = vi.spyOn(api, "importProblem").mockResolvedValue({
    problem: { ...detail.summary, hash: "c".repeat(64), title: "新问题" },
    warnings: [],
    already: false,
  });

  show("#/describe");
  await user.type(await screen.findByLabelText("描述一个决策"), "比较两套房子");
  await user.click(screen.getByRole("button", { name: "起草问题文件" }));

  const importBtn = await screen.findByRole("button", { name: "导入到问题库" });
  expect(screen.getByText(/确认后点击导入/)).toBeInTheDocument();
  expect(llmProblem).toHaveBeenCalledTimes(2);
  expect(llmProblem).toHaveBeenNthCalledWith(2, "比较两套房子", '{"v":1}');
  expect(importSpy).not.toHaveBeenCalled();

  await user.click(importBtn);
  await waitFor(() => expect(importSpy).toHaveBeenCalledTimes(1));

  // Now verify leaving mid-draft prevents a 2nd/3rd request.
  vi.clearAllMocks();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  let resolveFirst!: (v: S["LlmProblemResponse"]) => void;
  const secondSpy = vi.spyOn(api, "llmProblem").mockReturnValueOnce(
    new Promise((r) => {
      resolveFirst = r;
    }),
  );
  const view = render(<App />);
  window.location.hash = "#/describe";
  const boxes = await screen.findAllByLabelText("描述一个决策");
  await user.type(boxes[boxes.length - 1]!, "再次起草");
  const btns = screen.getAllByRole("button", { name: "起草问题文件" });
  await user.click(btns[btns.length - 1]!);
  view.unmount();
  resolveFirst({ cannot: false, text: '{"v":1}', check: badCheck });
  await new Promise((r) => setTimeout(r, 20));
  expect(secondSpy).toHaveBeenCalledTimes(1);
});

// ---------- 6. fill: deleting first candidate keeps cells aligned & reason unverified ----------

test("fill maps remaining cells to right candidate after deleting first candidate, and marks basis unverified", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  saveDescription(HASH, "樱台月租 80000，站前月租 90000，河畔月租 75000。");
  vi.spyOn(api, "llmFill").mockResolvedValue({
    options: ["樱台", "站前", "河畔"],
    cells: [
      {
        option: 0,
        found: "樱台",
        criterion: "rent",
        value: { kind: "exact", value: 80000 },
        quote: "樱台月租 80000",
        source: "quoted",
        reason: null,
      },
      {
        option: 1,
        found: "站前",
        criterion: "rent",
        value: { kind: "exact", value: 90000 },
        quote: "站前月租 90000",
        source: "quoted",
        reason: null,
      },
      {
        option: 2,
        found: "河畔",
        criterion: "rent",
        value: { kind: "exact", value: 75000 },
        quote: null,
        source: "llm_inferred",
        reason: "原文没有给出站名与数值的直接对应",
      },
    ],
  });
  const made = vi.spyOn(api, "newFromProblem").mockResolvedValue({
    id: "abcdef123456",
    kind: "choice",
    updated_at: "",
    model: detail.problem,
    valid: false,
    issues: [],
    carried_from: null,
    carried: [],
  });
  vi.spyOn(api, "get").mockResolvedValue({
    id: "abcdef123456",
    kind: "choice",
    updated_at: "",
    model: detail.problem,
    valid: false,
    issues: [],
  });

  show(`#/p/${HASH}/new`);
  await user.click(await screen.findByRole("button", { name: "找出候选和数值" }));
  expect(await screen.findByText("已找出 3 项数值（新建后仍需你逐条确认）")).toBeInTheDocument();

  // Delete the first candidate ("樱台") -> "站前" becomes index 0, "河畔" becomes index 1!
  await user.click(screen.getByRole("button", { name: "移除候选“樱台”" }));
  expect(screen.getByText("已找出 2 项数值（新建后仍需你逐条确认）")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "新建决策" }));
  expect(made).toHaveBeenCalledWith(HASH, ["站前", "河畔"], null, {
    text: "樱台月租 80000，站前月租 90000，河畔月租 75000。",
    cells: [
      {
        option: 0,
        found: "站前",
        criterion: "rent",
        value: { kind: "exact", value: 90000 },
        quote: "站前月租 90000",
      },
      {
        option: 1,
        found: "河畔",
        criterion: "rent",
        value: { kind: "exact", value: 75000 },
        quote: null,
      },
    ],
  });
  clearDescription(HASH);

  // Also verify problem page marks reasons as unverified.
  show(`#/p/${HASH}`);
  expect((await screen.findAllByText("理由（未经核实）")).length).toBeGreaterThan(0);
});

test("editing description mid-extraction resets loading state so extraction can be run again", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  let resolveSlow!: (v: S["LlmFillResponse"]) => void;
  vi.spyOn(api, "llmFill").mockReturnValueOnce(
    new Promise((r) => {
      resolveSlow = r;
    }),
  );

  show(`#/p/${HASH}/new`);
  const box = await screen.findByLabelText("从文字里找候选和数值（可选）", { selector: "textarea" });
  await user.type(box, "甲月租 8000");
  await user.click(screen.getByRole("button", { name: "找出候选和数值" }));
  expect(screen.getByRole("button", { name: "正在提取候选和数值…" })).toBeDisabled();

  await user.type(box, "，乙月租 9000");
  expect(screen.getByRole("button", { name: "找出候选和数值" })).toBeEnabled();
  resolveSlow({ options: ["甲", "乙"], cells: [] });
});

// ---------- 6. every helper says which check threw its answer away ----------

const REJECTED = new ApiFailure(422, {
  code: "llm_output_rejected",
  message: "语言模型的回答没有通过检查，已经丢弃。",
  issues: [{ loc: "W5", message: "引文在你的话里找不到", code: "W5" }],
});

test("the kind of check that rejected an answer is named, and only for a rejected answer", () => {
  expect(rejectedReason(REJECTED)).toBe("引文在你的话里找不到");
  expect(failureWithReason(REJECTED)).toBe("语言模型的回答没有通过检查，已经丢弃。（引文在你的话里找不到）");
  const refused = new ApiFailure(502, {
    code: "llm_refused",
    message: "服务拒绝了",
    issues: [{ loc: "provider", message: "invalid key", code: "llm_refused" }],
  });
  expect(rejectedReason(refused)).toBeNull();
  expect(failureWithReason(refused)).toBe("服务拒绝了");
  expect(rejectedReason(new Error("x"))).toBeNull();
});

test("ask whatif and describe show which check rejected the answer", async () => {
  const user = userEvent.setup();
  vi.spyOn(api, "llmSettings").mockResolvedValue(CONFIGURED);
  vi.spyOn(api, "llmWhatIf").mockRejectedValue(REJECTED);
  const view = render(<ResultStep draft={normalize(example)} edit={() => {}} />);
  const box = await screen.findByLabelText("用自然语言描述改动");
  await user.type(box, "房租涨两成");
  await user.click(screen.getByRole("button", { name: "翻译成改动" }));
  expect((await screen.findAllByText(/引文在你的话里找不到/)).length).toBeGreaterThan(0);
  view.unmount();

  vi.spyOn(api, "llmProblem").mockRejectedValue(REJECTED);
  show("#/describe");
  await user.type(await screen.findByLabelText("描述一个决策"), "比较两套房子");
  await user.click(screen.getByRole("button", { name: "起草问题文件" }));
  expect((await screen.findAllByText(/引文在你的话里找不到/)).length).toBeGreaterThan(0);
});
