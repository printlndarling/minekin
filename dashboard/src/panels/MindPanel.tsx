import type { KinReadAdapter } from "../domain/adapter";
import type { BeliefMemory, CommitmentMemory, GoalInfo, MediaStreamRef } from "../domain/model";
import { isKnown, type Signal } from "../domain/signals";
import { useGoalRead } from "../hooks/useGoalController";
import { useMemoryRead } from "../hooks/useMemoryController";
import { Panel } from "../components/Panel";
import { readingIsStale } from "../lib/format";
import { boundaryCopy, GoalErrorNotes, goalSourceNote } from "./GoalPanel";
import { emptyText, statusLabel } from "./MemoryPanel";
import styles from "./mind.module.css";

/**
 * The 心智 page's own panels. This page is a composition of reads, not a new read: the
 * standing goal comes from the goal projection, the two memory packets from the memory
 * projection, and the latest step and body are the same panels the overview already uses.
 * These three panels add only what a single "current state" view needs — the goal in one
 * line, each packet's own status and counts rather than its rows, and the named boundary of
 * what this page cannot show. None of them writes, and none of them turns a record into a
 * current-world claim.
 */

function goalPlanLine(goal: GoalInfo | null): string {
  if (goal === null || !goal.configured) return "";
  if (goal.plan !== null) return `照这个目标，需要 ${goal.plan.length} 步；完整步骤在「目标」页。`;
  return "现在列不出做法；原因在「目标」页。";
}

function packetLine(packet: CommitmentMemory | BeliefMemory, kind: "承诺" | "人物结论"): string {
  const counts = [`这次读到 ${packet.records.length} 条，最多读 ${packet.recordLimit} 条`];
  if (packet.recordsOmittedWithinScan > 0) {
    counts.push(`另有 ${packet.recordsOmittedWithinScan} 条这次没有读`);
  }
  if (packet.skippedUnreadable > 0) {
    counts.push(`跳过 ${packet.skippedUnreadable} 条读不懂的记录`);
  }
  return `${kind}：${statusLabel(packet.status)}；${counts.join("；")}。`;
}

export function MindGoalPanel({
  adapter,
  nowMs,
}: {
  readonly adapter: KinReadAdapter;
  readonly nowMs: number;
}) {
  const { goal, failure, isLoading } = useGoalRead(adapter);

  return (
    <Panel
      title="他现在的目标"
      note="这是下次启动会照着做的目标，不是这一刻的进度。完整的步骤在「目标」页。"
      testId="panel-mind-goal"
    >
      {isLoading && goal === null ? (
        <p className={styles.state} data-testid="mind-goal-loading">
          正在读取目标…
        </p>
      ) : null}

      {failure !== null && goal === null ? (
        <p className={styles.readFailure} data-testid="mind-goal-read-failure">
          这次没有读到目标：{failure.message}
        </p>
      ) : null}

      {goal === null ? null : (
        <>
          <p className={styles.freshness} data-testid="mind-goal-freshness">
            {readingIsStale(goal.observedAt, goal.staleAfterMs, nowMs)
              ? "这是上次读到的内容，之后没有更新。"
              : `读到于 ${goal.observedAt}。`}
          </p>

          <GoalErrorNotes goal={goal} testIdPrefix="mind-goal" className={styles.readFailure} />

          {goal.configured === false ? (
            goal.loadError === null && goal.environmentError === null && goal.goalError === null ? (
              <p className={styles.empty} data-testid="mind-goal-empty">
                还没有可用的目标产物。设置页保存的目标会在下次启动时使用；启动时另外设置的值优先。
              </p>
            ) : null
          ) : (
            <>
              <p className={styles.direction} data-testid="mind-goal-direction">
                {goal.milestone?.direction ?? ""}
              </p>
              <dl className={styles.facts}>
                <div className={styles.fact}>
                  <dt>产物</dt>
                  <dd data-testid="mind-goal-product">{goal.milestone?.productId ?? ""}</dd>
                </div>
                <div className={styles.fact}>
                  <dt>数量</dt>
                  <dd data-testid="mind-goal-quantity">{goal.milestone?.quantity ?? 0}</dd>
                </div>
                <div className={styles.fact}>
                  <dt>来源物品</dt>
                  <dd data-testid="mind-goal-source">{goal.milestone?.sourceItemId ?? ""}</dd>
                </div>
              </dl>
              {goal.precondition !== null ? (
                <p className={styles.note} data-testid="mind-goal-boundary">
                  合成边界：{boundaryCopy(goal.precondition)}（{goal.precondition}）
                </p>
              ) : null}
              <p className={styles.note} data-testid="mind-goal-plan">
                {goalPlanLine(goal)}
              </p>
            </>
          )}

          {goalSourceNote(goal) !== "" ? (
            <p className={styles.note} data-testid="mind-goal-source-note">
              {goalSourceNote(goal)}
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}

export function MindMemoryPanel({
  adapter,
  nowMs,
}: {
  readonly adapter: KinReadAdapter;
  readonly nowMs: number;
}) {
  const { memory, failure, isLoading } = useMemoryRead(adapter);

  return (
    <Panel
      title="他记住的事"
      note="只报承诺和对人的看法各有几条；详细内容在「记忆」页。这些都是以前记下的，不代表现在仍然如此。"
      testId="panel-mind-memory"
    >
      {isLoading && memory === null ? (
        <p className={styles.state} data-testid="mind-memory-loading">
          正在读取记忆…
        </p>
      ) : null}

      {failure !== null && memory === null ? (
        <p className={styles.readFailure} data-testid="mind-memory-read-failure">
          这次没有读到记忆：{failure.message}
        </p>
      ) : null}

      {memory === null ? null : (
        <>
          <p className={styles.packet} data-testid="mind-memory-commitments">
            {packetLine(memory.commitments, "承诺")}
          </p>
          {memory.commitments.records.length === 0 ? (
            <p className={styles.empty} data-testid="mind-memory-commitments-empty">
              {emptyText("承诺", memory.commitments.status)}
            </p>
          ) : null}

          <p className={styles.packet} data-testid="mind-memory-beliefs">
            {packetLine(memory.beliefs, "人物结论")}
          </p>
          {memory.beliefs.records.length === 0 ? (
            <p className={styles.empty} data-testid="mind-memory-beliefs-empty">
              {emptyText("人物结论", memory.beliefs.status)}
            </p>
          ) : null}

          <p className={styles.note} data-testid="mind-memory-note">
            详细内容（包括地点、做过的尝试和上次会话）在「记忆」页。以前记下的事不代表现在，也不表示他可以照着继续做什么。
          </p>
          <p className={styles.freshness}>
            {readingIsStale(memory.observedAt, memory.staleAfterMs, nowMs)
              ? `这是上次读到的内容（读取于 ${memory.observedAt}）；每条记录自己的时间在「记忆」页。`
              : `读到于 ${memory.observedAt}；每条记录自己的时间在「记忆」页。`}
          </p>
        </>
      )}
    </Panel>
  );
}

export function MindBoundariesPanel({ liveView }: { readonly liveView: Signal<MediaStreamRef> }) {
  return (
    <Panel
      title="这一页看不到什么"
      note="这里只是把已经记下的决定和结果放在一起。没有实时思维流可看。"
      testId="panel-mind-boundaries"
    >
      {isKnown(liveView) ? (
        <p className={styles.note} data-testid="mind-live-view">
          实时画面：{liveView.value.transport}。
        </p>
      ) : (
        <p className={styles.note} data-testid="mind-live-view">
          没有实时画面：{liveView.reason}
        </p>
      )}
      <p className={styles.note} data-testid="mind-thought-stream">
        没有实时思维流。记录里只有每一步的决定来源、结果和原因；没写下的过程，这里不补。
      </p>
      <p className={styles.note}>
        身体数字和动作结果是当时记下的，不代表现在，也不表示他可以继续做下一个动作。
      </p>
    </Panel>
  );
}
