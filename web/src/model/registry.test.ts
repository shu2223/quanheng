import { ALLOCATION_SCHEMA_VERSION } from "./allocation";
import { SCHEMA_VERSION } from "./draft";
import { checkImportable, MODEL_REGISTRY, resolveKind, specFor } from "./registry";
import { TIMING_SCHEMA_VERSION } from "./timing";

test("resolveKind maps omitted or known kinds and rejects unknown kinds", () => {
  expect(resolveKind({})).toBe("choice");
  expect(resolveKind({ kind: "choice" })).toBe("choice");
  expect(resolveKind({ kind: "timing" })).toBe("timing");
  expect(resolveKind({ kind: "allocation" })).toBe("allocation");
  expect(resolveKind({ kind: "alien" })).toBeNull();
});

test("MODEL_REGISTRY registers all three kinds with valid blank drafts", () => {
  expect(Object.keys(MODEL_REGISTRY).sort()).toEqual(["allocation", "choice", "timing"]);
  for (const kind of ["choice", "timing", "allocation"] as const) {
    const spec = specFor(kind);
    const blank = spec.blank();
    expect(spec.damage(blank)).toEqual([]);
    const read = spec.read(blank);
    expect(spec.titleOf(read as never)).toBe("");
  }
});

test("checkImportable accepts valid drafts and reports unknown kind, tooNew, and damage", () => {
  expect(checkImportable(specFor("choice").blank())).toEqual({ ok: true, kind: "choice" });
  expect(checkImportable(specFor("timing").blank())).toEqual({ ok: true, kind: "timing" });
  expect(checkImportable(specFor("allocation").blank())).toEqual({ ok: true, kind: "allocation" });

  const unknown = checkImportable({ kind: "future" });
  expect(unknown.ok).toBe(false);
  expect("toast" in unknown && unknown.toast).toContain("future");

  const newerTiming = checkImportable({ kind: "timing", schema_version: TIMING_SCHEMA_VERSION + 1 });
  expect(newerTiming.ok).toBe(false);
  expect("toast" in newerTiming && newerTiming.toast).toContain(String(TIMING_SCHEMA_VERSION + 1));

  const newerChoice = checkImportable({ schema_version: SCHEMA_VERSION + 1 });
  expect(newerChoice.ok).toBe(false);

  const newerAlloc = checkImportable({ kind: "allocation", schema_version: ALLOCATION_SCHEMA_VERSION + 1 });
  expect(newerAlloc.ok).toBe(false);

  const damaged = checkImportable({ kind: "timing", schema_version: "bad" });
  expect(damaged.ok).toBe(false);
  expect("issues" in damaged && damaged.issues.length).toBeGreaterThan(0);
});
