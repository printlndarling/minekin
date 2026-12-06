import type { KinReadAdapter } from "../domain/adapter";
import type {
  BeliefMemory,
  BeliefRecord,
  CommitmentMemory,
  CommitmentRecord,
  InputRelease,
  LastSessionMemory,
  LastSessionStatus,
  MemoryPacketStatus,
  PlaceMemory,
  PlacePacketStatus,
  PlaceRecord,
  RecordedSessionPhase,
} from "../domain/model";
import { useMemoryRead } from "../hooks/useMemoryController";
import { Panel } from "../components/Panel";
import styles from "./memory.module.css";

const SOURCE_NOTE =
  "这一页是纯读：三包记忆都来自账本里的行，由 Core 的判定点写入，页面不提交、不控制会话，也不注入游戏输入。";

/**
 * The 记忆 page. It consumes `gateway/memory_read.py` through the adapter seam and renders the
 * materialized memories exactly as their readers carry them: unfinished commitments with their
 * due hints and citing rows, the Kin's current conclusions about named accounts with the chat
 * line each one was drawn from, and the places earlier steps concluded at with their world
 * scope. No section is a summary, and none is a claim about the present — the page prints each
 * packet's own reading rule or scope and the counts of what its bound left out. An empty ledger
 * reads as "no record yet" rather than as an empty mind, and a failed read keeps the panel
 * mounted with the named reason instead of painting a memory.
 *
 * There is no write control anywhere on this page. Commitments and beliefs are proposed by the
 * model and judged, recorded or refused by Core; places are written by the step that concluded.
 * A panel that offered to edit or delete any of them would be a second writer the ledger's
 * discipline does not have.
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
      title="记忆 · 承诺、信念与地点"
      note="显示 Kin 在会话之间带着什么：未完成的承诺、对说过话的账号留下的结论、过去在哪些方块位置结束过步骤，以及上一次会话写下的最后阶段。四者都是历史记录，不是当前世界事实，也不是动作许可。"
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

          <section className={styles.section} data-testid="memory-places">
            <h3 className={styles.sectionHead}>去过的地点</h3>
            <p className={styles.rule} data-testid="memory-places-rule">
              这些是 Kin 过去的步骤在哪个方块位置得出结论的记录，来自账本；它们是历史读数，不是 Kin 当前的位置，也不表示那里现在还有什么。
            </p>
            {"gap" in memory.places ? (
              <p className={styles.empty} data-testid="memory-places-gap">
                {memory.places.gap.reason}
              </p>
            ) : (
              <PlacesSection packet={memory.places.value} />
            )}
          </section>

          <section className={styles.section} data-testid="memory-last-session">
            <h3 className={styles.sectionHead}>上次会话</h3>
            <p className={styles.rule} data-testid="memory-last-session-rule">
              这是账本里最近一次会话在结束前写下的最后阶段和输入释放事实。它是历史读数，不是当前会话状态，也不是继续动作的许可。
            </p>
            {"gap" in memory.lastSession ? (
              <p className={styles.empty} data-testid="memory-last-session-gap">
                {memory.lastSession.gap.reason}
              </p>
            ) : (
              <LastSessionSection
                packet={memory.lastSession.value}
                activeRunExcluded={memory.lastSessionActiveRunExcluded}
              />
            )}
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

/**
 * The place packet, printed with the two limits a coordinate needs: the saved target's profile
 * name is the whole scope, and that name cannot distinguish two saves behind one target. The
 * counts are the reader's own, including rows from other targets and rows whose run named none.
 */
function PlacesSection({ packet }: { readonly packet: PlaceMemory }) {
  const counts = [`带出 ${packet.records.length} 条，包的上限 ${packet.recordLimit} 条`];
  if (packet.recordsOmittedWithinScan > 0) {
    counts.push(`窗口内另有 ${packet.recordsOmittedWithinScan} 条未带入`);
  }
  if (packet.recordsFromOtherWorlds > 0) {
    counts.push(`另有 ${packet.recordsFromOtherWorlds} 条来自别的服务器目标`);
  }
  if (packet.recordsWithoutWorld > 0) {
    counts.push(`跳过 ${packet.recordsWithoutWorld} 条没有记下世界的行`);
  }
  if (packet.skippedUnreadable > 0) {
    counts.push(`跳过 ${packet.skippedUnreadable} 条不可读的行`);
  }
  return (
    <>
      <p className={styles.rule} data-testid="memory-places-scope">
        {packet.anchor.value === "" ? (
          "当前没有可用的服务器目标，无法判断旧坐标属于哪个世界，所以一条坐标也不显示。"
        ) : (
          <>
            {"范围：当前保存的服务器目标（档案名 "}
            <code>{packet.anchor.value}</code>
            {"）。同一个档案只说明连的是同一个目标，不能说明是同一个存档；账本里没有能区分同一目标背后两个存档的事实。"}
          </>
        )}
      </p>
      <p className={styles.counts} data-testid="memory-places-counts">
        {placeStatusLabel(packet.status)}：{counts.join("；")}。
      </p>
      {packet.records.length === 0 ? (
        <p className={styles.empty} data-testid="memory-places-empty">
          {emptyPlaceText(packet.status)}
        </p>
      ) : (
        <ul className={styles.records}>
          {packet.records.map((record) => (
            <PlaceRow key={record.eventId} record={record} />
          ))}
        </ul>
      )}
    </>
  );
}

export function placeStatusLabel(status: PlacePacketStatus): string {
  switch (status) {
    case "found":
      return "读到了记录";
    case "not_retrieved":
      return "还没有记录";
    case "world_unknown":
      return "当前世界未命名";
    case "ledger_missing":
      return "账本不存在";
    case "ledger_unavailable":
      return "账本不可读";
  }
}

export function emptyPlaceText(status: PlacePacketStatus): string {
  switch (status) {
    case "found":
      return "";
    case "not_retrieved":
      return "账本里还没有这个服务器目标下的地点记录。这是历史读数，不代表 Kin 没去过别处。";
    case "world_unknown":
      return "当前没有可用的服务器目标，读不到属于它的地点；这不等于 Kin 没去过任何地方。";
    case "ledger_missing":
      return "账本文件不存在，读不到地点记录。这不等于没有记录。";
    case "ledger_unavailable":
      return "账本打不开，读不到地点记录。这不等于没有记录。";
  }
}

export function lastSessionStatusLabel(status: LastSessionStatus): string {
  switch (status) {
    case "found":
      return "读到了记录";
    case "not_retrieved":
      return "账本里还没有会话记录";
    case "invalid_record":
      return "会话记录不可读";
    case "ledger_missing":
      return "账本不存在";
    case "ledger_unavailable":
      return "账本不可读";
  }
}

export function lastSessionEmptyText(status: LastSessionStatus): string {
  switch (status) {
    case "found":
      return "";
    case "not_retrieved":
      return "账本里还没有可读的会话记录。这不等于 Kin 没有启动过会话。";
    case "invalid_record":
      return "账本里有会话记录，但这一条连字段或摘要校验都过不了，不补造阶段或释放状态。";
    case "ledger_missing":
      return "账本文件不存在，读不到会话记录。这不等于没有记录。";
    case "ledger_unavailable":
      return "账本打不开，读不到会话记录。这不等于没有记录。";
  }
}

export function sessionPhaseLabel(phase: RecordedSessionPhase): string {
  switch (phase) {
    case "STOPPED":
      return "已停止";
    case "PREPARING":
      return "准备中";
    case "STARTING_CLIENT":
      return "正在启动客户端";
    case "WAITING_BRIDGE":
      return "等待客户端连接";
    case "HANDSHAKING":
      return "握手";
    case "READY_MENU":
      return "菜单就绪";
    case "CONNECTING":
      return "正在进入世界";
    case "JOINED_UNVERIFIED":
      return "已进入，未确认";
    case "PLAYABLE":
      return "可行动";
    case "STOPPING":
      return "正在停止";
    case "FAILED":
      return "失败";
  }
}

export function inputReleaseText(release: InputRelease): string {
  switch (release) {
    case "nothing_held":
      return "输入释放：这次运行没有授予过输入租约。";
    case "released_recorded":
      return "输入释放：账本记下了释放命令；客户端是否收到确认不在这条记录里。";
    case "not_released":
      return "输入释放：这次运行授予过输入租约，但没有记下释放；当时按住的键可能还按着。";
    case "unknown":
      return "输入释放：租约记录不完整，无法判断当时有没有按键被按住。";
  }
}

function lastSessionWorldText(packet: LastSessionMemory): string {
  const profile = packet.record?.serverProfileId ?? "";
  switch (packet.currentWorldApplicability) {
    case "same_profile":
      return `与当前保存的服务器目标使用同一档案（档案名 ${profile}）。`;
    case "different_profile":
      return `上次会话连接的是另一个服务器档案（档案名 ${profile}）。`;
    case "unknown":
      return profile === ""
        ? "这次会话没有记下服务器档案，无法与当前保存目标比较。"
        : `上次会话的档案名是 ${profile}，当前没有保存目标，无法比较。`;
  }
}

/**
 * The last session's lifecycle record. The active-run line exists because the read
 * subtracts the run an observed-live client belongs to; without it, a reader would
 * wonder why the newest run is missing. The record still prints its own phase and
 * release facts rather than a summary of them.
 */
function LastSessionSection({
  packet,
  activeRunExcluded,
}: {
  readonly packet: LastSessionMemory;
  readonly activeRunExcluded: boolean;
}) {
  return (
    <>
      <p className={styles.counts} data-testid="memory-last-session-counts">
        {lastSessionStatusLabel(packet.status)}。
      </p>
      {activeRunExcluded ? (
        <p className={styles.note} data-testid="memory-last-session-active-run">
          当前有客户端正在运行；这次读数排除了它所属的那次运行，所以下面显示的是再往前的一次记录。
        </p>
      ) : null}
      {packet.record === null ? (
        <p className={styles.empty} data-testid="memory-last-session-empty">
          {lastSessionEmptyText(packet.status)}
        </p>
      ) : (
        <>
          <p className={styles.recordText} data-testid="memory-last-session-phase">
            最后记录的阶段：<code>{packet.record.lastRecordedPhase}</code>（
            {sessionPhaseLabel(packet.record.lastRecordedPhase)}）
          </p>
          <p className={styles.meta} data-testid="memory-last-session-release">
            {inputReleaseText(packet.record.inputRelease)}
          </p>
          <p className={styles.meta}>
            记录于 {packet.record.observedAtUtc} · 运行 {packet.record.runId ?? "未记录"}
          </p>
          <p className={styles.meta} data-testid="memory-last-session-world">
            {lastSessionWorldText(packet)}
          </p>
          {packet.worldIdentity === "unconfirmed" ? (
            <p className={styles.rule} data-testid="memory-last-session-identity">
              同一档案不能说明是同一个存档；账本里没有能区分同一目标背后两个存档的事实。
            </p>
          ) : null}
        </>
      )}
    </>
  );
}

function PlaceRow({ record }: { readonly record: PlaceRecord }) {
  return (
    <li className={styles.record} data-testid={`memory-place-${record.eventId}`}>
      <p className={styles.recordText}>
        坐标{" "}
        <code>
          ({record.place.x}, {record.place.y}, {record.place.z})
        </code>
      </p>
      <p className={styles.meta}>
        步骤 {record.skill} · 结果 {record.result} · 记录于 {record.observedAtUtc} · 运行{" "}
        {record.runId}
      </p>
    </li>
  );
}
