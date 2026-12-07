import { useState } from "react";
import { Panel } from "../components/Panel";
import type { Field, SkillExperience } from "../domain/model";
import { formatDateTime } from "../lib/format";
import styles from "./identity.module.css";
import controls from "./timeline.module.css";

const RESULTS: Readonly<Record<string, string>> = {
  CONFIRMED: "已确认", FAILED: "失败", UNKNOWN: "结果未知", INTERRUPTED: "已中断", STARTED: "已开始",
};
const SOURCES: Readonly<Record<string, string>> = {
  model: "模型", local_reflection: "本地反思", OPERATOR_PLAN: "操作员计划", "": "未记录",
};

export function ExperiencesPanel({ experiences }: {
  readonly experiences: Field<readonly SkillExperience[]> | undefined;
}) {
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("all");
  const [result, setResult] = useState("all");
  const records = experiences !== undefined && "value" in experiences ? experiences.value : null;
  const terms = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const shown = records?.filter((record) => {
    const text = [record.skill, record.reason, record.event_id, record.run_id, record.session_id ?? ""]
      .join(" ").toLocaleLowerCase();
    return (source === "all" || record.decision_source === source)
      && (result === "all" || record.result === result)
      && terms.every((term) => text.includes(term));
  }) ?? [];
  const hasFilter = query !== "" || source !== "all" || result !== "all";
  return <Panel title="他最近做过的事" testId="panel-experiences"
    note="最多 8 条，可能包含这次正在跑的会话。以前做成或没做成，都不代表现在还能做；这里也不能重放动作。记录里没写当时的决定方式，本地执行也可能是旧版本失败后的回退，所以不回头猜。">
    {records === null ? <p className={styles.state}>
      {experiences !== undefined && "gap" in experiences ? experiences.gap.reason : "现在还没有读到经历。"}
    </p> : <>
      <div className={controls.toolbar}>
        <label className={controls.searchLabel}>搜索
          <input className={controls.search} type="search" value={query}
            placeholder="动作、原因或编号…" onChange={(event) => setQuery(event.target.value)} />
        </label>
        <label className={controls.searchLabel}>谁做的决定
          <select className={controls.search} value={source} onChange={(event) => setSource(event.target.value)}>
            <option value="all">全部来源</option>
            {Object.entries(SOURCES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className={controls.searchLabel}>结果
          <select className={controls.search} value={result} onChange={(event) => setResult(event.target.value)}>
            <option value="all">全部结果</option>
            {Object.entries(RESULTS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <button type="button" className={controls.chip} disabled={!hasFilter}
          onClick={() => { setQuery(""); setSource("all"); setResult("all"); }}>清除筛选</button>
      </div>
      <p className={styles.state} role="status">显示 {shown.length} / {records.length} 条；不代表全部经历。</p>
      {records.length === 0 ? <p className={styles.state}>读到了记录，但还没有做过什么。</p>
        : shown.length === 0 ? <p className={styles.state}>读到的经历里没有符合条件的。</p> : null}
      <ol aria-label="他最近做过的事">
      {shown.map((record) => <li key={record.event_id}>
        <h3>{record.skill} · {RESULTS[record.result] ?? record.result}</h3>
        <p>{formatDateTime(record.observed_at_utc)} · 谁做的决定：{SOURCES[record.decision_source] ?? record.decision_source}</p>
        {record.reason ? <p>原因：{record.reason}</p> : null}
        <details><summary>这次动作的编号</summary>
          <p className={styles.mono}>event={record.event_id} · position={record.event_position}</p>
          <p className={styles.mono}>run={record.run_id} · session={record.session_id ?? "未记录"}</p>
          <p>这是当时记下的结果，不代表现在还能做同样的事。</p>
        </details>
      </li>)}
    </ol></>}
  </Panel>;
}
