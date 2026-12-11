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

async function send(
  method: string,
  path: string,
  body?: BodyInit,
  type?: string,
  options?: { signal?: AbortSignal; keepalive?: boolean },
): Promise<Response> {
  const headers: Record<string, string> = { [TOKEN_HEADER]: token() };
  if (type !== undefined) headers["Content-Type"] = type;
  const response = await fetch(path, {
    method,
    headers,
    body,
    signal: options?.signal,
    keepalive: options?.keepalive,
  });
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

async function call<T>(
  method: string,
  path: string,
  body?: unknown,
  options?: { signal?: AbortSignal; keepalive?: boolean },
): Promise<T> {
  const response =
    body === undefined
      ? await send(method, path, undefined, undefined, options)
      : await send(method, path, JSON.stringify(body), "application/json", options);
  if (response.status === 204) return undefined as T;
  return json<T>(response);
}

/** Send a file as it is: its own bytes, not JSON and not decoded text. */
async function upload<T>(path: string, bytes: Uint8Array<ArrayBuffer>): Promise<T> {
  return json<T>(await send("POST", path, bytes, "application/octet-stream"));
}

const problemPath = (hash: string) => `/api/problems/${encodeURIComponent(hash)}`;

export const api = {
  solve: (model: ChoiceModel, samples: number, seed: number, provisional = false, signal?: AbortSignal) =>
    call<S["SolveResponse"]>("POST", "/api/solve", { model, samples, seed, provisional }, { signal }),
  whatif: (model: ChoiceModel, ops: S["PatchOp"][], samples: number, seed: number, signal?: AbortSignal) =>
    call<S["WhatIfResponse"]>("POST", "/api/whatif", { model, ops, samples, seed }, { signal }),
  pairwise: (criteria: string[], judgments: S["PairwiseJudgment"][], signal?: AbortSignal) =>
    call<S["PairwiseResult"]>("POST", "/api/weights/pairwise", { criteria, judgments }, { signal }),
  rescale: (body: S["RescaleRequest"], signal?: AbortSignal) =>
    call<S["RescaleResponse"]>("POST", "/api/weights/rescale", body, { signal }),
  example: () => call<Record<string, unknown>>("GET", "/api/example"),
  timingSolve: (model: TimingModel, samples: number, seed: number, signal?: AbortSignal) =>
    call<S["TimingSolveResponse"]>("POST", "/api/timing/solve", { model, samples, seed }, { signal }),
  timingWhatIf: (model: TimingModel, ops: S["PatchOp"][], samples: number, seed: number, signal?: AbortSignal) =>
    call<S["TimingWhatIfResponse"]>("POST", "/api/timing/whatif", { model, ops, samples, seed }, { signal }),
  timingExample: () => call<Record<string, unknown>>("GET", "/api/timing/example"),
  allocationSolve: (model: AllocationModel, samples: number, seed: number, signal?: AbortSignal) =>
    call<S["AllocationSolveResponse"]>("POST", "/api/allocation/solve", { model, samples, seed }, { signal }),
  allocationWhatIf: (model: AllocationModel, ops: S["PatchOp"][], samples: number, seed: number, signal?: AbortSignal) =>
    call<S["AllocationWhatIfResponse"]>("POST", "/api/allocation/whatif", { model, ops, samples, seed }, { signal }),
  allocationExample: () => call<Record<string, unknown>>("GET", "/api/allocation/example"),
  list: () => call<S["DecisionSummary"][]>("GET", "/api/decisions"),
  create: (model: unknown) => call<S["Decision"]>("POST", "/api/decisions", { model }),
  get: (id: string) => call<S["Decision"]>("GET", `/api/decisions/${encodeURIComponent(id)}`),
  save: (
    id: string,
    model: unknown,
    options?: { expectedUpdatedAt?: string | null; keepalive?: boolean; signal?: AbortSignal },
  ) =>
    call<S["Decision"]>(
      "PUT",
      `/api/decisions/${encodeURIComponent(id)}`,
      options?.expectedUpdatedAt ? { model, expected_updated_at: options.expectedUpdatedAt } : { model },
      { keepalive: options?.keepalive, signal: options?.signal },
    ),
  remove: (id: string) => call<void>("DELETE", `/api/decisions/${encodeURIComponent(id)}`),

  checkProblem: (bytes: Uint8Array<ArrayBuffer>) => upload<S["ProblemCheck"]>("/api/problems/check", bytes),
  importProblem: (bytes: Uint8Array<ArrayBuffer>) => upload<S["ProblemImported"]>("/api/problems", bytes),
  problems: () => call<S["ProblemSummary"][]>("GET", "/api/problems"),
  problem: (hash: string) => call<S["ProblemDetail"]>("GET", problemPath(hash)),
  removeProblem: (hash: string) => call<void>("DELETE", problemPath(hash)),
  /** A new decision of a rule pack. `carryOver`: the saved decision to carry over from; null carries nothing over. */
  newFromProblem: (hash: string, options: string[], carryOver: S["CarryFrom"] | null) =>
    call<S["DecisionFromProblem"]>(
      "POST",
      `${problemPath(hash)}/decisions`,
      carryOver === null ? { options } : { options, carry_over: carryOver },
    ),
  /** The authoring kit as a zip archive. */
  kit: async () => (await send("GET", "/api/kit")).blob(),

  checkMarket: (bytes: Uint8Array<ArrayBuffer>) => upload<S["MarketCheck"]>("/api/markets/check", bytes),
  importMarket: (bytes: Uint8Array<ArrayBuffer>) => upload<S["MarketImported"]>("/api/markets", bytes),
  markets: () => call<S["MarketSummary"][]>("GET", "/api/markets"),
  market: (hash: string) => call<S["MarketDetail"]>("GET", `/api/markets/${encodeURIComponent(hash)}`),
  removeMarket: (hash: string) => call<void>("DELETE", `/api/markets/${encodeURIComponent(hash)}`),
  previewMarketListings: (hash: string, body: S["MarketListingsPreviewRequest"]) =>
    call<S["MarketListingsPreview"]>("POST", `/api/markets/${encodeURIComponent(hash)}/preview/listings`, body),
  newChoiceFromMarket: (hash: string, body: S["MarketChoiceCreateRequest"]) =>
    call<S["Decision"]>("POST", `/api/markets/${encodeURIComponent(hash)}/decisions/choice`, body),
  previewMarketPriceSeries: (hash: string, body: S["MarketPriceSeriesPreviewRequest"]) =>
    call<S["MarketPriceSeriesPreview"]>("POST", `/api/markets/${encodeURIComponent(hash)}/preview/price-series`, body),
  newTimingFromMarket: (hash: string, body: S["MarketTimingCreateRequest"]) =>
    call<S["Decision"]>("POST", `/api/markets/${encodeURIComponent(hash)}/decisions/timing`, body),
  marketKit: async () => (await send("GET", "/api/market-kit")).blob(),
};
