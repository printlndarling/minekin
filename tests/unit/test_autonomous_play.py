"""The loop plays one intent per reading, and stops for a reason the projection can name.

`test_player_mind.py` judges what the mind asks and `test_skill_plan.py` judges how a step is
run. What is under test here is the turn between them: that a run asks once, acts once, then
reads again; that the milestone chain is walked *by the loop* rather than by a plan someone
wrote; that a decision claiming the goal did not finish anything; and that every way the loop
can end arrives as a word rather than as silence or a stack trace. The chain tests run under
the explicitly selected `rules` policy — the offline demo shape, chosen by the operator and
never inferred from a missing credential.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import cast

import pytest
from google.protobuf.message import Message

from minekin_core.adapters.model import OffModelProvider
from minekin_core.application import autonomous_play
from minekin_core.application.autonomous_play import (
    CONTROL_CHANNEL_LOST,
    DEFAULT_STEP_BUDGET,
    GOAL_HELD_IN_HAND,
    NO_FRESH_OBSERVATION,
    PAUSE_DECISION_DISCARDED,
    PAUSE_NOT_RESUMABLE,
    STEP_BUDGET_SPENT,
    AutonomousAsk,
    AutonomousRun,
    AutonomousStep,
    PauseControl,
    run_autonomous_loop,
)
from minekin_core.application.player_mind import (
    CRAFT_MATERIALS_MISSING,
    GOAL_ACHIEVED,
    NO_LATEST_OBSERVATION,
    SKILL_OFFER,
    DecisionPolicy,
    MindDecisionKind,
    MindIntent,
    PlayerMind,
    mind_for,
    observation_ref,
)
from minekin_core.application.skill_plan import SkillPlan
from minekin_core.application.world_observation import WorldObservationStore
from minekin_core.application.world_skills import (
    CLIENT_EXITED,
    DEFAULT_STEP_TIMEOUT_NS,
    RETREAT_FLEE_SECONDS,
    ActionAuthority,
    WorldSkills,
)
from minekin_core.domain.control_vocabulary import (
    AIM_CAPABILITY,
    GUI_CAPABILITY,
    HOTBAR_CAPABILITY,
    MINE_CAPABILITY,
    MOVE_CAPABILITY,
    RESPAWN_CAPABILITY,
    SAY_CAPABILITY,
    SCREEN_CAPABILITY,
    USE_CAPABILITY,
)
from minekin_core.domain.goal_spec import Milestone
from minekin_core.domain.model_access import (
    CostLedger,
    Decision,
    DecisionRequest,
    ModelUnavailable,
    UnavailableReason,
)
from minekin_core.domain.perception import (
    AimKind,
    AimTargetValue,
    EntityCandidate,
    GuiScreenValue,
    InventoryStackValue,
    InventoryValue,
    SelfStateValue,
    WorldObservationValue,
)
from minekin_core.domain.recipe_catalog import coverage_of, learned_catalog
from minekin_core.domain.world_actions import ActionResultClass, SkillOutcome

LOG = "minecraft:oak_log"
PLANKS = "minecraft:oak_planks"
STICK = "minecraft:stick"
PICKAXE = "minecraft:wooden_pickaxe"
TABLE = "minecraft:crafting_table"
CAP = 1_000_000

#: The milestone these cells walk the loop against. It is a parameter of the fixture and not a
#: constant of the product: `PlayerMind` now asks its caller what to hold, so a run built without
#: one would be a Kin with nothing to craft toward, and the chain below would never be asked for.
#: Another item id standing in for this one changes nothing in the loop — that reuse is what
#: `test_player_mind.py` pins, and the live run names it in the harness.
GOAL = Milestone(product_id=PICKAXE, source_item_id=LOG)

ALL_CAPABILITIES = frozenset(
    {AIM_CAPABILITY, MINE_CAPABILITY, HOTBAR_CAPABILITY, SCREEN_CAPABILITY, GUI_CAPABILITY}
)
AUTHORITY = ActionAuthority(lease_id="lease-1", generation=1, deadline_monotonic_ns=10**15)


class _NullSender:
    """The transport a tape never reaches: nothing is built, so nothing is sent."""

    async def send_control(self, message_type: str, message: Message) -> None:
        del message_type, message
        raise AssertionError("the tape answers before a command is built")


def reading(
    *,
    tick: int = 100,
    items: tuple[tuple[int, str, int], ...] = (),
    selected_slot: int | None = None,
    food: int = 20,
    health: float = 20.0,
    aim: AimTargetValue | None = None,
    entities: tuple[EntityCandidate, ...] = (),
    gui: GuiScreenValue | None = None,
) -> WorldObservationValue:
    return WorldObservationValue(
        generation=1,
        game_tick=tick,
        self_state=SelfStateValue(
            health=health,
            max_health=20.0,
            food=food,
            saturation=5.0,
            alive=True,
            yaw_degrees=0.0,
            pitch_degrees=0.0,
            selected_slot=selected_slot,
        ),
        aim=aim,
        inventory=InventoryValue(
            revision=tick,
            stacks=tuple(
                InventoryStackValue(slot=slot, item_id=item_id, count=count)
                for slot, item_id, count in items
            ),
        ),
        visible_entities=entities,
        mining=None,
        gui=gui,
    )


class Stage:
    """The world as the loop sees it: a newest reading, and what replaces each action."""

    def __init__(self, *readings: WorldObservationValue | None) -> None:
        self.current: WorldObservationValue | None = readings[0] if readings else None
        self.follow_ups = list(readings[1:])
        self.death_count = 0

    @property
    def latest(self) -> WorldObservationValue | None:
        return self.current

    async def wait_until(
        self, predicate: Callable[[WorldObservationValue], bool], *, timeout_s: float
    ) -> WorldObservationValue | None:
        del timeout_s
        current = self.latest
        return current if current is not None and predicate(current) else None

    def advance(self) -> None:
        if self.follow_ups:
            self.current = self.follow_ups.pop(0)


class TapeSkills(WorldSkills):
    """The skills as a tape: each answer is scripted, and the world moves when it is given.

    Subclasses the real skills rather than standing in for them, so the argument names
    `perform_skill` passes are checked by the same signatures the client path uses.
    """

    def __init__(
        self,
        stage: Stage,
        outcomes: dict[str, SkillOutcome],
        breaks: frozenset[str] = frozenset(),
        client_exit: Callable[[], int | None] | None = None,
    ) -> None:
        super().__init__(
            sender=_NullSender(),
            observations=WorldObservationStore(),
            capabilities=ALL_CAPABILITIES,
            client_exit=client_exit or (lambda: None),
        )
        self.stage = stage
        self.outcomes = outcomes
        self.breaks = breaks
        self.ran: list[tuple[str, dict[str, object]]] = []

    async def _answer(self, name: str, **kwargs: object) -> SkillOutcome:
        if name in self.breaks:
            raise ConnectionError("the bridge closed")
        if name not in self.outcomes:
            raise AssertionError(f"the tape has no outcome for {name}")
        self.ran.append((name, kwargs))
        self.stage.advance()
        return self.outcomes[name]

    async def turn_to(
        self,
        *,
        yaw_degrees: float,
        pitch_degrees: float,
        authority: ActionAuthority,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("turn_to", yaw_degrees=yaw_degrees, pitch_degrees=pitch_degrees)

    async def retreat(
        self,
        *,
        authority: ActionAuthority,
        hold_seconds: float = 0.0,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("retreat", hold_seconds=hold_seconds)

    async def respawn(
        self, *, authority: ActionAuthority, timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("respawn")

    async def fight_back(
        self,
        *,
        authority: ActionAuthority,
        swing_seconds: float = 0.0,
        target_entity_type: str = "",
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer(
            "fight_back", swing_seconds=swing_seconds, target_entity_type=target_entity_type
        )

    async def break_seen_block(
        self,
        *,
        authority: ActionAuthority,
        expected_drop_item: str | None = None,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("break_seen_block", expected_drop_item=expected_drop_item)

    async def collect_dropped(
        self,
        *,
        item_id: str,
        authority: ActionAuthority,
        walk_seconds: float = 1.0,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, walk_seconds, timeout_ns
        return await self._answer("collect_dropped", item_id=item_id)

    async def craft_take_result(
        self,
        *,
        recipe_id: str,
        materials: Mapping[str, int],
        product_id: str,
        authority: ActionAuthority,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer(
            "craft_take_result",
            recipe_id=recipe_id,
            product_id=product_id,
            materials=dict(materials),
        )

    async def select_hotbar(
        self,
        *,
        slot: int,
        authority: ActionAuthority,
        expected_item_id: str | None = None,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("select_hotbar", slot=slot, expected_item_id=expected_item_id)

    async def close_screen(
        self,
        *,
        authority: ActionAuthority,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("close_screen")

    async def consume_item(
        self,
        *,
        item_id: str,
        authority: ActionAuthority,
        timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
    ) -> SkillOutcome:
        del authority, timeout_ns
        return await self._answer("consume_item", item_id=item_id)


class _OneShotProvider:
    """Answers the first ask and refuses by name after that, like an endpoint that went quiet."""

    def __init__(self, answer: Decision | ModelUnavailable) -> None:
        self.answer = answer
        self.used = False

    def decide(
        self, request: object, *, abort: Callable[[], bool] | None = None
    ) -> Decision | ModelUnavailable:
        del request
        if self.used:
            return ModelUnavailable(UnavailableReason.TRANSPORT_FAILURE)
        self.used = True
        return self.answer


class _BlockingProvider:
    """An endpoint that answers over a *synchronous* round-trip, like `urllib.urlopen`.

    It samples a shared heartbeat counter the moment the call starts and the moment it ends. A
    `next_intent` that ran on the event loop would freeze that counter for the whole sleep —
    which is the exact mechanism that starved the stop-request watcher and forced the SIGTERM.
    """

    def __init__(self, answer: Decision, *, delay: float, probe: Callable[[], int]) -> None:
        self.answer = answer
        self.delay = delay
        self.probe = probe
        self.ticks_at_start = 0
        self.ticks_at_end = 0

    def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
        del request
        self.ticks_at_start = self.probe()
        time.sleep(self.delay)
        self.ticks_at_end = self.probe()
        return self.answer


def confirmed() -> SkillOutcome:
    return SkillOutcome(result=ActionResultClass.CONFIRMED, reason="", action_id="a-1")


def failed(reason: str = "MINING_STALLED") -> SkillOutcome:
    return SkillOutcome(result=ActionResultClass.FAILED, reason=reason, action_id="a-1")


def off_mind(goal: Milestone | None = GOAL) -> PlayerMind:
    """A mind on the shipped `off` provider under the explicitly selected rule strategy.

    The offline demo shape: no credentials, so the operator selected `rules` — never because
    `off` implies it. The goal is an argument here rather than a default the product carries:
    which of these cells walks a craft chain and which one wanders a world with nothing to want
    is decided by what the caller hands in, and the loop's own behaviour must read the same
    either way.
    """

    return mind_for(
        OffModelProvider(),
        CostLedger(run_cost_cap=CAP),
        kin_id="kin-01",
        goal=goal,
        model_enabled=False,
        policy=DecisionPolicy.RULES,
    )


def run(
    stage: Stage,
    skills: TapeSkills,
    mind: PlayerMind,
    *,
    step_budget: int = DEFAULT_STEP_BUDGET,
    pause: PauseControl | None = None,
    timeout_ns: int = DEFAULT_STEP_TIMEOUT_NS,
) -> AutonomousRun:
    """One turn of the loop, asked for the authority only after the mind has chosen."""

    return asyncio.run(
        run_autonomous_loop(
            mind=mind,
            skills=skills,
            observations=stage,
            authority=AUTHORITY,
            step_budget=step_budget,
            timeout_ns=timeout_ns,
            pause=pause,
        )
    )


# ------------------------------------------------------------------------ the closed loop


def test_the_loop_walks_the_plan_and_stands_up_the_grid_enabler() -> None:
    # Every reading is what the previous confirmed step would leave behind. Nothing here names
    # a skill: the order comes from the mind, and so does the stopping — by the step budget once
    # every craft the two-by-two grid can pay for has run.
    stage = Stage(
        reading(tick=100, items=((0, LOG, 1),)),
        reading(tick=140, items=((0, PLANKS, 4),)),
        reading(tick=180, items=((0, PLANKS, 4), (1, STICK, 2))),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    mind = off_mind()

    result = run(stage, skills, mind, step_budget=3)

    # The mind asks for the transaction whose product lands where a reading can see it: the
    # recipe click alone leaves the result on the cursor or in the grid, and 2026-09-30's two
    # live runs showed nothing coming back from either, so a chain built on it cannot close.
    assert all(name == "craft_take_result" for name, _ in skills.ran)
    # Each of those calls was answered as an order: the ask names the milestone's product on every
    # step, and the plan says which ingredient craft the reading could run for it. Two vocabularies
    # on one document, which is what lets a reader tell what was wanted from what was clicked.
    assert [dict(step.intent.arguments) for step in result.steps] == [
        {"target_item": PICKAXE, "quantity": 1}
    ] * 3
    # The plan for a three-by-three tool reserves the crafting table as its own owed step — the
    # general grid-enabler the catalog declares through `opens_grid_side`, not a name hardcoded
    # here. So the chain the off-model loop walks is planks, then the sticks the tool eats, then
    # the table itself: the last is a two-by-two shape this grid CAN hold, and the step the pickaxe
    # dead-ended on before the enabler existed is now a payable craft rather than a wall.
    assert [kwargs.get("recipe_id") for _, kwargs in skills.ran] == [PLANKS, STICK, TABLE]
    # The run ends on the budget, not on `CRAFT_GRID_TOO_SMALL`: standing a wider grid up is a
    # runnable plan now, so the terminal craft is reached by placing the table (select, then the
    # use key) rather than refused against the inventory. That place-then-open is judged against a
    # live reading in the mind's offer, not by this tape, which carries only the craft outcome.
    assert result.stop_reason == STEP_BUDGET_SPENT
    assert mind.goal_met is False
    assert len(result.steps) == 3


def test_the_loop_closes_on_a_reading_that_shows_the_tool_held() -> None:
    """Where the tool came from is not this loop's business; what ends the direction is a
    reading that shows it in the selected slot. The bag here gets the pickaxe from outside the
    skills this build has — no recipe in the inventory's two-by-two grid makes it — which is
    precisely why a reading, and not a step's own claim, is what closes the run."""

    stage = Stage(
        reading(tick=100, items=((3, PICKAXE, 1),)),
        reading(tick=140, items=((3, PICKAXE, 1),), selected_slot=3),
    )
    skills = TapeSkills(stage, {"select_hotbar": confirmed()})
    mind = off_mind()

    result = run(stage, skills, mind)

    assert [name for name, _ in skills.ran] == ["select_hotbar"]
    assert skills.ran[0][1] == {"slot": 3, "expected_item_id": PICKAXE}
    assert result.stop_reason == GOAL_HELD_IN_HAND
    assert mind.goal_met is True


def test_a_decision_that_claims_the_tool_does_not_end_the_run() -> None:
    # The provider says the craft finishes the milestone; the bag says it did not, so the
    # direction stays unmet — the whole of §4's rule. The one-shot provider then refuses the
    # next ask, and under the model policy that refusal is a named stop rather than a cue for
    # the rules to carry on.
    stage = Stage(
        reading(tick=100, items=((0, LOG, 1), (1, PLANKS, 1), (2, STICK, 2))),
        reading(tick=140, items=((0, LOG, 1), (1, PLANKS, 1), (2, STICK, 2))),
        reading(tick=180, items=((0, LOG, 1), (1, PLANKS, 1), (2, STICK, 2))),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    mind = mind_for(
        _OneShotProvider(
            Decision(
                skill_id="craft_take_result",
                reason="this finishes the pickaxe",
                intent_generation=1,
                arguments={"target_item": PICKAXE, "quantity": 1},
            )
        ),
        CostLedger(run_cost_cap=CAP),
    )

    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["craft_take_result"]
    assert result.stop_reason == "TRANSPORT_FAILURE"
    assert mind.goal_met is False


def test_a_blocking_model_round_trip_does_not_freeze_the_event_loop() -> None:
    """The real provider answers over a blocking socket call, so `next_intent` must leave the loop.

    This is the regression behind the exit-143 diagnosis: run on the loop, a round-trip that
    sleeps for its `timeout_ms` would stall every other task the supervision needs — the IPC
    reader delivering the confirming frame, and the stop-request watcher that releases keys over
    a still-live channel — which is exactly how a cooperative stop became a forced SIGTERM. A
    heartbeat task runs throughout; the provider samples it at the start and end of its own
    blocking call. If the loop were frozen the two samples would be equal; they must not be.
    """

    stage = Stage(
        reading(tick=100, items=((0, LOG, 1), (1, PLANKS, 2))),
        reading(tick=140, items=((0, LOG, 1), (1, PLANKS, 2))),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})

    ticks = {"n": 0}
    provider = _BlockingProvider(
        Decision(skill_id="craft_take_result", reason="off the loop", intent_generation=1),
        delay=0.25,
        probe=lambda: ticks["n"],
    )
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP))

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(0.02)
            ticks["n"] += 1

    async def play() -> None:
        pulse = asyncio.create_task(heartbeat())
        try:
            await run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=1,
            )
        finally:
            pulse.cancel()

    asyncio.run(play())

    assert provider.ticks_at_end > provider.ticks_at_start


# ------------------------------------------------------------------------- its named endings


def test_a_reading_that_has_not_moved_stops_the_loop_before_it_asks_again() -> None:
    stage = Stage(reading(tick=100, items=((0, LOG, 3),)))
    skills = TapeSkills(stage, {"craft_take_result": failed()})
    mind = off_mind()

    result = run(stage, skills, mind)

    # The tape had no follow-up, so the world is the one the first intent was already built on.
    assert [name for name, _ in skills.ran] == ["craft_take_result"]
    assert result.stop_reason == NO_FRESH_OBSERVATION
    assert len(result.steps) == 1


def test_nothing_to_read_ends_the_run_with_the_mind_s_own_word() -> None:
    stage = Stage(None)
    skills = TapeSkills(stage, {})
    mind = off_mind()

    result = run(stage, skills, mind)

    assert result.stop_reason == NO_LATEST_OBSERVATION
    assert result.steps == ()
    assert skills.ran == []


def test_the_milestone_held_in_hand_before_the_first_ask_needs_no_step() -> None:
    stage = Stage(reading(items=((3, PICKAXE, 1),), selected_slot=3))
    skills = TapeSkills(stage, {})
    mind = off_mind()

    result = run(stage, skills, mind)

    assert result.stop_reason == GOAL_ACHIEVED
    assert result.steps == ()


def test_a_channel_that_goes_out_from_under_a_step_ends_the_run_by_name() -> None:
    stage = Stage(reading(items=((0, LOG, 3),)))
    skills = TapeSkills(
        stage, {"craft_take_result": confirmed()}, breaks=frozenset({"craft_take_result"})
    )
    mind = off_mind()

    result = run(stage, skills, mind)

    assert result.stop_reason == CONTROL_CHANNEL_LOST
    assert result.steps == ()


def test_a_lost_channel_names_the_error_that_lost_it() -> None:
    """Which error ended the channel is a fact the run has to carry out of the loop.

    `CONTROL_CHANNEL_LOST` says the loop stopped; only the error's own name says whether the
    bridge closed a socket or refused a write, and after the channel is gone no later reading
    can answer that — the run that lost it is the only witness.
    """

    stage = Stage(reading(items=((0, LOG, 3),)))
    skills = TapeSkills(
        stage, {"craft_take_result": confirmed()}, breaks=frozenset({"craft_take_result"})
    )
    mind = off_mind()

    result = run(stage, skills, mind)

    assert result.stop_detail == "ConnectionError"
    assert result.as_document()["stop_detail"] == "ConnectionError"


def test_a_stop_the_world_caused_names_no_channel_error() -> None:
    """A run that stopped for a reading's own reason carried no error, and says so empty.

    The name belongs to the channel branch alone; inventing one elsewhere would let a reader
    mistake a stalled world for a lost bridge.
    """

    stage = Stage(None)
    skills = TapeSkills(stage, {})
    mind = off_mind()

    result = run(stage, skills, mind)

    assert result.stop_reason == NO_LATEST_OBSERVATION
    assert result.stop_detail == ""


@pytest.mark.parametrize("step_budget", [4, 48])
def test_the_step_budget_bounds_one_turn_rather_than_the_session(step_budget: int) -> None:
    stage = Stage(*[reading(tick=100 + step) for step in range(step_budget + 6)])
    skills = TapeSkills(stage, {"turn_to": confirmed()})
    mind = off_mind()

    result = run(stage, skills, mind, step_budget=step_budget)

    assert result.stop_reason == STEP_BUDGET_SPENT
    assert len(result.steps) == step_budget
    assert [name for name, _ in skills.ran] == ["turn_to"] * step_budget


# ---------------------------------------------------------------------------- the projection


def step_rows(document: dict[str, object]) -> list[dict[str, object]]:
    """Reach into the run document the way the gateway will: rows inside rows."""

    return cast(list[dict[str, object]], document["steps"])


def mind_row(document: dict[str, object]) -> dict[str, object]:
    return cast(dict[str, object], document["mind"])


def intent_row(row: dict[str, object]) -> dict[str, object]:
    return cast(dict[str, object], row["intent"])


def test_the_run_document_says_who_chose_and_what_the_world_said() -> None:
    stage = Stage(
        reading(tick=100, items=((0, LOG, 3),)),
        reading(tick=140, items=((0, LOG, 2), (1, PLANKS, 4))),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    mind = off_mind()

    document = run(stage, skills, mind).as_document()

    # Two crafts went out, one for the planks the first reading could afford and one for the
    # sticks the second could; the run ended because the tape ran out of world, not because the
    # mind ran out of ideas.
    assert document["stop_reason"] == NO_FRESH_OBSERVATION
    assert document["confirmed"] == 2
    steps = step_rows(document)
    assert steps[0]["result"] == ActionResultClass.CONFIRMED.value
    assert steps[0]["attribution"] is None
    assert intent_row(steps[0])["source"] == "local_reflection"
    assert steps[0]["result_observation_ref"] == "tick=140;generation=1"
    assert steps[1]["result_observation_ref"] == steps[0]["result_observation_ref"]
    block = mind_row(document)
    assert block["direction"] == "hold_wooden_pickaxe"
    assert block["milestone"] == GOAL.as_document()
    assert block["goal_met"] is False
    # The rule strategy never consults the provider, so there is no refusal to show — the
    # policy field is what says these steps were the rules' by the operator's choice.
    assert block["decision_policy"] == "rules"
    assert block["model_refusal"] == ""
    assert block["model_calls"] == 0


def test_a_step_that_failed_carries_its_attribution_into_the_document() -> None:
    stage = Stage(
        reading(tick=100, items=((0, LOG, 3),)),
        reading(tick=140, items=((0, LOG, 3),)),
    )
    skills = TapeSkills(stage, {"craft_take_result": failed(CRAFT_MATERIALS_MISSING)})
    mind = off_mind()

    document = run(stage, skills, mind).as_document()

    step = step_rows(document)[0]
    assert step["result"] == ActionResultClass.FAILED.value
    assert step["attribution"] == "RESOURCE_UNAVAILABLE"
    assert mind_row(document)["failure_attribution"] == "RESOURCE_UNAVAILABLE"


def test_the_same_loop_walks_a_milestone_other_than_the_fixture_one() -> None:
    """One item stands in for another and the loop does not notice.

    The pickaxe is a parameter of these cells, not a constant of this module's subject, so the
    honest check is that a different milestone is walked by the same code and closes on *its*
    being held. The arguments ride along in the intent: what the ask named is what the step was
    built for, and that is the half a live run has to agree with.
    """

    stage = Stage(
        reading(tick=100, items=((0, PLANKS, 5),)),
        reading(tick=140, items=((3, STICK, 4),), selected_slot=3),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    mind = off_mind(goal=Milestone(product_id=STICK, source_item_id=PLANKS))

    result = run(stage, skills, mind)
    document = result.as_document()

    assert result.stop_reason == GOAL_HELD_IN_HAND
    step = step_rows(document)[0]
    assert intent_row(step)["skill"] == "craft_take_result"
    assert intent_row(step)["arguments"] == {"target_item": STICK, "quantity": 1}
    assert mind_row(document)["direction"] == "hold_stick"


def test_a_mind_with_no_milestone_still_asks_and_never_stops_on_a_held_item() -> None:
    """A session that named no goal is a shape of run, not a misconfiguration.

    Nothing in Core wants a product on the Kin's own behalf — including the rule order, which
    must not pick the table's first payable row when neither a milestone nor an ask named it: a
    craftable bag with no goal gets the conservative look, not an invented product. And the run
    must not end on `GOAL_HELD_IN_HAND`, because no item was ever asked to be held. The run
    document says so in the same two fields a reader of a run with a goal reads.
    """

    stage = Stage(
        reading(tick=100, items=((0, LOG, 3),)),
        reading(tick=140, items=((0, LOG, 2), (1, PLANKS, 4)), selected_slot=0),
    )
    skills = TapeSkills(stage, {"turn_to": confirmed()})

    document = run(stage, skills, off_mind(goal=None)).as_document()

    block = mind_row(document)
    assert [name for name, _ in skills.ran] == ["turn_to", "turn_to"]
    assert "craft_take_result" not in {name for name, _ in skills.ran}
    assert document["stop_reason"] == NO_FRESH_OBSERVATION
    assert block["milestone"] is None
    assert block["direction"] == ""
    assert block["goal_met"] is False
    assert intent_row(step_rows(document)[0])["skill"] == "turn_to"


def test_the_ask_covers_the_whole_offer_and_nothing_the_offer_does_not_use() -> None:
    """The lease is decided before the mind chooses, so it has to cover every name it may be
    offered — and only those: a run that also held `look` would be a run holding a key nobody
    told it to hold, while `use` belongs here because `use_target` is now part of the offer."""

    ask = AutonomousAsk(skills=SKILL_OFFER, step_budget=DEFAULT_STEP_BUDGET, step_seconds=7.5)

    assert ask.capabilities == frozenset(
        {
            AIM_CAPABILITY,
            MINE_CAPABILITY,
            MOVE_CAPABILITY,
            SCREEN_CAPABILITY,
            GUI_CAPABILITY,
            HOTBAR_CAPABILITY,
            USE_CAPABILITY,
            RESPAWN_CAPABILITY,
            SAY_CAPABILITY,
        }
    )
    assert ask.lease_seconds == DEFAULT_STEP_BUDGET * 7.5


def test_an_ask_over_an_unknown_name_authorises_no_invented_capability() -> None:
    """A name outside the five is refused by the CLI's own skill-name check rather than by the
    union, so the union has to answer `None` as no capabilities and not as a stack trace."""

    assert AutonomousAsk(skills=("fly",), step_budget=1, step_seconds=1.0).capabilities == (
        frozenset()
    )


def test_a_step_that_lost_its_client_ends_the_run_by_name() -> None:
    """A dead JVM is not a stalled world.

    The loop would otherwise keep the mind asking a client that can no longer answer,
    and the document would read as a mind that tried everything rather than a run whose
    process exited. The step is still recorded, with the exit code the supervisor gave.
    """

    stage = Stage(reading(items=((0, LOG, 3),)))
    skills = TapeSkills(
        stage,
        {
            "craft_take_result": SkillOutcome(
                result=ActionResultClass.UNKNOWN,
                reason=CLIENT_EXITED,
                action_id="",
                details={"exit_code": "143"},
            )
        },
    )

    result = run(stage, skills, off_mind())

    assert result.stop_reason == CLIENT_EXITED
    assert result.stop_detail == "143"
    assert len(result.steps) == 1
    assert result.steps[0].outcome.reason == CLIENT_EXITED


def test_a_run_reads_which_crafts_the_world_confirmed_and_grows_coverage_from_them() -> None:
    """The dynamic recipe source's first wired edge, end to end. The same loop that stands up the
    grid enabler answers the next question without any hand-editing: which products did the world
    *say* it crafted? On this tape planks, sticks and the table each come back `CONFIRMED`, so the
    run reports exactly those three — and feeding them to `learned_catalog` moves the crafting
    table, until now only a curated claim, onto the watched side. The pickaxe is the honest
    residue: its shape needs a 3x3 grid this two-by-two tape never opened, so it was never
    confirmed and stays curated. Coverage thus grows from readings, and the boundary a reader sees
    after a run is that run's own, recomputed — not a table somebody marked watched."""

    stage = Stage(
        reading(tick=100, items=((0, LOG, 1),)),
        reading(tick=140, items=((0, PLANKS, 4),)),
        reading(tick=180, items=((0, PLANKS, 4), (1, STICK, 2))),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})

    result = run(stage, skills, off_mind(), step_budget=3)

    assert result.confirmed_craft_products() == frozenset({PLANKS, STICK, TABLE})

    learned = coverage_of(learned_catalog(result.confirmed_craft_products()))
    assert TABLE in learned.live_confirmed
    assert TABLE not in learned.curated_only
    assert learned.curated_only == frozenset({PICKAXE})


def test_step_document_keeps_the_execution_readings_needed_to_diagnose_unknowns() -> None:
    intent = off_mind().next_intent(reading())
    outcome = SkillOutcome(
        result=ActionResultClass.UNKNOWN,
        reason="NO_CONFIRMING_OBSERVATION",
        action_id="craft-1",
        pre_tick=100,
        details={"pre_inventory_revision": "100", "newest_inventory_revision": "130"},
    )
    step = AutonomousStep(intent, outcome, None, "tick=130;generation=1")
    document = step.as_document()
    assert document["details"] == dict(outcome.details)


def test_a_goal_already_in_hand_still_closes_the_crafting_window_before_success() -> None:
    opened = replace(
        reading(tick=100, items=((0, PICKAXE, 1),), selected_slot=0),
        gui=GuiScreenValue(screen_id="minecraft:crafting", sync_id=1),
    )
    closed = reading(tick=110, items=((0, PICKAXE, 1),), selected_slot=0)
    stage = Stage(opened, closed)
    skills = TapeSkills(stage, {"close_screen": confirmed()})
    outcome = run(stage, skills, off_mind(), step_budget=3)
    assert outcome.stop_reason == GOAL_HELD_IN_HAND
    assert [name for name, _ in skills.ran] == ["close_screen"]
    assert stage.latest is not None and stage.latest.gui is None


def test_model_choice_is_rechecked_when_a_screen_opens_during_decision() -> None:
    stage = Stage(
        reading(tick=100),
        replace(reading(tick=120), gui=GuiScreenValue(screen_id="minecraft:crafting", sync_id=1)),
    )
    skills = TapeSkills(stage, {"turn_to": confirmed()})

    class OpeningScreenProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            stage.advance()
            return Decision(
                skill_id="turn_to",
                reason="inspect",
                intent_generation=1,
                arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
            )

    mind = mind_for(OpeningScreenProvider(), CostLedger(run_cost_cap=CAP))
    result = run(stage, skills, mind, step_budget=1)
    assert skills.ran == []
    assert result.steps[0].outcome.result is ActionResultClass.INTERRUPTED
    assert result.steps[0].outcome.reason == "DECISION_PRECONDITION_CHANGED"
    assert mind.attempts == {}


def test_the_loop_eats_when_the_bar_is_low_and_the_bag_holds_a_meal() -> None:
    """A hungry Kin with no milestone still lives: the local layer reaches for the
    meal the reading supports, the step runs the consume skill the plan names, and
    the run goes on afterwards — the same loop, one more skill in its offer."""

    miss_aim = AimTargetValue(game_tick=100, kind=AimKind.MISS)
    later_miss = AimTargetValue(game_tick=140, kind=AimKind.MISS)
    stage = Stage(
        reading(tick=100, items=((0, "minecraft:apple", 2),), food=4, aim=miss_aim),
        reading(tick=140, items=((0, "minecraft:apple", 1),), food=8, aim=later_miss),
    )
    skills = TapeSkills(stage, {"consume_item": confirmed(), "turn_to": confirmed()})
    mind = off_mind(goal=None)

    result = run(stage, skills, mind, step_budget=2)

    assert next(name for name, _ in skills.ran) == "consume_item"
    assert skills.ran[0][1] == {"item_id": "minecraft:apple"}
    assert result.steps[0].intent.arguments == {"target_item": "minecraft:apple"}
    assert result.steps[0].outcome.result is ActionResultClass.CONFIRMED
    assert result.stop_reason == STEP_BUDGET_SPENT
    assert mind.goal_met is False


@pytest.mark.parametrize("change", ["hunger", "generation", "missing"])
def test_model_choice_is_invalidated_by_new_safety_or_world_context(change: str) -> None:
    first = reading(
        items=((0, "minecraft:apple", 2),), aim=AimTargetValue(game_tick=100, kind=AimKind.MISS)
    )
    later: WorldObservationValue | None = reading(
        tick=120,
        items=((0, "minecraft:apple", 2),),
        aim=AimTargetValue(game_tick=120, kind=AimKind.MISS),
    )
    if change == "hunger":
        later = replace(later, self_state=replace(later.self_state, food=4))
    elif change == "generation":
        later = replace(later, generation=2)
    else:
        later = None
    stage = Stage(first, later)
    skills = TapeSkills(stage, {"turn_to": confirmed()})

    class ChangingBodyProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            stage.advance()
            return Decision(
                skill_id="turn_to",
                reason="inspect",
                intent_generation=1,
                arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
            )

    mind = mind_for(ChangingBodyProvider(), CostLedger(run_cost_cap=CAP))
    result = run(stage, skills, mind, step_budget=1)
    assert skills.ran == []
    assert result.steps[0].outcome.result is ActionResultClass.INTERRUPTED
    assert result.steps[0].outcome.reason == "DECISION_PRECONDITION_CHANGED"
    assert mind.attempts == {}


def test_death_during_model_choice_has_priority_over_the_step_budget() -> None:
    first = reading()
    dead = replace(reading(tick=120), self_state=replace(first.self_state, health=0, alive=False))
    stage = Stage(first, dead)
    skills = TapeSkills(stage, {"turn_to": confirmed()})

    class DyingProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            stage.advance()
            return Decision(
                skill_id="turn_to",
                reason="inspect",
                intent_generation=1,
                arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
            )

    mind = mind_for(DyingProvider(), CostLedger(run_cost_cap=CAP))
    result = run(stage, skills, mind, step_budget=1)
    assert skills.ran == []
    assert result.stop_reason == "PLAYER_DEAD"
    assert mind.attempts == {}
    assert mind.last_model_refusal == "CANCELLED"


def test_damage_arriving_during_the_model_wait_ends_the_wait_and_runs_the_retreat() -> None:
    """The 2026-12-07 night runs: the body was hit and killed while the model was still
    answering, and the step it chose for the living body was either discarded or run
    against a body that no longer matched. The loop now hands the provider a danger watch;
    this cell shows the result end to end: the answer is not run, the step is built on the
    reading that showed the hit, and it is the one bounded retreat."""

    first = reading()
    hurt = reading(tick=120, health=4)
    stage = Stage(first, hurt)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class LateProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            stage.advance()
            return Decision(
                skill_id="turn_to",
                reason="inspect",
                intent_generation=1,
                arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
            )

    mind = mind_for(LateProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=1)

    assert [name for name, _ in skills.ran] == ["retreat"]
    step = result.steps[0]
    assert step.intent.skill == "retreat"
    assert step.intent.source == "local_reflection"
    assert step.intent.model_refusal == "CANCELLED"
    assert step.intent.observation_ref == observation_ref(hurt)
    assert step.outcome.result is ActionResultClass.CONFIRMED


def test_a_threat_already_on_the_decision_reading_does_not_cut_the_model_wait() -> None:
    """The watch reacts to danger the decision reading did not have. A hostile that was
    already in reach when the model was asked is part of the question, so the watch does
    not throw the answer away: the model's choice runs. Local protection may now take a
    retreat for that same hostile while the call is in flight; this call returns at once,
    so here the answer reaches the loop unchanged."""

    zombie = EntityCandidate(
        observation_id="e-zombie",
        entity_type="minecraft:zombie",
        relative_x=2.0,
        relative_y=0.0,
        relative_z=0.0,
        line_of_sight=True,
    )
    first = reading(entities=(zombie,))
    later = reading(tick=120, entities=(zombie,))
    stage = Stage(first, later)
    skills = TapeSkills(stage, {"turn_to": confirmed()})

    class LateProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            stage.advance()
            return Decision(
                skill_id="turn_to",
                reason="inspect",
                intent_generation=1,
                arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
            )

    mind = mind_for(LateProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=1)

    assert [name for name, _ in skills.ran] == ["turn_to"]
    step = result.steps[0]
    assert step.intent.source == "model"
    assert step.intent.model_refusal == ""
    assert step.outcome.result is ActionResultClass.CONFIRMED


ZOMBIE = EntityCandidate(
    observation_id="e-zombie",
    entity_type="minecraft:zombie",
    relative_x=2.0,
    relative_y=0.0,
    relative_z=0.0,
    line_of_sight=True,
)


def _face_the_threat() -> Decision:
    return Decision(
        skill_id="turn_to",
        reason="face the threat",
        intent_generation=1,
        arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
    )


def test_after_a_protection_step_the_model_answers_through_damage_taken_during_the_wait() -> None:
    """The 2026-12-09 night shelter: a pursuer's hits cancelled every wait, so the model was
    never heard while eight local retreats walked and a skeleton killed the Kin. Once the
    protection has taken its confirmed step away, the next wait may outlast the damage that
    step was answering: the answer is applied and judged on the newest reading, and the run
    document counts the calls the window opened for and the damage they let pass."""

    stage = Stage(reading(), reading(tick=130, health=16.0))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class PursuingProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            self.calls += 1
            if self.calls == 1:
                stage.current = reading(tick=120, health=16.0)
            else:
                stage.current = reading(tick=140, health=12.0)
            return _face_the_threat()

    mind = mind_for(PursuingProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["retreat", "turn_to"]
    assert result.steps[0].intent.source == "local_reflection"
    assert result.steps[0].intent.model_refusal == "CANCELLED"
    assert result.steps[1].intent.source == "model"
    assert result.steps[1].intent.model_refusal == ""
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 1}


def test_the_answer_window_closes_after_its_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    """A window is a wait, not a truce: once its seconds are gone, a hit that lands during
    the wait ends it and the protection takes the step, exactly as before."""

    monkeypatch.setattr(autonomous_play, "DANGER_ANSWER_WINDOW_S", -1.0)
    stage = Stage(reading(), reading(tick=130, health=16.0))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class PursuingProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            self.calls += 1
            if self.calls == 1:
                stage.current = reading(tick=120, health=16.0)
            else:
                stage.current = reading(tick=140, health=12.0)
            return _face_the_threat()

    mind = mind_for(PursuingProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["retreat", "retreat"]
    assert result.steps[1].intent.source == "local_reflection"
    assert result.steps[1].intent.model_refusal == "CANCELLED"
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 0}


def test_a_hit_after_the_window_cuts_a_wait_the_first_hit_bought(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window lets the wait outlive the damage it already answered; it does not make the
    body invulnerable for the call. A later hit, below the health the window has already
    seen, ends the wait even when the ask reading's own drop is still on every reading."""

    clock = {"now": 100.0}
    monkeypatch.setattr(autonomous_play, "monotonic", lambda: clock["now"])
    stage = Stage(reading(), reading(tick=130, health=16.0))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class TwoHitsProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            self.calls += 1
            if self.calls == 1:
                stage.current = reading(tick=120, health=16.0)
                return _face_the_threat()
            stage.current = reading(tick=140, health=12.0)
            assert abort is not None
            assert abort() is False
            clock["now"] = 104.0
            stage.current = reading(tick=160, health=8.0)
            # The provider's watch no longer ends the wait on a hit: the answer is
            # delivered and the same fact refuses it at the boundary below.
            assert abort() is False
            return _face_the_threat()

    mind = mind_for(TwoHitsProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["retreat", "retreat"]
    assert result.steps[1].intent.source == "local_reflection"
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 1}


def test_a_hostile_walking_back_into_reach_inside_the_window_does_not_cut_the_wait() -> None:
    """The 2026-12-09 window run: the same zombie walked back inside swing reach during
    every wait, and `HOSTILE_CLOSED_IN` cut each answer the damage tolerance had just
    bought. Inside the window that body is the pursuer the protection step was answering,
    so the wait outlives it and the answer lands; the id is remembered for the re-check
    after the answer."""

    far = replace(ZOMBIE, relative_x=4.5)
    stage = Stage(reading(), reading(tick=130, health=16.0, entities=(far,)))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class ReturningProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            self.calls += 1
            if self.calls == 1:
                stage.current = reading(tick=120, health=16.0)
                return _face_the_threat()
            stage.current = reading(tick=136, health=16.0, entities=(far,))
            assert abort is not None
            assert abort() is False
            stage.current = reading(tick=140, health=16.0, entities=(ZOMBIE,))
            assert abort() is False
            return _face_the_threat()

    mind = mind_for(ReturningProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["retreat", "turn_to"]
    step = result.steps[1]
    assert step.intent.source == "model"
    assert step.intent.model_refusal == ""
    assert step.outcome.result is ActionResultClass.CONFIRMED
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 1}


def test_a_hostile_closed_in_after_the_window_still_cuts_the_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window tolerates the bodies the protection step answered for its seconds only.
    Once it has closed, a hostile entering swing reach ends the wait even when the health
    did not fall."""

    monkeypatch.setattr(autonomous_play, "DANGER_ANSWER_WINDOW_S", -1.0)
    stage = Stage(reading(), reading(tick=130, health=16.0))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class ClosingInProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            self.calls += 1
            if self.calls == 1:
                stage.current = reading(tick=120, health=16.0)
            else:
                stage.current = reading(tick=140, health=16.0, entities=(ZOMBIE,))
            return _face_the_threat()

    mind = mind_for(ClosingInProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["retreat", "retreat"]
    assert result.steps[1].intent.source == "local_reflection"
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 0}


def test_a_standing_screen_opens_the_window_because_the_protection_cannot_move() -> None:
    """The 2026-12-09 window run: a craft left its screen open, a hostile came during the
    next wait, the answer was cancelled, and the protection had no retreat to take through
    a window, so the run stopped on CANCELLED with nothing moved. While a screen stands,
    the wait is the only place a step can come from: damage inside the window is
    tolerated and the model's own close_screen runs."""

    screen = GuiScreenValue(screen_id="", sync_id=7)
    stage = Stage(reading(tick=100, health=16.0, gui=screen))
    skills = TapeSkills(stage, {"close_screen": confirmed()})

    class ScreenProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = reading(tick=140, health=12.0, gui=screen)
            return Decision(
                skill_id="close_screen",
                reason="close the screen before the next move",
                intent_generation=1,
                arguments={},
            )

    mind = mind_for(ScreenProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=1)

    assert [name for name, _ in skills.ran] == ["close_screen"]
    step = result.steps[0]
    assert step.intent.source == "model"
    assert step.intent.model_refusal == ""
    assert step.outcome.result is ActionResultClass.CONFIRMED
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 1}


def test_death_still_cuts_the_windowed_wait() -> None:
    """The one reading no window can tolerate: the body died. The run stops with the death
    named; no answer bought past a hit is applied to a body that is gone."""

    stage = Stage(reading(), reading(tick=130, health=16.0))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class DyingProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            self.calls += 1
            if self.calls == 1:
                stage.current = reading(tick=120, health=16.0)
            else:
                dead = reading(tick=140)
                stage.current = replace(
                    dead, self_state=replace(dead.self_state, health=0.0, alive=False)
                )
            return _face_the_threat()

    mind = mind_for(DyingProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["retreat"]
    assert result.stop_reason == "PLAYER_DEAD"
    assert result.as_document()["danger_window"] == {"calls": 1, "danger_tolerated": 0}


def test_a_model_step_before_the_damage_does_not_open_the_window() -> None:
    """The window belongs to the protection's step, not to any wait that happens to follow
    a model step. A first hit with no confirmed retreat behind it still ends the wait."""

    stage = Stage(reading(), reading(tick=120))
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class LateProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            self.calls += 1
            if self.calls == 2:
                stage.current = reading(tick=140, health=16.0)
            return _face_the_threat()

    mind = mind_for(LateProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["turn_to", "retreat"]
    assert result.steps[0].intent.source == "model"
    assert result.steps[1].intent.source == "local_reflection"
    assert result.steps[1].intent.model_refusal == "CANCELLED"
    assert result.as_document()["danger_window"] == {"calls": 0, "danger_tolerated": 0}


def test_dead_body_does_not_satisfy_a_goal_even_with_last_held_inventory() -> None:
    first = reading(items=((2, PICKAXE, 1),))
    dead = replace(
        reading(tick=140, items=((2, PICKAXE, 1),), selected_slot=2),
        self_state=replace(first.self_state, health=0, alive=False, selected_slot=2),
    )
    stage = Stage(first, dead)
    skills = TapeSkills(stage, {"select_hotbar": confirmed()})
    mind = off_mind()
    result = run(stage, skills, mind, step_budget=1)
    assert result.stop_reason == "PLAYER_DEAD"
    assert mind.goal_met is False


def test_observed_death_does_not_spend_the_skill_retry_budget() -> None:
    first = reading()
    dead = replace(reading(tick=140), self_state=replace(first.self_state, health=0, alive=False))
    stage = Stage(first, dead)
    skills = TapeSkills(
        stage,
        {
            "turn_to": SkillOutcome(
                result=ActionResultClass.INTERRUPTED, reason="PLAYER_DEAD", action_id="action"
            )
        },
    )
    mind = off_mind(goal=None)
    result = run(stage, skills, mind, step_budget=1)
    assert result.stop_reason == "PLAYER_DEAD"
    assert mind.attempts == {} and mind.excluded == set()


def test_changed_safety_replans_using_current_body_without_spending_retries() -> None:
    first = reading(
        items=((0, "minecraft:apple", 2),), aim=AimTargetValue(game_tick=100, kind=AimKind.MISS)
    )
    hungry = reading(
        tick=120,
        items=((0, "minecraft:apple", 2),),
        food=4,
        aim=AimTargetValue(game_tick=120, kind=AimKind.MISS),
    )
    fed = reading(
        tick=140,
        items=((0, "minecraft:apple", 1),),
        food=8,
        selected_slot=0,
        aim=AimTargetValue(game_tick=140, kind=AimKind.MISS),
    )
    stage = Stage(first, hungry, fed)
    skills = TapeSkills(stage, {"consume_item": confirmed()})

    class UpdatingProvider:
        def __init__(self) -> None:
            self.needs: list[int] = []

        def decide(
            self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
        ) -> Decision:
            self.needs.append(request.needs["safety"])
            if len(self.needs) == 1:
                stage.advance()
                return Decision(
                    skill_id="turn_to",
                    reason="inspect",
                    intent_generation=1,
                    arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
                )
            return Decision(
                skill_id="consume_item",
                reason="eat",
                intent_generation=2,
                arguments={"target_item": "minecraft:apple"},
            )

    provider = UpdatingProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)
    assert provider.needs == [1, 3]
    assert [name for name, _ in skills.ran] == ["consume_item"]
    assert result.steps[0].outcome.details["invalidated_by"] == "SAFETY_NEED_INCREASED"
    assert result.steps[1].outcome.result is ActionResultClass.CONFIRMED
    assert mind.attempts == {} and mind.excluded == set()


@pytest.mark.parametrize("health", [12.0, 8.0])
def test_a_local_retreat_survives_the_newer_reading_it_answers(health: float) -> None:
    """The night run of 2026-12-07 after the respawn deadline (`27ecd4f1…`): the first
    post-respawn decision timed out and the local retreat was built, then cancelled
    before it ran — twice by the newer reading's preconditions, once by the death. The
    step whose whole job is to answer a safety increase was cancelled because the
    safety need rose, or because the newer reading no longer listed it.

    A retreat takes its bearing from the hostile the skill itself re-reads when it
    starts, and its hold is bounded. The newer reading is the one it needs, not a
    reason to stand still while the model is asked again. Death and a generation
    change still end it; another skill's stale intent is still cancelled, as the
    cell above pins."""

    dead_state = replace(reading().self_state, health=0.0, alive=False, respawn_available=True)
    dead = replace(reading(tick=100), self_state=dead_state)
    alive = replace(reading(tick=120), self_state=replace(reading().self_state, health=20.0))
    hurt = replace(reading(tick=140), self_state=replace(reading().self_state, health=health))
    stage = Stage(dead, alive, hurt)
    skills = TapeSkills(stage, {"respawn": confirmed(), "retreat": confirmed()})

    class TimingOutProvider:
        def __init__(self) -> None:
            self.calls = 0

        def decide(
            self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
        ) -> Decision | ModelUnavailable:
            del request
            self.calls += 1
            if self.calls == 1:
                return Decision(skill_id="respawn", reason="back", intent_generation=1)
            stage.advance()
            return ModelUnavailable(UnavailableReason.TIMEOUT)

    mind = mind_for(TimingOutProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=2)

    assert [name for name, _ in skills.ran] == ["respawn", "retreat"]
    retreat = result.steps[1]
    assert retreat.intent.skill == "retreat"
    assert retreat.intent.source == "local_reflection"
    assert retreat.intent.model_refusal == "TIMEOUT"
    assert retreat.outcome.result is ActionResultClass.CONFIRMED


@pytest.mark.parametrize(
    ("health_before", "food_before", "health_after", "food_after"),
    [
        (4, 20, 6, 20),
        (20, 4, 20, 8),
    ],
)
def test_advancing_or_improving_body_does_not_invalidate_a_feasible_decision(
    health_before: float, food_before: int, health_after: float, food_after: int
) -> None:
    first = reading(food=food_before)
    first = replace(first, self_state=replace(first.self_state, health=health_before))
    later = reading(tick=120, food=food_after)
    later = replace(later, self_state=replace(later.self_state, health=health_after))
    stage = Stage(first, later)
    skills = TapeSkills(stage, {"turn_to": confirmed()})

    class AdvancingProvider:
        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            stage.advance()
            return Decision(
                skill_id="turn_to",
                reason="inspect",
                intent_generation=1,
                arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
            )

    mind = mind_for(AdvancingProvider(), CostLedger(run_cost_cap=CAP), goal=None)
    result = run(stage, skills, mind, step_budget=1)
    assert len(skills.ran) == 1
    assert result.steps[0].outcome.result is ActionResultClass.CONFIRMED


def test_death_observed_while_recording_a_step_wins_over_goal_completion() -> None:
    first = reading(items=((2, PICKAXE, 1),))
    held = reading(tick=140, items=((2, PICKAXE, 1),), selected_slot=2)
    dead = replace(held, game_tick=141, self_state=replace(held.self_state, health=0, alive=False))
    stage = Stage(first, held)
    skills = TapeSkills(stage, {"select_hotbar": confirmed()})
    mind = off_mind()

    async def report(step: AutonomousStep) -> None:
        assert step.outcome.result is ActionResultClass.CONFIRMED
        stage.current = dead

    result = asyncio.run(
        run_autonomous_loop(
            mind=mind,
            skills=skills,
            observations=stage,
            authority=AUTHORITY,
            step_budget=1,
            on_step=report,
        )
    )
    assert result.steps[0].outcome.result is ActionResultClass.CONFIRMED
    assert result.stop_reason == "PLAYER_DEAD"
    assert mind.goal_met is False


def test_death_then_live_during_model_call_cannot_reuse_the_old_decision() -> None:
    async def scenario() -> None:
        first = reading()
        dead = replace(
            reading(tick=120), self_state=replace(first.self_state, health=0, alive=False)
        )
        revived = reading(tick=140)
        store = WorldObservationStore(expected_generation=1)
        assert store.admit(first, ())
        skills = TapeSkills(Stage(first), {"turn_to": confirmed()})

        class RevivingProvider:
            def decide(
                self, request: object, *, abort: Callable[[], bool] | None = None
            ) -> Decision:
                del request
                assert store.admit(dead, ())
                assert store.admit(revived, ())
                return Decision(
                    skill_id="turn_to",
                    reason="inspect",
                    intent_generation=1,
                    arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
                )

        mind = mind_for(RevivingProvider(), CostLedger(run_cost_cap=CAP))
        result = await run_autonomous_loop(
            mind=mind,
            skills=skills,
            observations=store,
            authority=AUTHORITY,
            step_budget=1,
            timeout_ns=1_000_000_000,
        )
        assert skills.ran == []
        assert result.stop_reason == "PLAYER_DEAD"
        assert result.steps == ()
        assert mind.last_model_refusal == "CANCELLED"
        assert mind.attempts == {}

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["death", "death_then_live", "generation", "missing"])
def test_a_terminal_mind_answer_is_rechecked_against_the_current_body(
    monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    first = reading(items=((0, PICKAXE, 1),))
    later = reading(tick=120)
    if change == "death":
        later = replace(later, self_state=replace(later.self_state, health=0, alive=False))
    if change == "generation":
        later = replace(later, generation=2)
    stage = Stage(first, None if change == "missing" else later)
    skills = TapeSkills(stage, {})
    mind = off_mind()

    def terminal(
        self: PlayerMind,
        before: WorldObservationValue | None,
        *,
        abort: Callable[[], bool] | None = None,
        latest: Callable[[], WorldObservationValue | None] | None = None,
        provider_started: Callable[[], None] | None = None,
        answer_watch: Callable[[], bool] | None = None,
    ) -> MindIntent:
        del abort, latest, provider_started, answer_watch
        self.observe(before)
        stage.advance()
        if change == "death_then_live":
            stage.death_count += 1
        return MindIntent(
            kind=MindDecisionKind.HOLD,
            plan=SkillPlan(()),
            reason="MODEL_HOLD",
            observation_ref="old-reading",
        )

    monkeypatch.setattr(PlayerMind, "next_intent", terminal)
    result = run(stage, skills, mind)
    assert (
        result.stop_reason
        == {
            "death": "PLAYER_DEAD",
            "death_then_live": "PLAYER_DEAD",
            "generation": "DECISION_PRECONDITION_CHANGED",
            "missing": "NO_LATEST_OBSERVATION",
        }[change]
    )
    assert result.steps == ()
    assert skills.ran == []
    assert mind.goal_met is False
    if change == "generation":
        assert result.stop_detail == "WORLD_GENERATION_CHANGED"


@pytest.mark.parametrize("confirmed_respawn", [True, False])
def test_model_selected_respawn_reobserves_the_new_life_or_stops_without_replay(
    confirmed_respawn: bool,
) -> None:
    from minekin_core.domain.control_vocabulary import AIM_INPUT_TYPE, RESPAWN_INPUT_TYPE

    async def scenario() -> None:
        first = reading()
        dead = replace(
            first,
            self_state=replace(first.self_state, health=0, alive=False, respawn_available=False),
        )
        ready = replace(
            dead, game_tick=120, self_state=replace(dead.self_state, respawn_available=True)
        )
        revived = reading(tick=140)
        store = WorldObservationStore(expected_generation=1)
        assert store.admit(dead, ())
        sent: list[str] = []
        requests: list[DecisionRequest] = []

        class Provider:
            def decide(
                self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
            ) -> Decision:
                requests.append(request)
                if len(requests) == 1:
                    assert request.feasible_skill_ids == ("respawn",)
                    return Decision(skill_id="respawn", reason="recover", intent_generation=1)
                assert "respawn" not in request.feasible_skill_ids
                return Decision(
                    skill_id="turn_to",
                    reason="inspect new life",
                    intent_generation=1,
                    arguments={"yaw_degrees": 0.0, "pitch_degrees": 30.0},
                )

        class Sender:
            async def send_control(self, message_type: str, message: Message) -> None:
                del message
                sent.append(message_type)
                if message_type == RESPAWN_INPUT_TYPE and confirmed_respawn:
                    assert store.admit(revived, ())
                elif message_type == AIM_INPUT_TYPE:
                    assert store.admit(
                        replace(
                            reading(tick=160),
                            self_state=replace(first.self_state, pitch_degrees=30.0),
                        ),
                        (),
                    )

        async def enable_button() -> None:
            await asyncio.sleep(0.001)
            assert store.admit(ready, ())

        enabled = asyncio.create_task(enable_button())
        skills = WorldSkills(
            sender=Sender(),
            observations=store,
            capabilities=ALL_CAPABILITIES | {RESPAWN_CAPABILITY},
        )
        mind = mind_for(Provider(), CostLedger(run_cost_cap=CAP), goal=None)
        result = await run_autonomous_loop(
            mind=mind,
            skills=skills,
            observations=store,
            authority=AUTHORITY,
            step_budget=2,
            timeout_ns=20_000_000,
        )
        await enabled
        assert sent.count(RESPAWN_INPUT_TYPE) == 1
        assert result.steps[0].intent.skill == "respawn"
        assert result.steps[0].intent.source == "model"
        if confirmed_respawn:
            assert sent == [RESPAWN_INPUT_TYPE, AIM_INPUT_TYPE]
            assert len(requests) == 2
            assert result.steps[0].outcome.result is ActionResultClass.CONFIRMED
            assert result.steps[1].intent.skill == "turn_to"
            assert result.stop_reason == STEP_BUDGET_SPENT
        else:
            assert sent == [RESPAWN_INPUT_TYPE]
            assert len(requests) == 1
            assert result.steps[0].outcome.result is ActionResultClass.UNKNOWN
            assert result.stop_reason == "RESPAWN_NOT_CONFIRMED"
        assert mind.goal_met is False

    asyncio.run(scenario())


@pytest.mark.parametrize("interruption", ["stop", "exit", "cancel"])
def test_respawn_button_wait_obeys_session_lifecycle(interruption: str) -> None:
    async def scenario() -> None:
        started = asyncio.Event()
        finished = asyncio.Event()
        state: dict[str, bool | int | None] = {"stop": False, "exit": None}

        class WaitingStore(WorldObservationStore):
            async def wait_until(
                self,
                predicate: Callable[[WorldObservationValue], bool],
                *,
                timeout_s: float,
            ) -> WorldObservationValue | None:
                started.set()
                try:
                    return await super().wait_until(predicate, timeout_s=timeout_s)
                finally:
                    finished.set()

        class UnusedProvider:
            def decide(
                self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
            ) -> Decision:
                raise AssertionError("an interrupted readiness wait must not call the model")

        store = WaitingStore(expected_generation=1)
        first = reading()
        assert store.admit(
            replace(
                first,
                self_state=replace(
                    first.self_state, health=0, alive=False, respawn_available=False
                ),
            ),
            (),
        )
        skills = WorldSkills(
            sender=_NullSender(),
            observations=store,
            capabilities=frozenset({RESPAWN_CAPABILITY}),
            stop_requested=lambda: state["stop"] is True,
            client_exit=lambda: cast(int | None, state["exit"]),
        )
        task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind_for(UnusedProvider(), CostLedger(run_cost_cap=CAP), goal=None),
                skills=skills,
                observations=store,
                authority=AUTHORITY,
                step_budget=1,
                timeout_ns=2_000_000_000,
            )
        )
        await asyncio.wait_for(started.wait(), 0.5)
        if interruption == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            state[interruption] = True if interruption == "stop" else -9
            result = await asyncio.wait_for(task, 0.5)
            assert result.steps == ()
            assert result.stop_reason == (
                "SESSION_STOP_REQUESTED" if interruption == "stop" else "CLIENT_EXITED"
            )
            assert result.stop_detail == ("" if interruption == "stop" else "-9")
        assert finished.is_set(), "the observation waiter must be cancelled and joined"

    asyncio.run(scenario())


@pytest.mark.parametrize("moment", ["before", "decision", "report"])
@pytest.mark.parametrize("ending", ["stop", "exit"])
def test_session_ending_prevents_another_model_decision(moment: str, ending: str) -> None:
    from minekin_core.application.world_skills import SessionStopRequested

    ended = moment == "before"
    requests: list[DecisionRequest] = []

    class Provider:
        def decide(
            self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
        ) -> Decision:
            nonlocal ended
            requests.append(request)
            assert len(requests) == 1, "the ended session must not buy another decision"
            if moment == "decision":
                ended = True
            return Decision(
                skill_id="turn_to",
                reason="look around",
                intent_generation=1,
                arguments={"yaw_degrees": 40.0, "pitch_degrees": 0.0},
            )

    class LifecycleSkills(TapeSkills):
        def check_interruption(self, action_id: str) -> None:
            if ended and ending == "stop":
                raise SessionStopRequested(action_id=action_id)
            super().check_interruption(action_id)

        def client_exit_code(self) -> int | None:
            return -9 if ended and ending == "exit" else None

    async def report(step: AutonomousStep) -> None:
        nonlocal ended
        ended = True

    stage = Stage(reading(), reading(tick=120), reading(tick=140))
    skills = LifecycleSkills(stage, {"turn_to": confirmed()})
    result = asyncio.run(
        run_autonomous_loop(
            mind=mind_for(Provider(), CostLedger(run_cost_cap=CAP), goal=None),
            skills=skills,
            observations=stage,
            authority=AUTHORITY,
            step_budget=2,
            on_step=report if moment == "report" else None,
        )
    )
    assert len(requests) == (0 if moment == "before" else 1)
    assert len(skills.ran) == (1 if moment == "report" else 0)
    assert len(result.steps) == (1 if moment == "report" else 0)
    assert result.stop_reason == ("SESSION_STOP_REQUESTED" if ending == "stop" else CLIENT_EXITED)
    assert result.stop_detail == ("" if ending == "stop" else "-9")


def test_a_step_ended_by_damage_returns_to_the_mind_for_the_next_choice() -> None:
    """A hit inside the step is not the end of the turn: the step is filed under the
    reading that ended it, and the next decision is the mind's again. Only the stop
    and the body's death end the turn from here."""

    requests: list[DecisionRequest] = []

    class Provider:
        def decide(
            self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
        ) -> Decision:
            del abort
            requests.append(request)
            return Decision(
                skill_id="turn_to",
                reason="look",
                intent_generation=request.intent_generation,
                arguments={"yaw_degrees": 40.0, "pitch_degrees": 0.0},
            )

    stage = Stage(reading(), reading(tick=120), reading(tick=140))
    hit = SkillOutcome(
        result=ActionResultClass.INTERRUPTED,
        reason="DAMAGE_TAKEN",
        action_id="in-flight",
        post_tick=120,
    )
    skills = TapeSkills(stage, {"turn_to": hit})
    result = asyncio.run(
        run_autonomous_loop(
            mind=mind_for(Provider(), CostLedger(run_cost_cap=CAP), goal=None),
            skills=skills,
            observations=stage,
            authority=AUTHORITY,
            step_budget=2,
        )
    )

    assert len(requests) == 2
    assert [step.outcome.reason for step in result.steps] == ["DAMAGE_TAKEN", "DAMAGE_TAKEN"]
    assert result.stop_reason == STEP_BUDGET_SPENT


def test_an_interrupted_step_ends_the_turn_even_if_the_stop_signal_was_consumed() -> None:
    stage = Stage(reading(), reading(tick=120), reading(tick=140))
    stopped = SkillOutcome(
        result=ActionResultClass.INTERRUPTED,
        reason="SESSION_STOP_REQUESTED",
        action_id="in-flight",
    )
    skills = TapeSkills(stage, {"turn_to": stopped})
    result = asyncio.run(
        run_autonomous_loop(
            mind=off_mind(),
            skills=skills,
            observations=stage,
            authority=AUTHORITY,
            step_budget=2,
        )
    )
    assert len(skills.ran) == 1
    assert len(result.steps) == 1
    assert result.steps[0].outcome is stopped
    assert result.stop_reason == "SESSION_STOP_REQUESTED"


@pytest.mark.parametrize("confirmed_craft", [False, True])
def test_model_craft_runs_real_skills_through_workbench_deposit_and_cleanup(
    confirmed_craft: bool,
) -> None:
    """A controlled provider and observation transport exercise the actual executors.

    This is not a live model or game: unlike the skill tape, it does check the
    emitted recipe, workbench slot, selection and close messages end to end.
    """
    from minekin_core.domain.control_vocabulary import (
        GUI_CLICK_INPUT_TYPE,
        HOTBAR_SELECT_INPUT_TYPE,
        SCREEN_INPUT_TYPE,
    )
    from minekin_core.generated.minekin.v1 import control_pb2

    async def scenario() -> None:
        gui = GuiScreenValue(screen_id="minecraft:crafting", sync_id=7)
        store = WorldObservationStore(expected_generation=1)
        assert store.admit(
            replace(
                reading(items=((0, PLANKS, 3), (1, STICK, 2))),
                gui=gui,
            ),
            (),
        )
        requests: list[DecisionRequest] = []
        messages: list[tuple[str, Message]] = []

        class Provider:
            def decide(
                self, request: DecisionRequest, *, abort: Callable[[], bool] | None = None
            ) -> Decision:
                requests.append(request)
                if len(requests) == 1:
                    return Decision(
                        skill_id="craft_take_result",
                        reason="make the tool",
                        intent_generation=request.intent_generation,
                        arguments={"target_item": PICKAXE, "quantity": 1},
                    )
                if confirmed_craft and len(requests) == 3:
                    return Decision(
                        skill_id="select_hotbar",
                        reason="hold the tool",
                        intent_generation=request.intent_generation,
                        arguments={"slot": 0, "expected_item_id": PICKAXE},
                    )
                if not confirmed_craft:
                    assert "craft_take_result" not in request.feasible_skill_ids
                return Decision(
                    skill_id="close_screen",
                    reason="leave the window",
                    intent_generation=request.intent_generation,
                )

        class Sender:
            async def send_control(self, message_type: str, message: Message) -> None:
                kind = message_type
                messages.append((kind, message))
                current = store.latest
                assert current is not None
                tick = current.game_tick + 20
                if kind == GUI_CLICK_INPUT_TYPE:
                    click = cast(control_pb2.GuiClickInput, message)
                    assert click.sync_id == 7
                    if click.HasField("recipe"):
                        assert click.recipe.recipe_id == PICKAXE
                        assert click.recipe.craft_all is False
                        post = (
                            replace(reading(tick=tick), gui=gui)
                            if confirmed_craft
                            else replace(current, game_tick=tick)
                        )
                    elif click.slot.mode == control_pb2.SLOT_CLICK_MODE_QUICK_MOVE:
                        assert click.slot.slot_id == 0
                        post = replace(reading(tick=tick), gui=gui)
                    else:
                        assert click.slot.slot_id == 37
                        assert click.slot.mode == control_pb2.SLOT_CLICK_MODE_PICK
                        post = replace(reading(tick=tick, items=((0, PICKAXE, 1),)), gui=gui)
                elif kind == HOTBAR_SELECT_INPUT_TYPE:
                    assert cast(control_pb2.HotbarSelectInput, message).slot == 0
                    post = replace(
                        current,
                        game_tick=tick,
                        self_state=replace(
                            current.self_state,
                            selected_slot=0,
                            main_hand_item_id=PICKAXE,
                        ),
                    )
                else:
                    assert kind == SCREEN_INPUT_TYPE
                    assert (
                        cast(control_pb2.ScreenInput, message).control
                        == control_pb2.SCREEN_CONTROL_CLOSE
                    )
                    post = replace(current, game_tick=tick, gui=None)
                post = replace(post, inventory=replace(post.inventory, revision=tick))
                assert store.admit(post, ())

        mind = mind_for(Provider(), CostLedger(run_cost_cap=CAP), goal=GOAL)
        result = await run_autonomous_loop(
            mind=mind,
            skills=WorldSkills(sender=Sender(), observations=store, capabilities=ALL_CAPABILITIES),
            observations=store,
            authority=AUTHORITY,
            step_budget=3 if confirmed_craft else 2,
            timeout_ns=30_000_000,
        )
        assert all(step.intent.source == "model" for step in result.steps)
        recipe_clicks = [
            cast(control_pb2.GuiClickInput, message)
            for kind, message in messages
            if kind == GUI_CLICK_INPUT_TYPE
            and cast(control_pb2.GuiClickInput, message).HasField("recipe")
        ]
        assert len(recipe_clicks) == 1
        if confirmed_craft:
            assert result.stop_reason == GOAL_HELD_IN_HAND
            assert mind.goal_met is True
            assert [step.intent.skill for step in result.steps] == [
                "craft_take_result",
                "close_screen",
                "select_hotbar",
            ]
            assert all(step.outcome.result is ActionResultClass.CONFIRMED for step in result.steps)
        else:
            assert result.steps[0].outcome.result is ActionResultClass.UNKNOWN
            assert result.steps[1].intent.skill == "close_screen"
            assert mind.goal_met is False
        assert store.latest is not None and store.latest.gui is None

    asyncio.run(scenario())


def test_the_loop_steps_away_from_a_visible_slime_that_just_hit() -> None:
    """The retreat path end to end through the loop: a slime in sight with a fresh hit on
    the body makes the mind leave before anything else, and the reading after the step has
    no threat in view, so the ordinary work resumes. This is the seam a live crash (KeyError
    under INTERNAL_INVARIANT) went through; the fake refuses any skill but the ones it
    declares."""

    from minekin_core.domain.perception import EntityCandidate

    slime = EntityCandidate(
        observation_id="e-slime",
        entity_type="minecraft:slime",
        relative_x=2.0,
        relative_y=0.0,
        relative_z=0.0,
        line_of_sight=True,
    )
    mind = off_mind()
    # The body was at full health on an earlier reading, so the slime's approach reads as
    # a hit already taken -- which outranks swinging back, and escalates the hold.
    mind.observe(reading(tick=90, items=((0, LOG, 1),)))
    hurt = replace(reading(tick=100, items=((0, LOG, 1),)).self_state, health=12.0)
    first = replace(
        reading(tick=100, items=((0, LOG, 1),)),
        visible_entities=(slime,),
        self_state=hurt,
    )
    after = reading(tick=140, items=((0, LOG, 1),))
    stage = Stage(first, after, after)
    skills = TapeSkills(
        stage,
        {
            "retreat": confirmed(),
            "fight_back": confirmed(),
            "break_seen_block": confirmed(),
            "turn_to": confirmed(),
            "craft_take_result": confirmed(),
        },
    )

    result = run(stage, skills, mind, step_budget=2)

    assert skills.ran, (result.stop_reason, result.stop_detail, result.steps)
    assert next(name for name, _ in skills.ran) == "retreat"
    # A rendered threat with a fresh hit escalates to the long hold: the one-step retreat
    # lost ground to pursuers (the 2026-10-05 soaks), so the hit buys the flee.
    assert skills.ran[0][1] == {"hold_seconds": RETREAT_FLEE_SECONDS}
    assert result.stop_reason == STEP_BUDGET_SPENT


def test_the_loop_swings_back_at_a_slime_in_reach_and_resumes() -> None:
    """The fight path end to end through the loop: a whole-bodied Kin with a hostile in
    reach swings instead of scanning, and the reading after the swings no longer renders
    the entity, so the ordinary work resumes."""

    from minekin_core.domain.perception import EntityCandidate

    slime = EntityCandidate(
        observation_id="e-slime",
        entity_type="minecraft:slime",
        relative_x=2.0,
        relative_y=0.0,
        relative_z=0.0,
        line_of_sight=True,
    )
    first = replace(reading(tick=100, items=((0, LOG, 1),)), visible_entities=(slime,))
    after = reading(tick=140, items=((0, LOG, 1),))
    stage = Stage(first, after, after)
    skills = TapeSkills(
        stage,
        {
            "retreat": confirmed(),
            "fight_back": confirmed(),
            "break_seen_block": confirmed(),
            "turn_to": confirmed(),
            "craft_take_result": confirmed(),
        },
    )
    mind = off_mind()

    result = run(stage, skills, mind, step_budget=2)

    assert skills.ran, (result.stop_reason, result.stop_detail, result.steps)
    assert next(name for name, _ in skills.ran) == "fight_back"
    # Nothing named: the skill's own default hold and the nearest body, not a target the
    # mind invented.
    assert skills.ran[0][1] == {"swing_seconds": 0.0, "target_entity_type": ""}
    assert result.stop_reason == STEP_BUDGET_SPENT


def test_each_step_carries_where_its_verdict_reading_put_the_body() -> None:
    # The ledger row's place anchor is the verdict reading's own block floor — the
    # same value the mind's spoor holds — and a reading without a position gives
    # no place rather than the origin.
    placed = replace(
        reading(tick=140, items=((0, LOG, 2), (1, PLANKS, 4))),
        self_state=replace(reading().self_state, x=12.7, y=64.0, z=-3.2),
    )
    stage = Stage(reading(tick=100, items=((0, LOG, 3),)), placed)
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    outcome = run(stage, skills, off_mind(), step_budget=1)
    assert outcome.steps[0].place == {"x": 12, "y": 64, "z": -4}

    unplaced = Stage(
        reading(tick=100, items=((0, LOG, 3),)),
        reading(tick=140, items=((0, LOG, 2), (1, PLANKS, 4))),
    )
    skills = TapeSkills(unplaced, {"craft_take_result": confirmed()})
    assert run(unplaced, skills, off_mind(), step_budget=1).steps[0].place is None


# ----------------------------------------------------------- the operator's pause


class ScriptedPause:
    """A pause request whose arrival and lifting the test scripts.

    Reading `requested` is how the loop asks the operator's question, so the script
    counts those reads: `request_after=1` means the first boundary — before the model
    is asked — sees no request, and the second one, right after the answer, does. That
    is the decision the operator's pause interrupted.

    `apply_pause` advances the tape by one reading by default: the world keeps running
    during a pause, which is what the resumed decision has to be taken on.
    """

    def __init__(
        self,
        stage: Stage,
        *,
        request_after: int = 0,
        resume_polls: int = 1,
        refusal: str = "",
        advance_on_pause: bool = True,
        on_pause: Callable[[], None] | None = None,
    ) -> None:
        self.stage = stage
        self.request_after = request_after
        self.resume_polls = resume_polls
        self.refusal = refusal
        self.advance_on_pause = advance_on_pause
        self.on_pause = on_pause
        self.reads = 0
        self.polls = 0
        self.state = "idle"
        self.applied: list[tuple[str, int, str]] = []
        self.resumed_with: list[WorldObservationValue | None] = []

    @property
    def requested(self) -> bool:
        self.reads += 1
        if self.state == "idle" and self.reads > self.request_after:
            self.state = "requested"
        if self.state == "paused":
            self.polls += 1
            if self.polls > self.resume_polls:
                self.state = "resuming"
        return self.state in {"requested", "paused"}

    async def apply_pause(
        self, *, boundary: str, steps_completed: int, discarded_skill: str
    ) -> None:
        self.applied.append((boundary, steps_completed, discarded_skill))
        if self.advance_on_pause:
            self.stage.advance()
        if self.on_pause is not None:
            self.on_pause()
        self.state = "paused"

    async def apply_resume(
        self, reading: WorldObservationValue | None
    ) -> tuple[ActionAuthority | None, str]:
        self.resumed_with.append(reading)
        if self.refusal:
            return None, self.refusal
        self.state = "running"
        return RESUMED_AUTHORITY, ""


RESUMED_AUTHORITY = ActionAuthority(lease_id="lease-2", generation=1, deadline_monotonic_ns=10**15)


def test_a_pause_before_the_first_step_parks_and_resumes_on_the_new_reading() -> None:
    # The operator asked before anything ran. The turn parks at the boundary, the
    # world advances during the pause, and the model's first decision is taken on
    # the reading that arrived while the Kin stood still, not the one from before.
    stage = Stage(
        reading(tick=100, items=((0, LOG, 1),)),
        reading(tick=140, items=((0, LOG, 1),)),
        reading(tick=180, items=((0, PLANKS, 4),)),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    pause = ScriptedPause(stage, request_after=0, resume_polls=1)

    result = run(stage, skills, off_mind(), step_budget=1, pause=pause)

    assert pause.applied == [("BETWEEN_STEPS", 0, "")]
    assert [item.game_tick for item in pause.resumed_with if item] == [140]
    # A pause is not a step: the one step of a one-step budget still happened.
    assert len(result.steps) == 1
    assert [name for name, _ in skills.ran] == ["craft_take_result"]
    assert result.stop_reason == STEP_BUDGET_SPENT


def test_a_decision_answered_while_the_pause_arrived_is_discarded_not_executed() -> None:
    # The request lands after the model has already answered. That answer is thrown
    # away: the next decision is asked on the resumed reading, the discarded skill is
    # named in the pause row, and the step budget is not charged for an action nobody
    # took.
    stage = Stage(
        reading(tick=100, items=((0, LOG, 1),)),
        reading(tick=140, items=((0, LOG, 1),)),
        reading(tick=180, items=((0, PLANKS, 4),)),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    pause = ScriptedPause(stage, request_after=1, resume_polls=1)

    result = run(stage, skills, off_mind(), step_budget=1, pause=pause)

    assert pause.applied == [(PAUSE_DECISION_DISCARDED, 0, "craft_take_result")]
    assert [item.game_tick for item in pause.resumed_with if item] == [140]
    assert len(result.steps) == 1
    assert [name for name, _ in skills.ran] == ["craft_take_result"]


def test_a_client_that_exits_while_paused_ends_the_run_without_a_resume() -> None:
    exited = [0]
    stage = Stage(reading(tick=100, items=((0, LOG, 1),)))
    skills = TapeSkills(stage, {"craft_take_result": confirmed()}, client_exit=lambda: exited[0])
    pause = ScriptedPause(
        stage,
        resume_polls=10**9,
        advance_on_pause=False,
        on_pause=lambda: exited.__setitem__(0, 7),
    )

    result = run(stage, skills, off_mind(), step_budget=3, pause=pause)

    assert result.stop_reason == CLIENT_EXITED
    assert result.stop_detail == "7"
    assert pause.resumed_with == []
    assert pause.applied == [("BETWEEN_STEPS", 0, "")]


def test_readings_that_stop_while_paused_end_the_run_instead_of_parking_forever() -> None:
    # The runtime lets an answer finish before it winds down, so a pause that never
    # noticed a world gone quiet would hold the wind-down open. One step's window
    # without a newer reading is the same named stop an unpaused run uses.
    stage = Stage(reading(tick=100, items=((0, LOG, 1),)))
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    pause = ScriptedPause(
        stage,
        resume_polls=10**9,
        advance_on_pause=False,
    )

    result = run(
        stage,
        skills,
        off_mind(),
        step_budget=3,
        pause=pause,
        timeout_ns=1_000_000_000,
    )

    assert result.stop_reason == NO_FRESH_OBSERVATION
    assert result.stop_detail == "WHILE_PAUSED"
    assert result.steps == ()
    assert skills.ran == []


def test_a_resume_that_cannot_restore_the_authorisation_ends_with_its_reason() -> None:
    stage = Stage(
        reading(tick=100, items=((0, LOG, 1),)),
        reading(tick=140, items=((0, LOG, 1),)),
    )
    skills = TapeSkills(stage, {"craft_take_result": confirmed()})
    pause = ScriptedPause(stage, request_after=0, resume_polls=0, refusal="LEASE_EXPIRED")

    result = run(stage, skills, off_mind(), step_budget=3, pause=pause)

    assert result.stop_reason == PAUSE_NOT_RESUMABLE
    assert result.stop_detail == "LEASE_EXPIRED"
    assert result.steps == ()
    assert skills.ran == []


def test_local_protection_acts_while_a_model_call_is_still_in_flight() -> None:
    """The first call-recording night run: the successful calls took 7.1 to 23.9 seconds,
    while the answer window is three. Waiting for the answer before the protection step is
    what lost the choice, so the body takes the step while the call is still in flight and
    the answer is judged against the newest reading when it arrives."""

    far = replace(ZOMBIE, relative_x=4.5)
    ask = reading(health=16.0, entities=(far,))
    damage = reading(tick=130, health=15.0, entities=(far,))
    stage = Stage(ask)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = damage
            self.started.set()
            self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=2,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set() and skills.ran:
                    break
                await asyncio.sleep(0.01)
            assert provider.started.is_set(), "the model call never started"
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "local protection did not act while the model call was in flight"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert [name for name, _ in skills.ran] == ["retreat", "turn_to"]
    assert result.steps[0].intent.source == "local_reflection"
    assert result.steps[1].intent.source == "model"
    assert result.steps[1].outcome.result is ActionResultClass.CONFIRMED


def test_an_in_reach_hostile_moves_the_body_while_the_model_call_is_still_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The slow-answer design's second trigger: while the model thinks, a hostile a swing
    could land on is a fact the body may answer even when the ask reading already carried
    it. The first step of the wait may go at once; after a confirmed protection step the
    next in-reach step waits one answer-window length, so the 20 ms poll cannot spend the
    step budget in a row."""

    clock = {"now": 100.0}
    monkeypatch.setattr(autonomous_play, "monotonic", lambda: clock["now"])
    ask = reading(health=16.0, entities=(ZOMBIE,))
    stage = Stage(ask)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = reading(tick=130, health=16.0, entities=(ZOMBIE,))
            self.started.set()
            self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=3,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set() and skills.ran:
                    break
                await asyncio.sleep(0.01)
            assert provider.started.is_set(), "the model call never started"
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "a hostile inside swing reach did not move the body during the call"
            )
            await asyncio.sleep(0.1)
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "a second in-reach step ran before one answer-window length had passed"
            )
            clock["now"] += autonomous_play.PROTECTION_STEP_INTERVAL_S + 0.5
            for _ in range(200):
                if len(skills.ran) >= 2:
                    break
                await asyncio.sleep(0.01)
            assert [name for name, _ in skills.ran] == ["retreat", "retreat"], (
                "the in-reach step did not resume after one answer-window length"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert [name for name, _ in skills.ran] == ["retreat", "retreat", "turn_to"]
    assert [step.intent.source for step in result.steps] == [
        "local_reflection",
        "local_reflection",
        "model",
    ]
    assert result.steps[2].intent.model_refusal == ""


def test_a_visible_hostile_outside_swing_reach_moves_the_body_while_the_call_is_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 2026-12-09 third live run: a slime walked up from five blocks while the model
    call ran, hit the Kin, and the body kept standing until a swing could reach it. The
    offer already named a retreat for any hostile the client renders inside the eight-block
    threat range, but the wait's gate asked only for swing reach, so the two disagreed and
    the body waited for a hit. A hostile in sight is now the trigger: retreat turns away
    from it and leaves at once, and the answer that lands afterwards is still judged against
    the newest reading."""

    clock = {"now": 100.0}
    monkeypatch.setattr(autonomous_play, "monotonic", lambda: clock["now"])
    far = replace(ZOMBIE, relative_x=5.5)
    ask = reading(health=16.0, entities=(far,))
    stage = Stage(ask)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = reading(tick=130, health=16.0, entities=(far,))
            self.started.set()
            self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=2,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set() and skills.ran:
                    break
                await asyncio.sleep(0.01)
            assert provider.started.is_set(), "the model call never started"
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "a visible hostile outside swing reach did not move the body during the call"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert [name for name, _ in skills.ran] == ["retreat", "turn_to"]
    assert result.steps[0].intent.source == "local_reflection"
    assert result.steps[1].intent.source == "model"


def test_a_hostile_beyond_the_threat_range_leaves_the_body_to_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The widened trigger stops at the offer's own edge: eight blocks is what the client
    rendering a threat in sight means, and a body outside it has no bearing to take. The
    wait takes no step and the model's answer is the only one that runs."""

    clock = {"now": 100.0}
    monkeypatch.setattr(autonomous_play, "monotonic", lambda: clock["now"])
    far = replace(ZOMBIE, relative_x=9.0)
    ask = reading(health=16.0, entities=(far,))
    stage = Stage(ask)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = reading(tick=130, health=16.0, entities=(far,))
            self.started.set()
            self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=2,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set():
                    break
                await asyncio.sleep(0.01)
            assert provider.started.is_set(), "the model call never started"
            await asyncio.sleep(0.1)
            assert skills.ran == [], (
                "a hostile outside the eight-block threat range moved the body during the call"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert [name for name, _ in skills.ran] == ["turn_to", "turn_to"]
    assert [step.intent.source for step in result.steps] == ["model", "model"]


def test_new_damage_still_takes_a_protection_step_inside_the_in_reach_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cadence spaces in-reach steps only. A health drop is a new fact and still buys
    its step at once, with no window waited; the step budget still bounds the run."""

    clock = {"now": 100.0}
    monkeypatch.setattr(autonomous_play, "monotonic", lambda: clock["now"])
    ask = reading(health=16.0, entities=(ZOMBIE,))
    stage = Stage(ask)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = reading(tick=130, health=16.0, entities=(ZOMBIE,))
            self.started.set()
            self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=2,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set() and skills.ran:
                    break
                await asyncio.sleep(0.01)
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "the in-reach step did not go while the call was in flight"
            )
            stage.current = reading(tick=140, health=14.0, entities=(ZOMBIE,))
            for _ in range(200):
                if len(skills.ran) >= 2:
                    break
                await asyncio.sleep(0.01)
            assert [name for name, _ in skills.ran] == ["retreat", "retreat"], (
                "damage inside the interval was held back by the in-reach cadence"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert result.stop_reason == STEP_BUDGET_SPENT
    assert result.steps[1].intent.source == "local_reflection"


def test_a_hostile_closing_into_reach_still_takes_a_step_inside_the_visible_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """New damage and a newly closed-in hostile keep their immediate step. A hostile in
    sight at five blocks takes the first visible-threat step at once, and the cadence holds
    the next unchanged sight back; when the same body closes into swing reach, that is a new
    fact and it goes at once, inside the cadence."""

    clock = {"now": 100.0}
    monkeypatch.setattr(autonomous_play, "monotonic", lambda: clock["now"])
    far = replace(ZOMBIE, relative_x=5.0)
    near = replace(ZOMBIE, relative_x=2.0)
    ask = reading(health=16.0, entities=(far,))
    stage = Stage(ask)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request, abort
            stage.current = reading(tick=130, health=16.0, entities=(far,))
            self.started.set()
            self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=2,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set() and skills.ran:
                    break
                await asyncio.sleep(0.01)
            assert provider.started.is_set(), "the model call never started"
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "a hostile in sight at five blocks did not take the first step at once"
            )
            await asyncio.sleep(0.1)
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "an unchanged visible fact took a second step inside the cadence"
            )
            stage.current = reading(tick=140, health=16.0, entities=(near,))
            for _ in range(200):
                if len(skills.ran) >= 2:
                    break
                await asyncio.sleep(0.01)
            assert [name for name, _ in skills.ran] == ["retreat", "retreat"], (
                "a hostile closing into reach was held back by the visible-threat cadence"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert [step.intent.source for step in result.steps[:2]] == [
        "local_reflection",
        "local_reflection",
    ]


def test_the_in_reach_step_interval_is_one_answer_window() -> None:
    """The design spaces in-reach steps by one answer-window length. The two values are
    kept separate so tuning the window does not silently retime the body's protection;
    this pin makes a deliberate change to either one visible."""

    assert autonomous_play.PROTECTION_STEP_INTERVAL_S == autonomous_play.DANGER_ANSWER_WINDOW_S


def test_a_refused_answer_after_a_protection_step_asks_again_instead_of_stopping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The call is allowed to finish while the body protects itself, and the answer is
    judged when it arrives. When the Watch refuses it and the protection has already
    moved the body, the run asks again: ending on CANCELLED would throw away the step
    that kept the Kin alive. The refused answer keeps its choice in the document."""

    monkeypatch.setattr(autonomous_play, "DANGER_ANSWER_WINDOW_S", -1.0)
    ask = reading(health=16.0)
    damage = reading(tick=120, health=15.0)
    after_retreat = reading(tick=130, health=15.0)
    after_answer = reading(tick=160, health=15.0)
    stage = Stage(ask, after_retreat, after_answer)
    skills = TapeSkills(stage, {"retreat": confirmed(), "turn_to": confirmed()})

    class GatedProvider:
        def __init__(self) -> None:
            self.calls = 0
            self.started = threading.Event()
            self.release = threading.Event()

        def decide(self, request: object, *, abort: Callable[[], bool] | None = None) -> Decision:
            del request
            self.calls += 1
            if self.calls == 1:
                stage.current = damage
                self.started.set()
                self.release.wait(timeout=5)
            return _face_the_threat()

    provider = GatedProvider()
    mind = mind_for(provider, CostLedger(run_cost_cap=CAP), goal=None)

    async def scenario() -> AutonomousRun:
        loop_task = asyncio.create_task(
            run_autonomous_loop(
                mind=mind,
                skills=skills,
                observations=stage,
                authority=AUTHORITY,
                step_budget=2,
                timeout_ns=DEFAULT_STEP_TIMEOUT_NS,
            )
        )
        try:
            for _ in range(200):
                if provider.started.is_set() and skills.ran:
                    break
                await asyncio.sleep(0.01)
            assert provider.started.is_set(), "the first model call never started"
            assert [name for name, _ in skills.ran] == ["retreat"], (
                "local protection did not act while the model call was in flight"
            )
            provider.release.set()
            return await asyncio.wait_for(loop_task, timeout=5)
        finally:
            provider.release.set()

    result = asyncio.run(scenario())

    assert [name for name, _ in skills.ran] == ["retreat", "turn_to"]
    assert result.steps[0].intent.source == "local_reflection"
    assert result.steps[1].intent.source == "model"
    assert result.steps[1].outcome.result is ActionResultClass.CONFIRMED
    mind_document = cast(dict[str, object], result.as_document()["mind"])
    answers = cast(list[dict[str, object]], mind_document["recent_model_answers"])
    assert [entry["outcome"] for entry in answers] == ["cancelled", "adopted"]
    assert answers[0]["skill"] == "turn_to"
