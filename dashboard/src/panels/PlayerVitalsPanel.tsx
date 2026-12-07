import { Panel } from "../components/Panel";
import { SignalValue } from "../components/SignalValue";
import type { SelfState } from "../domain/model";
import { freshnessOf, isKnown, type Signal } from "../domain/signals";
import { formatDateTime, formatNumber } from "../lib/format";
import styles from "./vitals.module.css";

/** Instruments use only fresh admitted HUD observations, never default scores. */
export function PlayerVitalsPanel({ signal, nowMs }: {
  readonly signal: Signal<SelfState>;
  readonly nowMs: number;
}) {
  const fresh = isKnown(signal) && freshnessOf(signal, nowMs) === "fresh";
  return <Panel title="身体状态" testId="panel-vitals"
    note="只有游戏界面上能看到的生命和饱食度。这里不判断他是否安全，也不拿旧数字顶替新数字。">
    <SignalValue label="生命和饱食度" signal={signal} nowMs={nowMs}
      format={(v) => `${fresh ? "" : "上次看到 · "}生命 ${formatNumber(v.health)} · 饱食度 ${formatNumber(v.food, 0)}`}
      showSource />
    {fresh && isKnown(signal) ? <div className={styles.grid}>
      <div className={styles.reading}>
        <span>生命值</span>
        <strong>{formatNumber(signal.value.health)}</strong>
        <small>最大生命未知</small>
      </div>
      <div className={styles.reading}>
        <label htmlFor="player-food-meter">饱食度</label>
        <strong>{signal.value.food} / 20</strong>
        <meter id="player-food-meter" min={0} max={20} value={signal.value.food}
          aria-label="饱食度" />
        <small>数值越高，越饱</small>
      </div>
    </div> : <p className={styles.notice}>还没有新的身体数字，这里不会沿用旧数字。</p>}
    {isKnown(signal) ? <p className={styles.notice}>
      {signal.source === "mock" || signal.sourceRef.startsWith("mock://") ? "演示数据" : "来自游戏"} · 看到于 {formatDateTime(signal.observedAt)}
    </p> : null}
  </Panel>;
}
