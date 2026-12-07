import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type { KinReadAdapter } from "../domain/adapter";
import { KIN_STATE_LABELS } from "../domain/labels";
import { DEFAULT_IDENTITY_NAME, identityIsStale, isValidUsername } from "../domain/identityPolicy";
import { useIdentityController } from "../hooks/useIdentityController";
import { Panel } from "../components/Panel";
import styles from "./identity.module.css";
import { SavedPersonaPanel } from "./SavedPersonaPanel";
import { ExperiencesPanel } from "./ExperiencesPanel";

const STABILITY_NOTE =
  `新身份默认 ${DEFAULT_IDENTITY_NAME}；启动、重试、死亡或换服都不会随机改名——名字是持久化身份的一部分，只有这里的一次显式确认才能改动它。`;

/**
 * The identity-settings surface the card authorizes. Everything above the form is read-only
 * reporting of the stored identity; the form below is the single write the shell is allowed
 * to make, and it deliberately mirrors the server's own gates: the submit is reachable only
 * when the Kin is stopped, the name is valid, and the operator has confirmed the
 * UUID-changes consequence. A refusal the server gives still renders here (named, not folded
 * into a generic error) beside the identity that did NOT change.
 */
export function IdentityPanel({ adapter, nowMs }: { readonly adapter: KinReadAdapter; readonly nowMs: number }) {
  const controller = useIdentityController(adapter);
  const [draft, setDraft] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const { identity } = controller;

  useEffect(() => setConfirmed(false), [identity?.identityRevision, identity?.renameAllowed]);

  const trimmed = draft.trim();
  const nameValid = isValidUsername(trimmed);
  const sameAsCurrent = identity !== null && trimmed === identity.username;

  const onSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (identity === null || !identity.renameAllowed || !nameValid || !confirmed || controller.pending) return;
    // expectedRevision is the compare-and-swap token: whatever identity Core held at the
    // last poll. A concurrent rename advances it, and the server refuses on mismatch rather
    // than overwriting the newer name.
    controller.submit({ username: trimmed, confirm: true, expectedRevision: identity.identityRevision });
    setConfirmed(false);
  };

  const outcome = controller.outcome;

  return (
    <><Panel
      title="角色"
      note="这是他在游戏里的名字。改名会换一个身份；请先停掉会话，再确认改名。"
      testId="panel-identity"
    >
      {controller.isLoading && identity === null ? (
        <p className={styles.state} data-testid="identity-loading">
          正在读取名字…
        </p>
      ) : null}

      {controller.failure !== null && identity === null ? (
        <p className={styles.readFailure} data-testid="identity-read-failure">
          这次没有读到名字：{controller.failure.message}
        </p>
      ) : null}

      {identity === null ? null : (
        <>
          <dl className={styles.fields}>
            <div className={styles.field}>
              <dt className={styles.label}>Kin</dt>
              <dd className={styles.value}>{identity.kinId}</dd>
            </div>
            <div className={styles.field}>
              <dt className={styles.label}>用户名</dt>
              <dd className={styles.value} data-testid="identity-username">
                {identity.username}
              </dd>
            </div>
            <div className={styles.field}>
              <dt className={styles.label}>离线身份编号</dt>
              <dd className={styles.mono} data-testid="identity-uuid">
                {identity.uuidCanonical}
              </dd>
            </div>
            <div className={styles.field}>
              <dt className={styles.label}>名字版本</dt>
              <dd className={styles.value} data-testid="identity-revision">
                {identity.identityRevision}
              </dd>
            </div>
            <div className={styles.field}>
              <dt className={styles.label}>会话状态</dt>
              <dd className={styles.value} data-testid="identity-state">
                {KIN_STATE_LABELS[identity.state]}
              </dd>
            </div>
          </dl>

          <p className={styles.freshness} data-testid="identity-freshness">
            {identityIsStale(identity, nowMs)
              ? "这是上次读到的名字，之后可能改过。改名之前请重新读取。"
              : `读到于 ${identity.observedAt}。`}
          </p>

          <p className={styles.notice} data-testid="identity-notice">
            {identity.notice}
          </p>
          <p className={styles.stability}>{STABILITY_NOTE}</p>

          <form className={styles.form} onSubmit={onSubmit}>
            <label className={styles.inputLabel} htmlFor="identity-new-name">
              新名字（3-16 位字母、数字或下划线）
            </label>
            <input
              id="identity-new-name"
              className={styles.input}
              type="text"
              value={draft}
              maxLength={16}
              disabled={!identity.renameAllowed || controller.pending}
              onChange={(event) => {
                setDraft(event.target.value);
                setConfirmed(false);
                if (outcome !== null) controller.clearOutcome();
              }}
            />
            {!nameValid && trimmed !== "" ? (
              <p className={styles.hint} data-testid="identity-name-hint">
                名字需为 3-16 位字母、数字或下划线。
              </p>
            ) : null}
            {sameAsCurrent ? (
              <p className={styles.hint} data-testid="identity-same-name">
                与当前名字相同，提交不会改动身份。
              </p>
            ) : null}

            <label className={styles.confirm}>
              <input
                type="checkbox"
                checked={confirmed}
                disabled={!identity.renameAllowed || controller.pending}
                onChange={(event) => {
                  setConfirmed(event.target.checked);
                  if (outcome !== null) controller.clearOutcome();
                }}
              />
              <span>我明白：改名会得到一个全新的身份编号，游戏里已有的物品和进度不会跟过来。</span>
            </label>

            <button
              type="submit"
              className={styles.submit}
              data-testid="identity-submit"
              disabled={!identity.renameAllowed || !nameValid || !confirmed || controller.pending}
            >
              {controller.pending ? "提交中…" : "确认改名"}
            </button>

            {!identity.renameAllowed ? (
              <p className={styles.caption} data-testid="identity-locked">
                只有会话停下来才能改名（现在：{KIN_STATE_LABELS[identity.state]}）。
              </p>
            ) : null}
          </form>

          {outcome?.ok && outcome.result !== null ? (
            <p className={styles.result} data-testid="identity-result">
              {outcome.result.status === "renamed"
                ? `名字已改成 ${outcome.result.after.username}${outcome.result.uuidChanged ? "，身份编号也跟着变了" : ""}。`
                : "名字没有变，身份也没有变。"}
            </p>
          ) : null}

          {outcome !== null && !outcome.ok && outcome.failure !== null ? (
            <p className={styles.refusal} data-testid="identity-refusal">
              改名没有被接受：{outcome.failure.message}
            </p>
          ) : null}
        </>
      )}
    </Panel>
      {identity === null ? null : <SavedPersonaPanel persona={identity.persona} />}
      {identity === null ? null : <ExperiencesPanel experiences={identity.experiences} />}
    </>
  );
}
