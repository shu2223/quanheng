// Client-side preferences and session handoff for the optional language model.
import { useEffect, useState } from "react";

import { api, ApiFailure, failureText, type S } from "../api/client";

const AUTO_EXPLAIN_KEY = "quanheng.llm.autoExplain";
const DESCRIPTION_PREFIX = "quanheng.llm.description.";

export const UNCONFIGURED_LLM: S["LlmSettings"] = {
  configured: false,
  source: "none",
  base_url: "",
  model: "",
  key_set: false,
  remembered: false,
  problem: null,
};

/** Fetch active language-model settings; resolves to unconfigured on failure. */
export function useLlmSettings(): { settings: S["LlmSettings"]; reload: () => void } {
  const [settings, setSettings] = useState<S["LlmSettings"]>(UNCONFIGURED_LLM);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    api.llmSettings().then(
      (view) => live && setSettings(view),
      () => live && setSettings(UNCONFIGURED_LLM),
    );
    return () => {
      live = false;
    };
  }, [tick]);

  return { settings, reload: () => setTick((n) => n + 1) };
}

/** Which check threw a model's answer away, when that is why a request failed; else null. */
export function rejectedReason(e: unknown): string | null {
  if (!(e instanceof ApiFailure) || e.error.code !== "llm_output_rejected") return null;
  return e.error.issues?.[0]?.message ?? null;
}

/** What a failed request says, with the kind of check that rejected the answer, if one did. */
export function failureWithReason(e: unknown): string {
  const reason = rejectedReason(e);
  return reason ? `${failureText(e)}（${reason}）` : failureText(e);
}

export function getAutoExplain(): boolean {
  try {
    return window.localStorage.getItem(AUTO_EXPLAIN_KEY) === "1";
  } catch {
    return false;
  }
}

export function setAutoExplain(on: boolean): void {
  try {
    if (on) window.localStorage.setItem(AUTO_EXPLAIN_KEY, "1");
    else window.localStorage.removeItem(AUTO_EXPLAIN_KEY);
  } catch {
    // Storage unavailable (private browsing or disabled): ignore.
  }
}

export function saveDescription(hash: string, text: string): void {
  try {
    if (text.trim()) window.sessionStorage.setItem(`${DESCRIPTION_PREFIX}${hash}`, text);
  } catch {
    // Ignore storage quota errors.
  }
}

export function loadDescription(hash: string): string | null {
  try {
    return window.sessionStorage.getItem(`${DESCRIPTION_PREFIX}${hash}`);
  } catch {
    return null;
  }
}

export function clearDescription(hash: string): void {
  try {
    window.sessionStorage.removeItem(`${DESCRIPTION_PREFIX}${hash}`);
  } catch {
    // Ignore.
  }
}

/** Host (with port if any) shown in "sent to <host>" captions. */
export function hostOf(baseUrl: string): string {
  try {
    return new URL(baseUrl).host || baseUrl;
  } catch {
    return baseUrl;
  }
}

/** Provider raw error text carried on `llm_refused` errors, if any. */
export function providerMessage(issues?: S["Issue"][]): string | null {
  return issues?.find((i) => i.loc === "provider")?.message ?? null;
}

/** Format an extracted cell value concisely for preview before creating a decision. */
export function fmtExtractedValue(v: S["Exact"] | S["Range"] | S["ThreePoint"], unit: string): string {
  const u = unit ? ` ${unit}` : "";
  if (v.kind === "exact") return `${v.value.toLocaleString("en-US")}${u}`;
  if (v.kind === "range") return `${v.low.toLocaleString("en-US")}–${v.high.toLocaleString("en-US")}${u}`;
  return `${v.low.toLocaleString("en-US")}–${v.high.toLocaleString("en-US")}${u}（最可能 ${v.mode.toLocaleString("en-US")}）`;
}
