"""The turn that makes a mind and a skill into a run: read, want, act once, believe the reading.

`PlayerMind` decides; `skill_plan` performs. Neither of them plays. This module is the loop
between the two — one reading, one intent, one skill, one verdict — and it exists as its own
layer because the two halves have to be able to be tested without the third: the mind is
judged on what it asks, the skills on what the readings say about a command, and what is judged
here is only whether a run keeps those two honest to each other.

Three rules the loop is built to keep:

* **One intent, one step.** An intent carries exactly one call, and the next intent is asked
  only after the world has answered. An operator-written plan can chain six skills and stop at
  the first unconfirmed step; a mind does not get to chain at all, because every link in a
  chain it invented is a step nobody re-read the world for.
* **A step needs a newer reading.** Two intents built on the same reading would be the same
  decision twice, and the second one spends the retry budget of the first. When nothing newer
  has arrived, the loop names that and ends rather than spinning.
* **Every exit is a reason.** The run document always carries the word that ended it — the
  milestone held in hand, an offer that ran out, a spend at the cap, a channel lost — because
  "the Kin stopped" has many causes and a projection that cannot tell them apart is the one
  thing a dashboard must not be.

Nothing here holds a lease, an arbiter, or a clock. The caller supplies one authority for the
whole turn, which is where the session's own authorisation lives, so the loop can be run against
a real client and against a tape with the same lines of code.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from time import monotonic
from types import MappingProxyType
from typing import Final, Protocol

from minekin_core.application.player_mind import (
    DECISION_FROM_LOCAL,
    DECISION_PRECONDITION_CHANGED,
    NO_LATEST_OBSERVATION,
    PLAYER_DEAD,
    FailureCode,
    MindDecisionKind,
    MindIntent,
    PlayerMind,
    observation_ref,
    place_of_reading,
    safety_need,
    screen_open,
)
from minekin_core.application.skill_plan import perform_skill
from minekin_core.application.world_skills import (
    CLIENT_EXITED,
    DEFAULT_STEP_TIMEOUT_NS,
    ActionAuthority,
    ClientProcessExited,
    SessionStopRequested,
    WorldSkills,
)
from minekin_core.domain.danger_catalog import (
    DAMAGE_TAKEN,
    HOSTILE_CLOSED_IN,
    danger_reason,
    hostiles_closed_in,
    nearest_hostile,
)
from minekin_core.domain.perception import WorldObservationValue
from minekin_core.domain.world_actions import (
    ActionResultClass,
    SkillOutcome,
    skill_capabilities,
)

#: The default stays small. Multi-stage crafting can legitimately need more than
#: 24 confirmed actions once gathering, re-aiming and GUI cleanup are counted.
#: An explicit larger budget is bounded separately; it never disables model cost,
#: skill timeout, lease expiry or cooperative cancellation. The ceiling itself moved
#: from 64 when the first bounded survival soak needed to outlast several compressed
#: day cycles: a scanning minute is only a handful of steps, so living through three
#: nights is a few hundred — and it stays a number the operator names, not an
#: unlimited run.
DEFAULT_STEP_BUDGET: Final = 24
MAX_STEP_BUDGET: Final = 512


#: The loop's own three endings, beside the reasons an intent already carries.
GOAL_HELD_IN_HAND: Final = "GOAL_HELD_IN_HAND"
NO_FRESH_OBSERVATION: Final = "NO_FRESH_OBSERVATION"
STEP_BUDGET_SPENT: Final = "STEP_BUDGET_SPENT"
#: The same words the session uses when the channel goes: a loop that ended because the Bridge
#: stopped answering has to be filed under the reason a reader already knows.
CONTROL_CHANNEL_LOST: Final = "CONTROL_CHANNEL_LOST"

#: The word a run ends with when the operator asked to resume and the pause could not be
#: lifted: no live session, a changed world, no newer reading, or no authorisation left.
PAUSE_NOT_RESUMABLE: Final = "PAUSE_NOT_RESUMABLE"

#: Where a pause took effect. Between steps nothing was in flight; a discarded decision was
#: already asked of the model and is dropped rather than executed.
PAUSE_BETWEEN_STEPS: Final = "BETWEEN_STEPS"
PAUSE_DECISION_DISCARDED: Final = "DECISION_DISCARDED"

#: How often a parked turn asks whether the session is still there. The same question the
#: stop watcher asks, and the answer has to arrive before the runtime can wind down.
PAUSE_POLL_S: Final = 0.2

#: How long a model wait may outlive damage taken, once the local protection's retreat has
#: just been confirmed, or while a screen stands that the protection cannot move through.
#: The 2026-12-09 shelter run showed the failure this answers: a pursuer hit during every
#: wait, each answer was cancelled, eight local retreats walked, and the model was never
#: heard. The window run then showed the second half: a craft left its screen open, a
#: hostile arrived during the next wait, the answer was cancelled, and the protection had
#: no retreat to take through the window, so the run stopped on CANCELLED with nothing
#: moved. One wait per protection step, and any wait while a screen stands, may now run
#: through the hits it was already answering, for this many seconds measured from the
#: ask; a later hit, a hostile entering swing reach, and a death still end the wait. The
#: bound is the same scale as the respawn decision's shortened timeout, and it caps how
#: long the body may stand still under attack while the model thinks.
DANGER_ANSWER_WINDOW_S: Final = 3.0

#: The shortest gap between two protection steps taken for a hostile that was already
#: inside swing reach when the model was asked. Damage and a newly closed-in hostile
#: still buy their step at once; this cadence only keeps the 20 ms poll from spending the
#: step budget on one unchanged in-reach fact. The first such step of a wait may go at
#: once. The value matches the answer window by design and is kept separate, so tuning
#: one does not silently retime the other (`test_the_in_reach_step_interval_is_one_answer_window`).
PROTECTION_STEP_INTERVAL_S: Final = 3.0

#: How often the loop reads the newest observation while a model call is in flight. The
#: worker thread is inside a socket wait; the loop's own question is whether the body now
#: needs a protection step, and the answer has to be read before the call returns. This is
#: a poll cadence, not a timeout on the call: the provider's own timeout still bounds it.
PROTECTION_POLL_S: Final = 0.02


class ObservationSource(Protocol):
    """The readings as the loop needs them: the newest one, or nothing yet.

    `latest` is a property, the same shape `WorldObservationStore` and the skill layer
    already use. Declaring it as a method would type-check only against a test double that
    happens to define a method, and the wired session store would raise on the first read.
    """

    @property
    def latest(self) -> WorldObservationValue | None: ...

    @property
    def death_count(self) -> int: ...

    async def wait_until(
        self, predicate: Callable[[WorldObservationValue], bool], *, timeout_s: float
    ) -> WorldObservationValue | None: ...


#: The two states a managed job reports a pause in, since a pause is not a session state.
PAUSE_STATE_PAUSED: Final = "paused"
PAUSE_STATE_RUNNING: Final = "running"


class PauseControl(Protocol):
    """The operator's pause as one turn of the loop sees it.

    The loop owns the boundary: it is the only side that knows a step has ended. The
    control owns what follows from it — releasing the keys, the ledger rows, and the
    authorisation a resume needs — because a loop that could grant itself a lease would be
    a second door around the arbiter.
    """

    @property
    def requested(self) -> bool: ...

    async def apply_pause(
        self, *, boundary: str, steps_completed: int, discarded_skill: str
    ) -> None: ...

    async def apply_resume(
        self, reading: WorldObservationValue | None
    ) -> tuple[ActionAuthority | None, str]: ...


class ActionPauseControl(Protocol):
    """The managed job's side of one run's pause: what was asked, and what the run did."""

    @property
    def requested(self) -> bool: ...

    def acknowledge(
        self, *, state: str, remaining_authorization_ms: int, reason: str = ""
    ) -> None: ...

    def finished(self, *, reason: str = "") -> None: ...


@dataclass(frozen=True, slots=True)
class AutonomousAsk:
    """What the operator authorises before the mind has chosen anything.

    A lease is one object covering everything a run may ask for, so an autonomous run has to
    name its bounds up front: the skills it may be offered, how many steps it may take, and how
    long a step may wait for the reading that confirms it. The capability union is derived from
    the offer rather than typed, because an offer the lease does not cover is a step the arbiter
    would refuse mid-run.
    """

    skills: tuple[str, ...]
    step_budget: int
    step_seconds: float
    decision_seconds: float = 0.0

    @property
    def capabilities(self) -> frozenset[str]:
        wanted: set[str] = set()
        for name in self.skills:
            wanted |= skill_capabilities(name) or frozenset()
        return frozenset(wanted)

    @property
    def lease_seconds(self) -> float:
        """Cover each bounded decision and its following world-confirmation window."""

        return self.step_budget * (self.step_seconds + self.decision_seconds)


@dataclass(frozen=True, slots=True)
class AutonomousStep:
    """One intent, the verdict the readings gave it, and the reading that verdict was taken on."""

    intent: MindIntent
    outcome: SkillOutcome
    attribution: FailureCode | None
    result_ref: str
    #: Where the body stood on the reading the verdict was taken on, at block
    #: granularity, or None when that reading carried no honest position. The
    #: same value the mind's own place spoor records, carried here so the ledger
    #: row for this step can anchor it to a place a later session may recall.
    place: Mapping[str, int] | None = None

    def as_document(self) -> dict[str, object]:
        return {
            "intent": self.intent.as_document(),
            "result": self.outcome.result.value,
            "reason": self.outcome.reason,
            "action_id": self.outcome.action_id,
            "attribution": None if self.attribution is None else self.attribution.value,
            "result_observation_ref": self.result_ref,
            "details": dict(self.outcome.details),
        }


@dataclass(frozen=True, slots=True)
class AutonomousRun:
    """Every step one turn of the loop took, and the word that ended it."""

    steps: tuple[AutonomousStep, ...] = ()
    stop_reason: str = ""
    #: The class name of the error that ended a `CONTROL_CHANNEL_LOST` run, empty for every
    #: other stop. The channel's own end is the one fact no later reading can recover — by the
    #: time the loop notices, the witness is gone — so the loop names it as it catches it.
    stop_detail: str = ""
    mind_document: Mapping[str, object] = MappingProxyType({})
    #: The answer window's own count: model waits made with the window open, and how many
    #: of them had danger land during the wait and were let through — a health drop, a
    #: hostile re-entering swing reach, or both. A windowed call that saw neither is
    #: counted in `calls` only, so a reader can tell a wait the window saved from a
    #: quiet one.
    danger_window: Mapping[str, object] = MappingProxyType({})

    def as_document(self) -> dict[str, object]:
        return {
            "stop_reason": self.stop_reason,
            "stop_detail": self.stop_detail,
            "steps": [step.as_document() for step in self.steps],
            "confirmed": sum(
                1 for step in self.steps if step.outcome.result is ActionResultClass.CONFIRMED
            ),
            "mind": dict(self.mind_document),
            "danger_window": dict(self.danger_window),
        }

    def confirmed_craft_products(self) -> frozenset[str]:
        """Which products the world confirmed were crafted this run, as product ids.

        The seed of a world-derived recipe source: feed these to
        :func:`minekin_core.domain.recipe_catalog.learned_catalog` and the coverage boundary
        reports each one as watched rather than curated. A step counts here only when the reading
        said `CONFIRMED` and the call named a `product_id` — a break or collect step carries no
        product, and an UNKNOWN craft is exactly the inconclusive click the contract forbids
        crediting. This is what a finished run can say about which crafts it saw happen; whether
        the mind's curated catalog itself is edited from it is a separate, still-open question.
        """

        products: set[str] = set()
        for step in self.steps:
            if step.outcome.result is not ActionResultClass.CONFIRMED:
                continue
            for call in step.intent.plan.calls:
                if call.product_id:
                    products.add(call.product_id)
        return frozenset(products)


def _decision_invalidation(
    *,
    mind: PlayerMind,
    intent: MindIntent,
    before: WorldObservationValue | None,
    after: WorldObservationValue | None,
    authority: ActionAuthority,
) -> str:
    if after is None:
        return "OBSERVATION_LOST"
    if after.generation != authority.generation or (
        before is not None and after.generation != before.generation
    ):
        return "WORLD_GENERATION_CHANGED"
    if not after.self_state.alive and intent.skill != "respawn":
        return PLAYER_DEAD
    if intent.skill == "respawn" and (
        after.self_state.alive or after.self_state.respawn_available is not True
    ):
        return "SKILL_PRECONDITION_CHANGED"
    if intent.skill == "retreat":
        # The retreat step is the answer to the danger the newer reading shows: a safety
        # need that rose, or a feasible set that no longer lists it, is why it is still
        # the step to take. The skill takes its bearing from the hostile it re-reads when
        # it starts and its hold is bounded, so the newer reading is what it needs, not a
        # reason to stand still. The 2026-12-07 night run after the respawn deadline
        # (`27ecd4f1…`) lost one retreat to each of the two checks below while the body
        # stood at the spawn point, then lost the third to the death. Death, a lost
        # reading and a generation change above still end it.
        return ""
    if before is not None:
        previous_safety = safety_need(before)
        current_safety = safety_need(after)
        if current_safety >= 3 and current_safety > previous_safety:
            return "SAFETY_NEED_INCREASED"
    if observation_ref(
        after
    ) != intent.observation_ref and intent.skill not in mind.feasible_skills(after):
        return "SKILL_PRECONDITION_CHANGED"
    return ""


def _protection_step_confirmed(steps: list[AutonomousStep]) -> bool:
    """Whether the step just filed was the local protection's own retreat, confirmed.

    The answer window opens off this step and no other: the protection has moved the body
    off the damage it answered, so one wait may now outlast the next hit. A model's own
    retreat does not open it — that step was already a choice the model made, and the next
    wait needs no rescuing from the watch.
    """

    if not steps:
        return False
    step = steps[-1]
    return (
        step.intent.source == DECISION_FROM_LOCAL
        and step.intent.skill == "retreat"
        and step.outcome.result is ActionResultClass.CONFIRMED
    )


def _session_ending(skills: WorldSkills) -> tuple[str, str] | None:
    """A stop owns the remaining turn; no further model decision can revive it."""
    try:
        skills.check_interruption("")
    except SessionStopRequested:
        return "SESSION_STOP_REQUESTED", ""
    gone = skills.client_exit_code()
    if gone is not None:
        return CLIENT_EXITED, str(gone)
    return None


@dataclass(frozen=True, slots=True)
class _PauseOutcome:
    """What a park ended with: the resumed authorisation, the session's ending, or a refusal."""

    authority: ActionAuthority | None = None
    ending: tuple[str, str] | None = None
    refusal: str = ""


async def _pause_at_boundary(
    *,
    pause: PauseControl,
    skills: WorldSkills,
    observations: ObservationSource,
    timeout_ns: int,
    boundary: str,
    steps_completed: int,
    discarded_skill: str,
) -> _PauseOutcome:
    """Apply the pause, park until the operator lifts it, then take a fresh authorisation.

    The park watches three things, because it is the only task left running inside the
    turn: the session ending (a stop or a gone client), the operator's resume, and the
    world readings. The readings matter because the runtime lets an answer finish before
    it winds down: a pause that never noticed a channel that went would park the turn
    until the client happened to exit. One step's confirmation window without a newer
    reading is the same "no fresh observation" the unpaused loop already names, so the
    turn ends with a reason a reader knows rather than waiting on a world that stopped
    speaking.

    A resume is checked against the paused generation and must be taken on a newer
    reading than the one the pause applied on, so the model decides on the world as it is
    now, not on what it saw before the freeze.
    """

    latest = observations.latest
    paused_ref = "" if latest is None else observation_ref(latest)
    try:
        await pause.apply_pause(
            boundary=boundary,
            steps_completed=steps_completed,
            discarded_skill=discarded_skill,
        )
    except (OSError, RuntimeError) as error:
        return _PauseOutcome(ending=(CONTROL_CHANNEL_LOST, type(error).__name__))
    quiet_limit = max(1, int((timeout_ns / 1_000_000_000) / PAUSE_POLL_S))
    quiet_polls = 0
    last_seen = paused_ref
    while pause.requested:
        ending = _session_ending(skills)
        if ending is not None:
            return _PauseOutcome(ending=ending)
        fresh = await observations.wait_until(
            lambda value, seen=last_seen: observation_ref(value) != seen,
            timeout_s=PAUSE_POLL_S,
        )
        if fresh is None:
            quiet_polls += 1
            if quiet_polls >= quiet_limit:
                return _PauseOutcome(ending=(NO_FRESH_OBSERVATION, "WHILE_PAUSED"))
        else:
            quiet_polls = 0
            last_seen = observation_ref(fresh)
    resumed_on = await observations.wait_until(
        lambda value: observation_ref(value) != paused_ref,
        timeout_s=timeout_ns / 1_000_000_000,
    )
    if resumed_on is None:
        return _PauseOutcome(refusal=NO_FRESH_OBSERVATION)
    authority, refusal = await pause.apply_resume(resumed_on)
    if authority is None:
        return _PauseOutcome(refusal=refusal or PAUSE_NOT_RESUMABLE)
    return _PauseOutcome(authority=authority)


async def run_autonomous_loop(
    *,
    mind: PlayerMind,
    skills: WorldSkills,
    observations: ObservationSource,
    authority: ActionAuthority,
    step_budget: int = DEFAULT_STEP_BUDGET,
    timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    on_step: Callable[[AutonomousStep], Awaitable[None]] | None = None,
    pause: PauseControl | None = None,
) -> AutonomousRun:
    """Play one turn of the loop: keep asking until the world or the mind says stop.

    `authority` is the run's lease, the same object the operator-written plan path hands to every
    step: the authorisation is one thing covering the whole run, and a mind that could ask for a
    fresh one per step would be a mind holding a second door around the arbiter.
    `mind.record_result` is given the newest reading rather than the one the intent was built on
    — the direction closes on what the bag looks like now, which is the only place §4 allows it
    to close.

    `pause` is the operator's control, when one exists. It is consulted only at the two
    boundaries a step has: before anything is asked, and after the model has answered. The
    step in flight finishes, and a decision that arrives while the pause is being applied is
    dropped rather than executed — a pause between actions does not become one more action.
    """

    steps: list[AutonomousStep] = []
    stop_reason = STEP_BUDGET_SPENT
    stop_detail = ""
    asked_on = ""
    spent = 0
    window_calls = 0
    window_danger_calls = 0
    while spent < step_budget:
        stop_reason = STEP_BUDGET_SPENT
        if pause is not None and pause.requested:
            parked = await _pause_at_boundary(
                pause=pause,
                skills=skills,
                observations=observations,
                timeout_ns=timeout_ns,
                boundary=PAUSE_BETWEEN_STEPS,
                steps_completed=len(steps),
                discarded_skill="",
            )
            if parked.ending is not None:
                mind.observe(observations.latest)
                stop_reason, stop_detail = parked.ending
                break
            if parked.authority is None:
                mind.observe(observations.latest)
                stop_reason = PAUSE_NOT_RESUMABLE
                stop_detail = parked.refusal
                break
            authority = parked.authority
            # Frozen time is not spent on play: the budget stands for steps the Kin may
            # take, and this iteration took none.
            continue
        spent += 1
        ending = _session_ending(skills)
        if ending is not None:
            mind.observe(observations.latest)
            stop_reason, stop_detail = ending
            break
        reading = observations.latest
        if (
            reading is not None
            and not reading.self_state.alive
            and reading.self_state.respawn_available is False
            and skills.supports_respawn
        ):
            # Vanilla briefly disables its death-screen buttons. Wait only for a
            # newer visible affordance, within the existing step timeout and lease.
            try:
                await skills.wait_for_respawn_availability(
                    authority=authority, timeout_ns=timeout_ns
                )
            except SessionStopRequested:
                mind.observe(observations.latest)
                stop_reason = "SESSION_STOP_REQUESTED"
                break
            except ClientProcessExited as error:
                mind.observe(observations.latest)
                stop_reason = CLIENT_EXITED
                stop_detail = str(error.exit_code)
                break
            reading = observations.latest
        if reading is not None and reading.generation != authority.generation:
            mind.observe(reading)
            stop_reason = DECISION_PRECONDITION_CHANGED
            stop_detail = "WORLD_GENERATION_CHANGED"
            break
        death_count = observations.death_count
        current_ref = "" if reading is None else observation_ref(reading)
        if steps and current_ref == asked_on:
            stop_reason = NO_FRESH_OBSERVATION
            break

        # The answer window opens off a confirmed local protection retreat, and while a
        # screen stands: a window holds the input, so the protection has no retreat to
        # take and the wait is the only place a step can come from. Inside it, the two
        # facts a pursuer keeps producing — a health drop and the same body re-entering
        # swing reach — are let pass and remembered. After it, a drop below the health
        # it already saw or a body outside the set it already saw ends the wait, so the
        # answer bought through a tolerated hit is still applied when it arrives late.
        # A box rather than a value: a protection step taken while this call is in flight
        # opens the window then, and the watch has to read that end, not the one measured
        # before the wait began.
        window_end: list[float | None] = [
            monotonic() + DANGER_ANSWER_WINDOW_S
            if _protection_step_confirmed(steps) or (reading is not None and screen_open(reading))
            else None
        ]
        window_open_at_ask = window_end[0] is not None
        window_floor: list[float | None] = [None]
        window_hostiles: list[frozenset[str]] = [frozenset()]
        window_tolerated: list[bool] = [False]

        # The model call is a blocking socket round-trip (see adapters/model/openai_compatible),
        # so it goes to a worker thread: run here on the loop, a real endpoint would freeze the
        # event loop for its full `timeout_ms`, starving the IPC reader and the stop-request
        # watcher alike — which is how a cooperative release became a forced SIGTERM (exit 143).
        def danger(
            _reading: WorldObservationValue | None = reading,
            _death_count: int = death_count,
            _window_end: list[float | None] = window_end,
            _floor: list[float | None] = window_floor,
            _hostiles: list[frozenset[str]] = window_hostiles,
            _tolerated: list[bool] = window_tolerated,
        ) -> bool:
            """The watch handed to the provider: has the wait already outlived safety?

            A death transition is the store's own count, and a dead body ends the wait
            at any time. The two reading-level facts the window may let pass are the
            ones the protection step was answering: a health drop, and a hostile
            entering swing reach — the 2026-12-09 window run showed the same pursuer
            re-entering reach cut every wait the damage tolerance had just bought.
            Inside the window both are tolerated and remembered; after it, a drop below
            the remembered health or a body outside the remembered set is newer than
            the window and ends the wait. The values are bound as defaults so this
            closure stays about the iteration that built it; the lists are how it
            remembers and reports what it let pass.
            """

            if observations.death_count != _death_count:
                return True
            latest_reading = observations.latest
            if latest_reading is None or _reading is None:
                return False
            if not _reading.self_state.alive:
                # The wait was asked about a dead body: its only step is respawn, and no
                # newer reading makes that less true (the same boundary `danger_reason`
                # keeps).
                return False
            if not latest_reading.self_state.alive:
                return True
            inside = _window_end[0] is not None and monotonic() < _window_end[0]
            closed_in = hostiles_closed_in(_reading, latest_reading)
            if closed_in:
                if inside:
                    _hostiles[0] = _hostiles[0] | closed_in
                    _tolerated[0] = True
                elif not closed_in <= _hostiles[0]:
                    return True
            reason = danger_reason(_reading, latest_reading)
            if reason == HOSTILE_CLOSED_IN:
                # Every body it names was tolerated just above, inside the window or
                # earlier in this same wait.
                return False
            if reason != DAMAGE_TAKEN:
                return reason != ""
            if _window_end[0] is None:
                return True
            health = latest_reading.self_state.health
            if inside:
                floor = _floor[0]
                _floor[0] = health if floor is None else min(floor, health)
                _tolerated[0] = True
                return False
            floor = _floor[0]
            if floor is None:
                return True
            return health < floor

        answer_refused = [False]

        def stop_waiting(
            _reading: WorldObservationValue | None = reading,
            _death_count: int = death_count,
            _pause: PauseControl | None = pause,
            _danger: Callable[[], bool] = danger,
            _refused: list[bool] = answer_refused,
        ) -> bool:
            """The watch handed to the provider: has the run itself ended?

            Terminal facts only. Damage, a hostile entering reach and a hit below the
            floor no longer end the wait here: the answer is judged once it arrives, and
            a wait that stopped on every hit would never produce the choice the body is
            being protected for. Death, a gone body and the operator's pause still end
            it. A danger fact seen while waiting is remembered, so the answer boundary
            refuses the answer by the same watch.
            """

            if _pause is not None and _pause.requested:
                return True
            if observations.death_count != _death_count:
                return True
            latest_reading = observations.latest
            if (
                _reading is not None
                and _reading.self_state.alive
                and latest_reading is not None
                and not latest_reading.self_state.alive
            ):
                # A death during the wait ends it; a dead body asking for respawn does
                # not -- that is the only step it has, and no newer reading changes it.
                return True
            if _danger():
                _refused[0] = True
            return False

        provider_started = threading.Event()
        ask_task = asyncio.create_task(
            asyncio.to_thread(
                mind.next_intent,
                reading,
                abort=stop_waiting,
                latest=lambda: observations.latest,
                provider_started=provider_started.set,
                answer_watch=lambda _refused=answer_refused: _refused[0],
            )
        )
        # While the call is in flight the body is not waiting on it. Damage already being
        # taken, a fresh respawn, or any hostile the client renders inside the eight-block
        # threat range buys the same bounded retreat the danger watch would have taken after
        # the call returned; the step is local, stays inside the same step budget, and is
        # filed through the same post-step checks as a model's step. A visible hostile
        # already there when the model was asked counts too: the answer can outlive the
        # body it is being asked for, and the 2026-12-09 runs left that fact waiting on the
        # model every time -- the third one stood while a slime crossed five blocks and hit
        # it. The first such step of a wait may go at once; after a confirmed protection
        # step the next one waits `PROTECTION_STEP_INTERVAL_S`, while new damage and a newly
        # closed-in hostile still trigger immediately. The answer that arrives afterwards
        # still goes through the watch and the invalidation checks below.
        protection_steps = 0
        last_protection_at: list[float | None] = [None]
        step_stop = None
        while not ask_task.done():
            await asyncio.sleep(PROTECTION_POLL_S)
            if ask_task.done():
                # The answer landed while this poll was sleeping. The answer boundary
                # below is the place to judge it; a protection step taken now would be
                # one the wait never needed.
                break
            if pause is not None and pause.requested:
                # The operator asked for no action; the answer boundary below parks the
                # loop, and a protection step taken now would be one more action.
                continue
            if not provider_started.is_set():
                continue
            if danger():
                # The window's books and the refusal flag are kept by the same closure
                # the answer boundary uses; the wait itself goes on.
                answer_refused[0] = True
            latest_reading = observations.latest
            if (
                reading is None
                or latest_reading is None
                or not latest_reading.self_state.alive
                or observations.death_count != death_count
                or latest_reading.generation != authority.generation
            ):
                continue
            new_damage = latest_reading.self_state.health < reading.self_state.health
            new_hostile = bool(hostiles_closed_in(reading, latest_reading))
            if not new_damage and not new_hostile:
                # The two new facts keep their immediate step. Everything else moves the
                # body for any hostile the client renders inside the threat range the offer
                # already named -- not only one a swing could reach. The 2026-12-09 third
                # live run lost the body to a slime that crossed five blocks while the call
                # ran: the offer named retreat, the gate asked for swing reach, and the Kin
                # stood until the hit. After a confirmed protection step that step waits one
                # interval, so one unchanged visible fact cannot spend the budget at the
                # poll cadence.
                if nearest_hostile(latest_reading) is None:
                    continue
                since = last_protection_at[0]
                if since is not None and monotonic() - since < PROTECTION_STEP_INTERVAL_S:
                    continue
            protection = mind.protection_intent(latest_reading)
            if protection is None:
                continue
            if protection_steps:
                # The first protection step took the slot this iteration reserved for
                # its action; every later one needs a slot of its own.
                if spent >= step_budget:
                    step_stop = (STEP_BUDGET_SPENT, "")
                    break
                spent += 1
            protection_steps += 1
            step_stop = await _take_step(
                mind=mind,
                skills=skills,
                observations=observations,
                authority=authority,
                intent=protection,
                before=latest_reading,
                death_count=death_count,
                timeout_ns=timeout_ns,
                on_step=on_step,
                steps=steps,
            )
            if step_stop is not None:
                break
            if _protection_step_confirmed(steps):
                # The step that was taken during the wait opens the same window a step
                # taken after the wait would have opened: the damage it answered is now
                # tolerated by the watch this call is still holding. The same moment
                # starts the gap before another in-reach step.
                window_end[0] = monotonic() + DANGER_ANSWER_WINDOW_S
                last_protection_at[0] = monotonic()
        intent = await ask_task
        if step_stop is not None:
            stop_reason, stop_detail = step_stop
            break
        if window_open_at_ask:
            window_calls += 1
            if window_tolerated[0]:
                window_danger_calls += 1
        ending = _session_ending(skills)
        if ending is not None:
            mind.observe(observations.latest)
            stop_reason, stop_detail = ending
            break
        if pause is not None and pause.requested:
            # The answer was bought against a world the operator has since frozen. It is
            # dropped rather than executed, and the step it would have been is returned to
            # the budget: the model call happened, and it is already counted as usage, but
            # no action did. A hold answer takes the same road — the operator asked for
            # nothing to happen, and the loop is parked before it can report a decision.
            mind.observe(observations.latest)
            parked = await _pause_at_boundary(
                pause=pause,
                skills=skills,
                observations=observations,
                timeout_ns=timeout_ns,
                boundary=PAUSE_DECISION_DISCARDED,
                steps_completed=len(steps),
                discarded_skill=intent.skill,
            )
            if parked.ending is not None:
                stop_reason, stop_detail = parked.ending
                break
            if parked.authority is None:
                stop_reason = PAUSE_NOT_RESUMABLE
                stop_detail = parked.refusal
                break
            authority = parked.authority
            spent -= 1
            continue
        if intent.kind is not MindDecisionKind.INTENT:
            current = observations.latest
            mind.observe(current)
            if observations.death_count != death_count or (
                current is not None and not current.self_state.alive
            ):
                stop_reason = PLAYER_DEAD
            elif current is None:
                stop_reason = NO_LATEST_OBSERVATION
            elif current.generation != authority.generation:
                stop_reason = DECISION_PRECONDITION_CHANGED
                stop_detail = "WORLD_GENERATION_CHANGED"
            elif intent.reason == "CANCELLED" and protection_steps > 0:
                # The call was cut, but the body already took the step the cut was
                # asking for and is still alive on a fresh reading. Ending the run here
                # would throw away that step's point: ask again instead.
                continue
            else:
                stop_reason = intent.reason
            break
        # The ask is stamped, not the answer: the next turn may not be built on the reading this
        # intent already used, which is what makes a stalled world a named stop instead of a
        # retry loop that spends the mind's budget on one unchanged moment.
        asked_on = intent.observation_ref
        if protection_steps:
            # The wait's own action already used this iteration's slot; an answer the loop
            # goes on to act on is a second action and needs a slot of its own. A refused
            # or invalidated answer still files a step, so the check stands before both.
            if spent >= step_budget:
                stop_reason = STEP_BUDGET_SPENT
                break
            spent += 1
        step_stop = await _take_step(
            mind=mind,
            skills=skills,
            observations=observations,
            authority=authority,
            intent=intent,
            before=reading,
            death_count=death_count,
            timeout_ns=timeout_ns,
            on_step=on_step,
            steps=steps,
        )
        if step_stop is not None:
            stop_reason, stop_detail = step_stop
            break
    return AutonomousRun(
        tuple(steps),
        stop_reason,
        stop_detail,
        MappingProxyType(mind.as_document()),
        MappingProxyType({"calls": window_calls, "danger_tolerated": window_danger_calls}),
    )


async def _take_step(
    *,
    mind: PlayerMind,
    skills: WorldSkills,
    observations: ObservationSource,
    authority: ActionAuthority,
    intent: MindIntent,
    before: WorldObservationValue | None,
    death_count: int,
    timeout_ns: int,
    on_step: Callable[[AutonomousStep], Awaitable[None]] | None,
    steps: list[AutonomousStep],
) -> tuple[str, str] | None:
    """Perform one intent and file what the world said.

    One road for the model's answer and for a protection step taken while that answer is
    still in flight: both meet the same invalidation, produce the same ledger row, are
    reported through the same `on_step`, and conclude the run on the same conditions.
    `before` is the reading the intent was decided on, and `death_count` the run's count
    when this turn began.

    Returns the run's `(stop_reason, stop_detail)` when this step ends it, and `None`
    when the loop should continue. The respawn continuation is a `None`: a dead body
    with a respawn to take gets a fresh ask rather than an end.
    """

    try:
        latest = observations.latest
        invalidation = _decision_invalidation(
            mind=mind,
            intent=intent,
            before=before,
            after=latest,
            authority=authority,
        )
        if observations.death_count != death_count:
            invalidation = PLAYER_DEAD
        if invalidation:
            # A remote decision can outlive the screen or bag it was asked about.
            # Recheck the current offer without rejecting mere advancing ticks.
            outcome = SkillOutcome(
                result=ActionResultClass.INTERRUPTED,
                reason=DECISION_PRECONDITION_CHANGED,
                action_id="",
                pre_tick=None if before is None else before.game_tick,
                post_tick=None if latest is None else latest.game_tick,
                details={"invalidated_by": invalidation},
            )
        else:
            outcome = await perform_skill(
                skills,
                intent.plan.calls[0],
                authority=authority,
                timeout_ns=timeout_ns,
            )
    except (OSError, RuntimeError) as error:
        return CONTROL_CHANNEL_LOST, type(error).__name__
    after = observations.latest
    attribution = mind.record_result(intent, outcome, after)
    result_ref = "" if after is None else observation_ref(after)
    steps.append(AutonomousStep(intent, outcome, attribution, result_ref, place_of_reading(after)))
    if on_step is not None:
        # Reported as it lands rather than when the run ends: the question a reader
        # watching a long run asks is what the Kin is doing *now*, and the answer has
        # to be on the ledger before the next step's reading replaces it.
        await on_step(steps[-1])
    # Reporting can yield to the reader. Keep the step's original result
    # attribution, but conclude the run from the body's current observation.
    current = observations.latest
    mind.observe(current)
    ending = _session_ending(skills)
    if ending is not None:
        return ending
    if outcome.reason == "SESSION_STOP_REQUESTED":
        return outcome.reason, ""
    if intent.skill == "respawn" and outcome.result is not ActionResultClass.CONFIRMED:
        return outcome.reason or "RESPAWN_NOT_CONFIRMED", ""
    if outcome.reason == CLIENT_EXITED:
        # The step is on the ledger with the exit code, and no step after it can be
        # concluded either: the client that would have answered it is the process
        # that just went. Spending the mind's budget asking a dead JVM for readings
        # would look, on the document, like a mind that kept trying.
        return CLIENT_EXITED, str(outcome.details.get("exit_code", ""))
    if (
        outcome.reason == PLAYER_DEAD
        or observations.death_count != death_count
        or (current is not None and not current.self_state.alive)
    ):
        if (
            current is not None
            and not current.self_state.alive
            and current.self_state.respawn_available is not None
            and skills.supports_respawn
            and intent.skill != "respawn"
        ):
            return None
        return PLAYER_DEAD, ""
    if current is None:
        return NO_LATEST_OBSERVATION, ""
    if (
        outcome.details.get("invalidated_by") == "WORLD_GENERATION_CHANGED"
        or current.generation != authority.generation
    ):
        return DECISION_PRECONDITION_CHANGED, "WORLD_GENERATION_CHANGED"
    if mind.holds_goal(current) and not screen_open(current):
        return GOAL_HELD_IN_HAND, ""
    return None
