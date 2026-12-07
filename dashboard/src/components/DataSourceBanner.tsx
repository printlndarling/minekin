import type { AdapterDescriptor, ReadFailure } from "../domain/adapter";
import { MOCK_SCENARIOS, type MockScenarioId } from "../fixtures/mockFixtures";
import { POLL_INTERVAL_MS, type ReadHealth } from "../hooks/useKinReads";
import { formatAge, formatSpan } from "../lib/format";
import styles from "./DataSourceBanner.module.css";

export interface DataSourceBannerProps {
  readonly descriptor: AdapterDescriptor;
  readonly scenario: MockScenarioId;
  readonly onScenarioChange: (scenario: MockScenarioId) => void;
  readonly failure: ReadFailure | null;
  readonly isFetching: boolean;
  readonly health: ReadHealth;
  readonly nowMs: number;
}

/**
 * The poll is the only channel the frozen contract gives us, so a break in it
 * shows up as a streak of failed reads. Saying「断连」without a count and a retry
 * interval would leave the operator guessing whether the panel is deaf or the
 * Kin is gone.
 */
function healthText(health: ReadHealth, isFetching: boolean, nowMs: number): string {
  if (health.failureStreak > 0) {
    const broke = health.firstFailureAtMs === null ? "" : `，已经持续 ${formatSpan(nowMs - health.firstFailureAtMs)}`;
    return `没有连上 · 连续 ${health.failureStreak} 次读取失败${broke} · 每 ${POLL_INTERVAL_MS / 1000} 秒自动重试`;
  }
  if (health.lastSuccessAtMs === null) return isFetching ? "正在读取…" : "等待第一次读取";
  // A page that went deaf and got its reads back is not the same fact as one that never
  // missed a poll, so the closed break stays in the healthy line instead of vanishing.
  const recovered =
    health.lastOutage === null
      ? ""
      : ` · 中途断过 ${health.recoveredCount} 次（持续 ${formatSpan(health.lastOutage.spanMs)}），已自己恢复`;
  return `已连上 · ${formatAge(new Date(health.lastSuccessAtMs).toISOString(), nowMs)}更新 · 每 ${POLL_INTERVAL_MS / 1000} 秒自动刷新${recovered}`;
}

/** Loud about provenance: mock readings must never be mistaken for a live Kin. */
export function DataSourceBanner({ descriptor, scenario, onScenarioChange, failure, isFetching, health, nowMs }: DataSourceBannerProps) {
  const degraded = health.failureStreak > 0;
  return (
    <div className={`${styles.banner} ${descriptor.mock ? styles.bannerMock : styles.bannerReal}`} data-testid="data-source-banner">
      <div className={styles.left}>
        <span className={styles.badge}>{descriptor.mock ? "演示数据" : "真实数据"}</span>
        <span className={styles.label}>{descriptor.label}</span>
        <span className={styles.note}>{descriptor.note}</span>
      </div>
      <div className={styles.right}>
        {descriptor.mock ? (
          <label className={styles.picker}>
            <span>模拟场景</span>
            <select
              value={scenario}
              onChange={(event) => {
                const next = MOCK_SCENARIOS.find((s) => s.id === event.target.value);
                if (next) onScenarioChange(next.id);
              }}
            >
              {MOCK_SCENARIOS.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <span
          className={degraded ? styles.pollFailed : isFetching ? styles.pollBusy : styles.pollIdle}
          data-testid="poll-state"
        >
          {healthText(health, isFetching, nowMs)}
        </span>
      </div>
      {failure ? (
        <p className={styles.failure} data-testid="read-failure">
          读取失败：{failure.message}。下面的值先按未知显示。
        </p>
      ) : null}
    </div>
  );
}
