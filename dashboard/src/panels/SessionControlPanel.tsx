import { useState } from "react";
import type { FormEvent } from "react";
import type { KinReadAdapter } from "../domain/adapter";
import { KIN_STATE_LABELS } from "../domain/labels";
import type { SessionPauseState, StopReport } from "../domain/model";
import { useSessionController } from "../hooks/useSessionController";
import { Panel } from "../components/Panel";
import { readingIsStale } from "../lib/format";
import styles from "./sessionControl.module.css";

const STOP_NOTICE =
  "停止会先松开他按着的键、交还操作权，再结束能确认是本产品启动的游戏进程。认不出是谁启动的进程不会动。设置、名字和已经存下的记录都不会删，也不会自动重连。";

const PAUSE_NOTICE =
  "暂停只是收回操作权，角色还站在世界里，仍然可能受伤或死亡。恢复后要不要重生，也由他自己决定。";

// Only the verbs Core reports as unavailable get a Chinese label; the reason stays the server's own
// sentence, so a start/pause/resume the panel cannot offer is named, never silently dropped.
const UNAVAILABLE_VERB_LABELS: Record<string, string> = {
  start: "启动",
  pause: "暂停",
  resume: "恢复",
};

const PAUSE_STATE_LABELS: Record<SessionPauseState, string> = {
  running: "未暂停",
  pausing: "正在暂停（等待步边界）",
  paused: "已暂停",
  resuming: "正在恢复（等待新读数）",
  unavailable: "不可暂停",
};

function pids(list: readonly number[]): string {
  return list.length === 0 ? "无" : list.join(", ");
}

/**
 * The session-control surface the goal authorizes (capability 6: 暂停、恢复和停止). Everything above
 * the form reports the observed session, the managed job's pause, and the verbs this Gateway
 * actually carries out — `stop`, the managed `start` whose own bounded form sits above this panel,
 * and `pause`/`resume` when the job reports them. A verb the job does not offer stays a named
 * `unavailableControls` reason rather than a button a later POST would refuse, and a Gateway that
 * sends no pause object at all says so instead of guessing a state. The pause section states what a
 * pause does not stop: the body stays in the world and can still be hurt. The submit mirrors the
 * server's own gates: it is reachable only when `stopAllowed` (a session that is not idle) and the
 * operator has confirmed. A `blocked` stop report — one that left inputs unconfirmed or a process
 * unresolved — stays spelled as blocked, never folded into a green one.
 */
export function SessionControlPanel({
  adapter,
  nowMs,
}: {
  readonly adapter: KinReadAdapter;
  readonly nowMs: number;
}) {
  const controller = useSessionController(adapter);
  const [confirmed, setConfirmed] = useState(false);
  const { session } = controller;

  const onSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (session === null || !session.stopAllowed || controller.pending) return;
    // confirm is the explicit flag; the CSRF token is held in the adapter and echoed there, never
    // through this component, so a stop cannot fire on a stray keystroke and the token never renders.
    controller.submit({ confirm: true });
  };

  const outcome = controller.outcome;
  const controlOutcome = controller.controlOutcome;
  const pause = session?.pause ?? null;

  return (
    <Panel
      title="会话"
      note="看他现在在不在玩，可以暂停、继续或停止。暂停只停他自己的动作；停止前会先松开按键。"
      testId="panel-session-control"
    >
      {controller.isLoading && session === null ? (
        <p className={styles.state} data-testid="session-loading">
          正在读取会话状态…
        </p>
      ) : null}

      {controller.failure !== null && session === null ? (
        <p className={styles.readFailure} data-testid="session-read-failure">
          这次没有读到会话状态：{controller.failure.message}
        </p>
      ) : null}

      {session === null ? null : (
        <>
          <dl className={styles.fields}>
            <div className={styles.field}>
              <dt className={styles.label}>会话状态</dt>
              <dd className={styles.value} data-testid="session-state">
                {KIN_STATE_LABELS[session.state]}
              </dd>
            </div>
            <div className={styles.field}>
              <dt className={styles.label}>现在能做</dt>
              <dd className={styles.value} data-testid="session-available">
                {session.availableControls.length === 0
                  ? "没有可以做的操作"
                  : session.availableControls.map((verb) => UNAVAILABLE_VERB_LABELS[verb] ?? verb).join("、")}
              </dd>
            </div>
          </dl>

          <p className={styles.freshness} data-testid="session-freshness">
            {readingIsStale(session.observedAt, session.staleAfterMs, nowMs)
              ? "这是上次读到的会话状态，之后可能变了。停止之前请重新读取。"
              : `读到于 ${session.observedAt}。`}
          </p>

          {pause === null ? (
            <p className={styles.caption} data-testid="session-pause-unreported">
              本地数据服务没有报告能不能暂停，所以这里不显示暂停和继续按钮。
            </p>
          ) : (
            <div className={styles.pauseBlock} data-testid="session-pause">
              <p className={styles.caption}>
                现在：<span data-testid="session-pause-state">{PAUSE_STATE_LABELS[pause.state]}</span>
              </p>
              {pause.reason !== "" ? (
                <p className={styles.caption} data-testid="session-pause-reason">
                  原因：{pause.reason}
                </p>
              ) : null}
              {pause.requestedAt !== "" || pause.appliedAt !== "" ? (
                <p className={styles.caption} data-testid="session-pause-times">
                  请求于 {pause.requestedAt === "" ? "未记录" : pause.requestedAt}；生效于{" "}
                  {pause.appliedAt === "" ? "尚未生效" : pause.appliedAt}。
                </p>
              ) : null}
              <p className={styles.caption} data-testid="session-pause-notice">
                {PAUSE_NOTICE}
              </p>
              {pause.state === "unavailable" ? null : (
                <div className={styles.pauseButtons}>
                  <button
                    type="button"
                    className={styles.secondary}
                    data-testid="session-pause-submit"
                    disabled={!session.availableControls.includes("pause") || controller.pausePending}
                    onClick={() => {
                      controller.clearControlOutcome();
                      controller.pause();
                    }}
                  >
                    {controller.pausePending ? "处理中…" : "暂停"}
                  </button>
                  <button
                    type="button"
                    className={styles.secondary}
                    data-testid="session-resume-submit"
                    disabled={!session.availableControls.includes("resume") || controller.resumePending}
                    onClick={() => {
                      controller.clearControlOutcome();
                      controller.resume();
                    }}
                  >
                    {controller.resumePending ? "处理中…" : "继续"}
                  </button>
                </div>
              )}
              {controlOutcome?.ok && controlOutcome.result !== null ? (
                <p role="status" data-testid="session-pause-accepted">
                  {controlOutcome.result.pause.state === "resuming"
                    ? "已经请求继续：等他看到新的情况后再动。"
                    : "已经请求暂停：等这一步做完就停。"}
                </p>
              ) : null}
              {controlOutcome !== null && !controlOutcome.ok && controlOutcome.failure !== null ? (
                <p className={styles.refusal} data-testid="session-pause-refusal">
                  暂停或继续没有成功：{controlOutcome.failure.message}
                </p>
              ) : null}
            </div>
          )}

          {session.unavailableControls.length > 0 ? (
            <ul className={styles.unavailable} data-testid="session-unavailable">
              {session.unavailableControls.map((control) => (
                <li key={control.verb} className={styles.unavailableItem}>
                  <span className={styles.unavailableVerb}>
                    {UNAVAILABLE_VERB_LABELS[control.verb] ?? control.verb}
                  </span>
                  暂时做不到：{control.reason}
                </li>
              ))}
            </ul>
          ) : null}

          <form className={styles.form} onSubmit={onSubmit}>
            <label className={styles.confirm}>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={!session.stopAllowed || controller.pending}
                onChange={(event) => {
                  setConfirmed(event.target.checked);
                  if (outcome !== null) controller.clearOutcome();
                }}
              />
              <span>{STOP_NOTICE}</span>
            </label>

            <button
              type="submit"
              className={styles.submit}
              data-testid="session-stop-submit"
              disabled={!session.stopAllowed || !confirmed || controller.pending}
            >
              {controller.pending ? "正在停…" : "停止会话"}
            </button>

            {!session.stopAllowed ? (
              <p className={styles.caption} data-testid="session-stop-locked">
                现在没有正在玩的会话可以停（现在：{KIN_STATE_LABELS[session.state]}）。
              </p>
            ) : null}
          </form>

          {outcome?.ok && outcome.result !== null ? (
            outcome.result.jobCancelRequested ? <p role="status">已经请求取消这次启动，正在等后台任务结束；请看上面的启动进度。</p> : <StopReportView report={outcome.result.report} />
          ) : null}

          {outcome !== null && !outcome.ok && outcome.failure !== null ? (
            <p className={styles.refusal} data-testid="session-refusal">
              没有停下来：{outcome.failure.message}
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}

/**
 * Core's stop outcome rendered honestly: `stopped` and `blocked` are two different answers, and the
 * pid buckets name what was released and what was left unconfirmed or unresolved. A blocked report is
 * never presented as a clean success.
 */
function StopReportView({ report }: { readonly report: StopReport }) {
  const { release, outcome } = report;
  const blocked = report.status === "blocked";
  return (
    <div>
      <p
        className={blocked ? styles.blocked : styles.result}
        data-testid={blocked ? "session-result-blocked" : "session-result-stopped"}
      >
        {blocked
          ? "没有停干净：还有按键没确认松开，或者有进程认不出是谁启动的，不能当成已经停好。"
          : "会话已经停下：按键确认松开，本产品启动的游戏进程也已经结束。"}
      </p>
      <p className={styles.buckets} data-testid="session-report-buckets">
        松开按键：确认 {release.released.length} 个／没确认 {release.unconfirmed.length} 个／本来就没按着 {release.nothingHeld.length} 个；
        进程：已结束 {outcome.terminated.length} 个／有意留着 {outcome.leftAlone.length} 个／认不出 {outcome.unresolved.length} 个。
        已结束的进程号：{pids(outcome.terminated)}；没确认松开的进程号：{pids(release.unconfirmed)}；认不出的进程号：{pids(outcome.unresolved)}。
      </p>
    </div>
  );
}
