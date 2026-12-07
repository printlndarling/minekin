import { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type { FormEvent } from "react";
import type { KinReadAdapter } from "../domain/adapter";
import type { ConfigFieldMeta } from "../domain/configPolicy";
import {
  CONFIG_GROUPS,
  buildSaveFields,
  configFieldsSignature,
  configIsStale,
  fieldsToDraft,
  validateConfigDraft,
} from "../domain/configPolicy";
import type { ConfigDraft } from "../domain/configPolicy";
import { useConfigController } from "../hooks/useConfigController";
import { Panel } from "../components/Panel";
import styles from "./config.module.css";

const SECRET_BOUNDARY_NOTE =
  "这里只保存变量名，不保存密钥本身。密钥留在启动时的环境里，不写进数据库、不回传到页面，也不写进日志。";
const WHOLE_DOCUMENT_NOTE =
  "保存会整份替换现有设置：留空的项会变成未设置。页面先检查一遍，最终仍由 Gateway 判断。被拒绝时会说明原因，原来的设置不变。";

/**
 * The settings surface the whole-project goal authorizes as the second Dashboard write: the
 * operator's model and goal configuration, persisted through `gateway/config_write.py`. The
 * read is reported above the form; the form below is the write, and it deliberately mirrors the
 * server's own gates — it validates on the same rules `configPolicy` reuses from `operator_config`
 * before enabling 保存, so a value the panel lets through is one it believes the Gateway accepts.
 * A refusal the server gives still renders here (named, not folded into a generic error) beside
 * the document that did NOT change. The CSRF token never reaches this component's state or markup.
 */
export function ConfigPanel({ adapter, nowMs }: { readonly adapter: KinReadAdapter; readonly nowMs: number }) {
  const controller = useConfigController(adapter);
  const modelTest = useMutation({
    mutationFn: (_context: { signature: string | null; draftRevision: number }) => adapter.testModel(),
    retry: false,
  });
  const { config } = controller;
  const signature = config === null ? null : configFieldsSignature(config);

  const [draft, setDraft] = useState<ConfigDraft>({});
  const [edited, setEdited] = useState(false);
  const [draftRevision, setDraftRevision] = useState(0);
  // A -> B -> A during a request must not make its old answer current again.
  useEffect(() => setDraftRevision((current) => current + 1), [signature]);
  // Re-seed only when the SAVED document's signature actually changes (initial load, or the refetch
  // after an accepted save). A poll that returns the same document leaves the operator's in-progress
  // edits untouched, because the signature is unchanged and this effect does not fire.
  const [seededSignature, setSeededSignature] = useState<string | null>(null);
  useEffect(() => {
    if (signature === null) return;
    if (signature === seededSignature) {
      if (edited && controller.outcome?.ok) setEdited(false);
      return;
    }
    // A different polled document is not permission to erase unsaved operator input.
    if (edited && !controller.outcome?.ok) return;
    setDraft(fieldsToDraft(config!.fields));
    setSeededSignature(signature);
    setEdited(false);
  }, [signature, seededSignature, config, edited, controller.outcome?.ok]);

  const externalChange = edited && signature !== null && signature !== seededSignature;
  useEffect(() => {
    if (!edited) return;
    const warn = (event: BeforeUnloadEvent): void => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [edited]);

  const errors = useMemo(
    () => (config === null ? {} : validateConfigDraft(draft, config.providers, config.policies)),
    [draft, config],
  );
  const valid = Object.keys(errors).length === 0;
  const editable = config !== null && !controller.pending;

  const onSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (config === null || controller.pending || !valid || externalChange) return;
    // The form sends the whole document (blanks dropped), matching save_from_request's replace
    // semantics — a field the body omits is written as unset.
    controller.submit({ fields: buildSaveFields(draft) });
  };

  const setField = (key: string, value: string): void => {
    setDraftRevision((current) => current + 1);
    setEdited(true);
    setDraft((current) => ({ ...current, [key]: value }));
    if (controller.outcome !== null) controller.clearOutcome();
  };

  const outcome = controller.outcome;
  // Resetting a pending mutation does not cancel its network request. Keep it busy,
  // and bind its eventual answer to the saved configuration and draft generation.
  const modelTestCurrent = !edited && modelTest.variables?.signature === signature &&
    modelTest.variables?.draftRevision === draftRevision;

  return (
    <Panel
      title="模型设置"
      note="设置用哪个模型做决定，以及他要做的目标。改完点保存。密钥只写变量名，密钥本身不保存在这里。"
      testId="panel-config"
    >
      {controller.isLoading && config === null ? (
        <p className={styles.state} data-testid="config-loading">
          正在读取设置…
        </p>
      ) : null}

      {controller.failure !== null && config === null ? (
        <p className={styles.readFailure} data-testid="config-read-failure">
          这次没有读到设置：{controller.failure.message}
        </p>
      ) : null}

      {config === null ? null : (
        <>
          {config.loadError !== null ? (
            <p className={styles.loadError} data-testid="config-load-error">
              保存的设置读不出来：{config.loadError}。下面的表单仍可编辑，保存会写入一份新的设置。
            </p>
          ) : null}

          <p className={styles.freshness} data-testid="config-freshness">
            {configIsStale(config, nowMs)
              ? "这是上次读到的设置，之后在别处可能已经改过。保存前请重新读取。"
              : `读到于 ${config.observedAt}。`}
          </p>

          <p className={styles.notice} data-testid="config-secret-boundary">
            {SECRET_BOUNDARY_NOTE}
          </p>
          <p className={styles.stability}>{WHOLE_DOCUMENT_NOTE}</p>
          {edited ? <p className={styles.notice} role="status" data-testid="config-unsaved">
            {externalChange ? "保存的设置在别处改过了。你的修改还在；请先放弃修改并重新读取，再改一次，免得互相覆盖。" :
              "有还没保存的修改。关闭或刷新会提醒；切换页面会丢掉这些修改，请先保存或放弃。"}
          </p> : null}

          <form className={styles.form} onSubmit={onSubmit}>
            {CONFIG_GROUPS.map((group) => (
              <fieldset key={group.id} className={styles.group} data-testid={`config-group-${group.id}`}>
                <legend className={styles.groupLabel}>{group.label}</legend>
                {group.note !== undefined ? (
                  <p className={styles.hint} data-testid={`config-group-note-${group.id}`}>
                    {group.note}
                  </p>
                ) : null}
                {group.fields.map((meta) => (
                  <ConfigField
                    key={meta.key}
                    meta={meta}
                    value={draft[meta.key] ?? ""}
                    error={errors[meta.key]}
                    providers={config.providers}
                    policies={config.policies}
                    editable={editable}
                    onChange={setField}
                  />
                ))}
              </fieldset>
            ))}

            <button
              type="submit"
              className={styles.submit}
              data-testid="config-submit"
              disabled={!valid || controller.pending || externalChange}
            >
              {controller.pending ? "保存中…" : "保存"}
            </button>
            <button type="button" className={styles.submit} disabled={!edited || controller.pending}
              onClick={() => {
                setDraftRevision((current) => current + 1);
                setDraft(fieldsToDraft(config.fields));
                setSeededSignature(signature);
                setEdited(false);
                controller.clearOutcome();
              }}>放弃修改，重新读取</button>
          </form>

          <p className={styles.notice}>
            测试连接会真的调用一次模型，可能产生费用，最多等 20 秒。它返回的内容不会执行游戏动作。
          </p>
          <button type="button" className={styles.submit} data-testid="model-test-submit"
            disabled={edited || controller.pending || modelTest.isPending || config.loadError !== null}
            onClick={() => modelTest.mutate({ signature, draftRevision })}>
            {modelTest.isPending ? "测试中…" : "测试连接"}
          </button>
          {modelTest.data !== undefined && modelTestCurrent ? (
            <p className={modelTest.data.ok && modelTest.data.value.status === "connected" ? styles.result : styles.refusal} role="status" data-testid="model-test-result">
              {modelTest.data.ok
                ? `${modelTest.data.value.status === "connected" ? "模型连接和回答格式都通过" : `模型不能用：${modelTest.data.value.reason}`} · 用时 ${modelTest.data.value.elapsedMs} 毫秒 · 调用 ${modelTest.data.value.modelCalls} 次 · 估算花费 ${modelTest.data.value.estimatedCostMicro}（不是供应商账单）`
                : `连接测试失败：${modelTest.data.failure.message}`}
            </p>
          ) : null}
          {!modelTest.isPending && (modelTest.data !== undefined || modelTest.isError) && !modelTestCurrent ? (
            <p className={styles.notice} role="status">测试期间设置又改了，刚才的结果对不上现在的设置，需要的话请再测一次。</p>
          ) : null}
          {modelTest.isError && modelTestCurrent ? <p className={styles.refusal} role="alert">
            测试没有完成，请检查本地数据服务是否连上，再试一次。
          </p> : null}

          {outcome?.ok && outcome.result !== null ? (
            <p className={styles.result} data-testid="config-result">
              已保存：写入了 {Object.keys(outcome.result.fields).length} 项
              {Object.keys(outcome.result.fields).length === 0 ? "（全部清空）" : ""}。
            </p>
          ) : null}

          {outcome !== null && !outcome.ok && outcome.failure !== null ? (
            <p className={styles.refusal} data-testid="config-refusal">
              保存被拒绝：{outcome.failure.message}
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}

function ConfigField({
  meta,
  value,
  error,
  providers,
  policies,
  editable,
  onChange,
}: {
  readonly meta: ConfigFieldMeta;
  readonly value: string;
  readonly error: string | undefined;
  readonly providers: readonly string[];
  readonly policies: readonly string[];
  readonly editable: boolean;
  readonly onChange: (key: string, value: string) => void;
}) {
  const id = `config-field-${meta.key}`;
  return (
    <div className={styles.field}>
      <label className={styles.inputLabel} htmlFor={id}>
        {meta.label}
      </label>
      {meta.provider || meta.policy ? (
        <select
          id={id}
          className={styles.input}
          value={value}
          disabled={!editable}
          data-testid={`config-input-${meta.key}`}
          aria-invalid={error !== undefined}
          aria-describedby={`${id}-hint`}
          onChange={(event) => onChange(meta.key, event.target.value)}
        >
          {meta.policy ? (
            <option value="">（未设置，默认 model）</option>
          ) : null}
          {(meta.policy ? policies : providers).map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          className={styles.input}
          type={meta.int ? "number" : "text"}
          value={value}
          placeholder={meta.placeholder}
          disabled={!editable}
          data-testid={`config-input-${meta.key}`}
          aria-invalid={error !== undefined}
          aria-describedby={`${id}-hint`}
          onChange={(event) => onChange(meta.key, event.target.value)}
        />
      )}
      <p className={styles.hint} id={`${id}-hint`}>
        {error !== undefined ? (
          <span className={styles.fieldError} data-testid={`config-error-${meta.key}`}>
            {error}
          </span>
        ) : (
          meta.hint
        )}
      </p>
    </div>
  );
}
