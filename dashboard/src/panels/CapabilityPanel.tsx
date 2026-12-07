import type { AdapterDescriptor } from "../domain/adapter";
import type { DashboardConfig } from "../adapters/config";
import { IDENTITY_ENDPOINTS, READ_ENDPOINTS } from "../adapters/gatewayAdapter";
import { POLL_INTERVAL_MS } from "../hooks/useKinReads";
import { CAPABILITY_ROWS, CAPABILITY_STATE_LABELS, type CapabilityState } from "../shell/capability";
import type { ReadStatus } from "../shell/readStatus";
import { Pill, type Tone } from "../components/Pill";
import { Panel } from "../components/Panel";
import styles from "./capability.module.css";

export interface ReadRouteRow {
  readonly label: string;
  readonly path: string;
  readonly status: ReadStatus;
}

export interface CapabilityPanelProps {
  readonly descriptor: AdapterDescriptor;
  readonly config: DashboardConfig;
  readonly schemaVersion: string;
  readonly rows: readonly ReadRouteRow[];
}

const STATE_TONE: Record<CapabilityState, Tone> = { live: "ok", gap: "warn", reserved: "muted" };

/**
 * The page that answers「这条读路现在怎么样」和「哪些能力根本没有」，用同一份真实数据。
 *
 * The route table is per-read status, so a panel that went deaf is visible here even while
 * the Kin itself looks fine. The capability list below it is the registry the tabs used to
 * stand in for: an unimplemented surface is named with the source it is missing, and a
 * deliberately closed one is labelled as a boundary rather than a defect.
 */
export function CapabilityPanel({ descriptor, config, schemaVersion, rows }: CapabilityPanelProps) {
  const unconfigured = descriptor.kind === "gateway" && config.gatewayBaseUrl === null;
  return (
    <>
      <Panel title="数据来源现在怎么样" note="每次读取的结果都会更新这里。读不到就显示读不到，不拿旧值顶着。" testId="panel-read-routes">
        <table className={styles.table} data-testid="read-route-table">
          <thead>
            <tr>
              <th>内容</th>
              <th>地址</th>
              <th>现在</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.label}>
                <td>{row.label}</td>
                <td>
                  <code>{row.path}</code>
                </td>
                <td>
                  <Pill text={row.status.text} tone={row.status.tone} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className={styles.meta} data-testid="read-meta">
          数据来源 <code>{descriptor.id}</code> · 方式 <code>{descriptor.kind}</code> · 数据格式 <code>{schemaVersion || "未定"}</code> · 每 {POLL_INTERVAL_MS / 1000} 秒读一次 · 地址{" "}
          <code>{READ_ENDPOINTS.snapshot}</code> / <code>{READ_ENDPOINTS.timeline}</code> / <code>{READ_ENDPOINTS.alerts}</code> · 身份面{" "}
          <code>{IDENTITY_ENDPOINTS.identity}</code>
        </p>
        {unconfigured ? (
          <p className={styles.hint} data-testid="gateway-howto">
            现在没有填本地数据服务的地址，所以这个页面不会去读任何东西。启动面板时指定地址：
            <code>MINEKIN_GATEWAY_TARGET=http://127.0.0.1:8787 pnpm --dir dashboard dev</code>，或在网址后面加上{" "}
            <code>?adapter=gateway&amp;gateway=http://127.0.0.1:8787</code>。
          </p>
        ) : null}
      </Panel>

      <Panel title="这里有什么、没有什么" note="「未接入」表示还没有可靠的数据来源；「暂不开放」表示这一版故意不提供。两者都不是坏了，也不会画成能用的功能。" testId="panel-capability">
        <ul className={styles.list}>
          {CAPABILITY_ROWS.map((row) => (
            <li key={row.surface} className={styles.item} data-testid={`capability-${row.state}`}>
              <p className={styles.head}>
                <Pill text={CAPABILITY_STATE_LABELS[row.state]} tone={STATE_TONE[row.state]} />
                <strong>{row.surface}</strong>
              </p>
              <p className={styles.source}>{row.source}</p>
              <p className={styles.detail}>{row.detail}</p>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  );
}
