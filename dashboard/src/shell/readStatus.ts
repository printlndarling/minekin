import type { ReadFailure, ReadFailureKind } from "../domain/adapter";
import type { ReadHealth } from "../hooks/useKinReads";
import type { Tone } from "../components/Pill";
import { formatSpan } from "../lib/format";

export const FAILURE_KIND_LABELS: Record<ReadFailureKind, string> = {
  not_configured: "还没填地址",
  disconnected: "没有连上",
  timeout: "等了太久",
  contract_mismatch: "数据格式对不上",
  permission_denied: "没有权限",
  cancelled: "已取消",
  write_refused: "没有接受",
  unknown: "读到的东西不对",
};

export interface ReadLike {
  readonly isLoading: boolean;
  readonly failure: ReadFailure | null;
}

export interface ReadStatus {
  readonly tone: Tone;
  readonly text: string;
}

/**
 * One shape for “is this read channel answering”.
 *
 * The frozen contract gives the panel a poll and nothing else, so a dead channel is only
 * ever visible as reads that did not land. Each of the three ways that happens has to be
 * named apart: a read that never started, a read that just failed once, and a chain of
 * failed polls are three different operator actions.
 */
export function readStatusOf(
  read: ReadLike,
  options: { readonly nowMs: number; readonly health?: ReadHealth },
): ReadStatus {
  const { nowMs, health } = options;
  if (read.failure !== null) {
    return { tone: "bad", text: `失败 · ${FAILURE_KIND_LABELS[read.failure.kind]}` };
  }
  if (health !== undefined && health.failureStreak > 0) {
    const since =
      health.firstFailureAtMs === null ? "" : ` · ${formatSpan(nowMs - health.firstFailureAtMs)}`;
    return { tone: "bad", text: `连续 ${health.failureStreak} 次未落${since}` };
  }
  if (read.isLoading) return { tone: "muted", text: "读取中" };
  return { tone: "ok", text: "在读" };
}

const TONE_ORDER: Record<Tone, number> = { bad: 3, warn: 2, muted: 1, ok: 0 };

/**
 * One page can rest on more than one read. Its navigation dot has to answer the operator's
 * question — is anything on this page not answering — so the worst member wins: a failed
 * read is not hidden by a healthy one beside it, and a page still loading is not reported
 * as fully read. An empty list is "read", not a failure: a page with no channel has nothing
 * to complain about.
 */
export function worstReadStatus(statuses: readonly ReadStatus[]): ReadStatus {
  let worst: ReadStatus = { tone: "ok", text: "在读" };
  for (const status of statuses) {
    if (TONE_ORDER[status.tone] > TONE_ORDER[worst.tone]) worst = status;
  }
  return worst;
}
