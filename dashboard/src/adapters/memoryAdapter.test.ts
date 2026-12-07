import { describe, expect, it } from "vitest";
import { decodeMemoryPayload, MEMORY_ENDPOINTS } from "./gatewayAdapter";
import { MEMORY_SCHEMA_VERSION } from "../domain/model";

/**
 * The memory read is the one surface where recorded intentions and the Kin's
 * conclusions about people reach a panel. Its decoder is the single seam both
 * adapters feed bytes through, and the honesty it must keep is the packets'
 * own: every packet stays labeled `historical` with the rule that says how to
 * read it, a row carries only the judging writer's trust labels, and a packet
 * cannot carry more rows than its own stated bound. A byte that breaks any of
 * those is a whole-document mismatch, because a panel showing memory as current
 * fact or as player testimony would be exactly the lie this read exists to
 * avoid.
 */

function commitment(over: Record<string, unknown>): Record<string, unknown> {
  return {
    event_id: "event-commitment-1",
    event_position: 7,
    run_id: "run-a",
    observed_at_utc: "2026-12-06T00:00:00+00:00",
    source: "CORE",
    trust_class: "MODEL_SUGGESTED",
    text: "把一叠橡木板带给 Alex",
    due: "下次见面",
    evidence_ref: "event-line-1",
    observation_ref: "tick=650;generation=3",
    ...over,
  };
}

function belief(over: Record<string, unknown>): Record<string, unknown> {
  return {
    event_id: "event-belief-1",
    event_position: 8,
    run_id: "run-a",
    observed_at_utc: "2026-12-06T00:00:00+00:00",
    source: "CORE",
    trust_class: "MODEL_SUGGESTED",
    subject: "key-alex",
    statement: "Alex 说话算话",
    evidence_ref: "event-line-1",
    observation_ref: "tick=650;generation=3",
    ...over,
  };
}

function place(over: Record<string, unknown>): Record<string, unknown> {
  return {
    event_id: "event-place-1",
    event_position: 9,
    run_id: "run-a",
    observed_at_utc: "2026-12-06T00:00:00+00:00",
    source: "CORE",
    trust_class: "CORE",
    skill: "break_seen_block",
    result: "CONFIRMED",
    place: { x: 3, y: 64, z: -2 },
    server_profile_id: "dashboard-server-0123456789abcdef",
    ...over,
  };
}

function commitments(over: Record<string, unknown>): Record<string, unknown> {
  return {
    retriever_version: "commitments-v2",
    status: "found",
    freshness: "historical",
    reading_rule: "remembered_intent_revalidate",
    scan_limit: 64,
    record_limit: 8,
    records_omitted_within_scan: 0,
    skipped_unreadable: 0,
    records: [commitment({})],
    ...over,
  };
}

function beliefs(over: Record<string, unknown>): Record<string, unknown> {
  return {
    retriever_version: "beliefs-overview-v1",
    status: "found",
    freshness: "historical",
    reading_rule: "kin_conclusion_not_world_fact",
    scan_limit: 64,
    record_limit: 8,
    records_omitted_within_scan: 0,
    skipped_unreadable: 0,
    records: [belief({})],
    ...over,
  };
}

function places(over: Record<string, unknown>): Record<string, unknown> {
  return {
    retriever_version: "place-history-v1",
    status: "found",
    freshness: "historical",
    current_world_applicability: "same_profile",
    world_identity: "unconfirmed",
    world_identity_reason: "profile_is_not_a_save_key",
    anchor: { kind: "world_scope", value: "dashboard-server-0123456789abcdef" },
    scan_limit: 128,
    record_limit: 6,
    records_omitted_within_scan: 0,
    records_from_other_worlds: 0,
    records_without_world: 0,
    skipped_unreadable: 0,
    records: [place({})],
    ...over,
  };
}

function lastSessionRecord(over: Record<string, unknown>): Record<string, unknown> {
  return {
    event_id: "event-session-1",
    event_position: 10,
    run_id: "run-a",
    session_id: "session-a",
    observed_at_utc: "2026-12-06T00:00:00+00:00",
    source: "CORE",
    trust_class: "CORE",
    last_recorded_phase: "STOPPED",
    input_release: "released_recorded",
    server_profile_id: "dashboard-server-0123456789abcdef",
    ...over,
  };
}

function lastSession(over: Record<string, unknown>): Record<string, unknown> {
  return {
    retriever_version: "last-session-v1",
    status: "found",
    freshness: "historical",
    current_world_applicability: "same_profile",
    world_identity: "unconfirmed",
    world_identity_reason: "profile_is_not_a_save_key",
    world_facts: "not_retrieved",
    record: lastSessionRecord({}),
    ...over,
  };
}

function goalHistoryRecord(over: Record<string, unknown>): Record<string, unknown> {
  return {
    event_id: "event-step-1",
    event_position: 11,
    run_id: "run-a",
    observed_at_utc: "2026-12-06T00:00:00+00:00",
    source: "CORE",
    trust_class: "CORE",
    skill: "craft_take_result",
    result: "CONFIRMED",
    reason: "",
    product_id: "minecraft:wooden_pickaxe",
    association: "product",
    survival_phase: "hungry",
    ...over,
  };
}

function goalHistory(over: Record<string, unknown>): Record<string, unknown> {
  return {
    retriever_version: "goal-history-v1",
    status: "found",
    freshness: "historical",
    current_world_applicability: "unknown",
    anchor: { kind: "goal_scope", value: "minecraft:wooden_pickaxe" },
    scan_limit: 64,
    record_limit: 8,
    records_omitted_within_scan: 0,
    skipped_unreadable: 0,
    records: [goalHistoryRecord({})],
    ...over,
  };
}

function goalAnchor(over: Record<string, unknown>): Record<string, unknown> {
  return {
    kind: "launch_goal",
    state: "configured",
    productId: "minecraft:wooden_pickaxe",
    source: "config",
    ...over,
  };
}

function doc(over: Record<string, unknown>): Record<string, unknown> {
  return {
    schemaVersion: MEMORY_SCHEMA_VERSION,
    observedAt: "2026-12-06T00:00:00+00:00",
    staleAfterMs: 8_000,
    commitments: commitments({}),
    beliefs: beliefs({}),
    places: places({}),
    goalAnchor: goalAnchor({}),
    goalHistory: goalHistory({}),
    lastSession: lastSession({}),
    activeRunExcluded: false,
    ...over,
  };
}

describe("decodeMemoryPayload：整份解码", () => {
  it("接住两种记忆，snake→camel 只在解码器发生，各自的阅读规则保留", () => {
    const decoded = decodeMemoryPayload(doc({}));
    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    expect(decoded.memory.observedAt).toBe("2026-12-06T00:00:00+00:00");
    expect(decoded.memory.staleAfterMs).toBe(8_000);

    expect(decoded.memory.commitments.retrieverVersion).toBe("commitments-v2");
    expect(decoded.memory.commitments.status).toBe("found");
    expect(decoded.memory.commitments.freshness).toBe("historical");
    expect(decoded.memory.commitments.readingRule).toBe("remembered_intent_revalidate");
    const intent = decoded.memory.commitments.records[0];
    if (intent === undefined) throw new Error("解码结果应含一条承诺");
    expect(intent.text).toBe("把一叠橡木板带给 Alex");
    expect(intent.due).toBe("下次见面");
    expect(intent.eventPosition).toBe(7);
    expect(intent.trustClass).toBe("MODEL_SUGGESTED");

    expect(decoded.memory.beliefs.retrieverVersion).toBe("beliefs-overview-v1");
    expect(decoded.memory.beliefs.readingRule).toBe("kin_conclusion_not_world_fact");
    const conclusion = decoded.memory.beliefs.records[0];
    if (conclusion === undefined) throw new Error("解码结果应含一条信念");
    expect(conclusion.subject).toBe("key-alex");
    expect(conclusion.statement).toBe("Alex 说话算话");
    expect(conclusion.evidenceRef).toBe("event-line-1");
  });

  it("运行记录为空读作 not_retrieved，与「读不到」和「找到了」是三个状态", () => {
    const decoded = decodeMemoryPayload(
      doc({
        commitments: commitments({ status: "not_retrieved", records: [] }),
        beliefs: beliefs({ status: "not_retrieved", records: [] }),
      }),
    );
    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    expect(decoded.memory.commitments.status).toBe("not_retrieved");
    expect(decoded.memory.commitments.records).toEqual([]);
    expect(decoded.memory.beliefs.status).toBe("not_retrieved");
    expect(decoded.memory.beliefs.records).toEqual([]);
  });

  it("schemaVersion 不符整份拒解", () => {
    const decoded = decodeMemoryPayload(doc({ schemaVersion: "kin-dashboard-memory/9.9.9" }));
    expect(decoded.ok).toBe(false);
  });

  it("记忆必须是 historical：把读到的行说成当前事实整份拒解", () => {
    const decoded = decodeMemoryPayload(
      doc({ beliefs: beliefs({ freshness: "current" }) }),
    );
    expect(decoded.ok).toBe(false);
    if (decoded.ok) return;
    expect(decoded.issues.join("；")).toContain("freshness");
  });

  it("阅读规则必须是这个包自己的那条，换成世界事实整份拒解", () => {
    const decoded = decodeMemoryPayload(
      doc({ beliefs: beliefs({ reading_rule: "world_fact" }) }),
    );
    expect(decoded.ok).toBe(false);
    if (decoded.ok) return;
    expect(decoded.issues.join("；")).toContain("reading_rule");
  });

  it("来源与信任标签不许升级：玩家聊天或被过滤的桥数据不得当作 Kins 的结论", () => {
    const decoded = decodeMemoryPayload(
      doc({ beliefs: beliefs({ records: [belief({ trust_class: "PLAYER_CHAT" })] }) }),
    );
    expect(decoded.ok).toBe(false);
    if (decoded.ok) return;
    expect(decoded.issues.join("；")).toContain("trust_class");

    const foreign = decodeMemoryPayload(
      doc({ beliefs: beliefs({ records: [belief({ source: "BRIDGE" })] }) }),
    );
    expect(foreign.ok).toBe(false);
  });

  it("行里出现别处含义的字段整份拒解，不把权限之类的东西混进记忆", () => {
    const decoded = decodeMemoryPayload(
      doc({ beliefs: beliefs({ records: [belief({ permission: "move" })] }) }),
    );
    expect(decoded.ok).toBe(false);
  });

  it("状态未知整份拒解，面板不猜这个包能不能读", () => {
    const decoded = decodeMemoryPayload(
      doc({ commitments: commitments({ status: "probably" }) }),
    );
    expect(decoded.ok).toBe(false);
  });

  it("记录条数不得超过这个包自己声明的上限", () => {
    const decoded = decodeMemoryPayload(
      doc({ beliefs: beliefs({ record_limit: 1, records: [belief({}), belief({ event_id: "event-belief-2" })] }) }),
    );
    expect(decoded.ok).toBe(false);
    if (decoded.ok) return;
    expect(decoded.issues.join("；")).toContain("record_limit");
  });

  it("地点包保留世界范围与「档案不是存档键」的说明，坐标逐轴带出", () => {
    const decoded = decodeMemoryPayload(doc({}));
    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;

    const packet = decoded.memory.places;
    if (!("value" in packet)) throw new Error("地点包应可读");
    expect(packet.value.retrieverVersion).toBe("place-history-v1");
    expect(packet.value.status).toBe("found");
    expect(packet.value.freshness).toBe("historical");
    expect(packet.value.anchor).toEqual({
      kind: "world_scope",
      value: "dashboard-server-0123456789abcdef",
    });
    expect(packet.value.worldIdentity).toBe("unconfirmed");
    expect(packet.value.worldIdentityReason).toBe("profile_is_not_a_save_key");
    const record = packet.value.records[0];
    if (record === undefined) throw new Error("地点包应含一条地点");
    expect(record.place).toEqual({ x: 3, y: 64, z: -2 });
    expect(record.skill).toBe("break_seen_block");
    expect(record.result).toBe("CONFIRMED");
    expect(record.serverProfileId).toBe("dashboard-server-0123456789abcdef");
  });

  it("旧版 Gateway 的字节没有地点包时给出具名缺口，不把缺席当成没有地点", () => {
    const older = doc({});
    delete older.places;

    const decoded = decodeMemoryPayload(older);

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.places;
    expect("gap" in packet).toBe(true);
    if (!("gap" in packet)) return;
    expect(packet.gap.status).toBe("not_wired");
    expect(packet.gap.reason).toContain("未携带地点");
  });

  it("没有当前世界时地点包只能为空，坐标不许出现", () => {
    const decoded = decodeMemoryPayload(
      doc({
        places: places({
          status: "world_unknown",
          current_world_applicability: "unknown",
          world_identity: "unknown",
          world_identity_reason: "current_profile_unnamed",
          anchor: { kind: "world_scope", value: "" },
          records: [],
        }),
      }),
    );

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.places;
    if (!("value" in packet)) throw new Error("地点包应可读");
    expect(packet.value.status).toBe("world_unknown");
    expect(packet.value.records).toEqual([]);
    expect(packet.value.anchor.value).toBe("");
  });

  it("世界未命名却声称有世界身份，或带着坐标，整份拒解", () => {
    const contradictory = decodeMemoryPayload(
      doc({
        places: places({
          status: "world_unknown",
          current_world_applicability: "same_profile",
          world_identity: "unconfirmed",
          world_identity_reason: "profile_is_not_a_save_key",
          anchor: { kind: "world_scope", value: "" },
          records: [],
        }),
      }),
    );
    expect(contradictory.ok).toBe(false);

    const withRows = decodeMemoryPayload(
      doc({
        places: places({
          status: "world_unknown",
          current_world_applicability: "unknown",
          world_identity: "unknown",
          world_identity_reason: "current_profile_unnamed",
          anchor: { kind: "world_scope", value: "" },
        }),
      }),
    );
    expect(withRows.ok).toBe(false);
  });

  it("坐标超出可走范围、不是整数或是布尔值，整份拒解", () => {
    for (const bad of [
      { x: 40_000_000, y: 64, z: 0 },
      { x: 3.5, y: 64, z: 0 },
      { x: 3, y: 64, z: true },
    ]) {
      const decoded = decodeMemoryPayload(
        doc({ places: places({ records: [place({ place: bad })] }) }),
      );
      expect(decoded.ok).toBe(false);
    }
  });

  it("地点行只接受 Core 自己的标签，桥或玩家来源不得混入", () => {
    const decoded = decodeMemoryPayload(
      doc({ places: places({ records: [place({ trust_class: "BRIDGE_FILTERED" })] }) }),
    );
    expect(decoded.ok).toBe(false);
  });

  it("上次会话带出最后阶段、输入释放与档案比较，并标明是否排除了活动运行", () => {
    const decoded = decodeMemoryPayload(doc({ activeRunExcluded: true }));

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.lastSession;
    if (!("value" in packet)) throw new Error("上次会话包应可读");
    expect(packet.value.retrieverVersion).toBe("last-session-v1");
    expect(packet.value.status).toBe("found");
    expect(packet.value.freshness).toBe("historical");
    expect(packet.value.currentWorldApplicability).toBe("same_profile");
    expect(packet.value.worldIdentity).toBe("unconfirmed");
    expect(packet.value.worldIdentityReason).toBe("profile_is_not_a_save_key");
    expect(packet.value.worldFacts).toBe("not_retrieved");
    const record = packet.value.record;
    if (record === null) throw new Error("found 包必须带记录");
    expect(record.lastRecordedPhase).toBe("STOPPED");
    expect(record.inputRelease).toBe("released_recorded");
    expect(record.serverProfileId).toBe("dashboard-server-0123456789abcdef");
    expect(record.runId).toBe("run-a");
    expect(decoded.memory.activeRunExcluded).toBe(true);
  });

  it("上次会话有记录但当前档案未命名：比较结果保持 unknown，不判为坏数据", () => {
    const unnamed = lastSession({
      current_world_applicability: "unknown",
      world_identity: "unknown",
      world_identity_reason: "current_profile_unnamed",
    });
    const decoded = decodeMemoryPayload(doc({ lastSession: unnamed }));
    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.lastSession;
    if (!("value" in packet)) throw new Error("上次会话包应可读");
    expect(packet.value.currentWorldApplicability).toBe("unknown");
    expect(packet.value.worldIdentityReason).toBe("current_profile_unnamed");
    expect(packet.value.record?.lastRecordedPhase).toBe("STOPPED");

    // 档案未命名之外，有记录的包仍必须写明比较结果。
    const unexplained = decodeMemoryPayload(doc({
      lastSession: lastSession({ current_world_applicability: "unknown" }),
    }));
    expect(unexplained.ok).toBe(false);
  });

  it("旧版 Gateway 没有上次会话成员时给具名缺口，不把缺席读成没有会话", () => {
    const older = doc({});
    delete older.lastSession;
    delete older.activeRunExcluded;

    const decoded = decodeMemoryPayload(older);

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.lastSession;
    expect("gap" in packet).toBe(true);
    if (!("gap" in packet)) return;
    expect(packet.gap.status).toBe("not_wired");
    expect(packet.gap.reason).toContain("未携带上次会话");
    // 旧字节没有排除标记；不能把它读成“排除了活动运行”。
    expect(decoded.memory.activeRunExcluded).toBe(false);
  });

  it("上次会话的未知状态、未知阶段、未知释放词或不带时区的时刻整份拒解", () => {
    const cases: Array<Record<string, unknown>> = [
      lastSession({ status: "done" }),
      lastSession({ record: lastSessionRecord({ last_recorded_phase: "PAUSED" }) }),
      lastSession({ record: lastSessionRecord({ input_release: "released" }) }),
      lastSession({ record: lastSessionRecord({ observed_at_utc: "2026-12-06T00:00:00" }) }),
      lastSession({ world_facts: "current" }),
    ];
    for (const packet of cases) {
      expect(decodeMemoryPayload(doc({ lastSession: packet })).ok).toBe(false);
    }
  });

  it("found 必须带记录，非 found 不得带记录", () => {
    expect(decodeMemoryPayload(doc({ lastSession: lastSession({ record: null }) })).ok).toBe(false);
    expect(
      decodeMemoryPayload(
        doc({ lastSession: lastSession({ status: "not_retrieved" }) }),
      ).ok,
    ).toBe(false);
  });

  it("上次会话行的写者与信任标签必须是 CORE", () => {
    for (const record of [
      lastSessionRecord({ source: "BRIDGE" }),
      lastSessionRecord({ trust_class: "MODEL_SUGGESTED" }),
    ]) {
      expect(decodeMemoryPayload(doc({ lastSession: lastSession({ record }) })).ok).toBe(false);
    }
  });

  it("排除标记只接受布尔值", () => {
    expect(decodeMemoryPayload(doc({ activeRunExcluded: "yes" })).ok).toBe(false);
  });

  it("目标历史按启动目标的产物锚定，带出关联事实与读取计数", () => {
    const decoded = decodeMemoryPayload(doc({}));

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const anchor = decoded.memory.goalAnchor;
    if (!("value" in anchor)) throw new Error("目标锚点应可读");
    expect(anchor.value).toEqual({
      kind: "launch_goal",
      state: "configured",
      productId: "minecraft:wooden_pickaxe",
      source: "config",
    });
    const packet = decoded.memory.goalHistory;
    if (!("value" in packet)) throw new Error("目标历史应可读");
    expect(packet.value.retrieverVersion).toBe("goal-history-v1");
    expect(packet.value.status).toBe("found");
    expect(packet.value.freshness).toBe("historical");
    expect(packet.value.currentWorldApplicability).toBe("unknown");
    expect(packet.value.anchor).toEqual({
      kind: "goal_scope",
      value: "minecraft:wooden_pickaxe",
    });
    expect(packet.value.scanLimit).toBe(64);
    expect(packet.value.recordLimit).toBe(8);
    const row = packet.value.records[0];
    if (row === undefined) throw new Error("found 包应含一行");
    expect(row.association).toBe("product");
    expect(row.skill).toBe("craft_take_result");
    expect(row.result).toBe("CONFIRMED");
    expect(row.trustClass).toBe("CORE");
    expect(row.observedAtUtc).toBe("2026-12-06T00:00:00+00:00");
    expect(row.survivalPhase).toBe("hungry");
  });

  it("决策时处境缺席的旧行读成未记录，不当成当时身体稳定", () => {
    const older = doc({});
    const history = older.goalHistory as Record<string, unknown>;
    const records = history.records as Record<string, unknown>[];
    delete records[0]!.survival_phase;

    const decoded = decodeMemoryPayload(older);

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.goalHistory;
    if (!("value" in packet)) throw new Error("目标历史应可读");
    expect(packet.value.records[0]?.survivalPhase).toBeNull();
  });

  it("决策时处境为空串表示这一步没有决策读数，不是缺字段", () => {
    const decoded = decodeMemoryPayload(
      doc({ goalHistory: goalHistory({ records: [goalHistoryRecord({ survival_phase: "" })] }) }),
    );

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const packet = decoded.memory.goalHistory;
    if (!("value" in packet)) throw new Error("目标历史应可读");
    expect(packet.value.records[0]?.survivalPhase).toBe("");
  });

  it("决策时处境类型不符或超长时拒绝整份读数", () => {
    for (const phase of [7, "x".repeat(33)]) {
      expect(
        decodeMemoryPayload(
          doc({ goalHistory: goalHistory({ records: [goalHistoryRecord({ survival_phase: phase })] }) }),
        ).ok,
      ).toBe(false);
    }
  });

  it("旧版 Gateway 没有目标历史时两个成员都给具名缺口，不把缺席读成没试过", () => {
    const older = doc({});
    delete older.goalAnchor;
    delete older.goalHistory;

    const decoded = decodeMemoryPayload(older);

    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    for (const field of [decoded.memory.goalAnchor, decoded.memory.goalHistory]) {
      expect("gap" in field).toBe(true);
      if (!("gap" in field)) continue;
      expect(field.gap.status).toBe("not_wired");
      expect(field.gap.reason).toContain("目标历史");
    }
    expect(decoded.memory.activeRunExcluded).toBe(false);
  });

  it("目标锚点与目标历史必须同时存在，缺一个就是契约不符", () => {
    const onlyAnchor = doc({});
    delete onlyAnchor.goalHistory;
    expect(decodeMemoryPayload(onlyAnchor).ok).toBe(false);

    const onlyHistory = doc({});
    delete onlyHistory.goalAnchor;
    expect(decodeMemoryPayload(onlyHistory).ok).toBe(false);
  });

  it("没有目标或目标设置读不出来时，锚点为空且历史是 no_anchor", () => {
    for (const state of ["not_configured", "unreadable"]) {
      const decoded = decodeMemoryPayload(
        doc({
          goalAnchor: goalAnchor({ state, productId: "", source: "none" }),
          goalHistory: goalHistory({
            status: "no_anchor",
            anchor: { kind: "goal_scope", value: "" },
            records: [],
          }),
        }),
      );
      expect(decoded.ok).toBe(true);
    }
    // 有产物锚点却读成 no_anchor，或没配置却带了产物，都是契约不符。
    expect(
      decodeMemoryPayload(
        doc({
          goalHistory: goalHistory({
            status: "no_anchor",
            anchor: { kind: "goal_scope", value: "" },
            records: [],
          }),
        }),
      ).ok,
    ).toBe(false);
    // 没配置却带了产物：契约不符。
    expect(decodeMemoryPayload(doc({ goalAnchor: goalAnchor({ state: "not_configured" }) })).ok).toBe(
      false,
    );
  });

  it("锚点记录产物来自启动环境还是保存设置", () => {
    const decoded = decodeMemoryPayload(
      doc({
        goalAnchor: goalAnchor({ source: "environment" }),
      }),
    );
    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    const anchor = decoded.memory.goalAnchor;
    if (!("value" in anchor)) throw new Error("目标锚点应可读");
    expect(anchor.value.source).toBe("environment");
  });

  it("锚点来源与状态必须一致，未知来源或缺来源都整份拒解", () => {
    const cases: Array<Record<string, unknown>> = [
      goalAnchor({ source: "shell" }),
      goalAnchor({ source: "none" }),
      goalAnchor({ state: "not_configured", productId: "", source: "config" }),
      goalAnchor({ state: "unreadable", productId: "", source: "environment" }),
    ];
    for (const anchor of cases) {
      expect(decodeMemoryPayload(doc({ goalAnchor: anchor })).ok).toBe(false);
    }
    const missing = goalAnchor({});
    delete missing.source;
    expect(decodeMemoryPayload(doc({ goalAnchor: missing })).ok).toBe(false);
  });

  it("目标历史的锚点必须与启动目标的产物一致", () => {
    expect(
      decodeMemoryPayload(
        doc({ goalHistory: goalHistory({ anchor: { kind: "goal_scope", value: "minecraft:stick" } }) }),
      ).ok,
    ).toBe(false);
  });

  it("目标历史的未知状态、未知关联、未知来源或不带时区的时刻整份拒解", () => {
    const cases: Array<Record<string, unknown>> = [
      goalHistory({ status: "done" }),
      goalHistory({ records: [goalHistoryRecord({ association: "guess" })] }),
      goalHistory({ records: [goalHistoryRecord({ source: "BRIDGE" })] }),
      goalHistory({ records: [goalHistoryRecord({ trust_class: "MODEL_SUGGESTED" })] }),
      goalHistory({ records: [goalHistoryRecord({ observed_at_utc: "2026-12-06T00:00:00" })] }),
      goalHistory({ current_world_applicability: "same_profile" }),
    ];
    for (const packet of cases) {
      expect(decodeMemoryPayload(doc({ goalHistory: packet })).ok).toBe(false);
    }
  });

  it("found 必须带记录，非 found 不得带记录", () => {
    expect(decodeMemoryPayload(doc({ goalHistory: goalHistory({ records: [] }) })).ok).toBe(false);
    expect(
      decodeMemoryPayload(doc({ goalHistory: goalHistory({ status: "not_retrieved" }) })).ok,
    ).toBe(false);
  });

  it("导线上的 csrfToken 不进模型，也不进 DOM 可达的字段", () => {
    const decoded = decodeMemoryPayload(
      doc({ csrfToken: "a-live-csrf-token" }),
    );
    expect(decoded.ok).toBe(true);
    if (!decoded.ok) return;
    expect(JSON.stringify(decoded.memory)).not.toContain("csrf");
  });

  it("端点固定为 Gateway 的记忆只读路径", () => {
    expect(MEMORY_ENDPOINTS.memory).toBe("/api/v1/dashboard/memory");
  });
});
