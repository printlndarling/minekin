import type { AlertsEnvelope, KinSnapshot } from "../domain/model";
import { fieldValue } from "../domain/model";
import { SIGNAL_STATUS_LABELS } from "../domain/labels";
import { freshnessOf, isKnown, type Signal } from "../domain/signals";
import type { IdentityRead } from "../hooks/useIdentityController";
import type { ReadHealth } from "../hooks/useKinReads";
import type { SessionProgress } from "../domain/sessionProgress";
import type { ReadFailure } from "../domain/adapter";
import { formatNumber } from "../lib/format";
import styles from "./ContextBar.module.css";

export interface ContextBarProps {
  readonly snapshot: KinSnapshot;
  readonly nowMs: number;
  readonly identityRead: IdentityRead;
  readonly snapshotHealth: ReadHealth;
  readonly progress: SessionProgress;
  readonly timelineFailure: ReadFailure | null;
  readonly alertsEnvelope: AlertsEnvelope | null;
  readonly alertsFailure: ReadFailure | null;
}

type Tone = "ok" | "warn" | "bad" | "muted";

/** Four questions that stay on every page: who, where, what now, what is wrong. */
interface Cell {
  readonly id: string;
  readonly question: string;
  readonly lines: readonly string[];
  readonly tone: Tone;
}

function gapText(signal: Signal<unknown>): string {
  return SIGNAL_STATUS_LABELS[signal.status];
}

function fieldText<T>(field: Parameters<typeof fieldValue>[0], render: (value: T) => string, absent: string): string {
  const value = fieldValue(field);
  return value === null ? absent : render(value as T);
}

export function ContextBar(props: ContextBarProps) {
  const { snapshot, nowMs, progress, identityRead } = props;
  const identity = identityRead.identity;

  const world = isKnown(snapshot.world) ? snapshot.world.value : null;
  const state = isKnown(snapshot.runtimeState) ? snapshot.runtimeState.value : null;
  const self = isKnown(snapshot.selfState) ? snapshot.selfState.value : null;
  const joined = world === null ? null : fieldValue(world.joined);
  const stale = freshnessOf(snapshot.world, nowMs) === "stale";

  const who: Cell = {
    id: "who",
    question: "这是谁",
    tone: identity === null ? "warn" : "ok",
    lines: [
      identity === null
        ? identityRead.isLoading
          ? "正在读名字"
          : "还没有读到名字"
        : identity.username,
      identity === null ? `Kin 编号 ${signalText(snapshot.kinId, (v) => v)}` : `Kin 编号 ${snapshotKinId(snapshot)}`,
    ],
  };

  const where: Cell = {
    id: "where",
    question: "他在哪",
    tone: joined === true ? "ok" : joined === false ? "muted" : "warn",
    lines: [
      joined === true
        ? `已经在世界里${world === null ? "" : `：${fieldText(world.profileName, (v: string) => v, "世界名字未知")}`}`
        : joined === false
          ? "还没进入世界"
          : world === null
            ? "不知道在哪个世界"
            : "还没有读到是否入服",
      world === null
        ? "没有世界信息。"
        : `Minecraft ${fieldText(world.resolvedVersion, (v: string) => v, "版本未知")}`,
      stale ? "这些是旧数据，不代表现在。" : "",
    ].filter((line) => line !== ""),
  };

  const doing: Cell = {
    id: "doing",
    question: "正在做什么",
    tone: state === "running" ? "ok" : state === null ? "warn" : "muted",
    lines: [
      state === "running" ? "正在玩" : state === "idle" ? "没在玩" : "不知道他在不在玩",
      progress.furthest === null
        ? progress.hasRows
          ? "进行到：还没有读到阶段"
          : "进行到：暂时没有记录"
        : `进行到：${progress.furthest.label}`,
      self === null
        ? "还没有身体状态"
        : `生命 ${formatNumber(self.health, 0)} · 饱食度 ${formatNumber(self.food, 0)} / 20`,
    ],
  };

  const problems: string[] = [];
  if (props.snapshotHealth.failureStreak > 0) {
    problems.push(`页面已经连续 ${props.snapshotHealth.failureStreak} 次没有读到数据，正在重试。`);
  }
  if (progress.terminal !== null) {
    problems.push(
      `上一次会话：${progress.terminal.label}${progress.terminal.failed ? "（没有正常结束）" : "（正常结束）"}${progress.terminal.detail === null ? "" : ` · ${progress.terminal.detail}`}`,
    );
  }
  if (progress.refused > 0) {
    problems.push(`有 ${progress.refused} 次操作被游戏拒绝。`);
  }
  if (!progress.pinned && progress.hasRows) {
    problems.push("这些记录可能来自不止一次会话，不能当成同一次。");
  }
  if (props.timelineFailure !== null) {
    problems.push("经历记录这次没有读到。");
  }
  if (props.alertsFailure !== null) {
    problems.push("提醒列表这次没有读到。");
  } else if (props.alertsEnvelope !== null && props.alertsEnvelope.status !== "known") {
    problems.push("没有可以判断“有没有问题”的来源。");
  } else if (props.alertsEnvelope !== null) {
    const active = props.alertsEnvelope.alerts.filter((alert) => alert.state === "active");
    if (active.length > 0) problems.push(`有 ${active.length} 条需要注意：${active.map((alert) => alert.title).join("、")}`);
  }

  const why: Cell = {
    id: "why",
    question: "有什么问题",
    tone: problems.length === 0 ? "ok" : progress.terminal?.failed === true ? "bad" : "warn",
    lines: problems.length === 0 ? ["现在没有看到问题。"] : [...new Set(problems)],
  };

  return (
    <div className={styles.bar} data-testid="context-bar">
      {[who, where, doing, why].map((cell) => (
        <div key={cell.id} className={`${styles.cell} ${styles[cell.tone]}`} data-testid={`context-${cell.id}`}>
          <p className={styles.question}>{cell.question}</p>
          <ul className={styles.lines}>
            {cell.lines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function signalText<T>(signal: Signal<T>, render: (value: T) => string): string {
  return isKnown(signal) ? render(signal.value) : gapText(signal);
}

function snapshotKinId(snapshot: KinSnapshot): string {
  return isKnown(snapshot.kinId) ? snapshot.kinId.value : "未读到";
}
