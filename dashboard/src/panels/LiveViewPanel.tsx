import { useCallback, useEffect, useState } from "react";
import styles from "./live.module.css";

export const LIVE_STATUS_URL = "/live/status";
export const LIVE_STREAM_URL = "/live/stream.mjpg";

type Phase = "checking" | "live" | "absent";
type Absence = "unreachable" | "waiting" | "capture-failed" | "image-failed";

interface RelayStatus {
  readonly streaming: boolean;
  readonly error: string | null;
  readonly last_frame_age_ms?: number | null;
}

const ABSENCE: Readonly<Record<Absence, { readonly title: string; readonly detail: string }>> = {
  unreachable: {
    title: "还没有游戏画面",
    detail: "带画面采集的会话开始后，这里会出现 Kin 在 Minecraft 里的实时画面。",
  },
  waiting: {
    title: "还没有收到游戏画面",
    detail: "游戏已经启动的话，画面通常在几秒内出现。",
  },
  "capture-failed": {
    title: "画面采集没有启动",
    detail: "这次会话没有打开画面采集，会话本身不受影响。",
  },
  "image-failed": {
    title: "画面中断了",
    detail: "连接断开了，画面没有继续传输。",
  },
};

const POLL_MS = 5_000;

/**
 * The game window, shown only when frames are actually arriving.
 *
 * The player is an `<img>` over the demo's MJPEG stream, not a video element and not
 * a canvas: the stream is ordinary multipart JPEG, and the browser paints it as it
 * arrives. Nothing here draws a stand-in picture. When the status route cannot be
 * reached, when the capture reports no frames, or when the image itself fails, the
 * stage says which of those happened and offers a reconnect.
 */
export function LiveViewPanel({
  kinName,
  worldName,
  activity,
  statusUrl = LIVE_STATUS_URL,
  streamUrl = LIVE_STREAM_URL,
}: {
  readonly kinName: string;
  readonly worldName?: string | undefined;
  readonly activity?: string | undefined;
  readonly statusUrl?: string;
  readonly streamUrl?: string;
}) {
  const [phase, setPhase] = useState<Phase>("checking");
  const [absence, setAbsence] = useState<Absence>("unreachable");
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState<RelayStatus | null>(null);

  const check = useCallback(async () => {
    try {
      const response = await fetch(statusUrl, { cache: "no-store" });
      if (!response.ok) throw new Error(`status ${response.status}`);
      const next = (await response.json()) as RelayStatus;
      setStatus(next);
      if (next.streaming) {
        setPhase("live");
      } else {
        setPhase("absent");
        setAbsence(next.error === null ? "waiting" : "capture-failed");
      }
    } catch {
      setStatus(null);
      setPhase("absent");
      setAbsence("unreachable");
    }
  }, [statusUrl]);

  useEffect(() => {
    void check();
    const timer = window.setInterval(() => {
      void check();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [check]);

  const retry = (): void => {
    setPhase("checking");
    setAttempt((value) => value + 1);
    void check();
  };

  const copy = ABSENCE[absence];

  return (
    <section className={styles.stage} data-testid="live-view" aria-label="Minecraft 画面">
      <div className={styles.screen}>
        {phase === "live" ? (
          <img
            key={attempt}
            className={styles.frame}
            src={`${streamUrl}?attempt=${attempt}`}
            alt="Kin 正在玩的 Minecraft 画面"
            onError={() => {
              setPhase("absent");
              setAbsence("image-failed");
            }}
          />
        ) : null}
        {phase === "live" ? (
          <div className={styles.liveBadge}>
            <span className={styles.liveDot} />
            实时
          </div>
        ) : null}
        {phase !== "live" ? (
          <div className={styles.absent}>
            <div className={styles.absentInner}>
              <p className={styles.absentTitle}>{phase === "checking" ? "正在连接游戏画面…" : copy.title}</p>
              <p className={styles.absentDetail}>
                {phase === "checking" ? "稍等片刻。" : copy.detail}
              </p>
              {phase === "absent" ? (
                <button className={styles.retry} type="button" onClick={retry}>
                  再试一次
                </button>
              ) : null}
            </div>
            <p className={styles.noFake}>
              没有画面时，这里不会放示例视频或旧截图。
            </p>
          </div>
        ) : null}
        <div className={styles.hud}>
          <span className={styles.kinName}>{kinName}</span>
          {worldName ? <span className={styles.hudItem}>{worldName}</span> : null}
          {activity ? <span className={styles.hudItem}>{activity}</span> : null}
        </div>
      </div>
      <p className={styles.caption}>
        {phase === "live"
          ? `画面来自这次会话的 Minecraft 窗口${status?.last_frame_age_ms == null ? "" : "，正在持续更新"}。`
          : "画面来自正在运行的 Minecraft 窗口；会话结束后会在这里断开。"}
      </p>
    </section>
  );
}
