import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import type { DashboardConfig } from "../adapters/config";
import { MEMORY_SCHEMA_VERSION } from "../domain/model";
import { buildMockMemory } from "../fixtures/mockFixtures";

/**
 * The 记忆 page through the shell the operator uses. These readings prove the
 * panel shows what the two memory readers actually recorded and nothing more:
 * the remembered intention with its due hint, the Kin's conclusions about named
 * accounts with their citing lines, the rule that says these are historical and
 * revisable rather than current facts; an empty ledger rendered as an empty
 * ledger rather than an empty mind; a failed read that keeps the panel mounted
 * with its named reason; and no control surface at all, because memory is
 * written by the judging sites in Core, never from this page.
 */

function mockConfig(scenario: DashboardConfig["scenario"]): DashboardConfig {
  return { adapter: "mock", scenario, gatewayBaseUrl: null, latencyMs: 0 };
}

function openMemory(scenario: DashboardConfig["scenario"]): void {
  render(<App config={mockConfig(scenario)} initialPage="memory" />);
}

describe("记忆面板：承诺与人物结论都是历史记录", () => {
  it("列出未完成承诺与人物结论，并写明它们不代表现在，也不能当成允许他做什么", async () => {
    openMemory("healthy_run_07");
    const panel = await screen.findByTestId("panel-memory");

    const intentions = await screen.findByTestId("memory-commitments");
    expect(intentions).toHaveTextContent("把一叠橡木板带给 Alex");
    expect(intentions).toHaveTextContent("下次见面");

    const conclusions = screen.getByTestId("memory-beliefs");
    expect(conclusions).toHaveTextContent("key-alex");
    expect(conclusions).toHaveTextContent("Alex 说话算话");
    expect(conclusions).toHaveTextContent("Kin 自己过去的判断");

    const spots = screen.getByTestId("memory-places");
    expect(spots).toHaveTextContent("去过的地点");
    expect(spots).toHaveTextContent("(3, 64, -2)");
    expect(spots).toHaveTextContent("break_seen_block");
    expect(spots).toHaveTextContent("不是他现在的位置");
    expect(spots).toHaveTextContent("不能说明是同一个存档");

    const goalHistory = screen.getByTestId("memory-goal-history");
    expect(goalHistory).toHaveTextContent("这个目标最近的尝试");
    expect(goalHistory).toHaveTextContent("minecraft:wooden_pickaxe");
    expect(goalHistory).toHaveTextContent("保存设置里的目标产物");
    expect(goalHistory).toHaveTextContent("craft_take_result");
    expect(goalHistory).toHaveTextContent("不代表现在的世界");
    expect(goalHistory).toHaveTextContent("不表示他可以照着继续做");
    expect(goalHistory).toHaveTextContent("决策时处境：饥饿（hungry）");
    expect(goalHistory).toHaveTextContent("是当时读到的，不是现在");

    const lastSession = screen.getByTestId("memory-last-session");
    expect(lastSession).toHaveTextContent("上次会话");
    expect(lastSession).toHaveTextContent("STOPPED");
    expect(lastSession).toHaveTextContent("释放");
    expect(lastSession).toHaveTextContent("不能说明是同一个存档");
    expect(lastSession).toHaveTextContent("不代表现在的会话状态");

    expect(screen.getByTestId("memory-freshness")).toHaveTextContent("以前发生的事不代表现在");

    // 这一页没有任何写入控件：导航在面板之外，内存行只由 Core 的判定点写入。
    expect(within(panel).queryAllByRole("button")).toEqual([]);
    expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
  });

  it("目标产物来自启动环境时，记忆页写明查找锚点的来源", async () => {
    const original = globalThis.fetch;
    const memory = buildMockMemory(Date.now());
    (memory.goalAnchor as Record<string, unknown>).source = "environment";
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/memory")) {
        return new Response(JSON.stringify(memory), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      return new Response("{}", { status: 404, headers: { "content-type": "application/json" } });
    }) as typeof fetch;

    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="memory"
        />,
      );
      expect(await screen.findByTestId("memory-goal-history-anchor")).toHaveTextContent(
        "启动环境里的目标产物 minecraft:wooden_pickaxe",
      );
    } finally {
      globalThis.fetch = original;
    }
  });

  it("旧行没有决策时处境时说未记录，脚本步的空值也不补造身体状态", async () => {
    const original = globalThis.fetch;
    const memory = buildMockMemory(Date.now());
    const history = memory.goalHistory as Record<string, unknown>;
    const records = history.records as Record<string, unknown>[];
    records[0]!.survival_phase = "";
    delete records[1]!.survival_phase;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/memory")) {
        return new Response(JSON.stringify(memory), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      return new Response("{}", { status: 404, headers: { "content-type": "application/json" } });
    }) as typeof fetch;

    try {
      render(
        <App
          config={{ adapter: "gateway", scenario: "healthy_run_07", gatewayBaseUrl: "http://127.0.0.1:8000", latencyMs: 0 }}
          initialPage="memory"
        />,
      );
      const scripted = await screen.findByTestId("memory-goal-step-survival-event-step-mock-1");
      expect(scripted).toHaveTextContent("决策时处境");
      expect(scripted).toHaveTextContent("没有决策时的身体读数");
      const older = screen.getByTestId("memory-goal-step-survival-event-step-mock-2");
      expect(older).toHaveTextContent("早于该成员");
      expect(older).toHaveTextContent("不补造");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("空运行记录说成「还没有可读的记录」，不冒充 Kin 不记得任何人", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/memory")) {
        return new Response(
          JSON.stringify({
            schemaVersion: MEMORY_SCHEMA_VERSION,
            observedAt: new Date().toISOString(),
            staleAfterMs: 8_000,
            commitments: {
              retriever_version: "commitments-v2",
              status: "not_retrieved",
              freshness: "historical",
              reading_rule: "remembered_intent_revalidate",
              scan_limit: 64,
              record_limit: 8,
              records_omitted_within_scan: 0,
              skipped_unreadable: 0,
              records: [],
            },
            beliefs: {
              retriever_version: "beliefs-overview-v1",
              status: "not_retrieved",
              freshness: "historical",
              reading_rule: "kin_conclusion_not_world_fact",
              scan_limit: 64,
              record_limit: 8,
              records_omitted_within_scan: 0,
              skipped_unreadable: 0,
              records: [],
            },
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
          initialPage="memory"
        />,
      );
      expect(await screen.findByTestId("memory-commitments-empty")).toHaveTextContent("还没有可读的承诺记录");
      expect(screen.getByTestId("memory-beliefs-empty")).toHaveTextContent("还没有可读的人物结论");
      // 空不证明心里空：面板同时说明这是运行记录读数。
      expect(screen.getByTestId("memory-commitments-empty")).toHaveTextContent("这是以前的记录");
      // 旧字节没有地点包：缺口要具名，不能读成“没去过任何地方”。
      expect(await screen.findByTestId("memory-places-gap")).toHaveTextContent("未携带地点");
      // 同样，旧字节没有上次会话成员时，不能说 Kin 没有会话。
      expect(screen.getByTestId("memory-last-session-gap")).toHaveTextContent("未携带上次会话");
      // 旧字节没有目标历史成员时，不能说这个目标没有试过。
      expect(await screen.findByTestId("memory-goal-history-gap")).toHaveTextContent("未携带目标历史");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("经真实 gateway 解码路径呈现两种记忆，令牌不落到 DOM", async () => {
    const original = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/memory")) {
        return new Response(
          JSON.stringify({
            schemaVersion: MEMORY_SCHEMA_VERSION,
            observedAt: new Date().toISOString(),
            staleAfterMs: 8_000,
            commitments: {
              retriever_version: "commitments-v2",
              status: "found",
              freshness: "historical",
              reading_rule: "remembered_intent_revalidate",
              scan_limit: 64,
              record_limit: 8,
              records_omitted_within_scan: 0,
              skipped_unreadable: 0,
              records: [
                {
                  event_id: "event-commitment-live",
                  event_position: 12,
                  run_id: "run-live",
                  observed_at_utc: "2026-12-06T00:00:00+00:00",
                  source: "CORE",
                  trust_class: "MODEL_SUGGESTED",
                  text: "把工作台留在洞口",
                  due: "",
                  evidence_ref: "event-line-live",
                  observation_ref: "tick=900;generation=4",
                },
              ],
            },
            beliefs: {
              retriever_version: "beliefs-overview-v1",
              status: "found",
              freshness: "historical",
              reading_rule: "kin_conclusion_not_world_fact",
              scan_limit: 64,
              record_limit: 8,
              records_omitted_within_scan: 0,
              skipped_unreadable: 0,
              records: [
                {
                  event_id: "event-belief-live",
                  event_position: 13,
                  run_id: "run-live",
                  observed_at_utc: "2026-12-06T00:00:00+00:00",
                  source: "CORE",
                  trust_class: "MODEL_SUGGESTED",
                  subject: "key-bo",
                  statement: "Bo 只在有好处时出现",
                  evidence_ref: "event-line-bo",
                  observation_ref: "tick=901;generation=4",
                },
              ],
            },
            csrfToken: "a-live-csrf-token",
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
          initialPage="memory"
        />,
      );
      expect(await screen.findByTestId("memory-commitment-event-commitment-live")).toHaveTextContent("把工作台留在洞口");
      expect(screen.getByTestId("memory-belief-event-belief-live")).toHaveTextContent("Bo 只在有好处时出现");
      expect(document.body.textContent?.toLowerCase()).not.toContain("csrf");
      expect(document.body).not.toHaveTextContent("a-live-csrf-token");
    } finally {
      globalThis.fetch = original;
    }
  });

  it("读数失败时面板保持挂载并具名报错，不铺一份记忆", async () => {
    openMemory("read_failed");
    const failure = await screen.findByTestId("memory-read-failure");
    expect(failure).toHaveTextContent("模拟场景：记忆读取失败");
    expect(screen.queryByTestId("memory-commitments")).toBeNull();
    expect(screen.queryByTestId("memory-beliefs")).toBeNull();
  });
});
