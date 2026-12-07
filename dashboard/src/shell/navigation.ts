/**
 * The shell's navigation model.
 *
 * A page exists only when a real read backs it. The labels are the words a person
 * watching this Kin would use; the page ids stay stable so a saved link still
 * opens the same page.
 */

export type PageId = "overview" | "mind" | "task" | "timeline" | "memory" | "alerts" | "config" | "server" | "identity" | "session" | "recipes" | "data";

export interface NavItem {
  readonly id: PageId;
  readonly label: string;
  readonly hint: string;
}

export interface NavGroup {
  readonly id: string;
  readonly label: string;
  readonly items: readonly NavItem[];
}

export const NAV_GROUPS: readonly NavGroup[] = [
  {
    id: "watch",
    label: "看",
    items: [
      { id: "overview", label: "首页", hint: "实时画面，以及他现在在哪、身体怎么样、在做什么" },
      { id: "timeline", label: "经历", hint: "他做过的事，按时间从新到旧排列" },
      { id: "memory", label: "记忆", hint: "他记住的人、地点和答应过的事" },
    ],
  },
  {
    id: "understand",
    label: "了解",
    items: [
      { id: "mind", label: "他的状态", hint: "现在的目标、身体状态和最近一次动作" },
      { id: "task", label: "目标", hint: "他想完成的长期目标，以及已经做到哪一步" },
      { id: "recipes", label: "会做的配方", hint: "游戏里能合成的物品和缺什么材料" },
      { id: "alerts", label: "需要留意", hint: "需要人看一眼的问题，没有就明确说没有" },
    ],
  },
  {
    id: "settings",
    label: "设置",
    items: [
      { id: "config", label: "模型设置", hint: "连接用来做决定的模型" },
      { id: "server", label: "服务器设置", hint: "要进入的游戏服务器地址" },
      { id: "identity", label: "角色", hint: "名字、人格和保存下来的经历" },
      { id: "session", label: "会话", hint: "启动一次会话，或现在结束它" },
      { id: "data", label: "技术详情", hint: "每个数据来源现在能不能读、缺什么" },
    ],
  },
];

export const PAGES: readonly NavItem[] = NAV_GROUPS.flatMap((group) => [...group.items]);

export const DEFAULT_PAGE: PageId = "overview";

const BY_ID = new Map<string, NavItem>(PAGES.map((page) => [page.id, page]));

export function pageLabel(id: PageId): string {
  return BY_ID.get(id)?.label ?? id;
}

export function isPageId(value: string): value is PageId {
  return BY_ID.has(value);
}

/** `#timeline` → `"timeline"`; an unknown or empty fragment falls back to the default page. */
export function pageFromHash(hash: string): PageId {
  const fragment = hash.replace(/^#/, "").trim();
  return isPageId(fragment) ? fragment : DEFAULT_PAGE;
}
