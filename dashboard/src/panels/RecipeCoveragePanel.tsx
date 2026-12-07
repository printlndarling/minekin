import { useState } from "react";
import type { KinReadAdapter } from "../domain/adapter";
import type { RecipeRow } from "../domain/model";
import { useRecipeCoverageRead } from "../hooks/useRecipeCoverageController";
import { Panel } from "../components/Panel";
import { readingIsStale } from "../lib/format";
import styles from "./recipe.module.css";

const SOURCE_NOTE =
  "这份名单随游戏版本保存，只收了一部分配方，不是游戏里所有能做的物品。这里只显示名单写明的范围，不写入，也不代表他已经做过这些合成。";

function provenanceLabel(row: RecipeRow): string {
  return row.provenance === "live_confirmed" ? "在真实运行里见过" : "来自游戏数据，还没在运行里见过";
}

/**
 * The 配方知识 page. It consumes the pure recipe-coverage read (`gateway/recipe_read.py`) through the
 * adapter seam and renders exactly what that document claims: the single version the rows describe,
 * the hard-wired `universal: false` boundary, the covered region split into watched and curated, and
 * one row per known craft with its grid shape, per-batch cost, yield, and whether the two-by-two grid
 * this build opens can hold it. There is no write here and no fabricated progress: a row is catalog
 * knowledge, not a claim that anything was crafted this session. A recipe whose shape exceeds the
 * opened grid (a three-by-three pickaxe) is marked as beyond what this build can lay out — the same
 * boundary the task page names with `CRAFT_GRID_TOO_SMALL`, stated here as data rather than paraphrased.
 */
export function RecipeCoveragePanel({
  adapter,
  nowMs,
}: {
  readonly adapter: KinReadAdapter;
  readonly nowMs: number;
}) {
  const { coverage, failure, isLoading } = useRecipeCoverageRead(adapter);
  const [search, setSearch] = useState("");
  const terms = search.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const recipes = (coverage?.recipes ?? []).filter((row) => {
    const text = [row.productId, row.recipeId, ...row.ingredients.map((ingredient) => ingredient.itemId)]
      .join(" ").toLowerCase();
    return terms.every((term) => text.includes(term));
  });

  return (
    <Panel
      title="会做的配方"
      note="这里列出名单里有哪些合成、要什么材料、合成格多大。名单不完整，也不代表他现在有这些材料。"
      testId="panel-recipe"
    >
      {isLoading && coverage === null ? (
        <p className={styles.state} data-testid="recipe-loading">
          正在读取配方…
        </p>
      ) : null}

      {failure !== null && coverage === null ? (
        <p className={styles.readFailure} data-testid="recipe-read-failure">
          这次没有读到配方：{failure.message}
        </p>
      ) : null}

      {coverage === null ? null : (
        <>
          <p className={styles.freshness} data-testid="recipe-freshness">
            {readingIsStale(coverage.observedAt, coverage.staleAfterMs, nowMs)
              ? "这是上次读到的名单，之后没有更新。"
              : `读到于 ${coverage.observedAt}。`}
          </p>

          <div className={styles.boundary} data-testid="recipe-boundary">
            <p className={styles.boundaryHead}>
              游戏版本 <code>{coverage.gameVersion}</code> · 名单里有 <code>{coverage.covered.length}</code> 个产物 ·
              现在能摆 {coverage.playerGridSide}×{coverage.playerGridSide} 的合成格
            </p>
            <p className={styles.boundaryNote} data-testid="recipe-universal-false">
              {SOURCE_NOTE}
            </p>
          </div>

          <dl className={styles.split}>
            <div className={styles.splitGroup} data-testid="recipe-live">
              <dt>在真实运行里见过</dt>
              <dd>
                {coverage.liveConfirmed.length === 0
                  ? "（无）"
                  : coverage.liveConfirmed.map((id) => (
                      <code key={id} className={styles.tag}>
                        {id}
                      </code>
                    ))}
              </dd>
            </div>
            <div className={styles.splitGroup} data-testid="recipe-curated">
              <dt>只在名单里，还没见过</dt>
              <dd>
                {coverage.curatedUnwatched.length === 0
                  ? "（无）"
                  : coverage.curatedUnwatched.map((id) => (
                      <code key={id} className={styles.tag}>
                        {id}
                      </code>
                    ))}
              </dd>
            </div>
          </dl>

          <div>
            <label htmlFor="recipe-search">搜索物品或材料</label>
            <input id="recipe-search" type="search" value={search}
              onChange={(event) => setSearch(event.target.value)} placeholder="例如 oak_log planks" />
            <button type="button" disabled={search.length === 0} onClick={() => setSearch("")}>清空搜索</button>
            <p role="status">显示 {recipes.length} / {coverage.recipes.length} 个配方。这里只是名单，不代表这次合成过。</p>
          </div>

          {coverage.recipes.length === 0 ? (
            <p className={styles.empty} data-testid="recipe-empty">
名单里现在没有可列出的配方。
            </p>
          ) : recipes.length === 0 ? (
            <p className={styles.empty}>名单里没有符合条件的配方；这不代表游戏里做不出这个物品。</p>
          ) : (
            <ul className={styles.rows}>
              {recipes.map((row) => (
                <li
                  key={row.productId}
                  className={styles.row}
                  data-testid={`recipe-row-${row.productId}`}
                  data-fits={row.fitsPlayerGrid ? "true" : "false"}
                >
                  <p className={styles.rowHead}>
                    <span className={styles.rowProduct}>{row.productId}</span>
                    <span className={styles.rowShape}>
                      {row.gridWidth}×{row.gridHeight} · 每批产出 {row.yields}
                    </span>
                  </p>
                  <p className={styles.rowProvenance} data-testid={`recipe-provenance-${row.productId}`}>
                    来源：{provenanceLabel(row)}
                  </p>
                  {row.fitsPlayerGrid ? null : (
                    <p className={styles.gridBoundary} data-testid={`recipe-grid-boundary-${row.productId}`}>
                      这个形状是 {row.gridWidth}×{row.gridHeight}，比现在能摆的 {coverage.playerGridSide}×
                      {coverage.playerGridSide} 大，需要先能放下或打开工作台。
                    </p>
                  )}
                  <ul className={styles.materials}>
                    {row.ingredients.map((ingredient) => (
                      <li key={ingredient.itemId} className={styles.material}>
                        <span>{ingredient.itemId}</span>
                        <span className={styles.materialCount}>每批 ×{ingredient.count}</span>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}

          <p className={styles.caveat}>
            每行是一次合成要摆的形状、产出和材料。名单里的内容不代表已经做过，也不代表现在背包里有什么；「在真实运行里见过」只是说以前有一次运行确认过这个配方。
          </p>
        </>
      )}
    </Panel>
  );
}
