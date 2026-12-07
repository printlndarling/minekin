import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { KinReadAdapter } from "../domain/adapter";
import type { SessionStartRequest } from "../domain/model";
import { Panel } from "../components/Panel";
import { useServerRead } from "./ServerPanel";
import { SessionJobProgress } from "./SessionJobProgress";
import styles from "./config.module.css";

export function SessionStartPanel({ adapter }: { readonly adapter: KinReadAdapter }) {
  const serverRead = useServerRead(adapter);
  const server = serverRead.config;
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["session-job", adapter.describe().id],
    queryFn: ({ signal }) => adapter.sessionJob(signal), refetchInterval: 1000, refetchOnWindowFocus: false });
  const [confirmed, setConfirmed] = useState(false);
  const [remote, setRemote] = useState(false);
  const [mode, setMode] = useState("observe");
  const [duration, setDuration] = useState("300");
  const [steps, setSteps] = useState("24");
  const [download, setDownload] = useState("0");
  const context = useRef(0);
  const start = useMutation({ mutationFn: async (request: SessionStartRequest) => {
    const submittedContext = context.current;
    return { result: await adapter.startSession(request), context: submittedContext };
  }, retry: false,
    onSuccess: () => { setConfirmed(false); void client.invalidateQueries({ queryKey: ["session-job", adapter.describe().id] }); } });
  useEffect(() => {
    context.current += 1;
    setConfirmed(false); setRemote(false);
    // A request may already have started a client. Never discard its pending lock.
    if (!start.isPending) start.reset();
  }, [adapter, server?.revision, mode, duration, steps, download, start.reset]);
  const job = query.data?.ok ? query.data.value.job : null;
  const active = job !== null && ["preparing", "supervising", "stopping"].includes(job.phase);
  const requiresRemote = server?.fields !== null && server?.fields !== undefined && !["127.0.0.1", "::1"].includes(server.fields.host);
  const whole = (text: string, min: number, max: number) => /^\d+$/.test(text) && Number(text) >= min && Number(text) <= max;
  const valid = whole(duration, 1, 3600) && whole(download, 0, 2048) && (mode === "observe" || whole(steps, 1, 64));
  const ready = server?.fields !== null && server?.fields !== undefined && server.loadError === null &&
    !serverRead.isError && serverRead.failure === null && !query.isError && query.data?.ok === true;
  useEffect(() => { if (!ready) { setConfirmed(false); setRemote(false); } }, [ready]);
  const result = start.data?.context === context.current ? start.data.result : undefined;
  return <Panel title="开始玩" note="点下面才会启动。后台会准备游戏文件、计时，并在到点或出错时停下。刷新页面不会再启动一次。" testId="panel-session-start">
    <p>{server?.fields ? `要进的服务器：${server.fields.host}:${server.fields.port}` : "先到「服务器设置」保存地址。"}</p>
    <form className={styles.form} onSubmit={(event) => { event.preventDefault(); if (!ready || !confirmed || !valid || active || start.isPending || (requiresRemote && !remote)) return;
      start.mutate({ confirm: true, serverRevision: server!.revision, allowRemote: remote, maxDownloadBytes: Number(download) * 1024 * 1024,
        durationSeconds: Number(duration), autonomousSteps: mode === "observe" ? 0 : Number(steps) }); }}>
      <label className={styles.field}>运行方式<select value={mode} disabled={active || start.isPending} onChange={(e) => setMode(e.target.value)}>
        <option value="observe">只是进去看看（不调用模型）</option><option value="autonomous">按保存的模型和目标自己玩</option></select></label>
      <label className={styles.field}>最多玩多久（秒，1–3600）<input value={duration} disabled={active || start.isPending} onChange={(e) => setDuration(e.target.value)} /></label>
      {mode === "autonomous" ? <label className={styles.field}>最多做几个动作（1–64）<input value={steps} disabled={active || start.isPending} onChange={(e) => setSteps(e.target.value)} /></label> : null}
      <label className={styles.field}>最多下载多少（MiB，0 表示只用已经有的文件）<input value={download} disabled={active || start.isPending} onChange={(e) => setDownload(e.target.value)} /></label>
      {requiresRemote ? <label><input type="checkbox" checked={remote} disabled={active || start.isPending} onChange={(e) => { setRemote(e.target.checked); setConfirmed(false); }} />允许连接这个已保存的远程服务器</label> : null}
      <label><input type="checkbox" data-testid="session-start-confirm" checked={confirmed} disabled={!ready || active || start.isPending} onChange={(e) => setConfirmed(e.target.checked)} />我知道要启动的是这个角色，进的是上面这个服务器</label>
      <button className={styles.submit} data-testid="session-start-submit" disabled={!ready || !confirmed || !valid || active || start.isPending || (requiresRemote && !remote)}>{start.isPending ? "正在启动…" : "开始"}</button>
    </form>
    {result ? <p role="status" data-testid="session-start-result">{result.ok ? "已经请求启动，等真正进入世界的消息。" : `没有启动：${result.failure.message}`}</p> : null}
    {start.isError ? <p role="alert">启动请求没有完成，请检查本地数据服务是否连上。</p> : null}
    {query.data && !query.data.ok ? <p role="alert">读不到启动进度：{query.data.failure.message}</p> : null}
    {query.isError ? <p role="alert">读不到启动进度；恢复读取后请重新确认再启动。</p> : null}
    {serverRead.isError || serverRead.failure !== null ? <p role="alert">读不到服务器设置；恢复读取后请重新确认再启动。</p> : null}
    {job ? <SessionJobProgress job={job} /> : <p>还没有启动过。</p>}
  </Panel>;
}
