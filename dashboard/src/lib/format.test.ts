import { describe, expect, it } from "vitest";
import { formatSpan, readingIsStale } from "./format";

describe("readingIsStale", () => {
  it("按观测时间与窗口判断新鲜，时间读不出来时按陈旧处理", () => {
    const now = Date.parse("2026-12-06T00:00:10Z");
    expect(readingIsStale("2026-12-06T00:00:05Z", 8_000, now)).toBe(false);
    expect(readingIsStale("2026-12-06T00:00:00Z", 8_000, now)).toBe(true);
    expect(readingIsStale("不是时间", 8_000, now)).toBe(true);
  });
});

describe("formatSpan", () => {
  it("秒级窗口按秒说，不给时间戳", () => {
    expect(formatSpan(0)).toBe("0 秒");
    expect(formatSpan(-5_000)).toBe("0 秒");
    expect(formatSpan(15_400)).toBe("15 秒");
    expect(formatSpan(59_999)).toBe("59 秒");
  });

  it("过一分钟换成「分 + 秒」，过一小时换成「小时 + 分」", () => {
    expect(formatSpan(60_000)).toBe("1 分 0 秒");
    expect(formatSpan(95_000)).toBe("1 分 35 秒");
    expect(formatSpan(3_600_000)).toBe("1 小时 0 分");
    expect(formatSpan(7_320_000)).toBe("2 小时 2 分");
  });
});
