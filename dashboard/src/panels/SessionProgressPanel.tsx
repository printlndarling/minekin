import type { ReadFailure } from "../domain/adapter";
import type { SessionProgress } from "../domain/sessionProgress";
import { formatAge, formatDateTime } from "../lib/format";
import { Panel } from "../components/Panel";
import { Pill } from "../components/Pill";
import styles from "./session.module.css";

export interface SessionProgressPanelProps {
  readonly progress: SessionProgress;
  readonly nowMs: number;
  readonly isLoading: boolean;
  readonly failure: ReadFailure | null;
}

/** Core's own wording for an empty ledger, so the two surfaces never disagree. */
const EMPTY_LEDGER = "运行记录里还没有任何一条：这个 Kin 还没有启动过会话。";

const GAPS: readonly string[] = [
  "客户端文件包准备了哪些文件、花了多少时间，运行记录里没有写；这些只在启动命令的输出里，本页面读不到。",
  "登录失败时，服务器的原话不在可读内容里；这里只显示 Core 写下的原因。",
];

export function SessionProgressPanel({ progress, nowMs, isLoading, failure }: SessionProgressPanelProps) {
  return (
    <Panel
      title="这次会话进行到哪"
      note="每一步都以 Core 当时写下的记录为准。没有那一条就写「没读到」，不画进度条，也不沿用上一次会话。"
      testId="panel-session-progress"
    >
      {failure ? (
        <p className={styles.empty} data-testid="progress-failure">
          经历记录这次没有读到：进度全部按未知显示，不拿旧内容顶替。
        </p>
      ) : isLoading && !progress.hasRows ? (
        <p className={styles.empty} data-testid="progress-loading">
          正在读取运行记录…
        </p>
      ) : !progress.hasRows ? (
        <p className={styles.empty} data-testid="progress-empty">
          {EMPTY_LEDGER}
        </p>
      ) : (
        <>
          {!progress.pinned ? (
            <p className={styles.stopped} data-testid="progress-unpinned">
              这段记录里没有「游戏客户端启动」这一条，所以下面可能混着不止一次会话。
            </p>
          ) : null}
          <ul className={styles.list}>
            {progress.stages.map((stage) => (
              <li key={stage.key} className={stage.state === "observed" ? styles.item : `${styles.item} ${styles.absent}`}>
                <Pill text={stage.state === "observed" ? "看到了" : "没读到"} tone={stage.state === "observed" ? "ok" : "muted"} />
                <span className={styles.label}>{stage.label}</span>
                <span className={styles.time}>
                  {stage.at === null ? "—" : `${formatDateTime(stage.at)} · ${formatAge(stage.at, nowMs)}`}
                </span>
                {stage.detail ? <span className={styles.detail}>{stage.detail}</span> : null}
              </li>
            ))}
          </ul>
          <p className={styles.counts} data-testid="progress-counts">
            <span>最远到：{progress.furthest?.label ?? "还没有读到任何一步"}</span>
            <span>拿到操作权 {progress.granted} 次</span>
            <span>交还 {progress.released} 次</span>
            {progress.releases.handedBack + progress.releases.withoutLease > 0 ? (
              <span data-testid="release-breakdown">
                （其中 {progress.releases.handedBack} 次确实交还了、{progress.releases.withoutLease} 次手上已经没有操作权）
              </span>
            ) : null}
            {progress.releases.unrecorded > 0 ? (
              <span data-testid="release-unrecorded">（{progress.releases.unrecorded} 次没写当时有没有操作权，不算进上面两类）</span>
            ) : null}
            <span>操作被拒绝 {progress.refused} 次</span>
          </p>
          {progress.terminal ? (
            <p className={styles.stopped} data-testid="progress-terminal">
              会话已停止 · {progress.terminal.label}
              {progress.terminal.failed ? "（没有正常结束）" : "（正常结束）"} · {formatDateTime(progress.terminal.at)}
              {progress.terminal.detail ? ` · ${progress.terminal.detail}` : ""}
            </p>
          ) : (
            <p className={styles.stopped} data-testid="progress-running">
              运行记录里还没有结束那一行：这次会话还没离场，也没被判为中断。
            </p>
          )}
          {progress.refusalReasons.length > 0 ? (
            <ul className={styles.gaps} data-testid="progress-refusals">
              {progress.refusalReasons.map((reason) => (
                <li key={reason}>操作被拒绝：{reason}</li>
              ))}
            </ul>
          ) : null}
          <ul className={styles.gaps}>
            {GAPS.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}
