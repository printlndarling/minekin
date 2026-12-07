import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LIVE_STATUS_URL, LIVE_STREAM_URL, LiveViewPanel } from "./LiveViewPanel";

function statusResponse(streaming: boolean, error: string | null = null): Response {
  return new Response(
    JSON.stringify({ streaming, frames: streaming ? 4 : 0, last_frame_age_ms: 20, error }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("LiveViewPanel", () => {
  it("does not mount an image before the status answers", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));
    render(<LiveViewPanel kinName="kin-3x3" />);
    expect(screen.getByText("正在连接游戏画面…")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("mounts the stream image only when the status says frames are flowing", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => statusResponse(true)));
    render(<LiveViewPanel kinName="kin-3x3" />);
    const image = await screen.findByRole("img", { name: "Kin 正在玩的 Minecraft 画面" });
    expect(image).toHaveAttribute("src", expect.stringContaining(LIVE_STREAM_URL));
    expect(screen.getByText("实时")).toBeInTheDocument();
    expect(screen.getByText("kin-3x3")).toBeInTheDocument();
  });

  it("names the absence and offers a retry when no stream answers", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => {
      throw new TypeError("fetch failed");
    }));
    render(<LiveViewPanel kinName="kin-3x3" />);
    expect(await screen.findByText("还没有游戏画面")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "再试一次" })).toBeInTheDocument();
  });

  it("reports a failed capture without showing the last picture as live", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => statusResponse(false, "ffmpeg exited with status 1")));
    render(<LiveViewPanel kinName="kin-3x3" />);
    expect(await screen.findByText("画面采集没有启动")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("takes the picture down when the image itself fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => statusResponse(true)));
    render(<LiveViewPanel kinName="kin-3x3" />);
    const image = await screen.findByRole("img", { name: "Kin 正在玩的 Minecraft 画面" });
    fireEvent.error(image);
    expect(screen.getByText("画面中断了")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("checks the status again when the operator retries", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn(async () => {
      throw new TypeError("fetch failed");
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<LiveViewPanel kinName="kin-3x3" />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByText("还没有游戏画面")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(LIVE_STATUS_URL, expect.anything());
    fireEvent.click(screen.getByRole("button", { name: "再试一次" }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(fetchMock.mock.calls.length).toBeGreaterThan(1);
  });
});
