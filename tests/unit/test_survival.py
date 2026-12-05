"""The body's condition named once, with the facts that named it.

Hunger, danger and the ground a respawn has not shown safe were each read in a
separate place: the safety tier ordered actions, the danger summary told the model
what was rendered, and the post-respawn retreat lived in local state the model never
saw. These cells pin the one reading both consumers now share: the phase a body is
in, and the facts that put it there.
"""

from __future__ import annotations

import pytest

from minekin_core.domain.perception import (
    EntityCandidate,
    InventoryValue,
    SelfStateValue,
    WorldObservationValue,
)
from minekin_core.domain.survival import (
    SAFETY_NEED_BY_PHASE,
    SURVIVAL_PHASES,
    survival_phase,
    survival_reading,
)


def body(
    *,
    health: float = 20.0,
    max_health: float = 20.0,
    food: int = 20,
    alive: bool = True,
) -> SelfStateValue:
    return SelfStateValue(
        health=health,
        max_health=max_health,
        food=food,
        saturation=5.0,
        alive=alive,
        x=0.0,
        y=64.0,
        z=0.0,
        yaw_degrees=0.0,
        pitch_degrees=0.0,
    )


def reading(
    *,
    health: float = 20.0,
    max_health: float = 20.0,
    food: int = 20,
    alive: bool = True,
    entities: tuple[EntityCandidate, ...] = (),
) -> WorldObservationValue:
    return WorldObservationValue(
        generation=1,
        game_tick=100,
        self_state=body(health=health, max_health=max_health, food=food, alive=alive),
        aim=None,
        inventory=InventoryValue(revision=0, stacks=()),
        visible_entities=entities,
        mining=None,
        gui=None,
    )


def slime(*, at: float = 2.0, los: bool = True) -> EntityCandidate:
    return EntityCandidate(
        observation_id=f"e-slime-{at}-{los}",
        entity_type="minecraft:slime",
        relative_x=at,
        relative_y=0.0,
        relative_z=0.0,
        line_of_sight=los,
    )


def test_a_whole_body_with_nothing_around_reads_stable() -> None:
    assert survival_reading(reading(), recent_damage=False, just_respawned=False) == {
        "phase": "stable",
        "because": [],
    }


def test_death_outranks_every_other_condition_and_is_the_whole_reading() -> None:
    """A dead body is not "in danger" and not "recovering": the other facts are about
    a body that can still act, so the phase and its reasons stop at death."""

    dead = reading(
        health=0.0,
        food=0,
        alive=False,
        entities=(slime(at=1.0),),
    )

    assert survival_reading(dead, recent_damage=True, just_respawned=True) == {
        "phase": "dead",
        "because": ["not_alive"],
    }


def test_damage_taken_between_readings_reads_as_danger() -> None:
    """The one damage signal a single reading cannot carry: a health lower than the
    previous reading's. It names danger even with nothing in view."""

    assert survival_reading(reading(), recent_damage=True, just_respawned=False) == {
        "phase": "in_danger",
        "because": ["taking_damage"],
    }


def test_a_hostile_in_sight_within_threat_range_reads_as_danger() -> None:
    assert survival_reading(
        reading(entities=(slime(at=8.0),)), recent_damage=False, just_respawned=False
    ) == {"phase": "in_danger", "because": ["hostile_nearby"]}


@pytest.mark.parametrize(
    "entity",
    [
        # Behind the camera: the client rendered it, the Kin cannot see it.
        slime(at=2.0, los=False),
        # Out of the threat range a hostile closes in a few seconds.
        slime(at=9.0),
    ],
)
def test_a_hostile_the_threat_scan_does_not_hold_is_not_the_phase(
    entity: EntityCandidate,
) -> None:
    assert survival_reading(
        reading(entities=(entity,)), recent_damage=False, just_respawned=False
    ) == {
        "phase": "stable",
        "because": [],
    }


def test_danger_outranks_hunger_and_injury_without_hiding_them() -> None:
    """The phase is the most urgent condition; `because` is every fact that applies,
    so the model still sees the hunger and the wound it will have to answer next."""

    hurt_and_hungry = reading(health=5.0, food=2, entities=(slime(at=2.0),))

    assert survival_reading(hurt_and_hungry, recent_damage=True, just_respawned=False) == {
        "phase": "in_danger",
        "because": [
            "taking_damage",
            "hostile_nearby",
            "food_at_or_below_2",
            "health_below_half",
        ],
    }


@pytest.mark.parametrize(
    ("food", "phase", "because"),
    [
        (2, "starving", ["food_at_or_below_2"]),
        (3, "hungry", ["food_at_or_below_6"]),
        (6, "hungry", ["food_at_or_below_6"]),
        (7, "stable", []),
    ],
)
def test_hunger_steps_at_the_two_food_numbers_the_safety_tier_uses(
    food: int, phase: str, because: list[str]
) -> None:
    assert survival_reading(reading(food=food), recent_damage=False, just_respawned=False) == {
        "phase": phase,
        "because": because,
    }


def test_starvation_outranks_a_wound_without_hiding_it() -> None:
    assert survival_reading(
        reading(health=5.0, food=2), recent_damage=False, just_respawned=False
    ) == {
        "phase": "starving",
        "because": ["food_at_or_below_2", "health_below_half"],
    }


@pytest.mark.parametrize(
    ("health", "phase", "because"),
    [
        (9.9, "badly_hurt", ["health_below_half"]),
        (10.0, "hurt", ["health_below_90_percent"]),
        (17.9, "hurt", ["health_below_90_percent"]),
        (18.0, "stable", []),
    ],
)
def test_health_steps_at_half_and_ninety_percent(
    health: float, phase: str, because: list[str]
) -> None:
    assert survival_reading(reading(health=health), recent_damage=False, just_respawned=False) == {
        "phase": phase,
        "because": because,
    }


@pytest.mark.parametrize(
    ("health", "food", "recent_damage", "just_respawned", "phase"),
    [
        (5.0, 6, False, False, "badly_hurt"),
        (17.0, 6, False, False, "hungry"),
        (17.0, 20, False, True, "hurt"),
    ],
)
def test_the_phase_follows_the_declared_priority_when_conditions_overlap(
    health: float,
    food: int,
    recent_damage: bool,
    just_respawned: bool,
    phase: str,
) -> None:
    assert (
        survival_phase(
            reading(health=health, food=food),
            recent_damage=recent_damage,
            just_respawned=just_respawned,
        )
        == phase
    )


def test_a_confirmed_respawn_reads_as_recovery() -> None:
    """The fact local state had and the summary did not: the body is whole again, but
    no step since the respawn has shown the ground around it safe."""

    assert survival_reading(reading(), recent_damage=False, just_respawned=True) == {
        "phase": "recovering",
        "because": ["just_respawned"],
    }


def test_a_body_condition_outranks_recovery_without_hiding_it() -> None:
    assert survival_reading(reading(food=2), recent_damage=False, just_respawned=True) == {
        "phase": "starving",
        "because": ["food_at_or_below_2", "just_respawned"],
    }


def test_every_phase_has_one_safety_number() -> None:
    """The safety tier is read off this same phase, so a phase with no number would be
    a phase one consumer cannot order. The numbers are the tiers the mind already used:
    9 dead, 7 badly hurt or starving or in danger, 3 hungry or hurt, 1 otherwise."""

    assert set(SAFETY_NEED_BY_PHASE) == set(SURVIVAL_PHASES)
    assert SAFETY_NEED_BY_PHASE == {
        "dead": 9,
        "in_danger": 7,
        "starving": 7,
        "badly_hurt": 7,
        "hungry": 3,
        "hurt": 3,
        "recovering": 1,
        "stable": 1,
    }
