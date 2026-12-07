import type { SessionJob } from "../domain/model";
import styles from "./sessionJob.module.css";

const PHASES: Readonly<Record<string, { label: string; explanation: string }>> = {
  preparing: { label: "正在准备游戏文件", explanation: "正在核对或下载这个版本需要的文件，还没进服务器。" },
  supervising: { label: "正在后台看着", explanation: "文件准备好了，游戏进程正在运行。有没有进世界、能不能操作，仍要看上面的状态。" },
  stopping: { label: "正在停下来", explanation: "已经收到停止请求，正在等按键松开和游戏进程结束。不要重复启动。" },
  ended: { label: "这次启动结束了", explanation: "后台任务已经结束。这不表示目标完成，也不表示所有按键都确认松开了。" },
  failed: { label: "这次启动失败了", explanation: "先看原因和进程状态，再重新启动。页面不会自己重连。" },
  interrupted: { label: "后台监督中断了", explanation: "管这次启动的进程不在了。游戏进程可能还在，需要到「会话」页核对；不会自动接管或重启。" },
};

const POLICY_SOURCE_LABELS: Readonly<Record<string, string>> = {
  environment: "启动时设置（优先）",
  config: "保存的设置",
  default: "默认",
};

export function SessionJobProgress({ job }: { readonly job: SessionJob }) {
  const phase = PHASES[job.phase] ?? { label: "任务状态未知", explanation: "尚不认识此阶段，不推断客户端可操作。" };
  const countsValid = Number.isSafeInteger(job.installed) && Number.isSafeInteger(job.total) &&
    job.installed >= 0 && job.total > 0 && job.installed <= job.total;
  const progressKnown = job.phase === "preparing" && countsValid;
  const cacheKnown = countsValid && (job.phase === "supervising" ||
    (["ended", "failed"].includes(job.phase) && job.outcome !== null));
  return <section className={styles.card} aria-label="启动进度" data-testid="session-job-status">
    <h3 className={styles.heading} aria-live="polite">{phase.label}</h3>
    <p>{phase.explanation}</p>
    <p className={styles.target}>服务器：{job.fields.host}:{job.fields.port}</p>
    {job.phase === "preparing" ? <>
      <label className={styles.progressLabel}>
        {progressKnown ? `文件核对与准备 ${job.installed} / ${job.total}` : "正在等文件清单"}
        <progress aria-label="游戏文件准备" max={progressKnown ? job.total : 1}
          value={progressKnown ? job.installed : undefined} />
      </label>
      <p className={styles.note}>这个进度按文件个数算，不是下载大小，也不是进游戏的进度；已经有的文件也算在里面。</p>
    </> : cacheKnown ? <p>新取得文件 {job.installed} 个 · 复用已有文件 {job.total - job.installed} 个 · 共 {job.total} 个。
      文件准备好不等于进了服务器。</p> : null}
    <p className={styles.note} data-testid="session-job-decision-policy">
      {job.decisionPolicy === null
        ? "这次启动用了哪种决定方式，没有记下来。旧记录没有这一项，这里不补默认值。"
        : `这次启动用：${job.decisionPolicy}（来自${job.decisionPolicySource === null
              ? "未记录"
              : POLICY_SOURCE_LABELS[job.decisionPolicySource] ?? job.decisionPolicySource
          }）。`}
    </p>
    <p className={styles.note} data-testid="session-job-policy-note">
      这是启动那一刻记下的。保存的设置只是下次启动的输入，启动时另外设置的值优先；之后再改设置，也不会改这条记录。旧记录没有这一项时显示未记录，不猜。
    </p>
    {job.reason || job.outcome ? <p>原因：{job.reason || job.outcome}</p> : null}
    {job.clientExitCode !== null && job.clientExitCode !== undefined ? <p>游戏进程退出码 {job.clientExitCode}</p> : null}
    {job.inputReleaseFailed === true ? <p className={styles.warning} role="alert">没有确认按键已经松开，请核对会话和游戏进程是否都停下来。</p>
      : job.outcome === "BRIDGE_LOST" ? <p className={styles.warning}>和游戏的连接断了，无法确认按键是否松开。</p>
      : <p className={styles.note}>按键有没有松开，请看会话和动作记录；这里不补一个“已松开”。</p>}
    <details><summary>这次启动的编号</summary>
      <p className={styles.reference}>job={job.jobId} · phase={job.phase}</p>
    </details>
  </section>;
}
