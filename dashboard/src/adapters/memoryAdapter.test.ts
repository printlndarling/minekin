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

function doc(over: Record<string, unknown>): Record<string, unknown> {
  return {
    schemaVersion: MEMORY_SCHEMA_VERSION,
    observedAt: "2026-12-06T00:00:00+00:00",
    staleAfterMs: 8_000,
    commitments: commitments({}),
    beliefs: beliefs({}),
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

  it("台账为空读作 not_retrieved，与「读不到」和「找到了」是三个状态", () => {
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
