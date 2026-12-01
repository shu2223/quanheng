import { fmtDayTime, fmtExact, fmtNumber, fmtPercent, inputText, parseNumber } from "./format";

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
