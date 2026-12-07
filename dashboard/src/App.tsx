import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { createAdapter, readDashboardConfig, type DashboardConfig } from "./adapters/config";
import { DataSourceBanner } from "./components/DataSourceBanner";
import type { MockScenarioId } from "./fixtures/mockFixtures";
import { deriveSessionProgress } from "./domain/sessionProgress";
import { useAlerts, useSnapshot, useTimeline } from "./hooks/useKinReads";
import { useNow } from "./hooks/useNow";
import { IdentityPanel } from "./panels/IdentityPanel";
import { ConfigPanel } from "./panels/ConfigPanel";
import { ServerPanel, useServerRead } from "./panels/ServerPanel";
import { SessionControlPanel } from "./panels/SessionControlPanel";
import { SessionStartPanel } from "./panels/SessionStartPanel";
import { GoalPanel } from "./panels/GoalPanel";
import { RecipeCoveragePanel } from "./panels/RecipeCoveragePanel";
import { MemoryPanel } from "./panels/MemoryPanel";
import { AlertsPanel } from "./panels/AlertsPanel";
import { CapabilityPanel } from "./panels/CapabilityPanel";
import { OverviewPanel } from "./panels/OverviewPanel";
import { MindBoundariesPanel, MindGoalPanel, MindMemoryPanel } from "./panels/MindPanel";
import { PlayerVitalsPanel } from "./panels/PlayerVitalsPanel";
import { SessionProgressPanel } from "./panels/SessionProgressPanel";
import { SkillStepPanel } from "./panels/SkillStepPanel";
import { TimelinePanel } from "./panels/TimelinePanel";
import { ContextBar } from "./components/ContextBar";
import { HomeSummary, RecentEvents } from "./panels/HomePanels";
import { LiveViewPanel } from "./panels/LiveViewPanel";
import { skillSentence } from "./domain/plainLanguage";
import { fieldValue } from "./domain/model";
import { isKnown } from "./domain/signals";
import { NAV_GROUPS, pageLabel, type PageId } from "./shell/navigation";
import { useHashRoute } from "./shell/useHashRoute";
import { IDENTITY_ENDPOINTS, READ_ENDPOINTS, CONFIG_ENDPOINTS, SESSION_ENDPOINTS, GOAL_ENDPOINTS, RECIPE_ENDPOINTS, MEMORY_ENDPOINTS } from "./adapters/gatewayAdapter";
import { useIdentityRead } from "./hooks/useIdentityController";
import { useConfigRead } from "./hooks/useConfigController";
import { useSessionRead } from "./hooks/useSessionController";
import { useGoalRead } from "./hooks/useGoalController";
import { useRecipeCoverageRead } from "./hooks/useRecipeCoverageController";
import { useMemoryRead } from "./hooks/useMemoryController";
import { readStatusOf, worstReadStatus, type ReadStatus } from "./shell/readStatus";
import styles from "./App.module.css";

export type { PageId } from "./shell/navigation";

export const READ_ONLY_STATEMENT =
  "看看这个 Kin 现在在 Minecraft 里做什么。状态和画面都来自真正运行的会话，不会用示例数据补空。";

export function App({
  config,
  initialPage,
}: {
  readonly config?: DashboardConfig;
  readonly initialPage?: PageId;
}) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  return (
    <QueryClientProvider client={client}>
      <Dashboard config={config} initialPage={initialPage} />
    </QueryClientProvider>
  );
}

function Dashboard({
  config,
  initialPage,
}: {
  readonly config: DashboardConfig | undefined;
  readonly initialPage: PageId | undefined;
}) {
  const resolved = useMemo(() => config ?? readDashboardConfig(window.location.search), [config]);
  const [scenario, setScenario] = useState<MockScenarioId>(resolved.scenario);
  const [page, selectPage] = useHashRoute(initialPage);
  const mainRef = useRef<HTMLElement>(null);
  const adapter = useMemo(
    () => createAdapter(resolved, resolved.adapter === "mock" ? scenario : resolved.scenario),
    [resolved, scenario],
  );
  const descriptor = useMemo(() => adapter.describe(), [adapter]);
  const nowMs = useNow(1_000);
  const snapshotRead = useSnapshot(adapter);
  const timelineRead = useTimeline(adapter, [], 50);
  const alertsRead = useAlerts(adapter);
  const identityRead = useIdentityRead(adapter);
  const configRead = useConfigRead(adapter);
  const serverRead = useServerRead(adapter);
  const sessionRead = useSessionRead(adapter);
  const goalRead = useGoalRead(adapter);
  const recipeRead = useRecipeCoverageRead(adapter);
  const memoryRead = useMemoryRead(adapter);
  const sessionProgress = useMemo(() => deriveSessionProgress(timelineRead.items), [timelineRead.items]);
  const kinName =
    identityRead.identity?.username ??
    (isKnown(snapshotRead.snapshot.kinId) ? snapshotRead.snapshot.kinId.value : "这个 Kin");
  const worldSignal = snapshotRead.snapshot.world;
  const worldName = (() => {
    if (!isKnown(worldSignal) || fieldValue(worldSignal.value.joined) !== true) return undefined;
    const name = fieldValue(worldSignal.value.profileName);
    return name === null || name === "" ? undefined : name;
  })();
  const skillGroup = snapshotRead.snapshot.skillSteps;
  const activity = isKnown(skillGroup) ? fieldValue(skillGroup.value.skill) : null;
  const activityText = activity === null ? undefined : skillSentence(activity);

  const snapshotStatus = readStatusOf(
    { isLoading: snapshotRead.isLoading, failure: snapshotRead.failure },
    { nowMs, health: snapshotRead.health },
  );
  const timelineStatus = readStatusOf(timelineRead, { nowMs });
  const alertsStatus = readStatusOf(alertsRead, { nowMs });
  const identityStatus = readStatusOf(identityRead, { nowMs });
  const configStatus = readStatusOf(configRead, { nowMs });
  const sessionStatus = readStatusOf(sessionRead, { nowMs });
  const goalStatus = readStatusOf(goalRead, { nowMs });
  const recipeStatus = readStatusOf(recipeRead, { nowMs });
  const memoryStatus = readStatusOf(memoryRead, { nowMs });

  const statusFor: Record<PageId, ReadStatus> = {
    overview: snapshotStatus,
    mind: worstReadStatus([snapshotStatus, goalStatus, memoryStatus]),
    task: goalStatus,
    timeline: timelineStatus,
    memory: memoryStatus,
    alerts: alertsStatus,
    config: configStatus,
    server: readStatusOf(serverRead, { nowMs }),
    identity: identityStatus,
    session: sessionStatus,
    recipes: recipeStatus,
    data: snapshotStatus,
  };

  const changeScenario = (next: MockScenarioId): void => {
    setScenario(next);
    if (resolved.adapter === "mock") {
      // The fragment is what selects the page, and `replaceState` with a bare query would
      // drop it: keeping both means a scenario switch cannot teleport the operator.
      window.history.replaceState(null, "", `?adapter=mock&scenario=${next}#${page}`);
    }
  };

  return (
    <div className={styles.shell}>
      <a className={styles.skipLink} href="#dashboard-content" onClick={(event) => {
        event.preventDefault();
        mainRef.current?.focus();
      }}>跳到当前面板</a>
      <header className={styles.header}>
        <div>
          <h1 className={styles.title}>MineKin</h1>
          <p className={styles.subtitle}>{READ_ONLY_STATEMENT}</p>
        </div>
      </header>

      <DataSourceBanner
        descriptor={descriptor}
        scenario={scenario}
        onScenarioChange={changeScenario}
        failure={snapshotRead.failure}
        isFetching={snapshotRead.isFetching}
        health={snapshotRead.health}
        nowMs={nowMs}
      />

      <ContextBar
        snapshot={snapshotRead.snapshot}
        nowMs={nowMs}
        identityRead={identityRead}
        snapshotHealth={snapshotRead.health}
        progress={sessionProgress}
        timelineFailure={timelineRead.failure}
        alertsEnvelope={alertsRead.envelope}
        alertsFailure={alertsRead.failure}
      />

      <div className={styles.body}>
        <nav className={styles.nav} aria-label="面板">
          {NAV_GROUPS.map((group) => (
            <div key={group.id} className={styles.group}>
              <p className={styles.groupLabel}>{group.label}</p>
              {group.items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={page === item.id ? styles.navActive : styles.navItem}
                  aria-current={page === item.id ? "page" : "false"}
                  title={item.hint}
                  onClick={() => selectPage(item.id)}
                >
                  <span className={statusFor[item.id].tone === "bad" ? styles.dotBad : statusFor[item.id].tone === "warn" ? styles.dotWarn : styles.dotOk} />
                  <span className={styles.navText}>
                    <span className={styles.navLabel}>{item.label}</span>
                    <span className={styles.navStatus}>{statusFor[item.id].text}</span>
                  </span>
                </button>
              ))}
            </div>
          ))}
        </nav>

        <main ref={mainRef} id="dashboard-content" tabIndex={-1} className={styles.main} data-testid={`page-${page}`} aria-label={pageLabel(page)}>
          {page === "overview" ? (
            <>
              <LiveViewPanel kinName={kinName} worldName={worldName} activity={activityText} />
              <HomeSummary snapshot={snapshotRead.snapshot} progress={sessionProgress} nowMs={nowMs} />
              <RecentEvents
                items={timelineRead.items}
                isLoading={timelineRead.isLoading}
                failure={timelineRead.failure}
                nowMs={nowMs}
              />
              <details className={styles.technical}>
                <summary>技术详情</summary>
                <p className={styles.schema} data-testid="schema-version">
                  数据格式 <code>{snapshotRead.snapshot.schemaVersion || "未定"}</code>
                </p>
                <OverviewPanel snapshot={snapshotRead.snapshot} nowMs={nowMs} />
                <SessionProgressPanel
                  progress={sessionProgress}
                  nowMs={nowMs}
                  isLoading={timelineRead.isLoading}
                  failure={timelineRead.failure}
                />
                <SkillStepPanel snapshot={snapshotRead.snapshot} />
              </details>
            </>
          ) : null}
          {page === "mind" ? (
            <>
              <MindGoalPanel adapter={adapter} nowMs={nowMs} />
              <PlayerVitalsPanel signal={snapshotRead.snapshot.selfState} nowMs={nowMs} />
              <SkillStepPanel snapshot={snapshotRead.snapshot} />
              <MindMemoryPanel adapter={adapter} nowMs={nowMs} />
              <MindBoundariesPanel liveView={snapshotRead.snapshot.liveView} />
            </>
          ) : null}
          {page === "task" ? <GoalPanel adapter={adapter} nowMs={nowMs} /> : null}
          {page === "recipes" ? <RecipeCoveragePanel adapter={adapter} nowMs={nowMs} /> : null}
          {page === "memory" ? <MemoryPanel adapter={adapter} nowMs={nowMs} /> : null}
          {page === "timeline" ? (
            <TimelinePanel items={timelineRead.items} isLoading={timelineRead.isLoading} failure={timelineRead.failure} />
          ) : null}
          {page === "alerts" ? (
            <AlertsPanel envelope={alertsRead.envelope} isLoading={alertsRead.isLoading} failure={alertsRead.failure} />
          ) : null}
          {page === "config" ? <ConfigPanel adapter={adapter} nowMs={nowMs} /> : null}
          {page === "server" ? <ServerPanel adapter={adapter} /> : null}
          {page === "identity" ? <IdentityPanel adapter={adapter} nowMs={nowMs} /> : null}
          {page === "session" ? <><SessionStartPanel adapter={adapter} /><SessionControlPanel adapter={adapter} nowMs={nowMs} /></> : null}
          {page === "data" ? (
            <CapabilityPanel
              descriptor={descriptor}
              config={resolved}
              schemaVersion={snapshotRead.snapshot.schemaVersion}
              rows={[
                { label: "当前状态", path: READ_ENDPOINTS.snapshot, status: snapshotStatus },
                { label: "经历记录", path: READ_ENDPOINTS.timeline, status: timelineStatus },
                { label: "提醒", path: READ_ENDPOINTS.alerts, status: alertsStatus },
                { label: "模型设置", path: CONFIG_ENDPOINTS.config, status: configStatus },
                { label: "服务器设置", path: "/api/v1/dashboard/server", status: statusFor.server },
                { label: "角色", path: IDENTITY_ENDPOINTS.identity, status: identityStatus },
                { label: "会话状态", path: SESSION_ENDPOINTS.session, status: sessionStatus },
                { label: "目标", path: GOAL_ENDPOINTS.goal, status: goalStatus },
                { label: "配方名单", path: RECIPE_ENDPOINTS.recipe, status: recipeStatus },
                { label: "记忆", path: MEMORY_ENDPOINTS.memory, status: memoryStatus },
              ]}
            />
          ) : null}
        </main>
      </div>

      <footer className={styles.footer}>
        <p>状态每 5 秒自动刷新。模型、服务器和角色的设置只在对应页面提交。</p>
        <p>每个数据来源当前是否能读、缺什么，在「技术详情」里逐条列出。</p>
      </footer>
    </div>
  );
}
