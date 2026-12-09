import { expect, test } from "@playwright/test";

/**
 * Opt-in read-only acceptance against an actual Gateway and the reviewed Kin ledger.
 *
 * The wire is read first and the page is checked against it, so this is a second reader
 * of the ledger rather than a restatement of the adapter's derivation. Each section is
 * judged from its own packet status: a found packet must show the same rows the wire
 * carries, and a packet with no rows must say why in its own named state instead of
 * disappearing or reading as an empty mind. The live ledger may legitimately have no
 * beliefs, no named world, or no launch goal; those are asserted as the packets report
 * them, never as invented rows.
 */
type PacketStatus = string;

interface CommitmentRow {
  readonly event_id: string;
  readonly text: string;
  readonly trust_class: string;
}

interface BeliefRow {
  readonly event_id: string;
  readonly subject: string;
  readonly statement: string;
}

interface PlaceRow {
  readonly event_id: string;
  readonly skill: string;
  readonly place: { readonly x: number; readonly y: number; readonly z: number };
}

interface WireMemory {
  readonly activeRunExcluded: boolean;
  readonly commitments: {
    readonly status: PacketStatus;
    readonly record_limit: number;
    readonly records: readonly CommitmentRow[];
  };
  readonly beliefs: {
    readonly status: PacketStatus;
    readonly record_limit: number;
    readonly records: readonly BeliefRow[];
  };
  readonly places: {
    readonly status: PacketStatus;
    readonly record_limit: number;
    readonly anchor: { readonly value: string };
    readonly records: readonly PlaceRow[];
  };
  readonly goalAnchor: { readonly state: string; readonly productId: string; readonly source: string };
  readonly goalHistory: {
    readonly status: PacketStatus;
    readonly record_limit: number;
    readonly records: readonly unknown[];
  };
  readonly lastSession: {
    readonly status: PacketStatus;
    readonly record: {
      readonly last_recorded_phase: string;
      readonly input_release: string;
    } | null;
  };
}

test("real memory reaches the memory page without rewriting or inventing rows", async ({ page, request }, testInfo) => {
  test.skip(process.env.E2E_LIVE_MEMORY !== "1", "Requires a real local Gateway with a recorded memory ledger.");

  const response = await request.get("/gateway/api/v1/dashboard/memory");
  expect(response.ok()).toBe(true);
  const memory = (await response.json()) as WireMemory;
  const hasRealRows =
    memory.commitments.records.length > 0
    || memory.beliefs.records.length > 0
    || memory.places.records.length > 0
    || memory.goalHistory.records.length > 0
    || memory.lastSession.record !== null;
  expect(hasRealRows, "这份账本应至少有一种记忆可读，否则这条用例没有验证到真实行").toBe(true);

  const writes: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/api/") && req.method() !== "GET") writes.push(req.method());
  });
  await page.setViewportSize({ width: 768, height: 1400 });
  await page.goto("/?adapter=gateway&gateway=/gateway#memory");
  const panel = page.getByTestId("panel-memory");
  await expect(panel).toBeVisible();
  await expect(page.getByTestId("memory-freshness")).toContainText("以前发生的事");
  await expect(panel).toContainText("这一页只能看");
  await expect(panel).toContainText("承诺是 Kin 自己记下的打算");
  await expect(panel).toContainText("这些是 Kin 自己过去的判断");
  await expect(panel).toContainText("不是他现在的位置");

  // Commitments: the rows the wire carries, in the same order, with their own trust label.
  const commitmentRows = panel.getByTestId("memory-commitments").getByRole("listitem");
  if (memory.commitments.records.length > 0) {
    await expect(commitmentRows).toHaveCount(memory.commitments.records.length);
    await expect(panel.getByTestId("memory-commitments")).toContainText(
      `带出 ${memory.commitments.records.length} 条`,
    );
    await expect(commitmentRows.first()).toContainText(memory.commitments.records[0]!.text);
    await expect(commitmentRows.first()).toContainText(memory.commitments.records[0]!.trust_class);
  } else {
    await expect(panel.getByTestId("memory-commitments-empty")).toBeVisible();
  }

  // Beliefs: no row is invented; an empty packet keeps its own named reason.
  const beliefRows = panel.getByTestId("memory-beliefs").getByRole("listitem");
  if (memory.beliefs.records.length > 0) {
    await expect(beliefRows).toHaveCount(memory.beliefs.records.length);
    await expect(beliefRows.first()).toContainText(memory.beliefs.records[0]!.statement);
  } else {
    await expect(panel.getByTestId("memory-beliefs-empty")).toBeVisible();
  }

  // Places: a coordinate only appears when the wire names the world it belongs to.
  if (memory.places.anchor.value === "") {
    await expect(panel.getByTestId("memory-places-scope")).toContainText("当前没有可用的服务器目标");
    await expect(panel.getByTestId("memory-places-counts")).toContainText("当前世界未命名");
  } else {
    const placeRows = panel.getByTestId("memory-places").getByRole("listitem");
    await expect(placeRows).toHaveCount(memory.places.records.length);
  }

  // Goal history: the anchor is printed as the wire reports it, and "no goal" is not silence.
  if (memory.goalAnchor.state === "not_configured") {
    await expect(panel.getByTestId("memory-goal-history-anchor")).toContainText("没有给出目标产物");
    await expect(panel.getByTestId("memory-goal-history-empty")).toContainText("没有目标产物");
  } else {
    await expect(panel.getByTestId("memory-goal-history-anchor")).toContainText(memory.goalAnchor.productId);
  }

  // Last session: the recorded phase and release state are the record's, not a summary.
  if (memory.lastSession.record !== null) {
    await expect(panel.getByTestId("memory-last-session-phase")).toContainText(
      memory.lastSession.record.last_recorded_phase,
    );
    await expect(panel.getByTestId("memory-last-session-release")).toContainText("输入释放：");
  } else {
    await expect(panel.getByTestId("memory-last-session-empty")).toBeVisible();
  }

  // Memory is a view: nothing on this page is a write partner.
  await expect(panel.getByRole("button")).toHaveCount(0);
  expect(writes).toEqual([]);
  await panel.screenshot({ path: testInfo.outputPath("memory-real-ledger.png") });
});
