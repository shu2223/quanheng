// Number formatting, kept identical to quanheng.choice.explain so that the interface and the
// command line never show the same number two ways.

/** fmt_number: four significant digits; thousands separators from 1,000 up. */
export function fmtNumber(x: number): string {
  const r = Number(x.toPrecision(4));
  if (Math.abs(r) >= 1000) return Math.round(r).toLocaleString("en-US");
  if (Number.isInteger(r)) return String(r);
  return String(r);
}

/** fmt_money: whole units from 1,000 up (an amount is never rounded to four digits), else fmtNumber. */
export function fmtMoney(x: number): string {
  if (Math.abs(x) < 1000) return fmtNumber(x);
  const r = Math.sign(x) * roundHalfEven(Math.abs(x)); // like Python's round()
  return (r === 0 ? 0 : r).toLocaleString("en-US");
}

/** A stored share (0.15) as the percent a person types (15): no float noise, 12 digits. */
export function percentText(n: number | null): string {
  if (n === null) return "";
  const v = Number((n * 100).toPrecision(12));
  return String(v === 0 ? 0 : v);
}

/** What a person typed as a percent (15) as the stored share (0.15): 15 digits, no float tail. */
export function parsePercent(text: string): number | null {
  const n = parseNumber(text);
  if (n === null) return null;
  const v = Number((n / 100).toPrecision(15));
  return v === 0 ? 0 : v;
}

/** A probability or a ratio as a percentage, to four significant digits: 0.07405 is "7.405%". */
export function fmtRate(p: number): string {
  const shown = fmtNumber(p * 100);
  return `${shown === "-0" || shown === "0" ? "0" : shown}%`;
}

/** fmt_percent: whole percent that never rounds onto 0% or 100% unless it is exactly that. */
export function fmtPercent(p: number): string {
  if (p === 0) return "0%";
  if (p === 1) return "100%";
  if (p < 0.005) return "<1%";
  if (p >= 0.995) return ">99%";
  return `${Math.max(roundHalfEven(p * 100), 1)}%`;
}

function roundHalfEven(x: number): number {
  const floor = Math.floor(x);
  const diff = x - floor;
  if (diff > 0.5) return floor + 1;
  if (diff < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

/** Parse what a person types into a number field: "78,000", " 25 ", "-3.5". */
export function parseNumber(text: string): number | null {
  const cleaned = text.replace(/[,，\s]/g, "");
  if (cleaned === "" || !/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(cleaned)) return null;
  const n = Number(cleaned);
  return Number.isFinite(n) ? n : null;
}

/** How a stored number is shown in an input: plain digits, no grouping, no float noise. */
export function inputText(n: number | null): string {
  if (n === null) return "";
  return String(Number(n.toPrecision(12)));
}

/**
 * A number in full, with thousands separators: for values the person is asked to judge, such
 * as a suggested reference value. Rounding it to four digits would show another number than
 * the one that is confirmed.
 */
export function fmtExact(x: number): string {
  return x.toLocaleString("en-US", { maximumFractionDigits: 12 });
}

/** When something was saved, for a list: "刚刚", the time today, the date before that. */
export function fmtWhen(iso: string, now: Date, justNow: string): string {
  const t = new Date(iso);
  if ((now.getTime() - t.getTime()) / 60000 < 1) return justNow;
  return now.toDateString() === t.toDateString()
    ? t.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })
    : t.toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric" });
}

/** The day and the minute something was saved, in full: it tells one saved decision from another. */
export function fmtDayTime(iso: string): string {
  const t = new Date(iso);
  const day = t.toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric" });
  const time = t.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  return `${day} ${time}`;
}
