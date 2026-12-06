import { describe, expect, it } from "vitest";
import { worstReadStatus, type ReadStatus } from "./readStatus";

function status(tone: ReadStatus["tone"], text: string): ReadStatus {
  return { tone, text };
}

describe("导航状态：一页有多个读时取最需要操作的那个", () => {
  it("坏读数压过读取中，读取中压过在读", () => {
    expect(worstReadStatus([status("ok", "在读"), status("muted", "读取中")])).toEqual(status("muted", "读取中"));
    expect(worstReadStatus([status("muted", "读取中"), status("bad", "失败 · 断连")])).toEqual(
      status("bad", "失败 · 断连"),
    );
    expect(worstReadStatus([status("warn", "陈旧"), status("ok", "在读")])).toEqual(status("warn", "陈旧"));
  });

  it("没有读数时显示在读，不把空列表当成失败", () => {
    expect(worstReadStatus([])).toEqual(status("ok", "在读"));
  });
});
