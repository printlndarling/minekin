import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import type { DashboardConfig } from "../adapters/config";
import { GOAL_SCHEMA_VERSION } from "../domain/model";
import type { MockScenarioId } from "../fixtures/mockFixtures";

/**
 * The 心智 page through the shell the operator uses. These readings prove the page composes
 * only reads this build already carries: the standing goal, the body, the latest recorded
 * step and the two memory packets' own status and counts. The full memory rows stay on the
 * memory page; this page does not repeat them. A goal the operator never set is an empty
 * goal, not a guessed direction. A failed read keeps the panel mounted and names what it
 * could not read. There is no write control anywhere on the page.
 */

function mockConfig(scenario: MockScenarioId): DashboardConfig {
  return { adapter: "mock", scenario, gatewayBaseUrl: null, latencyMs: 0 };
}

function openMind(scenario: MockScenarioId): void {
  render(<App config={mockConfig(scenario)} initialPage="mind" />);
}

/** A goal document at the current shape, with only the fields under test replaced. */
function goalDoc(overrides: Record<string, unknown> = {}): string {
  return JSON.stringify({
    schemaVersion: GOAL_SCHEMA_VERSION,
    configured: false,
    milestone: null,
    plan: null,
    precondition: null,
    loadError: null,
    environmentError: null,
    goalError: null,
    fieldsFromEnvironment: [],
    csrfToken: "a-live-csrf-token",
    observedAt: new Date().toISOString(),
    staleAfterMs: 8000,
    ...overrides,
  });
}

/** Serve one goal document through the real gateway decode path and open the mind page. */
function openMindWithGoal(document: string): () => void {
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/goal")) {
      return new Response(document, {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }
    return new Response("{}", { status: 404, headers: { "content-type": "application/json" } });
  }) as typeof fetch;
  render(
    <App
      config={{
        adapter: "gateway",
        scenario: "healthy_run_07",
        gatewayBaseUrl: "http://127.0.0.1:8000",
        latencyMs: 0,
      }}
      initialPage="mind"
    />,
  );
  return () => {
    globalThis.fetch = original;
  };
}

describe("心智面板：只把已记录的读数放在同一页", () => {
  it("正常场景：目标、身体、最近一步与记忆来源同页，且没有写控件", async () => {
    openMind("healthy_run_07");
    expect(await screen.findByTestId("page-mind")).toBeInTheDocument();

    const goal = await screen.findByTestId("panel-mind-goal");
    expect(await within(goal).findByTestId("mind-goal-direction")).toHaveTextContent("先挖木头，再合成木镐");
    expect(goal).toHaveTextContent("minecraft:wooden_pickaxe");
    expect(goal).toHaveTextContent("minecraft:oak_log");
    expect(await within(goal).findByTestId("mind-goal-plan")).toHaveTextContent("完整步骤在「目标」页");
    expect(await within(goal).findByTestId("mind-goal-source-note")).toHaveTextContent(
      "设置页里保存的值没有被启动时的设置覆盖",
    );
    expect(goal).not.toHaveTextContent("已存目标");

    const memory = await screen.findByTestId("panel-mind-memory");
    expect(await within(memory).findByTestId("mind-memory-commitments")).toHaveTextContent("这次读到 1 条");
    expect(within(memory).getByTestId("mind-memory-beliefs")).toHaveTextContent(/这次读到 \d+ 条/);
    // The full row text belongs to the memory page; the mind page only reports the packet.
    expect(memory).not.toHaveTextContent("把一叠橡木板带给 Alex");
    expect(memory).toHaveTextContent("不代表现在");

    expect(screen.getByTestId("panel-vitals")).toBeInTheDocument();
    expect(screen.getByTestId("panel-skill-steps")).toBeInTheDocument();
    const boundaries = screen.getByTestId("panel-mind-boundaries");
    expect(boundaries).toHaveTextContent("没有 framebuffer 采集与媒体中继进程");
    expect(boundaries).toHaveTextContent("没有实时思维流");

    const page = screen.getByTestId("page-mind");
    expect(within(page).queryAllByRole("button")).toEqual([]);
    expect(within(page).queryAllByRole("textbox")).toEqual([]);
    expect(page.querySelector("form")).toBeNull();
    expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
  });

  it("没有设置目标时呈现空目标，不编造方向", async () => {
    openMind("fields_unknown");
    const goal = await screen.findByTestId("panel-mind-goal");
    expect(await within(goal).findByTestId("mind-goal-empty")).toHaveTextContent(
      "还没有可用的目标产物",
    );
    expect(goal).not.toHaveTextContent("hold_");
    expect(goal).not.toHaveTextContent("先挖");
  });

  it("启动环境覆盖目标时，心智页也说明哪几项来自启动环境", async () => {
    const restore = openMindWithGoal(
      goalDoc({
        configured: true,
        milestone: {
          product_id: "minecraft:wooden_pickaxe",
          quantity: 1,
          source_item_id: "minecraft:oak_log",
          direction: "先挖木头，再合成木镐",
        },
        precondition: "CRAFT_RECIPE_UNAVAILABLE",
        fieldsFromEnvironment: ["goal_product_id"],
      }),
    );
    try {
      const goal = await screen.findByTestId("panel-mind-goal");
      expect(await within(goal).findByTestId("mind-goal-product")).toHaveTextContent(
        "minecraft:wooden_pickaxe",
      );
      expect(within(goal).getByTestId("mind-goal-source-note")).toHaveTextContent("来自启动时的设置");
      expect(within(goal).getByTestId("mind-goal-source-note")).toHaveTextContent(
        "以启动时的设置为准",
      );
    } finally {
      restore();
    }
  });

  it("启动环境文件读不出来时具名报错，不显示「尚未设置目标」", async () => {
    const restore = openMindWithGoal(
      goalDoc({
        environmentError: "启动环境文件不是有效的 UTF-8",
        fieldsFromEnvironment: ["goal_product_id"],
      }),
    );
    try {
      const goal = await screen.findByTestId("panel-mind-goal");
      expect(await within(goal).findByTestId("mind-goal-environment-error")).toHaveTextContent(
        "启动环境文件不是有效的 UTF-8",
      );
      expect(within(goal).queryByTestId("mind-goal-empty")).toBeNull();
      expect(goal).not.toHaveTextContent("尚未设置目标");
    } finally {
      restore();
    }
  });

  it("保存设置读不出来时显示自己的错误，不把它说成没有目标", async () => {
    const restore = openMindWithGoal(goalDoc({ loadError: "保存设置不是有效的 JSON" }));
    try {
      const goal = await screen.findByTestId("panel-mind-goal");
      expect(await within(goal).findByTestId("mind-goal-load-error")).toHaveTextContent(
        "保存设置不是有效的 JSON",
      );
      expect(within(goal).queryByTestId("mind-goal-empty")).toBeNull();
      expect(within(goal).queryByTestId("mind-goal-environment-error")).toBeNull();
    } finally {
      restore();
    }
  });

  it("合并后的目标被拒绝时显示拒绝原因，不显示空目标", async () => {
    const restore = openMindWithGoal(
      goalDoc({
        goalError: "MINEKIN_GOAL_PRODUCT 不是游戏里的物品 id",
        fieldsFromEnvironment: ["goal_product_id"],
      }),
    );
    try {
      const goal = await screen.findByTestId("panel-mind-goal");
      expect(await within(goal).findByTestId("mind-goal-goal-error")).toHaveTextContent(
        "MINEKIN_GOAL_PRODUCT",
      );
      expect(within(goal).queryByTestId("mind-goal-empty")).toBeNull();
      expect(within(goal).queryByTestId("mind-goal-source-note")).toBeNull();
    } finally {
      restore();
    }
  });

  it("读数失败时页面保持挂载，目标与记忆各自具名报错", async () => {
    openMind("read_failed");
    expect(await screen.findByTestId("page-mind")).toBeInTheDocument();
    expect(await screen.findByTestId("mind-goal-read-failure")).toHaveTextContent("目标读取失败");
    expect(await screen.findByTestId("mind-memory-read-failure")).toHaveTextContent("记忆读取失败");
    expect(screen.queryByTestId("mind-goal-direction")).toBeNull();
    expect(screen.queryByTestId("mind-memory-commitments")).toBeNull();
  });
});
