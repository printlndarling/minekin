import type { KinReadAdapter } from "../domain/adapter";
import type { BeliefMemory, CommitmentMemory, GoalInfo, MediaStreamRef } from "../domain/model";
import { isKnown, type Signal } from "../domain/signals";
import { useGoalRead } from "../hooks/useGoalController";
import { useMemoryRead } from "../hooks/useMemoryController";
import { Panel } from "../components/Panel";
import { boundaryCopy, goalErrorNotes, goalIsStale, goalSourceNote } from "./GoalPanel";
import { emptyText, memoryIsStale, statusLabel } from "./MemoryPanel";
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
  if (goal.plan !== null) return `目录推得的合成计划共 ${goal.plan.length} 个步骤；完整步骤在任务页。`;
  return "当前没有可投影的合成计划；边界与原因在任务页。";
}

function packetLine(packet: CommitmentMemory | BeliefMemory, kind: "承诺" | "人物结论"): string {
  const counts = [`带出 ${packet.records.length} 条，包的上限 ${packet.recordLimit} 条`];
  if (packet.recordsOmittedWithinScan > 0) {
    counts.push(`窗口内另有 ${packet.recordsOmittedWithinScan} 条未带入`);
  }
  if (packet.skippedUnreadable > 0) {
    counts.push(`跳过 ${packet.skippedUnreadable} 条不可读的行`);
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
      title="心智 · 当前目标"
      note="这是下次运行会使用的目标，不是实时进度；完整里程碑与合成计划在任务页。"
      testId="panel-mind-goal"
    >
      {isLoading && goal === null ? (
        <p className={styles.state} data-testid="mind-goal-loading">
          正在读取目标…
        </p>
      ) : null}

      {failure !== null && goal === null ? (
        <p className={styles.readFailure} data-testid="mind-goal-read-failure">
          目标读数失败（{failure.kind}）：{failure.message}
        </p>
      ) : null}

      {goal === null ? null : (
        <>
          <p className={styles.freshness} data-testid="mind-goal-freshness">
            {goalIsStale(goal.observedAt, goal.staleAfterMs, nowMs)
              ? "读数已陈旧：以最新一次成功读取为准。"
              : `读数新鲜（观测于 ${goal.observedAt}）。`}
          </p>

          {goalErrorNotes(goal).map((note) => (
            <p
              key={note.kind}
              className={styles.readFailure}
              data-testid={`mind-goal-${note.kind}-error`}
            >
              {note.text}
            </p>
          ))}

          {goal.configured === false ? (
            goal.loadError === null && goal.environmentError === null && goal.goalError === null ? (
              <p className={styles.empty} data-testid="mind-goal-empty">
                还没有可用的目标产物。配置页保存的目标会在下次运行使用；启动环境里设置的目标项优先。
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
      title="心智 · 记忆来源"
      note="只报承诺与人物结论两包的状态与条数；完整内容（含地点）在记忆页。这些都是 Core 写下的历史记录，不是当前世界事实。"
      testId="panel-mind-memory"
    >
      {isLoading && memory === null ? (
        <p className={styles.state} data-testid="mind-memory-loading">
          正在读取记忆…
        </p>
      ) : null}

      {failure !== null && memory === null ? (
        <p className={styles.readFailure} data-testid="mind-memory-read-failure">
          记忆读数失败（{failure.kind}）：{failure.message}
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
            完整内容（含地点、目标尝试与上次会话）在「记忆 · 承诺、信念与地点」页；这些是历史记录，不是当前事实，也不是动作许可。
          </p>
          <p className={styles.freshness}>
            {memoryIsStale(memory.observedAt, memory.staleAfterMs, nowMs)
              ? `历史读数已陈旧（本次读取于 ${memory.observedAt}）：记录时间见记忆页。`
              : `本次读取于 ${memory.observedAt}；记录时间见记忆页。`}
          </p>
        </>
      )}
    </Panel>
  );
}

export function MindBoundariesPanel({ liveView }: { readonly liveView: Signal<MediaStreamRef> }) {
  return (
    <Panel
      title="心智 · 读数边界"
      note="这一页只把已写入账本的决策和结果放在一起，不提供实时思维流。"
      testId="panel-mind-boundaries"
    >
      {isKnown(liveView) ? (
        <p className={styles.note} data-testid="mind-live-view">
          实况画面：{liveView.value.transport}。
        </p>
      ) : (
        <p className={styles.note} data-testid="mind-live-view">
          实况画面未接入：{liveView.reason}
        </p>
      )}
      <p className={styles.note} data-testid="mind-thought-stream">
        没有实时思维流：账本只记录每一步的决策来源、结果和原因，这一页不补造没有写下的过程。
      </p>
      <p className={styles.note}>
        身体读数和技能步是已记录的观察与结果，不是当前世界状态，也不构成继续动作的许可。
      </p>
    </Panel>
  );
}
