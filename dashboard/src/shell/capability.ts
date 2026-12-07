/**
 * What this dashboard can actually show, as a list rather than as a promise.
 *
 * `live` means a real source answers today. `gap` means the data does not exist
 * yet, and the row names what is missing. `reserved` means the capability exists
 * but this product deliberately does not open it. A new page has to appear here
 * with the source behind it, so a placeholder cannot re-enter as a tab.
 */

export type CapabilityState = "live" | "gap" | "reserved";

export interface CapabilityRow {
  readonly surface: string;
  readonly state: CapabilityState;
  /** The route or process that answers it, or the missing source that would have to. */
  readonly source: string;
  readonly detail: string;
}

export const CAPABILITY_STATE_LABELS: Record<CapabilityState, string> = {
  live: "已接入",
  gap: "未接入",
  reserved: "暂不开放",
};

export const CAPABILITY_ROWS: readonly CapabilityRow[] = [
  {
    surface: "当前状态、会话和版本",
    state: "live",
    source: "GET /api/v1/dashboard/snapshot",
    detail: "每一项都带自己的来源和读到时间；读不到就显示缺什么，不补默认值。",
  },
  {
    surface: "经历记录（含会话阶段和操作被拒的原因）",
    state: "live",
    source: "GET /api/v1/dashboard/timeline",
    detail: "阶段、操作权的授予和释放、拒绝原因都从记录里读出，页面不推断。",
  },
  {
    surface: "提醒",
    state: "live",
    source: "GET /api/v1/dashboard/alerts",
    detail: "「没有提醒」和「没有能判断提醒的来源」分开显示；当前 Core 没有提醒来源，所以读到的是后者。",
  },
  {
    surface: "角色名字",
    state: "live",
    source: "GET/POST /api/v1/dashboard/identity",
    detail: "只在会话停止时允许改名，需要明确确认，并按角色版本防止覆盖别人的修改。改名会改变离线编号，不会迁移服务器上的物品。",
  },
  {
    surface: "游戏画面",
    state: "live",
    source: "demo 会话里的 tools/live_view_stream.py",
    detail:
      "画面来自运行中的 Minecraft 窗口，经本机回环端口送到面板。只在 demo 会话运行期间存在；" +
      "没有媒体鉴权，也不是对外发布的产品视频通道。画面停了就显示停了，不拿旧截图或示例视频顶替。",
  },
  {
    surface: "目标、动作记录、失败原因和决策来源",
    state: "live",
    source: "GET /api/v1/dashboard/snapshot · skillSteps 组",
    detail:
      "每行来自一次动作结束时的记录，显示的是最近完成的动作，不是正在做的那一步。" +
      "没有目标、还没做过动作、没保存运行记录，都按缺少的内容显示，不写成 0 或空值。",
  },
  {
    surface: "人格、关系和模型花费",
    state: "gap",
    source: "只写在运行记录的 mind 段",
    detail: "花费和模型配置没有写进可读的事件记录；运行没有保存时，这里就看不到。没有来源就不显示数字。",
  },
  {
    surface: "实时推送",
    state: "gap",
    source: "目前只有轮询",
    detail: "页面每 5 秒主动读一次。没有推送通道，所以断开时表现为连续几次读不到。",
  },
  {
    surface: "结束会话",
    state: "live",
    source: "GET/POST /api/v1/dashboard/session",
    detail:
      "需要明确确认。先松开这个 Kin 按住的键，再停止能确认属于本产品的客户端进程；" +
      "无法确认归属的进程不碰。停止结果按实际发生的事报告。",
  },
  {
    surface: "开始会话",
    state: "live",
    source: "GET /api/v1/dashboard/session/job · POST /api/v1/dashboard/session/start",
    detail:
      "由 Gateway 自己监督的一次启动，使用已保存的服务器设置和探测到的版本；" +
      "有时间、动作步数和下载额度上限。刷新页面不会重新启动，取消或超时会先松开按键再停止客户端。",
  },
  {
    surface: "直接控制游戏（暂停、恢复、移动、注入按键）",
    state: "reserved",
    source: "本阶段有意不开放",
    detail: "面板不暂停、不恢复、不替 Kin 按键，也不保存任何凭据。这是产品边界，不是坏掉的缺口。",
  },
];
