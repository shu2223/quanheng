import { reportSummary, sourcesAreOld, webAddress } from "./problem";

test("sources are old once the earliest was looked up more than twelve months ago", () => {
  const today = new Date(2026, 11, 1); // 1 December 2026
  expect(sourcesAreOld("2025-11-30", today)).toBe(true);
  expect(sourcesAreOld("2025-12-01", today)).toBe(false); // twelve months to the day
  expect(sourcesAreOld("2025-12-02", today)).toBe(false);
  expect(sourcesAreOld("2026-11-29", today)).toBe(false);
  expect(sourcesAreOld("2019-01-01", today)).toBe(true);
  expect(sourcesAreOld(null, today)).toBe(false); // no sources is another matter
  expect(sourcesAreOld("last year", today)).toBe(false);
  // The time of day does not matter.
  expect(sourcesAreOld("2025-12-01", new Date(2026, 11, 1, 23, 59))).toBe(false);
  expect(sourcesAreOld("2024-02-29", new Date(2025, 2, 1))).toBe(false);
  expect(sourcesAreOld("2024-02-29", new Date(2025, 2, 2))).toBe(true);
});

test("the summary of a report is its last paragraph", () => {
  const text = "P601 错误 a.b\n  说明\n  改法：改\n\n1 个错误。文件不合规。改完请再校验一次。";
  expect(reportSummary(text)).toBe("1 个错误。文件不合规。改完请再校验一次。");
  expect(reportSummary("没有错误，也没有提醒。")).toBe("没有错误，也没有提醒。");
});

test("only web addresses become links", () => {
  expect(webAddress("https://example.org/a")).toBe("https://example.org/a");
  expect(webAddress("http://example.org")).toBe("http://example.org");
  for (const other of ["javascript:alert(1)", "data:text/html,x", " https://x", "ftp://x", "", null, undefined]) {
    expect(webAddress(other)).toBeNull();
  }
});
