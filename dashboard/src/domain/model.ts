import type { Signal, SignalStatus } from "./signals";

/**
 * The frozen read model of `docs/gateway-dashboard-readonly-contract-2026-09-28.md`.
 * The Gateway server and this frontend must answer/consume this exact literal;
 * any other version is a `contract_mismatch`, not a fallback (§2.3).
 */
export const SNAPSHOT_SCHEMA_VERSION = "kin-dashboard-readmodel/1.0.0";

/**
 * Only the three values Core's `ObservedState` carries. `paused` and `recovering`
 * were dropped by the contract census (§3): nothing produces them, so the union
 * must not let a UI show them.
 */
export type KinRuntimeState = "idle" | "running" | "unresolved";

export type LinkState = "connected" | "connecting" | "disconnected";

export type SessionMode = "A_companion" | "B_standalone";

/**
 * One member inside a `known` group. The group has a carrier, but each member
 * either carries a value or travels as a named gap (§3: C-tier fields have no
 * producer in Core and must render as such, never as a defaulted value).
 */
export type FieldGapStatus = "unknown" | "unavailable" | "not_wired";

export interface FieldGap {
  readonly status: FieldGapStatus;
  readonly reason: string;
}

export type Field<T> = { readonly value: T } | { readonly gap: FieldGap };

export function filled<T>(value: T): Field<T> {
  return { value };
}

export function gapField<T>(status: FieldGapStatus, reason: string): Field<T> {
  return { gap: { status, reason } };
}

/** The value of a filled member, or null when it is a gap — never a default. */
export function fieldValue<T>(field: Field<T>): T | null {
  return "value" in field ? field.value : null;
}

export function fieldGap<T>(field: Field<T>): FieldGap | null {
  return "value" in field ? null : field.gap;
}

export interface SessionInfo {
  readonly sessionId: Field<string>;
  readonly generation: Field<number>;
  readonly startedAt: Field<string>;
  readonly pid: Field<number>;
  readonly overlay: Field<string>;
  readonly mode: Field<SessionMode>;
}

export interface WorldInfo {
  readonly profileId: Field<string>;
  readonly profileName: Field<string>;
  readonly worldContext: Field<string>;
  readonly epoch: Field<number>;
  readonly joined: Field<boolean>;
  readonly resolvedVersion: Field<string>;
}

export interface VersionSet {
  readonly runtime: Field<string>;
  readonly bridge: Field<string>;
  readonly clientBundle: Field<string>;
  readonly java: Field<string>;
  readonly fabricLoader: Field<string>;
}

export interface Heartbeat {
  readonly lastSequence: Field<number>;
  readonly lastObservedAt: Field<string>;
  readonly intervalMs: Field<number>;
  readonly inputLeaseHeld: Field<boolean>;
}

/**
 * `dimension` and `guiOpen` were removed: the contract census (§3) found no
 * carrier for either, and this group is a whole-group gap in practice.
 * health/food do have a carrier (`SelfStateValue`), so they stay as plain
 * numbers inside the group value.
 */
export interface SelfState {
  readonly health: number;
  readonly food: number;
}

export interface EvidenceRef {
  readonly runId: Field<string>;
  readonly attempt: Field<number>;
  readonly bundleDigest: Field<string>;
  readonly sealedAt: Field<string>;
}

/**
 * The `skillSteps` group: the newest `SkillStepRecorded` ledger row of the newest run,
 * as `gateway/readmodel.py::_skill_steps_group` projects it. Every member is a `Field`
 * because each one is empty *by construction* for some legal run shape — a scripted
 * `--skill-plan` run has no goal, a CONFIRMED step has no failure reason, a local
 * decision never reached a model — and the Gateway renders those as named gaps rather
 * than as `""` or `0`. `decisionReason` is the one member that is prose rather than a
 * token: the mind's own sentence for choosing the step, kept separate from `reason`,
 * which is the outcome's failure token. `survivalPhase` is the body's condition on the
 * reading the decision was made from, before later readings judged the outcome; it is
 * not the current body and not a claim about the world after the step. `result` and
 * `decisionSource` stay plain strings:
 * they are Core's own enum tokens projected verbatim, and a new token from Core must
 * render rather than fail the whole snapshot decode. `modelCost`/`modelConfig` never
 * carry a value: Core records them only in the run document, which this read surface
 * does not parse.
 * `behaviorParameters` and mind-input provenance are read from a run document: each lands
 * as a value only for a sealed, verified bundle that carries a run document, and stays a
 * named `not_wired` gap otherwise. It is a backward-compatible addition, so the decoder
 * tolerates a snapshot from an older projection byte that omits the member entirely.
 * Persona/history are recorded inputs, not proof of model adoption or current world facts.
 */
export interface SkillStepInfo {
  readonly goal: Field<string>;
  readonly stepIndex: Field<number>;
  readonly skill: Field<string>;
  readonly result: Field<string>;
  readonly reason: Field<string>;
  readonly attribution: Field<string>;
  readonly decisionSource: Field<string>;
  readonly decisionReason: Field<string>;
  readonly survivalPhase: Field<string>;
  readonly modelRefusal: Field<string>;
  readonly stepCount: Field<number>;
  readonly modelCost: Field<string>;
  readonly modelConfig: Field<string>;
  readonly behaviorParameters: Field<string>;
  readonly personaContext: Field<string>;
  readonly sessionHistory: Field<string>;
}

export interface MediaStreamRef {
  readonly available: boolean;
  readonly transport: "webrtc" | "hls" | "mjpeg";
  readonly url: string;
  readonly startedAt: string;
}

export interface KinSnapshot {
  readonly schemaVersion: string;
  readonly kinId: Signal<string>;
  readonly runtimeState: Signal<KinRuntimeState>;
  readonly bridgeLink: Signal<LinkState>;
  readonly serverLink: Signal<LinkState>;
  readonly session: Signal<SessionInfo>;
  readonly world: Signal<WorldInfo>;
  readonly skillSteps: Signal<SkillStepInfo>;
  readonly versions: Signal<VersionSet>;
  readonly bridgeHeartbeat: Signal<Heartbeat>;
  readonly selfState: Signal<SelfState>;
  readonly evidence: Signal<EvidenceRef>;
  readonly liveView: Signal<MediaStreamRef>;
}

export type TimelineKind =
  | "observation"
  | "decision"
  | "intent"
  | "input"
  | "server_feedback"
  | "reflex"
  | "fault"
  | "session";

export type TimelineOutcome = "applied" | "rejected" | "expired" | "released" | "unknown";

export interface TimelineEvent {
  readonly eventId: string;
  readonly kind: TimelineKind;
  readonly at: string;
  readonly monotonicMs: number | null;
  readonly generation: number | null;
  readonly sequence: number | null;
  readonly title: string;
  readonly detail: string | null;
  readonly outcome: TimelineOutcome;
  readonly sourceRef: string;
}

export type AlertSeverity = "info" | "warning" | "critical";

export type AlertState = "active" | "resolved" | "acknowledged";

export type AlertComponent = "runtime" | "bridge" | "launcher" | "gateway" | "media" | "database";

export interface Alert {
  readonly alertId: string;
  readonly severity: AlertSeverity;
  readonly state: AlertState;
  readonly component: AlertComponent;
  readonly title: string;
  readonly detail: string | null;
  readonly firstSeenAt: string;
  readonly lastSeenAt: string | null;
  readonly sourceRef: string;
}

/**
 * The alerts envelope frozen by §5.3 (`ALERT_SOURCE_AMBIGUITY`): a bare empty
 * array would read as "nothing is wrong" when the truth is "nothing decides
 * what wrong would be". `reason` must be non-empty whenever the status is not
 * `known`; `known` with zero alerts means 「没有告警」, any other status with
 * zero alerts means 「无告警源」— two different UI facts.
 */
export interface AlertsEnvelope {
  readonly status: SignalStatus;
  /** "" only when `status === "known"`; every gap carries Core's own reason. */
  readonly reason: string;
  readonly alerts: readonly Alert[];
}

/**
 * The identity read model of `docs/stable-player-name-2026-09-29.md`. Unlike the three
 * frozen snapshot reads, this is a flat document — `gateway/identity.py` answers it whole
 * for one stopped Kin, so there is no per-field Signal to degrade. A decode mismatch is a
 * whole-read `contract_mismatch`, never a partial fill.
 */
export const IDENTITY_SCHEMA_VERSION = "kin-dashboard-identity/1.0.0";

/**
 * Who this Kin currently is, as Core's identity service stores it. `renameAllowed`
 * mirrors the exact predicate the write enforces (a stopped session), so the panel
 * disables the form for the same reason the server would refuse rather than guessing
 * from a poll that raced a launch.
 */
export interface IdentityInfo {
  readonly kinId: string;
  readonly username: string;
  readonly uuidCanonical: string;
  readonly identityRevision: number;
  readonly state: KinRuntimeState;
  readonly renameAllowed: boolean;
  readonly notice: string;
  readonly observedAt: string;
  readonly staleAfterMs: number;
  readonly persona?: Field<SavedPersona>;
  readonly experiences?: Field<readonly SkillExperience[]>;
}

export interface SkillExperience {
  readonly event_id: string;
  readonly event_position: number;
  readonly run_id: string;
  readonly session_id: string | null;
  readonly observed_at_utc: string;
  readonly source: "CORE";
  readonly trust_class: "CORE";
  readonly skill: string;
  readonly result: string;
  readonly reason: string;
  readonly decision_source: string;
}

export interface SavedPersona {
  readonly manifest_sha256: string;
  readonly schema_version: number;
  readonly algorithm: string;
  readonly traits: Readonly<Record<string, number>>;
  readonly value_priority: readonly string[];
}

/** One identity snapshot as a rename report carries it: the name and its derived UUID. */
export interface IdentityViewSnapshot {
  readonly username: string;
  readonly uuidCanonical: string;
  readonly identityRevision: number;
}

/**
 * A confirmed rename submission. `confirm` is the literal `true` type so no call site can
 * submit without having consciously set the confirmation flag, and `expectedRevision` is
 * the revision the operator reviewed — the compare-and-swap that refuses a stale write.
 */
export interface RenameRequest {
  readonly username: string;
  readonly confirm: true;
  readonly expectedRevision: number;
}

/** Core's two outcomes: it either moved to a new name or the name was already current. */
export type RenameStatus = "renamed" | "unchanged";

export interface RenameResult {
  readonly status: RenameStatus;
  readonly kinId: string;
  readonly before: IdentityViewSnapshot;
  readonly after: IdentityViewSnapshot;
  readonly uuidChanged: boolean;
  readonly notice: string;
}

/**
 * The operator-config read model of `gateway/config_write.py::config_read`. It is the second
 * authorized write surface after the identity rename: the settings form reviews this document
 * and submits it back whole. Like the identity read it is a flat document, so a decode
 * mismatch is a whole-read `contract_mismatch`, never a partial fill.
 *
 * `fields` carries ONLY the populated settings — an unset field is absent, not null — because
 * that is exactly the disk shape `operator_config.as_document` projects, and a save replaces
 * the whole document, so the fields the form sends back must be the fields it wants kept.
 * No field here can hold an API key: the closest is `model_api_key_env`, a variable NAME.
 * `csrfToken` is deliberately NOT part of this model (mirroring how the identity decode keeps
 * the token beside the model) so a panel cannot render it.
 */
export const CONFIG_SCHEMA_VERSION = "kin-dashboard-config/1.0.0";

/** A config value on the wire: a string setting or a positive-integer setting. */
export type ConfigValue = string | number;

export interface ConfigInfo {
  readonly fields: Readonly<Record<string, ConfigValue>>;
  readonly knownFields: readonly string[];
  readonly intFields: readonly string[];
  readonly providers: readonly string[];
  /** The decision-mode vocabulary `domain/decision_policy.py` owns (model / rules). */
  readonly policies: readonly string[];
  readonly maxBodyBytes: number;
  /** Core's own reason the saved document could not be read; null when it parsed. */
  readonly loadError: string | null;
  readonly observedAt: string;
  readonly staleAfterMs: number;
}

/**
 * The whole document a save submits. A field omitted is written as unset, so the form builds
 * this from its current draft (blanks dropped) rather than sending a patch.
 */
export interface ConfigSaveRequest {
  readonly fields: Record<string, ConfigValue>;
}

/** The document as it now lives after an accepted save — the same populated-only shape as the read. */
export interface ConfigSaveResult {
  readonly status: "saved";
  readonly fields: Record<string, ConfigValue>;
}

export interface ModelTestResult {
  readonly status: "connected" | "unavailable";
  readonly reason: string;
  readonly elapsedMs: number;
  readonly timeoutMs: number;
  readonly modelCalls: number;
  readonly estimatedCostMicro: number;
}

export interface ServerFields { readonly host: string; readonly port: number; }
export interface ServerConfigInfo {
  readonly revision: number;
  readonly fields: ServerFields | null;
  readonly authMode: "offline";
  readonly loadError: string | null;
  readonly observedAt: string;
}
export interface ServerSaveRequest { readonly revision: number; readonly fields: ServerFields; }
export interface ServerSaveResult { readonly revision: number; readonly fields: ServerFields; }
export interface ServerProbeResult {
  readonly revision: number;
  readonly fields: ServerFields;
  readonly outcome: string;
  readonly protocol: number | null;
  readonly serverVersion: string | null;
  readonly supportStatus: string;
  readonly supportReasons: readonly string[];
  readonly bundleId: string | null;
  readonly minecraftVersion: string | null;
  readonly osArch: string;
}

/**
 * The session-control read model of `gateway/session_control.py::session_read`: the observed
 * session state plus exactly what this surface can do about it. Like the identity and config
 * reads it is a flat document decoded whole or not at all — a mismatch is a `contract_mismatch`,
 * never a partial fill — and `csrfToken` stays beside the model rather than inside it.
 *
 * `stopAllowed` mirrors the write's own predicate (a session that is not idle, or a managed job
 * that is still active), so the panel enables 停止 for the same reason the server would act, not a
 * poll that raced a launch. `availableControls` is the verbs the composed surface offers today
 * (`stop`, the managed `start`, and `pause`/`resume` when the managed job reports that state);
 * `unavailableControls` carries a name-and-reason pair per verb the surface cannot carry out, so
 * the boundary is rendered rather than faked with a button a later POST would refuse.
 */
export const SESSION_SCHEMA_VERSION = "kin-dashboard-session/1.0.0";

export interface UnavailableControl {
  readonly verb: string;
  readonly reason: string;
}

/**
 * The states a managed job's pause can be in. `running` and `paused` are the two settled states;
 * `pausing` and `resuming` are the waits between the request and the boundary the turn reaches;
 * `unavailable` always carries the server's own reason. A pause is a control fact, not a session
 * state, so the observed `state` above never grows a `paused` member.
 */
export type SessionPauseState = "running" | "pausing" | "paused" | "resuming" | "unavailable";

export interface SessionPauseInfo {
  readonly state: SessionPauseState;
  readonly reason: string;
  readonly requestedAt: string;
  readonly appliedAt: string;
}

export interface SessionControlInfo {
  readonly state: KinRuntimeState;
  readonly stopAllowed: boolean;
  readonly availableControls: readonly string[];
  readonly unavailableControls: readonly UnavailableControl[];
  readonly observedAt: string;
  readonly staleAfterMs: number;
  /**
   * The managed job's pause, or `null` when the Gateway did not report one. `null` is an older
   * Gateway, not "running": the panel says so rather than guessing a state the wire never carried.
   */
  readonly pause: SessionPauseInfo | null;
}

/**
 * A confirmed stop submission. `confirm` is the literal `true` type so no call site can request
 * a stop without having consciously set the flag — the same explicit-confirmation shape the
 * rename uses, because stopping is a control verb, not a side effect of reading.
 */
export interface StopRequest {
  readonly confirm: true;
}

/** Core's two stop outcomes: the session either came to a complete stop or left something unresolved. */
export type StopStatus = "stopped" | "blocked";

/**
 * The input-release ledger inside a stop report (`StopReleaseReport.as_document`): which held
 * leases were asked to release, actually released, were never held, or could not be confirmed.
 * Each list holds the pids in that bucket. `unconfirmed` non-empty is a `UNKNOWN`-style caveat the
 * panel must not read as success.
 */
export interface StopReleaseReport {
  readonly asked: readonly number[];
  readonly released: readonly number[];
  readonly nothingHeld: readonly number[];
  readonly unconfirmed: readonly number[];
}

/**
 * The process-ownership outcome inside a stop report (`StopOutcome.as_document`): which pids were
 * terminated after their identity was proven, left alone on purpose, or could not be proven.
 * `unresolved` non-empty means the stop is `blocked`, not complete.
 */
export interface StopOutcomeReport {
  readonly terminated: readonly number[];
  readonly leftAlone: readonly number[];
  readonly unresolved: readonly number[];
}

/**
 * A stop report the server accepted (HTTP 200), projected from Core's `StopReport.as_dict`. The
 * wire spells its members in snake_case (`kin_id`, `nothing_held`, `left_alone`); the decoder maps
 * them onto this camelCase model, keeping the two `int[]` buckets (release / outcome) intact so
 * the panel can name what was and was not released rather than collapsing a `blocked` stop to a
 * green one.
 */
export interface StopReport {
  readonly status: StopStatus;
  readonly kinId: string;
  readonly release: StopReleaseReport;
  readonly outcome: StopOutcomeReport;
}

export interface StopResult {
  readonly state: KinRuntimeState;
  readonly report: StopReport;
  readonly jobCancelRequested?: boolean;
}

/**
 * A pause and a resume require the same explicit confirmation stop does. The servo accepts only
 * `{"confirm": true}`; the panel sets it from a deliberate button, never on a poll.
 */
export interface PauseRequest {
  readonly confirm: true;
}
export interface ResumeRequest {
  readonly confirm: true;
}

/** The accepted answer to either request: the state the job reported right after the write. */
export interface PauseResult {
  readonly pause: SessionPauseInfo;
}

export interface SessionStartRequest {
  readonly confirm: true;
  readonly serverRevision: number;
  readonly allowRemote: boolean;
  readonly maxDownloadBytes: number;
  readonly durationSeconds: number;
  readonly autonomousSteps: number;
}
export interface SessionJob {
  readonly clientExitCode?: number | null;
  readonly jobId: string;
  readonly phase: string;
  readonly reason: string;
  readonly fields: ServerFields;
  readonly serverRevision: number;
  readonly installed: number;
  readonly total: number;
  readonly outcome: string | null;
  readonly inputReleaseFailed: boolean | null;
  /** The mode this launch actually ran, captured at the start boundary; null = not recorded
   *  (a job from before the field existed -- never back-filled from today's configuration). */
  readonly decisionPolicy: string | null;
  /** Where the captured mode came from: environment / config / default; null = not recorded. */
  readonly decisionPolicySource: string | null;
}
export interface SessionJobInfo { readonly job: SessionJob | null; }
export interface SessionStartResult { readonly jobId: string; readonly phase: "preparing"; }

/**
 * The goal read model of `gateway/goal_read.py::goal_read`: the standing milestone the operator
 * already saved through the config write, plus the gross build plan the curated recipe catalog
 * implies for it — or the single named precondition (`CRAFT_RECIPE_UNAVAILABLE`) saying the product
 * sits OUTSIDE that catalog's declared cover. Like the config/session reads it is a flat document
 * decoded whole or not at all (a mismatch is a `contract_mismatch`, never a partial fill), and
 * `csrfToken` is dropped at the seam because this read is pure GET — setting a goal stays the
 * config write's job, so there is no fourth write to guard.
 *
 * The projection carries NO live progress: Core's ledger holds per-step `goal` strings, not a live
 * inventory snapshot, so `plan` counts are gross (what the goal implies), never how many the bag
 * already holds. `configured: false` with null milestone/plan/precondition is the honest empty
 * state, not a fault. The read resolves the same three sources a launch does — the shell, the
 * local env file, the saved document, in that order — and `fieldsFromEnvironment` says which
 * goal fields the environment supplied. A source that cannot be read, or merged values a launch
 * would refuse, surfaces through its own error member with the same empty projection; the three
 * errors are kept apart because they call for different operator actions.
 */
export const GOAL_SCHEMA_VERSION = "kin-dashboard-goal/1.1.0";

/** The goal fields whose source the read reports, in the saved document's names. */
export type GoalFieldOrigin =
  | "goal_product_id"
  | "goal_quantity"
  | "goal_source_item_id"
  | "goal_direction";

/** The milestone a launch would work toward; `direction` carries Core's derived label. */
export interface GoalMilestone {
  readonly productId: string;
  readonly quantity: number;
  readonly sourceItemId: string;
  readonly direction: string;
}

export interface GoalPlanMaterial {
  readonly itemId: string;
  readonly count: number;
}

/** One owed craft in the implied plan: what it makes, how many in total, and what it eats. */
export interface GoalPlanStep {
  readonly productId: string;
  readonly requiredTotal: number;
  readonly materials: readonly GoalPlanMaterial[];
}

export interface GoalInfo {
  readonly configured: boolean;
  readonly milestone: GoalMilestone | null;
  readonly plan: readonly GoalPlanStep[] | null;
  readonly precondition: string | null;
  /** The saved document could not be read at all. */
  readonly loadError: string | null;
  /** The local env file could not be read at all. */
  readonly environmentError: string | null;
  /** The merged goal values were refused by the resolver a launch uses. */
  readonly goalError: string | null;
  readonly fieldsFromEnvironment: readonly GoalFieldOrigin[];
  readonly observedAt: string;
  readonly staleAfterMs: number;
}

/**
 * The recipe-coverage read model of `gateway/recipe_read.py::recipe_read`: the whole covered region
 * of the curated catalog at once — the game version it claims, the watched/curated split, and one
 * row per known craft — so a panel can show the catalog's support BOUNDARY rather than only the plan
 * one product implies (`GoalInfo`). This is the criterion-6 surface: the small curated set is honest
 * precisely because it says out loud what it stands behind.
 *
 * Two honesty invariants survive the wire and are enforced at the seam, not trusted from the server:
 * `universal` is the catalog's hard-wired `false` (a `true` byte is a contract mismatch — a finite
 * fallback must never read as a general crafting source), and every row's `provenance` distinguishes
 * a craft watched on the controlled server from one only curated from the game's data. Like the goal
 * read this is a pure GET with NO write partner, so the payload carries no `csrfToken` at all — there
 * is nothing here to authorize. A product outside `covered` is simply absent from the rows; the
 * boundary is the empty room the table makes for it, named elsewhere by `CRAFT_RECIPE_UNAVAILABLE`.
 */
export const RECIPE_SCHEMA_VERSION = "kin-dashboard-recipe/1.0.0";

/** How this build came to hold a row — watched crafted, or curated and not yet watched. */
export type RecipeProvenance = "live_confirmed" | "curated_unwatched";

/** One ingredient a batch of the recipe eats. */
export interface RecipeIngredient {
  readonly itemId: string;
  readonly count: number;
}

/** One catalog craft: its name, shape, cost, yield, whether this build's grid can hold it, and
 *  the provenance saying how much the catalog actually stands behind it. */
export interface RecipeRow {
  readonly productId: string;
  readonly recipeId: string;
  readonly gridWidth: number;
  readonly gridHeight: number;
  readonly yields: number;
  readonly fitsPlayerGrid: boolean;
  readonly provenance: RecipeProvenance;
  readonly ingredients: readonly RecipeIngredient[];
}

export interface RecipeCoverageInfo {
  readonly gameVersion: string;
  /** Always `false` — the catalog never claims to know every craft. Enforced at the seam. */
  readonly universal: false;
  readonly playerGridSide: number;
  readonly covered: readonly string[];
  readonly liveConfirmed: readonly string[];
  readonly curatedUnwatched: readonly string[];
  readonly recipes: readonly RecipeRow[];
  readonly observedAt: string;
  readonly staleAfterMs: number;
}

/**
 * The memory read model of `gateway/memory_read.py::memory_read`: the kinds of
 * materialized memory the Kin carries between sessions — unfinished commitments (slice B),
 * the Kin's conclusions about each account (slice C), the places earlier steps concluded
 * at, and the last session's lifecycle record — projected by deterministic ledger readers.
 * No packet is a summary or a retelling; each carries every row the reader carried, the
 * references that row cites, and the counts of what the reader's own bound left out or
 * skipped. The last-session packet is the recovery reader's record only; its skill
 * experiences have their own read on the identity surface.
 *
 * The honesty properties are enforced at the seam rather than trusted from the server.
 * Every packet must say `historical`: a remembered intention is not a current fact and must
 * be revalidated, a belief is the Kin's own past judgment, never player testimony, a world
 * fact or permission, and a place is where a step once stood, not the current position or a
 * walk target. A place packet also keeps the reader's world scope: its profile name, and
 * the warning that one profile is not one save. And a row may carry only the judging
 * writer's labels (`CORE` source, `CORE`/`MODEL_SUGGESTED` trust for intentions and beliefs,
 * `CORE` for places) — a byte that would promote player chat or another writer into memory
 * is a contract mismatch. Like the goal read this surface is a pure GET with no write
 * partner; the payload carries no `csrfToken`.
 */
export const MEMORY_SCHEMA_VERSION = "kin-dashboard-memory/1.1.0";

/** What a reader could answer: rows found, an empty ledger, or the named reason it could not read. */
export type MemoryPacketStatus = "found" | "not_retrieved" | "ledger_missing" | "ledger_unavailable";

/** The rule printed beside a packet so a panel cannot re-read a row as something stronger. */
export type MemoryReadingRule = "remembered_intent_revalidate" | "kin_conclusion_not_world_fact";

/** The only trust labels a memory row may carry: Core's own, or the label on an accepted model suggestion. */
export type MemoryTrustClass = "CORE" | "MODEL_SUGGESTED";

interface MemoryRecordBase {
  readonly eventId: string;
  readonly eventPosition: number;
  readonly runId: string | null;
  readonly observedAtUtc: string;
  readonly source: "CORE";
  readonly trustClass: MemoryTrustClass;
  readonly evidenceRef: string;
  readonly observationRef: string;
}

/** One remembered intention, with its optional due hint and the row it cites. */
export interface CommitmentRecord extends MemoryRecordBase {
  readonly text: string;
  readonly due: string;
}

/** One account's current conclusion, with the chat line it was drawn from. */
export interface BeliefRecord extends MemoryRecordBase {
  readonly subject: string;
  readonly statement: string;
}

export interface CommitmentMemory {
  readonly retrieverVersion: "commitments-v2";
  readonly status: MemoryPacketStatus;
  readonly freshness: "historical";
  readonly readingRule: "remembered_intent_revalidate";
  readonly scanLimit: number;
  readonly recordLimit: number;
  readonly recordsOmittedWithinScan: number;
  readonly skippedUnreadable: number;
  readonly records: readonly CommitmentRecord[];
}

export interface BeliefMemory {
  readonly retrieverVersion: "beliefs-overview-v1";
  readonly status: MemoryPacketStatus;
  readonly freshness: "historical";
  readonly readingRule: "kin_conclusion_not_world_fact";
  readonly scanLimit: number;
  readonly recordLimit: number;
  readonly recordsOmittedWithinScan: number;
  readonly skippedUnreadable: number;
  readonly records: readonly BeliefRecord[];
}

/** A place packet can also say that no current world was named, which the other readers never do. */
export type PlacePacketStatus = MemoryPacketStatus | "world_unknown";

export interface PlaceCoordinates {
  readonly x: number;
  readonly y: number;
  readonly z: number;
}

/**
 * One place a step concluded at. The coordinates are the block floor of the reading the
 * verdict was taken on, not the Kin's position now and not a target the model may name.
 * The profile id is the reader's world scope; it names the endpoint the run joined, never
 * the save that answered.
 */
export interface PlaceRecord {
  readonly eventId: string;
  readonly eventPosition: number;
  readonly runId: string;
  readonly observedAtUtc: string;
  readonly source: "CORE";
  readonly trustClass: "CORE";
  readonly skill: string;
  readonly result: string;
  readonly place: PlaceCoordinates;
  readonly serverProfileId: string;
}

export interface PlaceMemory {
  readonly retrieverVersion: "place-history-v1";
  readonly status: PlacePacketStatus;
  readonly freshness: "historical";
  readonly currentWorldApplicability: "same_profile" | "unknown";
  readonly worldIdentity: "unconfirmed" | "unknown";
  readonly worldIdentityReason: "profile_is_not_a_save_key" | "current_profile_unnamed";
  readonly anchor: { readonly kind: "world_scope"; readonly value: string };
  readonly scanLimit: number;
  readonly recordLimit: number;
  readonly recordsOmittedWithinScan: number;
  readonly recordsFromOtherWorlds: number;
  readonly recordsWithoutWorld: number;
  readonly skippedUnreadable: number;
  readonly records: readonly PlaceRecord[];
}

/** The frozen session states a recorded transition can name; there is no PAUSED state. */
export type RecordedSessionPhase =
  | "STOPPED"
  | "PREPARING"
  | "STARTING_CLIENT"
  | "WAITING_BRIDGE"
  | "HANDSHAKING"
  | "READY_MENU"
  | "CONNECTING"
  | "JOINED_UNVERIFIED"
  | "PLAYABLE"
  | "STOPPING"
  | "FAILED";

/**
 * What the last session's own lease rows say about held input. `released_recorded`
 * means the release command was recorded, not that the client acknowledged it;
 * `not_released` means a lease was granted and no release row followed, so keys
 * may have been down when the ledger stopped.
 */
export type InputRelease = "nothing_held" | "released_recorded" | "not_released" | "unknown";

export type LastSessionStatus =
  | "found"
  | "not_retrieved"
  | "invalid_record"
  | "ledger_missing"
  | "ledger_unavailable";

/**
 * One lifecycle record: the last phase a session wrote down and the release facts
 * from that same run. The references may be absent in an older ledger row; that
 * is "not recorded", not an invitation to fill a value in.
 */
export interface LastSessionRecord {
  readonly eventId: string | null;
  readonly eventPosition: number;
  readonly runId: string | null;
  readonly sessionId: string | null;
  readonly observedAtUtc: string;
  readonly source: "CORE";
  readonly trustClass: "CORE";
  readonly lastRecordedPhase: RecordedSessionPhase;
  readonly inputRelease: InputRelease;
  /** Empty when the run froze no server profile. */
  readonly serverProfileId: string;
}

/**
 * The `last-session-v1` packet without its skill-experience member, which has its
 * own read on the identity surface. `worldFacts` is always `not_retrieved`: this
 * packet is lifecycle history, not a world snapshot. `world_identity` can never be
 * anything but `unknown` or `unconfirmed` — a profile name is not a save key.
 */
export interface LastSessionMemory {
  readonly retrieverVersion: "last-session-v1";
  readonly status: LastSessionStatus;
  readonly freshness: "historical";
  readonly currentWorldApplicability: "unknown" | "same_profile" | "different_profile";
  readonly worldIdentity: "unknown" | "unconfirmed";
  readonly worldIdentityReason:
    | "current_profile_unnamed"
    | "profile_is_not_a_save_key"
    | "different_profile";
  readonly worldFacts: "not_retrieved";
  readonly record: LastSessionRecord | null;
}

export type GoalAnchorState = "configured" | "not_configured" | "unreadable";

/** Where the product the goal history was searched for came from. */
export type GoalAnchorSource = "environment" | "config" | "none";

/**
 * Which product the goal-history member was searched for, where it came from,
 * and why there is none. The recall itself can only answer `no_anchor`; this
 * member separates a goal that was never set from one that was set but cannot
 * be read or used. `productId` is empty exactly when the state is not
 * `configured`, and `source` is `none` exactly then.
 */
export interface LaunchGoalAnchor {
  readonly kind: "launch_goal";
  readonly state: GoalAnchorState;
  readonly productId: string;
  readonly source: GoalAnchorSource;
}

export type GoalHistoryStatus =
  | "found"
  | "not_retrieved"
  | "no_anchor"
  | "ledger_missing"
  | "ledger_unavailable";

export type GoalAssociation = "product" | "goal_product" | "legacy_goal_label";

/**
 * One step the ledger associated with the goal's product. `association`
 * says which recorded fact made the link: the step made the product, the step
 * recorded this product as its goal, or an old goal label named it. The label
 * is the weakest of the three and never applies to a modded namespace.
 */
export interface GoalHistoryRecord {
  readonly eventId: string | null;
  readonly eventPosition: number;
  readonly runId: string | null;
  readonly observedAtUtc: string;
  readonly source: "CORE";
  readonly trustClass: "CORE";
  readonly skill: string;
  readonly result: string;
  /** The reader may clip a long reason with an ellipsis; the row keeps the full text. */
  readonly reason: string;
  /** The product the step wrote itself; empty for a row older than the anchor. */
  readonly productId: string;
  readonly association: GoalAssociation;
  /**
   * The body condition on the reading this step decided from, as the step wrote
   * it. Empty means the decision had no reading (a scripted plan or a hold
   * taken without one); null means the row predates the member.
   */
  readonly survivalPhase: string | null;
}

/**
 * The `goal-history-v1` packet: recent steps anchored on the goal a launch would
 * use, newest first. It keeps the reader's own status, scan and record
 * bounds, and omission counts. `currentWorldApplicability` is always `unknown`:
 * the reader matches on the product, not on a world profile.
 */
export interface GoalHistoryMemory {
  readonly retrieverVersion: "goal-history-v1";
  readonly status: GoalHistoryStatus;
  readonly freshness: "historical";
  readonly currentWorldApplicability: "unknown";
  readonly anchor: { readonly kind: "goal_scope"; readonly value: string };
  readonly scanLimit: number;
  readonly recordLimit: number;
  readonly recordsOmittedWithinScan: number;
  readonly skippedUnreadable: number;
  readonly records: readonly GoalHistoryRecord[];
}

export interface MemoryInfo {
  readonly commitments: CommitmentMemory;
  readonly beliefs: BeliefMemory;
  /** Absent only when an older Gateway projection did not carry the member. */
  readonly places: Field<PlaceMemory>;
  /** Absent only when an older Gateway projection did not carry the member. */
  readonly goalAnchor: Field<LaunchGoalAnchor>;
  /** Absent only when an older Gateway projection did not carry the member. */
  readonly goalHistory: Field<GoalHistoryMemory>;
  /** Absent only when an older Gateway projection did not carry the member. */
  readonly lastSession: Field<LastSessionMemory>;
  /** True when the read subtracted the run an observed-live client belongs to. */
  readonly activeRunExcluded: boolean;
  readonly observedAt: string;
  readonly staleAfterMs: number;
}
