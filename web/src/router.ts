// Hash routes: #/ (list) and #/d/<id>/<step>. Hash routing keeps every URL served by "/".
import { useSyncExternalStore } from "react";

export type Step = "model" | "weights" | "result";
export type Route = { page: "home" } | { page: "decision"; id: string; step: Step };

const STEPS: Step[] = ["model", "weights", "result"];

export function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "d" && parts[1]) {
    const step = STEPS.includes(parts[2] as Step) ? (parts[2] as Step) : "model";
    return { page: "decision", id: decodeURIComponent(parts[1]), step };
  }
  return { page: "home" };
}

export function href(route: Route): string {
  return route.page === "home" ? "#/" : `#/d/${encodeURIComponent(route.id)}/${route.step}`;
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
