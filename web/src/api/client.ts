// Typed calls to the local service. Types come from src/api/schema.d.ts (npm run gen:api).
import { zh } from "../zh";
import type { components } from "./schema";

export type S = components["schemas"];
export type ChoiceModel = S["ChoiceModel"];
export type TimingModel = S["TimingModel"];
export type AllocationModel = S["AllocationModel"];
export type ProblemFile = S["ProblemFile"];
export type Finding = S["Finding"];

const TOKEN_HEADER = "X-Quanheng-Token";

function token(): string {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="quanheng-token"]');
  return meta?.content ?? "";
}

/** A request the service refused, carrying its structured reason. */
export class ApiFailure extends Error {
  readonly status: number;
  readonly error: S["ApiError"];

  constructor(status: number, error: S["ApiError"]) {
    super(error.message);
    this.status = status;
    this.error = error;
  }
}

/** What to tell the person when a call failed: the service's reason, or that it is gone. */
export function failureText(e: unknown): string {
  return e instanceof ApiFailure ? e.message : zh.networkError;
}

async function send(method: string, path: string, body?: BodyInit, type?: string): Promise<Response> {
  const headers: Record<string, string> = { [TOKEN_HEADER]: token() };
  if (type !== undefined) headers["Content-Type"] = type;
  const response = await fetch(path, { method, headers, body });
  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null);
    const error =
      data && typeof data === "object" && "message" in data && typeof data.message === "string"
        ? (data as S["ApiError"])
        : unreadable(response.status);
    throw new ApiFailure(response.status, error);
  }
  return response;
}

/** What to say when an answer is not what the service sends: not that it cannot be reached. */
function unreadable(status: number): S["ApiError"] {
  return { code: "bad_answer", message: zh.badAnswer(status) };
}

async function json<T>(response: Response): Promise<T> {
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiFailure(response.status, unreadable(response.status));
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response =
    body === undefined
      ? await send(method, path)
      : await send(method, path, JSON.stringify(body), "application/json");
  if (response.status === 204) return undefined as T;
  return json<T>(response);
}

/** Send a file as it is: its own bytes, not JSON and not decoded text. */
async function upload<T>(path: string, bytes: Uint8Array<ArrayBuffer>): Promise<T> {
  return json<T>(await send("POST", path, bytes, "application/octet-stream"));
}

const problemPath = (hash: string) => `/api/problems/${encodeURIComponent(hash)}`;

export const api = {
  solve: (model: ChoiceModel, samples: number, seed: number) =>
    call<S["SolveResponse"]>("POST", "/api/solve", { model, samples, seed }),
  whatif: (model: ChoiceModel, ops: S["PatchOp"][], samples: number, seed: number) =>
    call<S["WhatIfResponse"]>("POST", "/api/whatif", { model, ops, samples, seed }),
  pairwise: (criteria: string[], judgments: S["PairwiseJudgment"][]) =>
    call<S["PairwiseResult"]>("POST", "/api/weights/pairwise", { criteria, judgments }),
  rescale: (body: S["RescaleRequest"]) =>
    call<S["RescaleResponse"]>("POST", "/api/weights/rescale", body),
  example: () => call<Record<string, unknown>>("GET", "/api/example"),
  timingSolve: (model: TimingModel, samples: number, seed: number) =>
    call<S["TimingSolveResponse"]>("POST", "/api/timing/solve", { model, samples, seed }),
  timingWhatIf: (model: TimingModel, ops: S["PatchOp"][], samples: number, seed: number) =>
    call<S["TimingWhatIfResponse"]>("POST", "/api/timing/whatif", { model, ops, samples, seed }),
  timingValidate: (model: unknown) =>
    call<S["ValidateResponse"]>("POST", "/api/timing/validate", { model }),
  timingExample: () => call<Record<string, unknown>>("GET", "/api/timing/example"),
  allocationSolve: (model: AllocationModel, samples: number, seed: number) =>
    call<S["AllocationSolveResponse"]>("POST", "/api/allocation/solve", { model, samples, seed }),
  allocationWhatIf: (model: AllocationModel, ops: S["PatchOp"][], samples: number, seed: number) =>
    call<S["AllocationWhatIfResponse"]>("POST", "/api/allocation/whatif", { model, ops, samples, seed }),
  allocationValidate: (model: unknown) =>
    call<S["AllocationValidateResponse"]>("POST", "/api/allocation/validate", { model }),
  allocationExample: () => call<Record<string, unknown>>("GET", "/api/allocation/example"),
  list: () => call<S["DecisionSummary"][]>("GET", "/api/decisions"),
  create: (model: unknown) => call<S["Decision"]>("POST", "/api/decisions", { model }),
  get: (id: string) => call<S["Decision"]>("GET", `/api/decisions/${encodeURIComponent(id)}`),
  save: (id: string, model: unknown) =>
    call<S["Decision"]>("PUT", `/api/decisions/${encodeURIComponent(id)}`, { model }),
  remove: (id: string) => call<void>("DELETE", `/api/decisions/${encodeURIComponent(id)}`),

  checkProblem: (bytes: Uint8Array<ArrayBuffer>) => upload<S["ProblemCheck"]>("/api/problems/check", bytes),
  importProblem: (bytes: Uint8Array<ArrayBuffer>) => upload<S["ProblemImported"]>("/api/problems", bytes),
  problems: () => call<S["ProblemSummary"][]>("GET", "/api/problems"),
  problem: (hash: string) => call<S["ProblemDetail"]>("GET", problemPath(hash)),
  removeProblem: (hash: string) => call<void>("DELETE", problemPath(hash)),
  /** A new decision of a problem. `carryOver`: the saved decision to carry over from, named as
   * the problem's page offered it (its id and when it was saved); null carries nothing over. */
  newFromProblem: (
    hash: string,
    options: string[],
    carryOver: S["CarryFrom"] | null,
    filled?: S["FilledFromText"] | null,
  ) =>
    call<S["DecisionFromProblem"]>(
      "POST",
      `${problemPath(hash)}/decisions`,
      carryOver === null && !filled
        ? { options }
        : {
            options,
            ...(carryOver !== null ? { carry_over: carryOver } : {}),
            ...(filled ? { filled } : {}),
          },
    ),
  /** The authoring kit as a zip archive. */
  kit: async () => (await send("GET", "/api/kit")).blob(),

  llmSettings: () => call<S["LlmSettings"]>("GET", "/api/llm/settings"),
  saveLlmSettings: (body: S["PutLlmSettings"]) =>
    call<S["LlmSettings"]>("PUT", "/api/llm/settings", body),
  forgetLlmSettings: () => call<void>("DELETE", "/api/llm/settings"),
  testLlm: () => call<S["LlmTestOk"]>("POST", "/api/llm/test"),
  llmExplain: (model: ChoiceModel, samples: number, seed: number) =>
    call<S["LlmExplainResponse"]>("POST", "/api/llm/explain", { model, samples, seed }),
  llmWhatIf: (model: ChoiceModel, question: string) =>
    call<S["LlmWhatIfResponse"]>("POST", "/api/llm/whatif", { model, question }),
  llmProblem: (text: string, previous: string | null) =>
    call<S["LlmProblemResponse"]>("POST", "/api/llm/problem", { text, previous }),
  llmFill: (hash: string, text: string) =>
    call<S["LlmFillResponse"]>("POST", "/api/llm/fill", { hash, text }),
};
