// Hash routes. Hash routing keeps every URL served by "/".
//   #/                    the rule packs and the decisions
//   #/import              import a rule pack
//   #/p/<hash>            a rule pack
//   #/p/<hash>/new        a new decision from that rule pack
//   #/d/<id>/<step>       a decision
import { useSyncExternalStore } from "react";

export type Step = "model" | "weights" | "result";
export type Route =
  | { page: "home" }
  | { page: "import" }
  | { page: "problem"; hash: string; view: "page" | "new" }
  | { page: "market-import" }
  | { page: "market"; hash: string }
  | { page: "decision"; id: string; step: Step };

const STEPS: Step[] = ["model", "weights", "result"];
// The shapes the service gives its ids. Anything else in an address is not an id.
const DECISION_ID = /^[a-z0-9]{12}$/;
const PROBLEM_HASH = /^[0-9a-f]{64}$/;

/** One part of an address, decoded, if it has the shape asked for; otherwise null. An address
 * can be typed or pasted, so it may hold anything, a broken escape like "%" included. */
function part(raw: string | undefined, shape: RegExp): string | null {
  if (!raw) return null;
  try {
    const text = decodeURIComponent(raw);
    return shape.test(text) ? text : null;
  } catch {
    return null;
  }
}

/** The page an address names. An address that names nothing leads to the first page. */
export function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "d") {
    const id = part(parts[1], DECISION_ID);
    const step = STEPS.includes(parts[2] as Step) ? (parts[2] as Step) : "model";
    return id === null ? { page: "home" } : { page: "decision", id, step };
  }
  if (parts[0] === "p") {
    const problem = part(parts[1], PROBLEM_HASH);
    return problem === null ? { page: "home" } : { page: "problem", hash: problem, view: parts[2] === "new" ? "new" : "page" };
  }
  if (parts[0] === "m") {
    const market = part(parts[1], PROBLEM_HASH);
    return market === null ? { page: "home" } : { page: "market", hash: market };
  }
  if (parts[0] === "market" && parts[1] === "import") return { page: "market-import" };
  if (parts[0] === "import") return { page: "import" };
  return { page: "home" };
}

export function href(route: Route): string {
  if (route.page === "home") return "#/";
  if (route.page === "import") return "#/import";
  if (route.page === "market-import") return "#/market/import";
  if (route.page === "market") return `#/m/${encodeURIComponent(route.hash)}`;
  if (route.page === "problem") {
    return `#/p/${encodeURIComponent(route.hash)}${route.view === "new" ? "/new" : ""}`;
  }
  return `#/d/${encodeURIComponent(route.id)}/${route.step}`;
}

// Whether the address changed since a page last took note of it. The first page shown is not
// reached by a change, so it does not take the focus from wherever the browser put it.
let moved = false;
if (typeof window !== "undefined") window.addEventListener("hashchange", () => (moved = true));

/** True once after each change of address: the page that answers it may take the focus. */
export function takeNavigation(): boolean {
  const was = moved;
  moved = false;
  return was;
}

export function go(route: Route): void {
  window.location.hash = href(route);
}

/** Move to another page without keeping the old address in the browser's list of places. */
export function replace(route: Route): void {
  const next = href(route);
  if (window.location.hash === next) return;
  window.history.replaceState(null, "", next);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return parse(hash);
}
