// Typed calls to the local service. Types come from src/api/schema.d.ts (npm run gen:api).
import type { components } from "./schema";

export type S = components["schemas"];
export type ChoiceModel = S["ChoiceModel"];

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

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { [TOKEN_HEADER]: token() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error =
      data && typeof data === "object" && "message" in data
        ? (data as S["ApiError"])
        : { code: "network", message: `HTTP ${response.status}` };
    throw new ApiFailure(response.status, error);
  }
  return data as T;
}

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
  list: () => call<S["DecisionSummary"][]>("GET", "/api/decisions"),
  create: (model: unknown) => call<S["Decision"]>("POST", "/api/decisions", { model }),
  get: (id: string) => call<S["Decision"]>("GET", `/api/decisions/${encodeURIComponent(id)}`),
  save: (id: string, model: unknown) =>
    call<S["Decision"]>("PUT", `/api/decisions/${encodeURIComponent(id)}`, { model }),
  remove: (id: string) => call<void>("DELETE", `/api/decisions/${encodeURIComponent(id)}`),
};
