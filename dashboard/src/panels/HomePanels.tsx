import type { ReadFailure } from "../domain/adapter";
import { TIMELINE_KIND_LABELS } from "../domain/labels";
import type { KinSnapshot, TimelineEvent } from "../domain/model";
import { fieldValue } from "../domain/model";
import type { SessionProgress } from "../domain/sessionProgress";
import { freshnessOf, isKnown } from "../domain/signals";
import { eventSentence, resultSentence, skillSentence } from "../domain/plainLanguage";
import { formatAge, formatNumber } from "../lib/format";
import styles from "./home.module.css";

interface Card {
  readonly id: string;
  readonly label: string;
  readonly title: string;
  readonly detail: string;
  readonly tone: "ok" | "warn" | "muted";
}

function cardsFor(snapshot: KinSnapshot, progress: SessionProgress, nowMs: number): readonly Card[] {
  const world = isKnown(snapshot.world) ? snapshot.world.value : null;
  const joined = world === null ? null : fieldValue(world.joined);
  const version = world === null ? null : fieldValue(world.resolvedVersion);
  const profile = world === null ? null : fieldValue(world.profileName);
  const state = isKnown(snapshot.runtimeState) ? snapshot.runtimeState.value : null;

  let where: Card;
  if (joined === true) {
    where = {
      id: "where",
      label: "他在哪",
      title: "已经在服务器里",
      detail: [profile, version === null ? null : `Minecraft ${version}`]
        .filter((part): part is string => part !== null && part !== "")
        .join(" · ") || "正在这个世界里活动。",
      tone: "ok",
    };
  } else if (joined === false) {
    where = {
      id: "where",
      label: "他在哪",
      title: "还没进入世界",
      detail: "客户端已经启动，正在连接服务器。",
      tone: "muted",
    };
  } else if (state === "running") {
    where = {
      id: "where",
      label: "他在哪",
      title: "不知道在哪个世界",
      detail: "客户端在运行，但还没有读到世界信息。",
      tone: "warn",
    };
  } else {
    where = {
      id: "where",
      label: "他在哪",
      title: "现在没有在玩",
      detail: progress.terminal === null ? "没有正在进行的会话。" : `上一次会话：${progress.terminal.label}。`,
      tone: "muted",
    };
  }

  const selfSignal = isKnown(snapshot.selfState) ? snapshot.selfState : null;
  const self = selfSignal?.value ?? null;
  const fresh = selfSignal !== null && freshnessOf(selfSignal, nowMs) === "fresh";
  const body: Card =
    self === null || selfSignal === null
      ? {
          id: "body",
          label: "身体怎么样",
          title: "还没有身体状态",
          detail: "客户端没有报生命和饱食度。",
          tone: "warn",
        }
      : {
          id: "body",
          label: "身体怎么样",
          title: `${formatNumber(self.health, 0)} 点生命`,
          detail: `${fresh ? "" : "上次看到 · "}饱食度 ${formatNumber(self.food, 0)} / 20 · ${formatAge(selfSignal.observedAt, nowMs)}`,
          tone: fresh ? "ok" : "warn",
        };

  const group = snapshot.skillSteps;
  let doing: Card;
  if (isKnown(group)) {
    const skill = fieldValue(group.value.skill);
    const result = fieldValue(group.value.result);
    const reason = fieldValue(group.value.decisionReason);
    if (skill === null) {
      doing = {
        id: "doing",
        label: "正在做什么",
        title: state === "running" ? "正在准备下一步" : "暂时空闲",
        detail: "还没有记录到具体动作。",
        tone: "muted",
      };
    } else {
      doing = {
        id: "doing",
        label: "正在做什么",
        title: skillSentence(skill),
        detail: [result === null ? null : resultSentence(result), reason]
          .filter((part): part is string => part !== null && part !== "")
          .join(" · ") || "最近完成的一步。",
        tone: result === "CONFIRMED" ? "ok" : result === null ? "muted" : "warn",
      };
    }
  } else {
    doing = {
      id: "doing",
      label: "正在做什么",
      title: state === "running" ? "正在玩" : state === "idle" ? "现在空闲" : "不知道在不在玩",
      detail: "还没有读到动作记录。",
      tone: state === "running" ? "ok" : "muted",
    };
  }

  return [where, body, doing];
}

export function HomeSummary({
  snapshot,
  progress,
  nowMs,
}: {
  readonly snapshot: KinSnapshot;
  readonly progress: SessionProgress;
  readonly nowMs: number;
}) {
  const cards = cardsFor(snapshot, progress, nowMs);
  return (
    <div className={styles.cards} data-testid="home-summary">
      {cards.map((card) => (
        <section key={card.id} className={styles.card} data-testid={`home-${card.id}`}>
          <p className={styles.cardLabel}>{card.label}</p>
          <p className={styles.cardTitle}>{card.title}</p>
          <p className={styles.cardDetail}>{card.detail}</p>
        </section>
      ))}
    </div>
  );
}

export function RecentEvents({
  items,
  isLoading,
  failure,
  nowMs,
  limit = 6,
}: {
  readonly items: readonly TimelineEvent[];
  readonly isLoading: boolean;
  readonly failure: ReadFailure | null;
  readonly nowMs: number;
  readonly limit?: number;
}) {
  const newest = [...items]
    .sort((left, right) => Date.parse(right.at) - Date.parse(left.at))
    .slice(0, limit);
  return (
    <section className={styles.recent} data-testid="home-recent" aria-label="最近发生的事">
      <div className={styles.recentHead}>
        <h2 className={styles.recentTitle}>最近发生的事</h2>
        <a className={styles.more} href="#timeline">
          查看全部
        </a>
      </div>
      {failure !== null ? (
        <p className={styles.recentEmpty}>读取失败，先不显示旧记录。</p>
      ) : isLoading && newest.length === 0 ? (
        <p className={styles.recentEmpty}>正在读取…</p>
      ) : newest.length === 0 ? (
        <p className={styles.recentEmpty}>还没有记录。启动一次会话后，这里会一条条出现。</p>
      ) : (
        <ol className={styles.recentList}>
          {newest.map((event) => (
            <li key={event.eventId} className={styles.recentItem}>
              <span className={styles.recentTime}>{formatAge(event.at, nowMs)}</span>
              <span className={styles.recentWhat}>{eventSentence(event)}</span>
              <span className={styles.recentKind}>{TIMELINE_KIND_LABELS[event.kind]}</span>
            </li>
          ))}
        </ol>
      )}
      <p className={styles.recentNote}>只显示最近几条；完整的记录在「经历」页。</p>
    </section>
  );
}
