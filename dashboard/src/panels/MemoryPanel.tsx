import type { KinReadAdapter } from "../domain/adapter";
import type {
  BeliefMemory,
  BeliefRecord,
  CommitmentMemory,
  CommitmentRecord,
  MemoryPacketStatus,
} from "../domain/model";
import { useMemoryRead } from "../hooks/useMemoryController";
import { Panel } from "../components/Panel";
import styles from "./memory.module.css";

const SOURCE_NOTE =
  "这一页是纯读：两包记忆都来自账本里的行，由 Core 的判定点写入，页面不提交、不控制会话，也不注入游戏输入。";

/**
 * The 记忆 page. It consumes `gateway/memory_read.py` through the adapter seam and renders the
 * two materialized memories exactly as their readers carry them: unfinished commitments with
 * their due hints and citing rows, and the Kin's current conclusions about named accounts with
 * the chat line each one was drawn from. Neither section is a summary, and neither is a claim
 * about the present — the page prints each packet's own reading rule and counts of what its
 * bound left out. An empty ledger reads as "no record yet" rather than as an empty mind, and a
 * failed read keeps the panel mounted with the named reason instead of painting a memory.
 *
 * There is no write control anywhere on this page. Commitments and beliefs are proposed by the
 * model and judged, recorded or refused by Core; a panel that offered to edit or delete them
 * would be a second writer the ledger's discipline does not have.
 */
export function MemoryPanel({
  adapter,
  nowMs,
}: {
  readonly adapter: KinReadAdapter;
  readonly nowMs: number;
}) {
  const { memory, failure, isLoading } = useMemoryRead(adapter);

  return (
    <Panel
      title="记忆 · 承诺与信念"
      note="显示 Kin 在会话之间带着什么：未完成的承诺，以及对说过话的账号留下的结论。两者都是历史记录，不是当前世界事实，也不是动作许可。"
      testId="panel-memory"
    >
      {isLoading && memory === null ? (
        <p className={styles.state} data-testid="memory-loading">
          正在读取记忆…
        </p>
      ) : null}

      {failure !== null && memory === null ? (
        <p className={styles.readFailure} data-testid="memory-read-failure">
          记忆读数失败（{failure.kind}）：{failure.message}
        </p>
      ) : null}

      {memory === null ? null : (
        <>
          <p className={styles.freshness} data-testid="memory-freshness">
            {memoryIsStale(memory.observedAt, memory.staleAfterMs, nowMs)
              ? `历史读数已陈旧（本次读取于 ${memory.observedAt}）：记录时间见各行，陈旧不改变记录本身。`
              : `历史读数（本次读取于 ${memory.observedAt}）：记录时间见各行，不是当前世界事实。`}
          </p>
          <p className={styles.caveat}>{SOURCE_NOTE}</p>

          <section className={styles.section} data-testid="memory-commitments">
            <h3 className={styles.sectionHead}>未完成承诺</h3>
            <p className={styles.rule} data-testid="memory-commitments-rule">
              承诺是 Kin 自己记下的打算，下次行动前要重新核对，不是当前事实或许可。
            </p>
            <PacketState
              packet={memory.commitments}
              kind="承诺"
              emptyTestId="memory-commitments-empty"
            />
            {memory.commitments.records.length > 0 ? (
              <ul className={styles.records}>
                {memory.commitments.records.map((record) => (
                  <CommitmentRow key={record.eventId} record={record} />
                ))}
              </ul>
            ) : null}
          </section>

          <section className={styles.section} data-testid="memory-beliefs">
            <h3 className={styles.sectionHead}>对人物的结论</h3>
            <p className={styles.rule} data-testid="memory-beliefs-rule">
              这些是 Kin 自己过去的判断，可能错，不是玩家证词、世界事实或许可。修订会留下新行，旧行不改写。
            </p>
            <PacketState packet={memory.beliefs} kind="人物结论" emptyTestId="memory-beliefs-empty" />
            {memory.beliefs.records.length > 0 ? (
              <ul className={styles.records}>
                {memory.beliefs.records.map((record) => (
                  <BeliefRow key={record.eventId} record={record} />
                ))}
              </ul>
            ) : null}
          </section>
        </>
      )}
    </Panel>
  );
}

export function memoryIsStale(observedAt: string, staleAfterMs: number, nowMs: number): boolean {
  const at = Date.parse(observedAt);
  if (Number.isNaN(at)) return true;
  return nowMs - at > staleAfterMs;
}

/** Why a packet has no rows, said differently for an empty ledger and a ledger it could not open. */
export function emptyText(kind: "承诺" | "人物结论", status: MemoryPacketStatus): string {
  switch (status) {
    case "found":
      return "";
    case "not_retrieved":
      return kind === "承诺"
        ? "账本里还没有可读的承诺记录。这是历史读数，不代表 Kin 现在没有新目标。"
        : "账本里还没有可读的人物结论。这是历史读数，不代表 Kin 对谁都没有判断。";
    case "ledger_missing":
      return `账本文件不存在，读不到${kind}记录。这不等于没有记录。`;
    case "ledger_unavailable":
      return `账本打不开，读不到${kind}记录。这不等于没有记录。`;
  }
}

export function statusLabel(status: MemoryPacketStatus): string {
  switch (status) {
    case "found":
      return "读到了记录";
    case "not_retrieved":
      return "还没有记录";
    case "ledger_missing":
      return "账本不存在";
    case "ledger_unavailable":
      return "账本不可读";
  }
}

/**
 * The state line every packet prints before its rows: the status in words, the bound it
 * applied, and the counts of what the bound left out or skipped. A packet with rows still
 * prints the counts, so a partial window never reads as the whole story.
 */
function PacketState({
  packet,
  kind,
  emptyTestId,
}: {
  readonly packet: CommitmentMemory | BeliefMemory;
  readonly kind: "承诺" | "人物结论";
  readonly emptyTestId: string;
}) {
  const counts = [`带出 ${packet.records.length} 条，包的上限 ${packet.recordLimit} 条`];
  if (packet.recordsOmittedWithinScan > 0) {
    counts.push(`窗口内另有 ${packet.recordsOmittedWithinScan} 条未带入`);
  }
  if (packet.skippedUnreadable > 0) {
    counts.push(`跳过 ${packet.skippedUnreadable} 条不可读的行`);
  }
  const empty = packet.records.length === 0;
  return (
    <>
      <p className={styles.counts} data-testid={`${emptyTestId}-counts`}>
        {statusLabel(packet.status)}：{counts.join("；")}。
      </p>
      {empty ? (
        <p className={styles.empty} data-testid={emptyTestId}>
          {emptyText(kind, packet.status)}
        </p>
      ) : null}
    </>
  );
}

function CommitmentRow({ record }: { readonly record: CommitmentRecord }) {
  return (
    <li className={styles.record} data-testid={`memory-commitment-${record.eventId}`}>
      <p className={styles.recordText}>{record.text}</p>
      <p className={styles.meta}>
        {record.due === "" ? "期限：未记" : `期限：${record.due}`} · 依据 {record.evidenceRef} · 记录于{" "}
        {record.observedAtUtc} · {record.trustClass}
      </p>
    </li>
  );
}

function BeliefRow({ record }: { readonly record: BeliefRecord }) {
  return (
    <li className={styles.record} data-testid={`memory-belief-${record.eventId}`}>
      <p className={styles.subject}>
        关于 <code>{record.subject}</code>
      </p>
      <p className={styles.recordText}>{record.statement}</p>
      <p className={styles.meta}>
        依据 {record.evidenceRef} · 记录于 {record.observedAtUtc} · {record.trustClass}
      </p>
    </li>
  );
}
