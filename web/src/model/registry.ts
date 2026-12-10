// Central registry of all decision model kinds for opening, importing, and editing.
import { zh } from "../zh";
import {
  ALLOCATION_SCHEMA_VERSION,
  allocationDamage,
  allocationTooNew,
  blankAllocationDraft,
  normalizeAllocation,
  writeAllocation,
  type AllocationDraft,
} from "./allocation";
import { blankDraft, damage, normalize, SCHEMA_VERSION, tooNew, type Draft, type Issue } from "./draft";
import {
  blankTimingDraft,
  normalizeTiming,
  TIMING_SCHEMA_VERSION,
  timingDamage,
  timingTooNew,
  writeTiming,
  type TimingDraft,
} from "./timing";

export type DecisionKind = "choice" | "timing" | "allocation";

export interface ModelCodec<T> {
  tooNew: (raw: unknown) => string | null;
  damage: (raw: unknown) => Issue[];
  read: (raw: unknown) => T;
  write: (draft: T) => unknown;
  titleOf: (draft: T) => string;
}

export interface ModelSpec<D = unknown> {
  kind: DecisionKind;
  schemaVersion: number;
  tooNew: (raw: unknown) => number | null;
  damage: (raw: unknown) => Issue[];
  read: (raw: unknown) => D;
  write: (draft: D) => unknown;
  blank: () => unknown;
  titleOf: (draft: D) => string;
  codec: ModelCodec<D>;
}

function makeSpec<D>(
  spec: Omit<ModelSpec<D>, "codec">,
): ModelSpec<D> {
  return {
    ...spec,
    codec: {
      tooNew: (raw) => {
        const newer = spec.tooNew(raw);
        return newer === null ? null : zh.tooNew(newer, spec.schemaVersion);
      },
      damage: spec.damage,
      read: spec.read,
      write: spec.write,
      titleOf: spec.titleOf,
    },
  };
}

export const MODEL_REGISTRY: {
  choice: ModelSpec<Draft>;
  timing: ModelSpec<TimingDraft>;
  allocation: ModelSpec<AllocationDraft>;
} = {
  choice: makeSpec<Draft>({
    kind: "choice",
    schemaVersion: SCHEMA_VERSION,
    tooNew,
    damage,
    read: normalize,
    write: (draft) => draft,
    blank: blankDraft,
    titleOf: (draft) => draft.title,
  }),
  timing: makeSpec<TimingDraft>({
    kind: "timing",
    schemaVersion: TIMING_SCHEMA_VERSION,
    tooNew: timingTooNew,
    damage: timingDamage,
    read: normalizeTiming,
    write: writeTiming,
    blank: () => writeTiming(blankTimingDraft()),
    titleOf: (draft) => draft.title,
  }),
  allocation: makeSpec<AllocationDraft>({
    kind: "allocation",
    schemaVersion: ALLOCATION_SCHEMA_VERSION,
    tooNew: allocationTooNew,
    damage: allocationDamage,
    read: normalizeAllocation,
    write: writeAllocation,
    blank: () => writeAllocation(blankAllocationDraft()),
    titleOf: (draft) => draft.title,
  }),
};

/** The raw `kind` field a saved file declares, if any. */
export function kindOf(raw: unknown): unknown {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Record<string, unknown>).kind : undefined;
}

/** Resolve raw file content to a known DecisionKind; omitted kind means choice, unknown means null. */
export function resolveKind(raw: unknown): DecisionKind | null {
  const kind = kindOf(raw);
  if (kind === undefined || kind === "choice") return "choice";
  if (kind === "timing" || kind === "allocation") return kind;
  return null;
}

export function specFor<K extends DecisionKind>(kind: K): (typeof MODEL_REGISTRY)[K] {
  return MODEL_REGISTRY[kind];
}

export type ImportCheck =
  | { ok: true; kind: DecisionKind }
  | { ok: false; toast: string }
  | { ok: false; issues: Issue[] };

/** Validate an imported decision object against the registry's version and damage rules. */
export function checkImportable(data: unknown): ImportCheck {
  const kind = resolveKind(data);
  if (kind === null) return { ok: false, toast: zh.unknownKind(String(kindOf(data))) };
  const spec = specFor(kind);
  const newer = spec.tooNew(data);
  if (newer !== null) return { ok: false, toast: zh.tooNew(newer, spec.schemaVersion) };
  const unreadable = spec.damage(data);
  if (unreadable.length > 0) return { ok: false, issues: unreadable };
  return { ok: true, kind };
}
