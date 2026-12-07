import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import type { DashboardConfig } from "../adapters/config";
import type { MockScenarioId } from "../fixtures/mockFixtures";

/**
 * The session-control panel driven through the same shell the operator uses. These readings prove the
 * card's acceptance on the shipped UI: the observed session is shown, the stop is gated behind a
 * non-idle session plus an explicit confirmation, the offered stop/start verbs read as available
 * while the withheld pause/resume verbs are named rather than rendered as buttons, a clean stop and
 * a blocked stop read apart, a server refusal stays named — and the per-process CSRF token never
 * reaches the rendered page.
 */

function mockSession(scenario: MockScenarioId): DashboardConfig {
  return { adapter: "mock", scenario, gatewayBaseUrl: null, latencyMs: 0 };
}

function openSession(scenario: MockScenarioId): void {
  render(<App config={mockSession(scenario)} initialPage="session" />);
}

describe("会话面板：显示观察到的会话", () => {
  it("运行场景显示 运行中 / 可执行 stop 与受管 start / 两个暂不开放动词，且不泄漏 CSRF 令牌", async () => {
    openSession("healthy_run_07");
    expect(await screen.findByTestId("panel-session-control")).toBeInTheDocument();
    await screen.findByTestId("session-state");
    expect(screen.getByTestId("session-state")).toHaveTextContent("运行中");
    expect(screen.getByTestId("session-available")).toHaveTextContent("stop");
    expect(screen.getByTestId("session-available")).toHaveTextContent("启动");
    const unavailable = screen.getByTestId("session-unavailable");
    expect(unavailable).not.toHaveTextContent("启动");
    expect(unavailable).toHaveTextContent("暂停");
    expect(unavailable).toHaveTextContent("恢复");
    // The token lives in the decoder and the adapter closure, never the rendered model.
    expect(document.body).not.toHaveTextContent("mock-csrf-token");
    expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
  });

  it("观测时间读不出来时按陈旧显示，不把坏时间当成新鲜读数", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      if (String(input).includes("/dashboard/session")) {
        const wire = gatewaySession(null, []);
        wire.observedAt = "不是时间";
        return jsonResponse(wire);
      }
      return jsonResponse({}, 404);
    }) as typeof fetch;
    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="session"
        />,
      );
      expect(await screen.findByTestId("session-freshness")).toHaveTextContent("这是上次读到的会话状态");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("这次没有读到会话状态时面板保持挂载并具名报错，不铺一个可用的假表单", async () => {
    openSession("read_failed");
    const failure = await screen.findByTestId("session-read-failure");
    expect(failure).toHaveTextContent("没有读到会话状态");
    expect(screen.queryByTestId("session-stop-submit")).toBeNull();
  });
});

describe("会话面板：停止只在会话非空闲且显式确认时可用", () => {
  it("空闲会话：提交禁用并说明没有可停止的会话，勾选框也不可勾", async () => {
    openSession("fields_unknown");
    await screen.findByTestId("session-state");
    expect(screen.getByTestId("session-state")).toHaveTextContent("空闲");
    expect(screen.getByTestId("session-stop-locked")).toHaveTextContent("现在没有正在玩的会话可以停");
    expect(screen.getByTestId("session-stop-submit")).toBeDisabled();
    expect(screen.getByTestId("panel-session-control").querySelector("input[type=checkbox]")!).toBeDisabled();
  });

  it("运行会话：确认后才提交，成功后如实报告已停止并列出已终止进程", async () => {
    openSession("healthy_run_07");
    await screen.findByTestId("session-state");
    const submit = screen.getByTestId("session-stop-submit");
    // A non-idle session alone is not a confirmed submission.
    expect(submit).toBeDisabled();
    await userEvent.click(screen.getByTestId("panel-session-control").querySelector("input[type=checkbox]")!);
    expect(submit).toBeEnabled();
    await userEvent.click(submit);

    expect(await screen.findByTestId("session-result-stopped")).toBeInTheDocument();
    const buckets = screen.getByTestId("session-report-buckets");
    expect(buckets).toHaveTextContent("确认 1 个");
    expect(buckets).toHaveTextContent("4242");
    expect(screen.queryByTestId("session-result-blocked")).toBeNull();
  });

  it("未定会话：停止回报 blocked，未确认释放不折成干净的已停止", async () => {
    openSession("bridge_disconnected");
    await screen.findByTestId("session-state");
    await userEvent.click(screen.getByTestId("panel-session-control").querySelector("input[type=checkbox]")!);
    await userEvent.click(screen.getByTestId("session-stop-submit"));

    expect(await screen.findByTestId("session-result-blocked")).toBeInTheDocument();
    const buckets = screen.getByTestId("session-report-buckets");
    expect(buckets).toHaveTextContent("没确认 1 个");
    expect(screen.queryByTestId("session-result-stopped")).toBeNull();
  });

  it("服务器具名拒止原样送到面板，不塌成通用成功", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") {
        return new Response(
          JSON.stringify({
            schemaVersion: "kin-dashboard-session/1.0.0",
            error: "session_not_running",
            message: "这个 Kin 没有运行中的会话可以停止。",
          }),
          { status: 409, headers: { "content-type": "application/json" } },
        );
      }
      const url = String(input);
      if (url.includes("/dashboard/session")) {
        return new Response(
          JSON.stringify({
            schemaVersion: "kin-dashboard-session/1.0.0",
            state: "running",
            stopAllowed: true,
            availableControls: ["stop"],
            unavailableControls: { start: "由实时进程承载", pause: "无 PAUSED 态", resume: "无 PAUSED 态" },
            csrfToken: "mock-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8_000,
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404, headers: { "content-type": "application/json" } });
    }) as typeof fetch;

    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="session"
        />,
      );
      await screen.findByTestId("session-state");
      await userEvent.click(screen.getByTestId("panel-session-control").querySelector("input[type=checkbox]")!);
      await userEvent.click(screen.getByTestId("session-stop-submit"));

      const refusal = await screen.findByTestId("session-refusal");
      expect(refusal).toHaveTextContent("没有停下来");
      expect(refusal).toHaveTextContent("session_not_running");
      // A refused stop reports no success.
      expect(screen.queryByTestId("session-result-stopped")).toBeNull();
      expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
    } finally {
      globalThis.fetch = original;
    }
  });
});

/** A gateway-shaped session payload with the managed job's pause object a test sets. */
function gatewaySession(
  pause: Record<string, unknown> | null,
  controls: readonly string[],
): Record<string, unknown> {
  const wire: Record<string, unknown> = {
    schemaVersion: "kin-dashboard-session/1.0.0",
    state: "running",
    stopAllowed: true,
    availableControls: ["stop", "start", ...controls],
    unavailableControls: {},
    csrfToken: "mock-csrf-token",
    observedAt: new Date().toISOString(),
    staleAfterMs: 8_000,
  };
  if (pause !== null) wire.pause = pause;
  return wire;
}

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("会话面板：暂停与恢复只按受管作业报出的状态出现", () => {
  it("旧 Gateway 不发暂停对象：明说没有报告，不摆出按钮", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      if (String(input).includes("/dashboard/session")) return jsonResponse(gatewaySession(null, []));
      return jsonResponse({}, 404);
    }) as typeof fetch;
    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="session"
        />,
      );
      expect(await screen.findByTestId("session-pause-unreported")).toHaveTextContent("没有报告能不能暂停");
      expect(screen.queryByTestId("session-pause-submit")).toBeNull();
      expect(screen.queryByTestId("session-resume-submit")).toBeNull();
    } finally {
      globalThis.fetch = original;
    }
  });

  it("运行中的受管作业：暂停可用，并说明角色仍可能受伤；提交后如实说等步边界", async () => {
    const posts: string[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST") {
        posts.push(url);
        return jsonResponse({
          schemaVersion: "kin-dashboard-session/1.0.0",
          pause: { state: "pausing", reason: "", requestedAt: new Date().toISOString(), appliedAt: "" },
        });
      }
      if (url.includes("/dashboard/session")) {
        return jsonResponse(gatewaySession({ state: "running", reason: "", requestedAt: "", appliedAt: "" }, ["pause"]));
      }
      return jsonResponse({}, 404);
    }) as typeof fetch;
    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="session"
        />,
      );
      await screen.findByTestId("session-pause-state");
      expect(screen.getByTestId("session-pause-state")).toHaveTextContent("未暂停");
      expect(screen.getByTestId("session-pause-notice")).toHaveTextContent("仍然可能受伤或死亡");
      expect(screen.getByTestId("session-pause-submit")).toBeEnabled();
      expect(screen.getByTestId("session-resume-submit")).toBeDisabled();

      await userEvent.click(screen.getByTestId("session-pause-submit"));

      expect(await screen.findByTestId("session-pause-accepted")).toHaveTextContent("等这一步做完就停");
      expect(posts).toEqual(["http://127.0.0.1:8000/api/v1/dashboard/session/pause"]);
      expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("已暂停的受管作业：恢复可用，提交后说等新的世界读数", async () => {
    const posts: string[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST") {
        posts.push(url);
        return jsonResponse({
          schemaVersion: "kin-dashboard-session/1.0.0",
          pause: { state: "resuming", reason: "", requestedAt: "2026-12-06T00:00:00Z", appliedAt: "2026-12-06T00:00:01Z" },
        });
      }
      if (url.includes("/dashboard/session")) {
        return jsonResponse(
          gatewaySession(
            { state: "paused", reason: "", requestedAt: "2026-12-06T00:00:00Z", appliedAt: "2026-12-06T00:00:01Z" },
            ["resume"],
          ),
        );
      }
      return jsonResponse({}, 404);
    }) as typeof fetch;
    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="session"
        />,
      );
      await screen.findByTestId("session-pause-state");
      expect(screen.getByTestId("session-pause-state")).toHaveTextContent("已暂停");
      expect(screen.getByTestId("session-pause-submit")).toBeDisabled();
      expect(screen.getByTestId("session-resume-submit")).toBeEnabled();

      await userEvent.click(screen.getByTestId("session-resume-submit"));

      expect(await screen.findByTestId("session-pause-accepted")).toHaveTextContent("看到新的情况后再动");
      expect(posts).toEqual(["http://127.0.0.1:8000/api/v1/dashboard/session/resume"]);
    } finally {
      globalThis.fetch = original;
    }
  });
});
