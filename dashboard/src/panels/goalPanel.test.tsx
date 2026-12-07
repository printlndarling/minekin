import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import type { DashboardConfig } from "../adapters/config";
import { GOAL_SCHEMA_VERSION } from "../domain/model";

/**
 * The 任务 page through the shell the operator uses. These readings prove the panel shows what the
 * pure goal read actually claims and nothing it does not: the standing milestone and the gross build
 * plan for a saved covered goal; a plain empty state when no goal is set; a named failure that keeps
 * the panel mounted instead of a fabricated goal; the coverage boundary rendered as the boundary it
 * is when the product falls outside the curated catalog; and no CSRF token reaching the DOM — plus no
 * invented "already have N" progress number, since the read carries gross counts and no bag snapshot.
 */

function mockConfig(scenario: DashboardConfig["scenario"]): DashboardConfig {
  return { adapter: "mock", scenario, gatewayBaseUrl: null, latencyMs: 0 };
}

function openTask(scenario: DashboardConfig["scenario"]): void {
  render(<App config={mockConfig(scenario)} initialPage="task" />);
}

describe("任务面板：投影已保存的目标", () => {
  it("已存的3×3目标显示工作台前提与完整材料计划", async () => {
    openTask("healthy_run_07");
    expect(await screen.findByTestId("panel-goal")).toBeInTheDocument();
    const product = await screen.findByTestId("goal-product");
    expect(product).toHaveTextContent("minecraft:wooden_pickaxe");
    expect(screen.getByTestId("goal-quantity")).toHaveTextContent("1");
    expect(screen.getByTestId("goal-source")).toHaveTextContent("minecraft:oak_log");

    const plan = await screen.findByTestId("goal-plan");
    expect(plan).toHaveTextContent("minecraft:crafting_table");
    expect(screen.getByTestId("goal-step-minecraft:oak_planks")).toHaveTextContent("9");
    expect(screen.getByTestId("goal-source-note")).toHaveTextContent("设置页里保存的值没有被启动时的设置覆盖");
    expect(screen.queryByTestId("goal-boundary")).toBeNull();

    // 页面不含 CSRF，也不含编造的已完成数量。
    expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
    expect(document.body).not.toHaveTextContent("mock-csrf-token");
  });

  it("目录内两格即可合成的目标显示步行计划与「非背包已有」提示，不出现边界", async () => {
    // 工作台只需 2×2，是当前技能可执行的计划。经真实的 gateway 解码路径（fetch 覆盖）呈现，
    // 证明面板对「可执行计划」与「网格边界」两种已配置目标给出的是各自准确的读法。
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: true,
            milestone: {
              product_id: "minecraft:crafting_table",
              quantity: 1,
              source_item_id: "minecraft:oak_log",
              direction: "做一张工作台",
            },
            plan: [
              {
                product_id: "minecraft:oak_planks",
                required_total: 4,
                materials: [{ item_id: "minecraft:oak_log", count: 1 }],
              },
              {
                product_id: "minecraft:crafting_table",
                required_total: 1,
                materials: [{ item_id: "minecraft:oak_planks", count: 4 }],
              },
            ],
            precondition: null,
            loadError: null,
            environmentError: null,
            goalError: null,
            fieldsFromEnvironment: [],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      expect(await screen.findByTestId("goal-product")).toHaveTextContent("minecraft:crafting_table");
      const plan = await screen.findByTestId("goal-plan");
      expect(plan).toBeInTheDocument();
      expect(screen.getByTestId("goal-step-minecraft:oak_planks")).toBeInTheDocument();
      expect(screen.getByTestId("goal-step-minecraft:crafting_table")).toBeInTheDocument();
      expect(plan).toHaveTextContent("不是背包里现在有的");
      expect(screen.queryByTestId("goal-boundary")).toBeNull();
      expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
      expect(document.body).not.toHaveTextContent("a-live-csrf-token");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("未设置目标是空状态，而不是错误", async () => {
    openTask("fields_unknown");
    expect(await screen.findByTestId("goal-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("goal-milestone")).toBeNull();
    expect(screen.queryByTestId("goal-plan")).toBeNull();
  });
});

describe("任务面板：失败与覆盖边界", () => {
  it("读数失败时面板保持挂载并具名报错，不铺一个假里程碑", async () => {
    openTask("read_failed");
    const failure = await screen.findByTestId("goal-read-failure");
    expect(failure).toHaveTextContent("这次没有读到目标");
    expect(screen.queryByTestId("goal-milestone")).toBeNull();
  });

  it("目录外产物把覆盖边界具名呈现，而不是冒充通用合成计划", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: true,
            milestone: {
              product_id: "minecraft:diamond_sword",
              quantity: 1,
              source_item_id: "minecraft:diamond",
              direction: "做一把钻石剑",
            },
            plan: null,
            precondition: "CRAFT_RECIPE_UNAVAILABLE",
            loadError: null,
            environmentError: null,
            goalError: null,
            fieldsFromEnvironment: [],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      const boundary = await screen.findByTestId("goal-boundary");
      expect(boundary).toHaveTextContent("CRAFT_RECIPE_UNAVAILABLE");
      expect(screen.queryByTestId("goal-plan")).toBeNull();
      // The token rode the wire; the seam and the panel both keep it out of the DOM.
      expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
      expect(document.body).not.toHaveTextContent("a-live-csrf-token");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("启动环境覆盖了目标项时，页面说明是哪几项来自启动环境", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: true,
            milestone: {
              product_id: "minecraft:wooden_pickaxe",
              quantity: 1,
              source_item_id: "minecraft:oak_log",
              direction: "先挖木头，再合成木镐",
            },
            plan: [
              {
                product_id: "minecraft:wooden_pickaxe",
                required_total: 1,
                materials: [{ item_id: "minecraft:oak_planks", count: 3 }],
              },
            ],
            precondition: null,
            loadError: null,
            environmentError: null,
            goalError: null,
            fieldsFromEnvironment: ["goal_product_id"],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      const note = await screen.findByTestId("goal-source-note");
      expect(note).toHaveTextContent("产物");
      expect(note).toHaveTextContent("来自启动时的设置");
      expect(note).toHaveTextContent("以启动时的设置为准");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("环境只写了数量、凑不成目标时，说明写了哪一项，不重复一句没有目标", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: false,
            milestone: null,
            plan: null,
            precondition: null,
            loadError: null,
            environmentError: null,
            goalError: null,
            fieldsFromEnvironment: ["goal_quantity"],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      expect(await screen.findByTestId("goal-empty")).toHaveTextContent("还没有可用的目标产物");
      const note = await screen.findByTestId("goal-source-note");
      expect(note).toHaveTextContent("启动时另外设置了数量");
      expect(note).toHaveTextContent("没有可用的目标产物");
      expect(note).not.toHaveTextContent("启动环境和保存设置都没有");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("启动环境文件读不出来时具名报错，不显示「尚未设置目标」", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: false,
            milestone: null,
            plan: null,
            precondition: null,
            loadError: null,
            environmentError: "启动环境文件读不出来",
            goalError: null,
            fieldsFromEnvironment: ["goal_product_id"],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      const error = await screen.findByTestId("goal-environment-error");
      expect(error).toHaveTextContent("启动环境文件读不出来");
      expect(screen.queryByTestId("goal-empty")).toBeNull();
      expect(screen.queryByTestId("goal-milestone")).toBeNull();
      expect(screen.queryByTestId("goal-source-note")).toBeNull();
    } finally {
      globalThis.fetch = original;
    }
  });

  it("保存设置读不出来时显示自己的错误，不把它说成没有目标", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: false,
            milestone: null,
            plan: null,
            precondition: null,
            loadError: "保存设置不是有效的 JSON",
            environmentError: null,
            goalError: null,
            fieldsFromEnvironment: [],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      const error = await screen.findByTestId("goal-load-error");
      expect(error).toHaveTextContent("保存设置不是有效的 JSON");
      expect(screen.queryByTestId("goal-empty")).toBeNull();
      expect(screen.queryByTestId("goal-milestone")).toBeNull();
    } finally {
      globalThis.fetch = original;
    }
  });

  it("合并后的目标被拒绝时显示拒绝原因，不显示空目标", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/goal")) {
        return new Response(
          JSON.stringify({
            schemaVersion: GOAL_SCHEMA_VERSION,
            configured: false,
            milestone: null,
            plan: null,
            precondition: null,
            loadError: null,
            environmentError: null,
            goalError: "MINEKIN_GOAL_PRODUCT 不是游戏里的物品 id",
            fieldsFromEnvironment: ["goal_product_id"],
            csrfToken: "a-live-csrf-token",
            observedAt: new Date().toISOString(),
            staleAfterMs: 8000,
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
          initialPage="task"
        />,
      );
      const error = await screen.findByTestId("goal-goal-error");
      expect(error).toHaveTextContent("MINEKIN_GOAL_PRODUCT");
      expect(screen.queryByTestId("goal-empty")).toBeNull();
      expect(screen.queryByTestId("goal-milestone")).toBeNull();
    } finally {
      globalThis.fetch = original;
    }
  });
});
