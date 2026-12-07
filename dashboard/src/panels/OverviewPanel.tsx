import { KIN_STATE_LABELS, LINK_STATE_LABELS, SESSION_MODE_LABELS } from "../domain/labels";
import type { KinSnapshot } from "../domain/model";
import { isKnown } from "../domain/signals";
import { fieldText, formatDateTime, formatNumber } from "../lib/format";
import { Panel } from "../components/Panel";
import { SignalValue } from "../components/SignalValue";
import { PlayerVitalsPanel } from "./PlayerVitalsPanel";

export function OverviewPanel({ snapshot, nowMs }: { readonly snapshot: KinSnapshot; readonly nowMs: number }) {
  const lease = snapshot.bridgeHeartbeat;
  return (
    <>
      <Panel title="运行状态" note="状态只来自实际读到的数据；没读到时不猜。" testId="panel-kin">
        <SignalValue label="Kin 编号" signal={snapshot.kinId} nowMs={nowMs} format={(v) => v} showSource />
        <SignalValue label="在不在玩" signal={snapshot.runtimeState} nowMs={nowMs} format={(v) => KIN_STATE_LABELS[v]} />
        <SignalValue label="游戏内连接" signal={snapshot.bridgeLink} nowMs={nowMs} format={(v) => LINK_STATE_LABELS[v]} />
        <SignalValue label="服务器连接" signal={snapshot.serverLink} nowMs={nowMs} format={(v) => LINK_STATE_LABELS[v]} />
        <SignalValue
          label="连接心跳"
          signal={snapshot.bridgeHeartbeat}
          nowMs={nowMs}
          format={(v) =>
            `序号 ${fieldText(v.lastSequence, (n) => String(n))} · 间隔 ${fieldText(v.intervalMs, (n) => `${formatNumber(n, 0)} 毫秒`)} · 操作权 ${fieldText(v.inputLeaseHeld, (b) => (b ? "有" : "没有"))}`
          }
        />
      </Panel>

      <PlayerVitalsPanel signal={snapshot.selfState} nowMs={nowMs} />

      <Panel title="会话与版本" note="会话代号变了，旧的操作权和旧数据就不能和新会话混用。" testId="panel-session">
        <SignalValue
          label="会话"
          signal={snapshot.session}
          nowMs={nowMs}
          format={(v) =>
            `${fieldText(v.sessionId, (s) => s)} · 代号 ${fieldText(v.generation, (g) => String(g))} · 方式 ${fieldText(v.mode, (m) => SESSION_MODE_LABELS[m])} · 起于 ${fieldText(v.startedAt, formatDateTime)} · 进程号 ${fieldText(v.pid, (p) => String(p))} · 覆盖层 ${fieldText(v.overlay, (o) => o)}`
          }
          showSource
        />
        <SignalValue
          label="世界"
          signal={snapshot.world}
          nowMs={nowMs}
          format={(v) =>
            `${fieldText(v.joined, (b) => (b ? "已进入" : "未进入"))} · 存档 ${fieldText(v.profileId, (p) => p)} · 名称 ${fieldText(v.profileName, (n) => n)} · 世界代号 ${fieldText(v.worldContext, (c) => c)} · 版本 ${fieldText(v.resolvedVersion, (r) => r)}`
          }
        />
        <SignalValue
          label="版本"
          signal={snapshot.versions}
          nowMs={nowMs}
          format={(v) =>
            `运行环境 ${fieldText(v.runtime, (r) => r)} · Java ${fieldText(v.java, (j) => j)} · 加载器 ${fieldText(v.fabricLoader, (f) => f)} · 游戏内连接 ${fieldText(v.bridge, (b) => b)} · 客户端文件包 ${fieldText(v.clientBundle, (c) => c)}`
          }
        />
      </Panel>

      <Panel title="记录和证据" note="这里只引用已经存下的内容，不据此说它测过或在线。" testId="panel-evidence">
        <SignalValue
          label="证据编号"
          signal={snapshot.evidence}
          nowMs={nowMs}
          format={(v) =>
            `运行 ${fieldText(v.runId, (r) => r)} · 第几次 ${fieldText(v.attempt, (a) => String(a))} · ${fieldText(v.bundleDigest, (d) => d)} · 存于 ${fieldText(v.sealedAt, formatDateTime)}`
          }
          showSource
        />
        <SignalValue label="实时画面" signal={snapshot.liveView} nowMs={nowMs} format={(v) => v.transport} />
        {isKnown(lease) ? null : <p className="muted">心跳读不到时，不能说他还在线。</p>}
      </Panel>
    </>
  );
}
