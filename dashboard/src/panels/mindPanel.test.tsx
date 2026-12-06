import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import type { DashboardConfig } from "../adapters/config";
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

describe("心智面板：只把已记录的读数放在同一页", () => {
  it("正常场景：目标、身体、最近一步与记忆来源同页，且没有写控件", async () => {
    openMind("healthy_run_07");
    expect(await screen.findByTestId("page-mind")).toBeInTheDocument();

    const goal = await screen.findByTestId("panel-mind-goal");
    expect(await within(goal).findByTestId("mind-goal-direction")).toHaveTextContent("先挖木头，再合成木镐");
    expect(goal).toHaveTextContent("minecraft:wooden_pickaxe");
    expect(goal).toHaveTextContent("minecraft:oak_log");
    expect(await within(goal).findByTestId("mind-goal-plan")).toHaveTextContent("完整步骤在任务页");

    const memory = await screen.findByTestId("panel-mind-memory");
    expect(await within(memory).findByTestId("mind-memory-commitments")).toHaveTextContent("带出 1 条");
    expect(within(memory).getByTestId("mind-memory-beliefs")).toHaveTextContent(/带出 \d+ 条/);
    // The full row text belongs to the memory page; the mind page only reports the packet.
    expect(memory).not.toHaveTextContent("把一叠橡木板带给 Alex");
    expect(memory).toHaveTextContent("不是当前事实");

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
    expect(await within(goal).findByTestId("mind-goal-empty")).toHaveTextContent("尚未设置目标");
    expect(goal).not.toHaveTextContent("hold_");
    expect(goal).not.toHaveTextContent("先挖");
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
