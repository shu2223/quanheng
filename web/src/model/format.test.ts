import {
  fmtDayTime,
  fmtExact,
  fmtMoney,
  fmtNumber,
  fmtPercent,
  inputText,
  parseNumber,
  parsePercent,
  percentText,
} from "./format";

// The same cases as tests/test_explain.py, so the interface and the engine format alike.
test.each([
  [39.99999, "40"],
  [41.1094, "41.11"],
  [83469.5, "83,470"],
  [78000, "78,000"],
  [0.5, "0.5"],
  [-1234.4, "-1,234"],
  [0, "0"],
])("fmtNumber(%s) is %s", (x, text) => {
  expect(fmtNumber(x)).toBe(text);
});

test.each([
  [0, "0%"],
  [0.001, "<1%"],
  [0.0049, "<1%"],
  [0.005, "1%"],
  [0.5, "50%"],
  [0.8092, "81%"],
  [0.9949, "99%"],
  [0.995, ">99%"],
  [0.99946, ">99%"],
  [1, "100%"],
])("fmtPercent(%s) is %s", (p, text) => {
  expect(fmtPercent(p)).toBe(text);
});

test("parseNumber accepts what people type and rejects the rest", () => {
  expect(parseNumber("78,000")).toBe(78000);
  expect(parseNumber(" 25 ")).toBe(25);
  expect(parseNumber("-3.5")).toBe(-3.5);
  expect(parseNumber(".5")).toBe(0.5);
  expect(parseNumber("1e3")).toBe(1000);
  for (const bad of ["", "abc", "1.2.3", "Infinity", "NaN", "--1", "7万"]) {
    expect(parseNumber(bad)).toBeNull();
  }
});

test("inputText hides float noise", () => {
  expect(inputText(0.1 + 0.2)).toBe("0.3");
  expect(inputText(null)).toBe("");
  expect(inputText(78000)).toBe("78000");
});

test("fmtExact shows every digit of a value that is to be judged", () => {
  expect(fmtExact(110000)).toBe("110,000");
  expect(fmtExact(123456)).toBe("123,456"); // fmtNumber would say 123,500
  expect(fmtExact(0.125)).toBe("0.125");
  expect(fmtExact(-1234.5)).toBe("-1,234.5");
  expect(fmtExact(10 / 3)).toBe("3.333333333333");
});

test("the day and the minute something was saved are written in full, in local time", () => {
  expect(fmtDayTime(new Date(2026, 10, 30, 9, 5).toISOString())).toBe("2026年11月30日 09:05");
  expect(fmtDayTime(new Date(2026, 11, 1, 0, 0).toISOString())).toBe("2026年12月1日 00:00");
  expect(fmtDayTime(new Date(2026, 0, 2, 23, 59).toISOString())).toBe("2026年1月2日 23:59");
});

// The same cases as tests/test_neutral_modules.py: amounts are whole units from 1,000 up.
test.each([
  [0, "0"],
  [775, "775"],
  [780.9, "780.9"],
  [999.9, "999.9"],
  [1000, "1,000"],
  [1000.5, "1,000"], // half to even, like Python's round
  [1001.5, "1,002"],
  [38600, "38,600"],
  [46251.4, "46,251"],
  [-1237.6, "-1,238"],
])("fmtMoney(%s) is %s", (x, text) => {
  expect(fmtMoney(x)).toBe(text);
});

test.each([
  [15, 0.15, "15"],
  [33.3, 0.333, "33.3"],
  [0.5, 0.005, "0.5"],
  [100, 1, "100"],
  [0, 0, "0"],
  [0.07, 0.0007, "0.07"],
])("a share typed as %s percent is stored as %s and shown as %s", (typed, stored, shown) => {
  expect(parsePercent(String(typed))).toBe(stored);
  expect(percentText(stored)).toBe(shown);
  expect(percentText(parsePercent(shown))).toBe(shown);
});

test("a percent is stored without a float tail, and an empty field is nothing", () => {
  expect(String(parsePercent("33.3"))).toBe("0.333");
  expect(String(0.333 * 100)).not.toBe("33.3"); // the noise the conversion keeps out of the file
  expect(percentText(0.33299999999999996)).toBe("33.3");
  expect(percentText(null)).toBe("");
  expect(parsePercent("")).toBeNull();
  expect(parsePercent("abc")).toBeNull();
  expect(parsePercent("-0")).toBe(0);
});