// What the interface works out about problem files. Checking them is the service's job.

const STALE_AFTER_MONTHS = 12;

/**
 * Whether the oldest source of a problem file was looked up more than twelve months ago.
 * `earliest` is a date as the file writes it, YYYY-MM-DD; null when it lists no sources.
 */
export function sourcesAreOld(earliest: string | null, today: Date): boolean {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(earliest ?? "");
  if (!match) return false;
  const [, year, month, day] = match.map(Number);
  const stale = new Date(year!, month! - 1 + STALE_AFTER_MONTHS, day!);
  const now = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  return stale < now;
}

/** The closing sentence of a report as the checker prints it: its last paragraph. */
export function reportSummary(text: string): string {
  return text.trim().split("\n\n").at(-1) ?? "";
}

/** Only web addresses are ever made into links; anything else stays text. */
export function webAddress(url: string | null | undefined): string | null {
  return typeof url === "string" && /^https?:\/\//.test(url) ? url : null;
}
