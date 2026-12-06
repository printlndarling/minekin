import type { KinReadAdapter } from "../domain/adapter";
import type { GoalFieldOrigin, GoalInfo } from "../domain/model";
import { useGoalRead } from "../hooks/useGoalController";
import { Panel } from "../components/Panel";
import styles from "./goal.module.css";

const FIELD_LABELS: Record<GoalFieldOrigin, string> = {
  goal_product_id: "产物",
  goal_quantity: "数量",
  goal_source_item_id: "来源物品",
  goal_direction: "说明",
};

/**
 * Where the goal the panel shows came from, in the operator's words. The read
 * resolves the same sources a launch does, so this sentence has to be a fact
 * about that resolution, not a restatement of the config page. The cases are
 * kept apart because they call for different actions: change the config page,
 * change the env file or shell, or set a product at all.
 */
export function goalSourceNote(goal: GoalInfo): string {
  if (goal.loadError !== null || goal.environmentError !== null || goal.goalError !== null) {
    return "";
  }
  const fields = goal.fieldsFromEnvironment.map((field) => FIELD_LABELS[field]);
  if (!goal.configured) {
    // The empty state already says no goal is set. A sentence here earns its
    // place only when it adds the source fact the empty state cannot carry: the
    // environment wrote some fields and they still did not make a goal.
    return fields.length === 0
      ? ""
      : `启动环境写了${fields.join("、")}，但没有可用的目标产物，所以下次运行没有目标。`;
  }
  if (fields.length === 0) {
    return "这是下次运行使用的目标，启动环境没有覆盖其中任何一项；配置页修改的是保存的设置。";
  }
  const all = fields.length === Object.keys(FIELD_LABELS).length;
  if (all) {
    return "下次运行使用的目标全部来自启动环境；配置页只改保存的设置，不会覆盖这些值。";
  }
  return `下次运行使用的目标里，${fields.join("、")}来自启动环境；同一项以启动环境为准，配置页只改保存的设置。`;
}

export type GoalErrorKind = "load" | "environment" | "goal";

/**
 * The three read failures in the operator's words, each tied to the field it came
 * from. The task page and the mind page keep their own styling and test ids, but
 * this sentence-to-field mapping has one definition so the two pages cannot name
 * different sources for the same document.
 */
export function goalErrorNotes(
  goal: GoalInfo,
): readonly { readonly kind: GoalErrorKind; readonly text: string }[] {
  const notes: { kind: GoalErrorKind; text: string }[] = [];
  if (goal.loadError !== null) {
    notes.push({
      kind: "load",
      text: `保存的目标设置读不出来：${goal.loadError}。下次运行无法确定目标，配置页保存一份干净的设置后重读。`,
    });
  }
  if (goal.environmentError !== null) {
    notes.push({
      kind: "environment",
      text: `启动环境文件读不出来：${goal.environmentError}。下次运行无法确定目标，修正或移除该文件后重读。`,
    });
  }
  if (goal.goalError !== null) {
    notes.push({
      kind: "goal",
      text: `启动环境与保存设置合并后的目标无法使用：${goal.goalError}。下次运行无法确定目标，修正后重读。`,
    });
  }
  return notes;
}

export function GoalErrorNotes({
  goal,
  testIdPrefix,
  className,
}: {
  readonly goal: GoalInfo;
  readonly testIdPrefix: string;
  readonly className: string | undefined;
}) {
  return (
    <>
      {goalErrorNotes(goal).map((note) => (
        <p key={note.kind} className={className} data-testid={`${testIdPrefix}-${note.kind}-error`}>
          {note.text}
        </p>
      ))}
    </>
  );
}

export function goalIsStale(observedAt: string, staleAfterMs: number, nowMs: number): boolean {
  const at = Date.parse(observedAt);
  if (Number.isNaN(at)) return true;
  return nowMs - at > staleAfterMs;
}

/**
 * Which known limit a null plan names, in the operator's words. Two boundaries reach this panel
 * and they are not the same sentence: one says the catalog has no recipe for the product, the
 * other says the recipe is known but a step needs a grid wider than this build can open. The raw
 * token always rides along in the render, so the panel never paraphrases a boundary into hiding
 * the exact word the read returned.
 */
export function boundaryCopy(precondition: string): string {
  if (precondition === "CRAFT_GRID_TOO_SMALL") {
    return "该配方需要更大的合成网格，当前配方知识没有提供可达到该网格的前提。";
  }
  if (precondition === "CRAFT_RECIPE_UNAVAILABLE") {
    return "该产物不在当前精选目录内，因此没有可投影的合成计划。这是目录覆盖的已知边界，不是通用合成能力；小目录只是暂时回退，不能冒充全量知识来源。";
  }
  return "该目标因一处前提限制无法投影出合成计划。这是已知边界，不是通用合成能力。";
}

/**
 * The 任务 page. It consumes the pure goal read (`gateway/goal_read.py`) through the adapter seam and
 * renders exactly what that document claims: the goal a launch would use, the gross build plan the
 * curated catalog implies, or — when the goal stops short of a runnable plan — the one named boundary
 * that says why (an out-of-cover recipe, or a grid this build cannot yet open).
 * There is no write here; a goal is set on the config page, and this panel deliberately reports no live
 * progress (the read carries gross counts, never a bag snapshot) so it can neither fake advancement nor
 * leak a token the seam already refuses to surface.
 */
export function GoalPanel({ adapter, nowMs }: { readonly adapter: KinReadAdapter; readonly nowMs: number }) {
  const { goal, failure, isLoading } = useGoalRead(adapter);

  return (
    <Panel
      title="任务 · 目标与合成计划"
      note="查看下次运行会使用的目标与合成材料预算。配置页修改保存的目标；启动环境里的设置优先。"
      testId="panel-goal"
    >
      {isLoading && goal === null ? (
        <p className={styles.state} data-testid="goal-loading">
          正在读取目标…
        </p>
      ) : null}

      {failure !== null && goal === null ? (
        <p className={styles.readFailure} data-testid="goal-read-failure">
          目标读数失败（{failure.kind}）：{failure.message}
        </p>
      ) : null}

      {goal === null ? null : (
        <>
          <GoalErrorNotes goal={goal} testIdPrefix="goal" className={styles.loadError} />

          <p className={styles.freshness} data-testid="goal-freshness">
            {goalIsStale(goal.observedAt, goal.staleAfterMs, nowMs)
              ? "读数已陈旧：以最新一次成功读取为准。"
              : `读数新鲜（观测于 ${goal.observedAt}）。`}
          </p>

          {goal.configured === false ? (
            goal.loadError === null && goal.environmentError === null && goal.goalError === null ? (
              <p className={styles.empty} data-testid="goal-empty">
                还没有可用的目标产物。配置页保存的目标会在下次运行使用；启动环境里设置的目标项优先。
              </p>
            ) : null
          ) : (
            <>
              <div className={styles.milestone} data-testid="goal-milestone">
                <p className={styles.direction}>{goal.milestone?.direction ?? ""}</p>
                <dl className={styles.facts}>
                  <div className={styles.fact}>
                    <dt>产物</dt>
                    <dd data-testid="goal-product">{goal.milestone?.productId ?? ""}</dd>
                  </div>
                  <div className={styles.fact}>
                    <dt>数量</dt>
                    <dd data-testid="goal-quantity">{goal.milestone?.quantity ?? 0}</dd>
                  </div>
                  <div className={styles.fact}>
                    <dt>来源物品</dt>
                    <dd data-testid="goal-source">{goal.milestone?.sourceItemId ?? ""}</dd>
                  </div>
                </dl>
              </div>

              {goal.precondition !== null ? (
                <p className={styles.boundary} data-testid="goal-boundary">
                  合成边界：{boundaryCopy(goal.precondition)}（{goal.precondition}）
                </p>
              ) : null}

              {goal.plan !== null ? (
                <div className={styles.plan} data-testid="goal-plan">
                  <p className={styles.planTitle}>目录推得的合成计划（按合成顺序，先配料后成品）</p>
                  <ol className={styles.steps}>
                    {goal.plan.map((step) => (
                      <li key={step.productId} className={styles.step} data-testid={`goal-step-${step.productId}`}>
                        <p className={styles.stepHead}>
                          <span className={styles.stepProduct}>{step.productId}</span>
                          <span className={styles.stepCount}>需 {step.requiredTotal} 个（总量）</span>
                        </p>
                        <ul className={styles.materials}>
                          {step.materials.map((material) => (
                            <li key={material.itemId} className={styles.material}>
                              <span>{material.itemId}</span>
                              <span className={styles.materialCount}>每批 ×{material.count}</span>
                            </li>
                          ))}
                        </ul>
                      </li>
                    ))}
                  </ol>
                  <p className={styles.planCaveat}>
                    「需 N 个（总量）」是该目标推得的总量、非背包已有；「每批 ×M」是单次合成的消耗。二者都不是执行确认；实际进展请查看会话动作记录。
                  </p>
                </div>
              ) : null}
            </>
          )}

          {goalSourceNote(goal) !== "" ? (
            <p className={styles.stability} data-testid="goal-source-note">
              {goalSourceNote(goal)}
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}
