import type { Field, SavedPersona } from "../domain/model";
import { Panel } from "../components/Panel";
import styles from "./identity.module.css";

const TRAITS: Readonly<Record<string, string>> = {
  social_initiative: "社交主动性", cooperation: "合作倾向", orderliness: "秩序倾向",
  curiosity: "好奇心", risk_tolerance: "风险容忍度",
};
const VALUES: Readonly<Record<string, string>> = {
  autonomy: "自主", fairness: "公平", resource_security: "资源保障",
  belonging: "归属", exploration: "探索", creation: "创造",
};

export function SavedPersonaPanel({ persona }: { readonly persona: Field<SavedPersona> | undefined }) {
  const value = persona !== undefined && "value" in persona ? persona.value : null;
  return <Panel title="他的性格" testId="panel-saved-persona"
    note="这些倾向跟着角色保存，启动或改名都不会重新抽。它们不是固定动作，也不代表模型真的已经这样表现过。">
    {value === null ? <p className={styles.state} data-testid="persona-gap">
      {persona !== undefined && "gap" in persona ? persona.gap.reason : "现在读不到性格设置，也不会自动生成一份默认的。"}
    </p> : <>
      <dl className={styles.fields}>
        {Object.entries(TRAITS).map(([name, label]) => <div className={styles.field} key={name}>
          <dt className={styles.label}>{label}</dt>
          <dd className={styles.value}>{value.traits[name]} / 9</dd>
        </div>)}
      </dl>
      <p className={styles.stability}>每项是 1 到 9 的倾向，不是熟练度，也不是成功率。</p>
      <h3 className={styles.inputLabel}>他更看重什么</h3>
      <ol aria-label="他更看重什么">
        {value.value_priority.map((name) => <li key={name}>{VALUES[name]}</li>)}
      </ol>
      <details><summary>这份性格从哪来</summary>
        <p className={styles.mono}>{value.algorithm} · v{value.schema_version}</p>
        <p className={styles.mono}>manifest_sha256={value.manifest_sha256}</p>
      </details>
    </>}
  </Panel>;
}
