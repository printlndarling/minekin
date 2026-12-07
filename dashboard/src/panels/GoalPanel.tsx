import type { KinReadAdapter } from "../domain/adapter";
import type { GoalFieldOrigin, GoalInfo } from "../domain/model";
import { useGoalRead } from "../hooks/useGoalController";
import { Panel } from "../components/Panel";
import { readingIsStale } from "../lib/format";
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
      : `启动时另外设置了${fields.join("、")}，但没有可用的目标产物，所以下次启动没有目标。`;
  }
  if (fields.length === 0) {
    return "下次启动会用这个目标；设置页里保存的值没有被启动时的设置覆盖。";
  }
  const all = fields.length === Object.keys(FIELD_LABELS).length;
  if (all) {
    return "下次启动会用启动时设置的这些值；设置页里保存的值不会覆盖它们。";
  }
  return `下次启动的目标里，${fields.join("、")}来自启动时的设置，其余来自设置页；同一项以启动时的设置为准。`;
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
      text: `保存的目标设置读不出来：${goal.loadError}。下次启动会不知道要做什么，请先到设置页重新保存一份。`,
    });
  }
  if (goal.environmentError !== null) {
    notes.push({
      kind: "environment",
      text: `启动时用的设置文件读不出来：${goal.environmentError}。下次启动会不知道要做什么，请修正或移走这个文件再试。`,
    });
  }
  if (goal.goalError !== null) {
    notes.push({
      kind: "goal",
      text: `启动时的设置和保存的目标合在一起仍然不能用：${goal.goalError}。下次启动会不知道要做什么，请改好再试。`,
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

/**
 * Which known limit a null plan names, in the operator's words. Two boundaries reach this panel
 * and they are not the same sentence: one says the catalog has no recipe for the product, the
 * other says the recipe is known but a step needs a grid wider than this build can open. The raw
 * token always rides along in the render, so the panel never paraphrases a boundary into hiding
 * the exact word the read returned.
 */
export function boundaryCopy(precondition: string): string {
  if (precondition === "CRAFT_GRID_TOO_SMALL") {
    return "这个配方要摆的合成格比现在能打开的大，所以暂时做不了。";
  }
  if (precondition === "CRAFT_RECIPE_UNAVAILABLE") {
    return "现有的配方名单里没有这个产物，所以列不出做法。名单只收了一部分配方，不是全部。";
  }
  return "有一个前提现在不满足，所以列不出做法。这不是全部配方都做不了。";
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
      title="他打算做什么"
      note="下次启动会照着这个目标做。这里只列计划和需要的材料，不代表已经开始做。"
      testId="panel-goal"
    >
      {isLoading && goal === null ? (
        <p className={styles.state} data-testid="goal-loading">
          正在读取目标…
        </p>
      ) : null}

      {failure !== null && goal === null ? (
        <p className={styles.readFailure} data-testid="goal-read-failure">
          这次没有读到目标：{failure.message}
        </p>
      ) : null}

      {goal === null ? null : (
        <>
          <GoalErrorNotes goal={goal} testIdPrefix="goal" className={styles.loadError} />

          <p className={styles.freshness} data-testid="goal-freshness">
            {readingIsStale(goal.observedAt, goal.staleAfterMs, nowMs)
              ? "这是上次读到的内容，之后没有更新。"
              : `读到于 ${goal.observedAt}。`}
          </p>

          {goal.configured === false ? (
            goal.loadError === null && goal.environmentError === null && goal.goalError === null ? (
              <p className={styles.empty} data-testid="goal-empty">
                还没有可用的目标产物。设置页保存的目标会在下次启动时使用；启动时另外设置的值优先。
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
                  <p className={styles.planTitle}>要依次做这些（先备料，再做成品）</p>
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
                    「需 N 个」是照这个目标算出的总数，不是背包里现在有的；「每批 ×M」是做一次要用的材料。这里都不代表已经做过，实际做过什么看「经历」页。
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
