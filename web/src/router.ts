// Hash routes. Hash routing keeps every URL served by "/".
//   #/                    the problems and the decisions
//   #/import              import a problem file
//   #/p/<hash>            a problem file
//   #/p/<hash>/new        a new decision from that problem file
//   #/d/<id>/<step>       a decision
import { useSyncExternalStore } from "react";

export type Step = "model" | "weights" | "result";
export type Route =
  | { page: "home" }
  | { page: "import" }
  | { page: "problem"; hash: string; view: "page" | "new" }
  | { page: "decision"; id: string; step: Step };

const STEPS: Step[] = ["model", "weights", "result"];

export function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "d" && parts[1]) {
    const step = STEPS.includes(parts[2] as Step) ? (parts[2] as Step) : "model";
    return { page: "decision", id: decodeURIComponent(parts[1]), step };
  }
  if (parts[0] === "p" && parts[1]) {
    return { page: "problem", hash: decodeURIComponent(parts[1]), view: parts[2] === "new" ? "new" : "page" };
  }
  if (parts[0] === "import") return { page: "import" };
  return { page: "home" };
}

export function href(route: Route): string {
  if (route.page === "home") return "#/";
  if (route.page === "import") return "#/import";
  if (route.page === "problem") {
    return `#/p/${encodeURIComponent(route.hash)}${route.view === "new" ? "/new" : ""}`;
  }
  return `#/d/${encodeURIComponent(route.id)}/${route.step}`;
}

export function go(route: Route): void {
  window.location.hash = href(route);
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return parse(hash);
}
