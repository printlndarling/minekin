import type { TimelineEvent } from "./model";

/**
 * The words this dashboard shows a person.
 *
 * Core's ledger keeps event-type names and skill identifiers in its own vocabulary;
 * those stay the record's words. This file adds a short Chinese sentence for the
 * names the interface actually presents, and hands back the original token for
 * anything it does not know. A missing gloss is visible, never guessed into a
 * different fact.
 */

const EVENT_TITLES: Readonly<Record<string, string>> = {
  SessionProcessStarted: "游戏客户端启动",
  SessionProcessFailed: "游戏客户端没能启动",
  BridgeHelloAccepted: "游戏里的桥接连上了",
  JoinObserved: "进入服务器",
  PlayableEstablished: "进入世界，可以开始玩了",
  InputLeaseGranted: "拿到操作权",
  InputReleased: "松开按键，交还操作权",
  InputRefused: "一次操作被拒绝",
  SessionInterrupted: "会话中断",
  ClientProcessExited: "游戏客户端关闭",
  ResourcePackPolicyApplied: "资源包设置已应用",
  SessionStateTransitioned: "会话状态变化",
  SessionIdentityCompared: "身份核对",
  SkillStepRecorded: "完成一个动作",
  AutonomousRunHalted: "自主运行结束",
  PlayerStateObserved: "读到身体状态",
  CommitmentRecorded: "记下一个承诺",
  CommitmentClosed: "一个承诺收尾",
  CommitmentRejected: "一个承诺没有记下",
  BeliefRecorded: "记下一个判断",
  BeliefRejected: "一个判断没有记下",
  AuthPolicyFrozen: "登录规则确定",
  PlayerChatObserved: "听到玩家说话",
  SessionPauseRequested: "请求暂停",
  SessionPaused: "会话暂停",
  SessionResumeRequested: "请求继续",
  SessionResumed: "会话继续",
  ModelDecisionRecorded: "模型做出一个决定",
  DecisionRecorded: "做出一个决定",
};

const SKILL_NAMES: Readonly<Record<string, string>> = {
  break_seen_block: "挖掉眼前的方块",
  collect_dropped: "捡起掉落物",
  consume_item: "吃点东西",
  select_hotbar: "切换手中的物品",
  fight_back: "还击",
  retreat: "后退躲开",
  move_forward: "向前走",
  look_at: "看向目标",
  aim: "瞄准",
  craft: "合成物品",
  craft_all: "批量合成",
  trade: "和村民交易",
  approach: "走近目标",
  place_block: "放下方块",
  use_item: "使用物品",
  deposit: "把物品放进箱子",
  accept_offer: "接受交易",
};

const RESULTS: Readonly<Record<string, string>> = {
  CONFIRMED: "已经完成",
  FAILED: "没有做成",
  UNKNOWN: "结果还不知道",
  INTERRUPTED: "做到一半停下了",
  SUCCEEDED: "已经完成",
};

export function eventSentence(event: TimelineEvent): string {
  return EVENT_TITLES[event.title] ?? event.title;
}

export function skillSentence(skill: string): string {
  return SKILL_NAMES[skill] ?? skill;
}

export function resultSentence(token: string): string {
  return RESULTS[token] ?? token;
}
